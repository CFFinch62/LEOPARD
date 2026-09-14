"""Phase 17: components (`serialport`, `tcpclient`, `udplistener`, `timer`), the hex/bitwise/
NMEA helpers, and runtime errors inside event handlers stopping the program cleanly.

Nothing here needs hardware or a network: a serial port is a pseudo-terminal pair
(`os.openpty`), and TCP/UDP peers are plain Python sockets on 127.0.0.1. Receiving is
asynchronous, so every test pumps the Qt event loop (`wait_ms`) before checking results.
"""

import os
import socket
import sys

import pytest

from leopard_lang.builtins_core import (
    leo_bit_and,
    leo_bit_or,
    leo_bit_xor,
    leo_from_hex,
    leo_hex,
    leo_nmea_checksum,
    leo_nmea_valid,
)
from leopard_lang.errors import LeopardRuntimeError, LeopardSyntaxError
from leopard_lang.interpreter import interpret
from leopard_lang import ast_nodes as ast
from leopard_lang.lexer import tokenize
from leopard_lang.parser import parse

GGA = "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"


# ---------------------------------------------------------------------------
# hex / bitwise / NMEA helpers (no GUI)
# ---------------------------------------------------------------------------


def test_hex_and_from_hex():
    assert leo_hex(255) == "FF"
    assert leo_hex(10, 2) == "0A"
    assert leo_hex(0, 4) == "0000"
    assert leo_from_hex("ff") == 255
    assert leo_from_hex(" 0A ") == 10


@pytest.mark.parametrize("bad", ["", "xyz", "0x10", "-1"])
def test_from_hex_rejects_non_hex(bad):
    with pytest.raises(ValueError, match="is not a hex number"):
        leo_from_hex(bad)


def test_hex_rejects_negative_and_fractional():
    with pytest.raises(ValueError):
        leo_hex(-1)
    with pytest.raises(TypeError):
        leo_hex(1.5)


def test_bitwise():
    assert leo_bit_and(0b1100, 0b1010) == 0b1000
    assert leo_bit_or(0b1100, 0b1010) == 0b1110
    assert leo_bit_xor(0b1100, 0b1010) == 0b0110
    with pytest.raises(ValueError):
        leo_bit_xor(-1, 1)


def test_nmea_checksum_ignores_leading_dollar_and_trailing_checksum():
    assert leo_nmea_checksum(GGA) == "47"
    assert leo_nmea_checksum(GGA[1 : GGA.index("*")]) == "47"
    assert leo_nmea_checksum("!AIVDM,1,1,,A,13aEOK?P00PD2wVMdLDRhgvL289?,0*26") == "26"


@pytest.mark.parametrize(
    "sentence, valid",
    [
        (GGA, True),
        (GGA + "\r\n", True),
        (GGA.replace("4807", "4808"), False),  # body changed, checksum didn't
        (GGA[:-2] + "48", False),
        (GGA[:-3], False),  # no checksum at all
        (GGA[:-2] + "ZZ", False),
        (GGA[1:], False),  # no leading $
        ("", False),
        ("garbage*", False),
    ],
)
def test_nmea_valid(sentence, valid):
    assert leo_nmea_valid(sentence) is valid


def test_helpers_callable_from_leopard(capsys):
    interpret(parse(tokenize(
        'print hex(bit_xor(from_hex("F0"), 15), 2)\n'
        f'print nmea_valid("{GGA}")\n'
        'print nmea_checksum("GPGGA,1")\n'
    )))
    assert capsys.readouterr().out.splitlines() == ["FF", "true", leo_nmea_checksum("GPGGA,1")]


def test_carriage_return_and_tab_escapes():
    assert tokenize(r'"a\r\nb\tc"')[0].value == "a\r\nb\tc"


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["serialport", "tcpclient", "udplistener", "timer"])
def test_component_declaration_parses(kind):
    prog = parse(tokenize(f"{kind} as thing\n"))
    assert prog.body == [ast.ComponentDecl(kind=kind, name="thing", line=1)]


def test_component_declaration_takes_no_geometry():
    with pytest.raises(LeopardSyntaxError, match="a serialport has no position or size"):
        parse(tokenize("serialport as gps at 0, 0, 10, 10\n"))


@pytest.mark.parametrize("event", ["receive", "disconnect", "tick"])
def test_new_events_parse(event):
    prog = parse(tokenize(f"on {event} thing:\n    x = 1\n"))
    (handler,) = prog.body
    assert (handler.event, handler.target) == (event, "thing")


def test_component_in_bare_script_needs_a_window():
    with pytest.raises(LeopardRuntimeError, match="a serialport needs a window"):
        interpret(parse(tokenize("serialport as gps\n")))


def test_list_serial_ports_in_bare_script_needs_a_window():
    with pytest.raises(LeopardRuntimeError, match="needs a window"):
        interpret(parse(tokenize("ports = list_serial_ports()\n")))


# ---------------------------------------------------------------------------
# GUI runtime
# ---------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
pytest.importorskip("PyQt6.QtSerialPort")
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QTextEdit  # noqa: E402

from leopard_lang.gui.app_host import run_window  # noqa: E402
from leopard_lang.gui.components import (  # noqa: E402
    SerialPortComponent,
    TcpClientComponent,
    TimerComponent,
    UdpListenerComponent,
)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def wait_ms(ms: int = 150) -> None:
    QTest.qWait(ms)


def build(qapp, body: str, **kwargs):
    """`body` is the window's contents, already indented one level. A textedit named `out`
    is always declared first, so handlers have somewhere to record what happened."""
    source = 'window "W", 200, 100:\n    textedit as out at 0, 0, 200, 100\n' + body
    return run_window(parse(tokenize(source)), existing_app=qapp, **kwargs)


def out_text(window) -> str:
    (edit,) = window.findChildren(QTextEdit)
    return edit.toPlainText()


def free_port(kind: int = socket.SOCK_STREAM) -> int:
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# -- timer ---------------------------------------------------------------------


def test_timer_ticks_until_stopped(qapp):
    window = build(qapp, (
        "    count = 0\n"
        "    timer as clock\n"
        "    clock.interval = 20\n"
        "    on tick clock:\n"
        "        count = count + 1\n"
        "        out.text = str(count)\n"
        "        if count = 3:\n"
        "            clock.stop()\n"
        "    clock.start()\n"
    ))
    (timer,) = window.findChildren(TimerComponent)
    wait_ms(300)
    assert out_text(window) == "3"
    assert timer.get_property("running") is False


def test_timer_properties(qapp):
    window = build(qapp, (
        "    timer as clock\n"
        "    out.text = str(clock.interval) & \" \" & str(clock.running)\n"
        "    clock.interval = 250\n"
        "    clock.start()\n"
        "    out.text = out.text & \" \" & str(clock.interval) & \" \" & str(clock.running)\n"
    ))
    assert out_text(window) == "1000 false 250 true"
    window.close()


def test_on_tick_needs_a_timer(qapp):
    with pytest.raises(LeopardRuntimeError, match="'on tick' needs a timer"):
        build(qapp, "    on tick out:\n        x = 1\n")


def test_event_a_component_does_not_have(qapp):
    with pytest.raises(LeopardRuntimeError, match="'on disconnect' is not an event a udplistener has"):
        build(qapp, "    udplistener as ais\n    on disconnect ais:\n        x = 1\n")


def test_closing_the_window_stops_timers(qapp):
    window = build(qapp, "    timer as clock\n    clock.start()\n")
    (timer,) = window.findChildren(TimerComponent)
    window.close()
    assert timer.get_property("running") is False


# -- errors inside handlers ------------------------------------------------------


def test_runtime_error_in_handler_stops_program_instead_of_aborting(qapp):
    errors = []
    window = build(qapp, (
        "    timer as clock\n"
        "    clock.interval = 10\n"
        "    on tick clock:\n"
        '        out.text = out.text & "x"\n'
        "        bad = [1][5]\n"
        "    clock.start()\n"
    ), on_error=errors.append)
    (timer,) = window.findChildren(TimerComponent)
    wait_ms(100)
    assert len(errors) == 1
    assert "Line 7: list index 5 is out of range" in str(errors[0])
    assert window.leo_error is errors[0]
    assert out_text(window) == "x"  # the handler ran exactly once
    assert timer.get_property("running") is False
    assert not window.isVisible()


def test_error_in_setup_code_releases_components(qapp, pty_pair):
    _master, path = pty_pair
    with pytest.raises(LeopardRuntimeError):
        build(qapp, (
            "    serialport as gps\n"
            f'    gps.device = "{path}"\n'
            "    gps.open()\n"
            "    bad = [1][5]\n"
        ))
    # The same device can be opened again straight away — nothing kept it locked.
    window = build(qapp, f'    serialport as gps\n    gps.device = "{path}"\n    out.text = str(gps.open())\n')
    assert out_text(window) == "true"
    window.close()


# -- serialport ------------------------------------------------------------------


@pytest.fixture
def pty_pair():
    if sys.platform == "win32":
        pytest.skip("pseudo-terminals are POSIX-only")
    import tty

    master, slave = os.openpty()
    tty.setraw(master)
    path = os.ttyname(slave)
    yield master, path
    for fd in (master, slave):
        try:
            os.close(fd)
        except OSError:
            pass


SERIAL_ECHO = (
    "    serialport as gps\n"
    '    gps.device = "{path}"\n'
    "    gps.baud = 38400\n"
    "    out.text = str(gps.open())\n"
    "    on receive gps:\n"
    '        out.text = out.text & "|" & gps.line\n'
    '        gps.write_line("ACK " & gps.line)\n'
    "    on disconnect gps:\n"
    '        out.text = out.text & "|lost"\n'
)


def test_serial_receives_lines_including_split_ones(qapp, pty_pair):
    master, path = pty_pair
    window = build(qapp, SERIAL_ECHO.format(path=path))
    os.write(master, b"$GPRMC,1*00\r\n$GPGGA,2")
    wait_ms()
    assert out_text(window) == "true|$GPRMC,1*00"
    os.write(master, b"*11\r\n\r\nbare-cr\rbare-lf\n")
    wait_ms()
    assert out_text(window) == "true|$GPRMC,1*00|$GPGGA,2*11|bare-cr|bare-lf"
    window.close()


def test_serial_write_sends_bytes(qapp, pty_pair):
    master, path = pty_pair
    window = build(qapp, SERIAL_ECHO.format(path=path))
    os.write(master, b"hello\r\n")
    wait_ms()
    os.set_blocking(master, False)
    assert os.read(master, 1000) == b"ACK hello\r\n"
    window.close()


def test_serial_unplugged_fires_disconnect(qapp, pty_pair):
    master, path = pty_pair
    window = build(qapp, SERIAL_ECHO.format(path=path))
    (port,) = window.findChildren(SerialPortComponent)
    os.close(master)
    wait_ms(300)
    assert out_text(window).endswith("|lost")
    assert port.get_property("connected") is False
    assert port.get_property("last_error") != ""


def test_serial_open_failure_reports_instead_of_raising(qapp):
    window = build(qapp, (
        "    serialport as gps\n"
        '    gps.device = "/dev/does-not-exist-leopard"\n'
        '    out.text = str(gps.open()) & "|" & str(gps.connected) & "|" & gps.last_error\n'
    ))
    ok, connected, error = out_text(window).split("|")
    assert (ok, connected) == ("false", "false")
    assert error != ""


def test_serial_open_without_device(qapp):
    window = build(qapp, '    serialport as gps\n    out.text = str(gps.open()) & "|" & gps.last_error\n')
    assert out_text(window) == "false|no device set — assign '.device' first"


def test_serial_write_when_closed_returns_false(qapp):
    window = build(qapp, '    serialport as gps\n    out.text = str(gps.write("x"))\n')
    assert out_text(window) == "false"


def test_serial_default_settings_are_nmea_0183(qapp):
    window = build(qapp, (
        "    serialport as gps\n"
        '    out.text = str(gps.baud) & " " & str(gps.databits) & " " & gps.parity & " " & '
        'str(gps.stopbits) & " " & gps.flowcontrol\n'
    ))
    assert out_text(window) == "4800 8 none 1 none"


def test_serial_settings_round_trip(qapp):
    window = build(qapp, (
        "    serialport as gps\n"
        "    gps.baud = 38400\n"
        "    gps.databits = 7\n"
        '    gps.parity = "Even"\n'
        "    gps.stopbits = 2\n"
        '    gps.flowcontrol = "hardware"\n'
        '    out.text = str(gps.baud) & " " & str(gps.databits) & " " & gps.parity & " " & '
        'str(gps.stopbits) & " " & gps.flowcontrol\n'
    ))
    assert out_text(window) == "38400 7 even 2 hardware"


@pytest.mark.parametrize(
    "stmt, message",
    [
        ('gps.baud = "fast"', "'.baud' needs a whole number"),
        ("gps.databits = 9", "'.databits' must be between 5 and 8"),
        ('gps.parity = "sideways"', "'.parity' must be one of"),
        ("gps.stopbits = 3", "'.stopbits' must be 1 or 2"),
        ('gps.line = "x"', "'.line' is read-only"),
        ("gps.connected = true", "'.connected' is read-only"),
        ("x = gps.colour", "'.colour' is not a property of a serialport"),
        ("gps.fly()", r"'\.fly\(\)' is not a recognized method"),
        ('gps.write(5)', "write\\(\\) needs a string"),
    ],
)
def test_serial_misuse_is_a_runtime_error(qapp, stmt, message):
    with pytest.raises(LeopardRuntimeError, match=message):
        build(qapp, f"    serialport as gps\n    {stmt}\n")


def test_list_serial_ports_returns_a_list(qapp):
    window = build(qapp, "    out.text = type_of(list_serial_ports())\n")
    assert out_text(window) == "list"


# -- tcpclient -------------------------------------------------------------------


TCP_CLIENT = (
    "    tcpclient as feed\n"
    '    feed.host = "127.0.0.1"\n'
    "    feed.port = {port}\n"
    "    feed.timeout = 1000\n"
    '    out.text = str(feed.open()) & "|" & str(feed.connected)\n'
    "    on receive feed:\n"
    '        out.text = out.text & "|" & feed.line\n'
    "    on disconnect feed:\n"
    '        out.text = out.text & "|lost"\n'
)


def test_tcp_client_receives_lines_and_sees_disconnect(qapp):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        window = build(qapp, TCP_CLIENT.format(port=port))
        conn, _ = server.accept()
        with conn:
            conn.sendall(f"{GGA}\r\n$GPRMC,par".encode())
            wait_ms()
            assert out_text(window) == f"true|true|{GGA}"
            conn.sendall(b"tial")
            wait_ms()
        wait_ms(200)
    # The unterminated final line is delivered when the peer closes, then on disconnect.
    assert out_text(window) == f"true|true|{GGA}|$GPRMC,partial|lost"
    (client,) = window.findChildren(TcpClientComponent)
    assert client.get_property("connected") is False


def test_tcp_client_connection_refused_reports(qapp):
    window = build(qapp, TCP_CLIENT.format(port=free_port()) + '    out.text = out.text & "|" & feed.last_error\n')
    ok, connected, error = out_text(window).split("|")
    assert (ok, connected) == ("false", "false")
    assert error != ""


def test_tcp_client_close_does_not_fire_disconnect(qapp):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        window = build(qapp, TCP_CLIENT.format(port=server.getsockname()[1]) + "    feed.close()\n")
        wait_ms()
    assert out_text(window) == "true|true"


def test_tcp_client_is_receive_only(qapp):
    with pytest.raises(LeopardRuntimeError, match="'.write\\(\\)' is not a recognized method"):
        build(qapp, '    tcpclient as feed\n    feed.write("x")\n')


def test_tcp_client_needs_host_and_port(qapp):
    window = build(qapp, '    tcpclient as feed\n    out.text = str(feed.open()) & "|" & feed.last_error\n')
    assert out_text(window) == "false|set '.host' and '.port' first"


# -- udplistener -----------------------------------------------------------------


def test_udp_listener_receives_datagrams(qapp):
    port = free_port(socket.SOCK_DGRAM)
    window = build(qapp, (
        "    udplistener as ais\n"
        f"    ais.port = {port}\n"
        "    out.text = str(ais.open())\n"
        "    on receive ais:\n"
        '        out.text = out.text & "|" & ais.line & "@" & ais.sender\n'
    ))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        # Two sentences in one datagram, then one with no terminator at all.
        sender.sendto(b"!AIVDM,1*00\r\n$GPGGA,2*00\r\n", ("127.0.0.1", port))
        sender.sendto(b"$GPRMC,3*00", ("127.0.0.1", port))
        wait_ms()
    assert out_text(window) == "true|!AIVDM,1*00@127.0.0.1|$GPGGA,2*00@127.0.0.1|$GPRMC,3*00@127.0.0.1"
    window.close()
    (listener,) = window.findChildren(UdpListenerComponent)
    assert listener.get_property("connected") is False


def test_udp_listener_needs_a_port(qapp):
    window = build(qapp, '    udplistener as ais\n    out.text = str(ais.open()) & "|" & ais.last_error\n')
    assert out_text(window) == "false|set '.port' first"


def test_udp_listener_is_receive_only(qapp):
    with pytest.raises(LeopardRuntimeError, match="is not a recognized method"):
        build(qapp, '    udplistener as ais\n    ais.write("x")\n')
