"""Non-visual components (GRAMMAR.md §17): `serialport`, `tcpclient`, `udplistener`, `timer`.

A component is declared like a control but has no caption and no `at x, y, w, h` —
`serialport as gps` — and is used the same way: properties (`gps.baud = 4800`), methods
(`gps.open()`), and parameterless `on <event> <name>:` handlers that read what happened
back through a property (`gps.line`), the pattern `on mousemove` + `.mouse_x` established.

Everything is event-driven on Qt's own loop — QSerialPort, QTcpSocket, QUdpSocket and
QTimer all signal when there's work, so no threads are involved and a window never
freezes waiting for data. The one deliberate exception is `tcpclient.open()`, which waits
up to `.timeout` milliseconds for the connection so it can return true/false directly.

Communication problems are reported, never raised: `.open()`/`.write()` return true/false,
`.last_error` says why, and a dropped connection fires `on disconnect`. Leopard has no way
to catch an error (GRAMMAR.md §16), and a cable being unplugged isn't a bug in the program.
Misuse that *is* a bug in the program (a string where `.baud` needs a number) still raises.

Received bytes are decoded as Latin-1, so every byte 0-255 maps to exactly one character
and nothing received can fail to decode. `.write()` encodes the same way.
"""

from __future__ import annotations

import sys
from typing import Any, Callable

from PyQt6.QtCore import QIODeviceBase, QObject, QTimer, pyqtSignal
from PyQt6.QtNetwork import QAbstractSocket, QHostAddress, QTcpSocket, QUdpSocket
from PyQt6.QtSerialPort import QSerialPort, QSerialPortInfo

from ..errors import describe_type

# A line longer than this with no terminator is delivered as-is rather than buffered
# forever — e.g. a serial port opened at the wrong baud rate produces no line endings.
# NMEA 0183 caps a sentence at 82 characters.
_MAX_LINE = 4096


def _require_str(value: object, prop: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"'.{prop}' needs a string, not {describe_type(value)}")
    return value


def _require_whole(value: object, prop: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"'.{prop}' needs a whole number, not {describe_type(value)}")
    if not lo <= value <= hi:
        raise ValueError(f"'.{prop}' must be between {lo} and {hi}, not {value}")
    return value


def _require_choice(value: object, prop: str, choices: dict) -> Any:
    if not isinstance(value, str) or value.lower() not in choices:
        names = ", ".join(f'"{c}"' for c in choices)
        raise ValueError(f"'.{prop}' must be one of {names}")
    return choices[value.lower()]


class LeopardComponent(QObject):
    """Base for every component: a property/method table the GUI dispatchers consult,
    plus the Qt signal name behind each `on <event>` this component supports."""

    kind = ""
    # event name -> name of the pyqtSignal attribute that fires it
    events: dict[str, str] = {}

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._getters: dict[str, Callable[[], Any]] = {}
        self._setters: dict[str, Callable[[Any], None]] = {}
        self._methods: dict[str, Callable[..., Any]] = {}

    def get_property(self, name: str) -> Any:
        getter = self._getters.get(name)
        if getter is None:
            raise ValueError(f"'.{name}' is not a property of a {self.kind}")
        return getter()

    def set_property(self, name: str, value: Any) -> None:
        setter = self._setters.get(name)
        if setter is None:
            if name in self._getters:
                raise ValueError(f"'.{name}' is read-only")
            raise ValueError(f"'.{name}' is not a property of a {self.kind}")
        setter(value)

    def method(self, name: str) -> Callable[..., Any] | None:
        return self._methods.get(name)

    def shutdown(self) -> None:
        """Called when the program's window closes: release ports, stop timers."""


class _LineComponent(LeopardComponent):
    """Shared by every component that receives text: splits incoming data into lines and
    fires `on receive` once per line, with that line readable as `.line`.

    Any of "\\r\\n", "\\n" or a bare "\\r" ends a line; empty lines are skipped.
    """

    received = pyqtSignal()

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._line = ""
        self._last_error = ""
        self._pending = ""
        self._getters.update({"line": lambda: self._line, "last_error": lambda: self._last_error})

    def _feed(self, data: bytes, *, complete: bool = False) -> None:
        text = self._pending + data.decode("latin-1")
        parts = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        self._pending = "" if complete else parts.pop()
        if len(self._pending) > _MAX_LINE:
            parts.append(self._pending)
            self._pending = ""
        self._deliver(parts)

    def _flush_pending(self) -> None:
        """Deliver an unterminated final line when the connection ends — called just as
        the source goes away, so it skips `_deliver`'s still-receiving check."""
        if self._pending:
            self._line, self._pending = self._pending, ""
            self.received.emit()

    def _deliver(self, lines: list[str]) -> None:
        for line in lines:
            if line == "":
                continue
            if not self._is_receiving():
                break  # closed (or the program stopped on an error) mid-batch
            self._line = line
            self.received.emit()

    def _is_receiving(self) -> bool:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# serialport
# ---------------------------------------------------------------------------

_PARITIES = {
    "none": QSerialPort.Parity.NoParity,
    "even": QSerialPort.Parity.EvenParity,
    "odd": QSerialPort.Parity.OddParity,
    "mark": QSerialPort.Parity.MarkParity,
    "space": QSerialPort.Parity.SpaceParity,
}
_FLOW_CONTROLS = {
    "none": QSerialPort.FlowControl.NoFlowControl,
    "hardware": QSerialPort.FlowControl.HardwareControl,
    "software": QSerialPort.FlowControl.SoftwareControl,
}
_DATA_BITS = {
    5: QSerialPort.DataBits.Data5,
    6: QSerialPort.DataBits.Data6,
    7: QSerialPort.DataBits.Data7,
    8: QSerialPort.DataBits.Data8,
}
_STOP_BITS = {1: QSerialPort.StopBits.OneStop, 2: QSerialPort.StopBits.TwoStop}


def _key_for(table: dict, value: Any) -> Any:
    return next(k for k, v in table.items() if v == value)


class SerialPortComponent(_LineComponent):
    kind = "serialport"
    events = {"receive": "received", "disconnect": "lost"}

    lost = pyqtSignal()

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._device = ""
        self._port = QSerialPort(self)
        # NMEA 0183's standard settings: 4800 baud, 8 data bits, no parity, 1 stop bit.
        self._port.setBaudRate(4800)
        self._port.setDataBits(QSerialPort.DataBits.Data8)
        self._port.setParity(QSerialPort.Parity.NoParity)
        self._port.setStopBits(QSerialPort.StopBits.OneStop)
        self._port.setFlowControl(QSerialPort.FlowControl.NoFlowControl)
        self._port.readyRead.connect(self._on_ready_read)
        self._port.errorOccurred.connect(self._on_error)

        self._getters.update({
            "device": lambda: self._device,
            "baud": self._port.baudRate,
            "databits": lambda: _key_for(_DATA_BITS, self._port.dataBits()),
            "parity": lambda: _key_for(_PARITIES, self._port.parity()),
            "stopbits": lambda: _key_for(_STOP_BITS, self._port.stopBits()),
            "flowcontrol": lambda: _key_for(_FLOW_CONTROLS, self._port.flowControl()),
            "connected": self._port.isOpen,
        })
        self._setters.update({
            "device": self._set_device,
            "baud": lambda v: self._port.setBaudRate(_require_whole(v, "baud", 1, 4_000_000)),
            "databits": lambda v: self._port.setDataBits(_DATA_BITS[_require_whole(v, "databits", 5, 8)]),
            "parity": lambda v: self._port.setParity(_require_choice(v, "parity", _PARITIES)),
            "stopbits": self._set_stopbits,
            "flowcontrol": lambda v: self._port.setFlowControl(_require_choice(v, "flowcontrol", _FLOW_CONTROLS)),
        })
        self._methods.update({
            "open": self.open,
            "close": self.close,
            "write": self.write,
            "write_line": self.write_line,
        })

    def _set_device(self, value: object) -> None:
        device = _require_str(value, "device")
        if self._port.isOpen():
            raise ValueError("close the serialport before changing '.device'")
        self._device = device

    def _set_stopbits(self, value: object) -> None:
        if value not in (1, 2) or isinstance(value, bool):
            raise ValueError("'.stopbits' must be 1 or 2")
        self._port.setStopBits(_STOP_BITS[value])

    def open(self) -> bool:
        if self._port.isOpen():
            return True
        if self._device == "":
            self._last_error = "no device set — assign '.device' first"
            return False
        self._port.setPortName(self._device)
        self._pending = ""
        if not self._port.open(QIODeviceBase.OpenModeFlag.ReadWrite):
            self._last_error = self._port.errorString()
            return False
        self._last_error = ""
        return True

    def close(self) -> None:
        if self._port.isOpen():
            self._port.flush()
            self._port.close()
        self._pending = ""

    def write(self, text: str) -> bool:
        if not isinstance(text, str):
            raise TypeError(f"write() needs a string, not {describe_type(text)}")
        if not self._port.isOpen():
            self._last_error = "the serialport is not open"
            return False
        try:
            data = text.encode("latin-1")
        except UnicodeEncodeError:
            raise ValueError("write() can only send characters with codes 0 to 255") from None
        if self._port.write(data) != len(data):
            self._last_error = self._port.errorString()
            return False
        return True

    def write_line(self, text: str) -> bool:
        if not isinstance(text, str):
            raise TypeError(f"write_line() needs a string, not {describe_type(text)}")
        return self.write(text + "\r\n")

    def shutdown(self) -> None:
        self.close()

    def _is_receiving(self) -> bool:
        return self._port.isOpen()

    def _on_ready_read(self) -> None:
        self._feed(bytes(self._port.readAll()))

    def _on_error(self, error: QSerialPort.SerialPortError) -> None:
        if error == QSerialPort.SerialPortError.NoError:
            return
        was_open = self._port.isOpen()
        message = self._port.errorString()
        if error == QSerialPort.SerialPortError.ReadError and message in ("", "Unknown error"):
            message = "the device stopped responding (read error)"
        self._last_error = message
        # A vanished device (unplugged USB adapter) leaves the port unusable, so close it and
        # tell the program. Qt 6.5+ reports that as ResourceError; Qt 6.4 (Ubuntu 24.04's
        # system PyQt6) reports ReadError instead, and repeats it endlessly while the port
        # stays open — so a read error is treated as the device being gone too.
        lost_errors = (QSerialPort.SerialPortError.ResourceError, QSerialPort.SerialPortError.ReadError)
        if error in lost_errors and was_open:
            self._flush_pending()
            self._port.close()
            self.lost.emit()


# ---------------------------------------------------------------------------
# tcpclient (receive only)
# ---------------------------------------------------------------------------


class TcpClientComponent(_LineComponent):
    kind = "tcpclient"
    events = {"receive": "received", "disconnect": "lost"}

    lost = pyqtSignal()

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._host = ""
        self._port = 0
        self._timeout = 3000
        self._closing = False
        self._socket = QTcpSocket(self)
        self._socket.readyRead.connect(self._on_ready_read)
        self._socket.disconnected.connect(self._on_disconnected)

        self._getters.update({
            "host": lambda: self._host,
            "port": lambda: self._port,
            "timeout": lambda: self._timeout,
            "connected": self._is_receiving,
        })
        self._setters.update({
            "host": lambda v: setattr(self, "_host", _require_str(v, "host")),
            "port": lambda v: setattr(self, "_port", _require_whole(v, "port", 1, 65535)),
            "timeout": lambda v: setattr(self, "_timeout", _require_whole(v, "timeout", 1, 600_000)),
        })
        self._methods.update({"open": self.open, "close": self.close})

    def open(self) -> bool:
        if self._is_receiving():
            return True
        if self._host == "" or self._port == 0:
            self._last_error = "set '.host' and '.port' first"
            return False
        self._abort()
        self._pending = ""
        self._socket.connectToHost(self._host, self._port)
        if not self._socket.waitForConnected(self._timeout):
            self._last_error = self._socket.errorString()
            self._abort()
            return False
        self._last_error = ""
        return True

    def close(self) -> None:
        self._abort()
        self._pending = ""

    def _abort(self) -> None:
        """Drop the socket without firing `on disconnect` — only when there's something to
        drop, since aborting an idle QTcpSocket prints a Qt warning to the console."""
        if self._socket.state() == QAbstractSocket.SocketState.UnconnectedState:
            return
        self._closing = True
        try:
            self._socket.abort()
        finally:
            self._closing = False

    def shutdown(self) -> None:
        self.close()

    def _is_receiving(self) -> bool:
        return self._socket.state() == QAbstractSocket.SocketState.ConnectedState

    def _on_ready_read(self) -> None:
        self._feed(bytes(self._socket.readAll()))

    def _on_disconnected(self) -> None:
        if self._closing:
            return
        self._last_error = self._socket.errorString() or "the connection was closed"
        self._flush_pending()
        self.lost.emit()


# ---------------------------------------------------------------------------
# udplistener (receive only)
# ---------------------------------------------------------------------------


class UdpListenerComponent(_LineComponent):
    kind = "udplistener"
    events = {"receive": "received"}

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._port = 0
        self._sender = ""
        self._socket = QUdpSocket(self)
        self._socket.readyRead.connect(self._on_ready_read)

        self._getters.update({
            "port": lambda: self._port,
            "sender": lambda: self._sender,
            "connected": self._is_receiving,
        })
        self._setters.update({"port": self._set_port})
        self._methods.update({"open": self.open, "close": self.close})

    def _set_port(self, value: object) -> None:
        port = _require_whole(value, "port", 1, 65535)
        if self._is_receiving():
            raise ValueError("close the udplistener before changing '.port'")
        self._port = port

    def open(self) -> bool:
        if self._is_receiving():
            return True
        if self._port == 0:
            self._last_error = "set '.port' first"
            return False
        # ShareAddress lets several programs (e.g. a chart plotter and this one) listen
        # to the same broadcast NMEA feed at once.
        flags = (
            QAbstractSocket.BindFlag.ShareAddress | QAbstractSocket.BindFlag.ReuseAddressHint
        )
        if not self._socket.bind(QHostAddress(QHostAddress.SpecialAddress.AnyIPv4), self._port, flags):
            self._last_error = self._socket.errorString()
            return False
        self._last_error = ""
        return True

    def close(self) -> None:
        self._socket.close()

    def shutdown(self) -> None:
        self.close()

    def _is_receiving(self) -> bool:
        return self._socket.state() == QAbstractSocket.SocketState.BoundState

    def _on_ready_read(self) -> None:
        while self._socket.hasPendingDatagrams():
            datagram = self._socket.receiveDatagram()
            self._sender = datagram.senderAddress().toString().removeprefix("::ffff:")
            # Each datagram stands alone: a final line with no terminator is still complete.
            self._feed(bytes(datagram.data()), complete=True)
            if not self._is_receiving():
                break


# ---------------------------------------------------------------------------
# timer
# ---------------------------------------------------------------------------


class TimerComponent(LeopardComponent):
    kind = "timer"
    events = {"tick": "ticked"}

    ticked = pyqtSignal()

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.ticked.emit)

        self._getters.update({"interval": self._timer.interval, "running": self._timer.isActive})
        self._setters.update({
            "interval": lambda v: self._timer.setInterval(_require_whole(v, "interval", 1, 86_400_000)),
        })
        self._methods.update({"start": self._timer.start, "stop": self._timer.stop})

    def shutdown(self) -> None:
        self._timer.stop()


_COMPONENT_FACTORIES = {
    "serialport": SerialPortComponent,
    "tcpclient": TcpClientComponent,
    "udplistener": UdpListenerComponent,
    "timer": TimerComponent,
}


def build_component(kind: str, parent: QObject) -> LeopardComponent:
    return _COMPONENT_FACTORIES[kind](parent)


def list_serial_ports() -> list:
    ports = []
    for info in QSerialPortInfo.availablePorts():
        ports.append(info.portName() if sys.platform == "win32" else info.systemLocation())
    return sorted(ports)
