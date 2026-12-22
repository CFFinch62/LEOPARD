# Built by packaging/build-rpm.sh, which passes:
#   leopard_version   the version in pyproject.toml
#   leopard_repo      the repository root
# It packages the same tree as the .deb: packaging/deb/usr/ (launchers, desktop
# entry, icon) and packaging/deb/opt/leopard/ (staged by packaging/stage.sh).
# Nothing is compiled, so it can be built on any Linux that has rpmbuild --
# including Debian, Ubuntu and Mint (sudo apt install rpm).

Name:           leopard-lang
Version:        %{leopard_version}
Release:        1
Summary:        Leopard language runtime, CLI, and companion IDE
License:        MIT
URL:            https://github.com/CFFinch62/Leopard
BuildArch:      noarch

# The dependencies are written out by hand. rpmbuild's own scan would work them
# out differently on each distribution it is run on.
AutoReqProv:    no
Requires:       /usr/bin/python3
Requires:       python(abi) >= 3.12
# PyQt6 with QtMultimedia, QtNetwork and QtSerialPort. Fedora calls the package
# python3-pyqt6 and openSUSE python3-PyQt6; on both, the one package has all three.
Requires:       (python3-pyqt6 or python3-PyQt6)
Provides:       leopard-lang = %{version}-%{release}

# No compiled files, so nothing to strip, no debug package, and no byte-compiling
# with whichever Python the build computer happens to have.
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
# xz rather than zstd: every rpm in use can read it.
%global _binary_payload w6.xzdio

%description
Leopard is a beginner-friendly language for writing desktop GUI programs.
This package installs the language runtime, the leopard CLI, and the
Leopard IDE with a desktop launcher and icon.

%prep
%build

%install
rm -rf "%{buildroot}"
deb="%{leopard_repo}/packaging/deb"
install -d "%{buildroot}/opt" "%{buildroot}%{_bindir}" \
    "%{buildroot}%{_datadir}/applications" \
    "%{buildroot}%{_datadir}/icons/hicolor/scalable/apps" \
    "%{buildroot}%{_datadir}/licenses/%{name}"
cp -r "$deb/opt/leopard" "%{buildroot}/opt/leopard"
install -m 755 "$deb/usr/bin/leopard" "$deb/usr/bin/leopard-ide" "%{buildroot}%{_bindir}/"
# Fedora and openSUSE want the interpreter named outright, not found through env.
sed -i '1s|^#!.*|#!/usr/bin/python3|' "%{buildroot}%{_bindir}/leopard" "%{buildroot}%{_bindir}/leopard-ide"
install -m 644 "$deb/usr/share/applications/leopard-ide.desktop" "%{buildroot}%{_datadir}/applications/"
install -m 644 "$deb/usr/share/icons/hicolor/scalable/apps/leopard.svg" \
    "%{buildroot}%{_datadir}/icons/hicolor/scalable/apps/"
install -m 644 "%{leopard_repo}/LICENSE" "%{buildroot}%{_datadir}/licenses/%{name}/LICENSE"
# The source tree may be shared with Windows or synced: settle the permissions here.
find "%{buildroot}/opt/leopard" -type d -exec chmod 755 {} +
find "%{buildroot}/opt/leopard" -type f -exec chmod 644 {} +

%post
update-desktop-database %{_datadir}/applications >/dev/null 2>&1 || :
gtk-update-icon-cache -f %{_datadir}/icons/hicolor >/dev/null 2>&1 || :

%postun
update-desktop-database %{_datadir}/applications >/dev/null 2>&1 || :
gtk-update-icon-cache -f %{_datadir}/icons/hicolor >/dev/null 2>&1 || :

%files
%defattr(-,root,root,-)
%license %{_datadir}/licenses/%{name}/LICENSE
%{_bindir}/leopard
%{_bindir}/leopard-ide
%{_datadir}/applications/leopard-ide.desktop
%{_datadir}/icons/hicolor/scalable/apps/leopard.svg
/opt/leopard
