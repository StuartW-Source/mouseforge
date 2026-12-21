Name:           mouseforge
Version:        1.5.0
Release:        1%{?dist}
Summary:        Configure any mouse: DPI, polling rate, lighting, remapping and per-app profiles

License:        GPL-3.0-or-later
URL:            https://github.com/StuartW-Source/mouseforge
Source0:        %{url}/archive/v%{version}/%{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  python3-devel
BuildRequires:  systemd-rpm-macros
BuildRequires:  desktop-file-utils
BuildRequires:  libappstream-glib

Requires:       python3-pyqt6
Requires:       qt6-qtsvg
Requires:       python3-evdev
Requires:       python3-gobject
Requires:       hicolor-icon-theme
Recommends:     libnotify
Suggests:       libratbag-ratbagd
Suggests:       solaar

%description
MouseForge is one app for every mouse on Linux. It sets DPI stages, polling rate
and lighting through the right driver for your mouse (its own Glorious driver,
libratbag, OpenRazer, rivalcfg or Solaar), and pointer speed through your desktop.

Its remap service works on any mouse and desktop: button remapping, macros, a
shift layer, gestures, tap vs hold, chords, per-app buttons, automatic profile
switching per app or Steam game, a sniper/precision mode, click lock and dwell
click. It also has a tray icon, an on-screen display, battery history, a mouse
tester and a sensitivity calculator.

%prep
%autosetup -n %{name}-%{version}

%build
# Pure Python, installed as it is.

%install
install -d %{buildroot}%{python3_sitelib}
cp -a mouseforge %{buildroot}%{python3_sitelib}/
find %{buildroot}%{python3_sitelib} -name __pycache__ -prune -exec rm -rf {} +
install -Dm755 packaging/mouseforge-launcher %{buildroot}%{_bindir}/mouseforge
install -Dm644 data/mouseforge-remap.service %{buildroot}%{_userunitdir}/mouseforge-remap.service
install -Dm644 data/70-mouseforge.rules %{buildroot}%{_udevrulesdir}/70-mouseforge.rules
install -Dm644 data/mouseforge.desktop %{buildroot}%{_datadir}/applications/mouseforge.desktop
install -Dm644 mouseforge/gui/mouseforge.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/mouseforge.svg
install -Dm644 data/io.github.stuartw_source.mouseforge.metainfo.xml \
    %{buildroot}%{_metainfodir}/io.github.stuartw_source.mouseforge.metainfo.xml

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/mouseforge.desktop
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/*.metainfo.xml
PYTHONPATH=%{buildroot}%{python3_sitelib} %{python3} -c "import mouseforge.cli, mouseforge.remap.daemon"

%post
%udev_rules_update

%postun
%udev_rules_update

%files
%license LICENSE
%doc README.md
%{_bindir}/mouseforge
%{python3_sitelib}/mouseforge/
%{_userunitdir}/mouseforge-remap.service
%{_udevrulesdir}/70-mouseforge.rules
%{_datadir}/applications/mouseforge.desktop
%{_datadir}/icons/hicolor/scalable/apps/mouseforge.svg
%{_metainfodir}/io.github.stuartw_source.mouseforge.metainfo.xml

%changelog
* Mon Dec 21 2026 StuartW-Source <173950430+StuartW-Source@users.noreply.github.com> - 1.5.0-1
- Friendlier app: changes apply by themselves with Undo, mouse drawing, app picker, macro list, first-run walkthrough

* Sun Dec 13 2026 StuartW-Source <173950430+StuartW-Source@users.noreply.github.com> - 1.4.0-1
- First Fedora package: sharing, accessibility, switch health, sensitivity calculator
