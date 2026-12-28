%global debug_package %{nil}

Name:           openmonster
Version:        1.7.1
Release:        1%{?dist}
Summary:        Monster/Uniwill laptop control center for Linux

License:        GPL-3.0-or-later
URL:            https://github.com/talhayksk/openmonster
Source0:        %{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  make
Requires:       python3
Requires:       python3-pyqt6
Requires:       polkit
Requires:       kmod
Requires:       systemd
Recommends:     akmod-acpi_call
Recommends:     akmod-nvidia
Recommends:     v4l-utils

%description
OpenMonster is a Linux control center for Monster/Abra (Uniwill/Tongfang ODM)
laptops. It controls fan profiles through the EC universal fan table, keyboard
RGB, battery charge limit and Intel RAPL power limits, and provides live CPU,
GPU, RAM, disk and battery monitoring plus a system cleaner.

The GUI asks for a PolicyKit password once and then uses a privileged helper.
The same functionality is available as the monsterctl command line tool.

%prep
%setup -q

%build
# Kaynak arsivinde host'ta derlenmis bir binary kalirsa kullanma.
make clean
make %{?_smp_mflags}

%install
rm -rf %{buildroot}
make install DESTDIR=%{buildroot} PREFIX=/usr
# Fedora/RPM convention: unit files live in /usr/lib/systemd/system
rm -f %{buildroot}/etc/systemd/system/monster-ctrl-fanprofile.service
rm -f %{buildroot}/etc/systemd/system/monster-ctrl-profile.service
install -Dm0644 etc/monster-ctrl-fanprofile.service \
    %{buildroot}%{_unitdir}/monster-ctrl-fanprofile.service
install -Dm0644 etc/monster-ctrl-profile.service \
    %{buildroot}%{_unitdir}/monster-ctrl-profile.service

%post
if [ -f /etc/openmonster/kbd.conf ]; then
    chgrp video /etc/openmonster/kbd.conf >/dev/null 2>&1 || :
    chmod 0664 /etc/openmonster/kbd.conf >/dev/null 2>&1 || :
fi
udevadm control --reload-rules >/dev/null 2>&1 || :
udevadm trigger --subsystem-match=leds >/dev/null 2>&1 || :
systemctl daemon-reload >/dev/null 2>&1 || :
systemctl disable --now monster-ctrl-fanprofile.service >/dev/null 2>&1 || :
systemctl enable --now monster-ctrl-profile.service >/dev/null 2>&1 || :
systemctl restart monster-ctrl-profile.service >/dev/null 2>&1 || :
update-desktop-database -q /usr/share/applications >/dev/null 2>&1 || :
gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor >/dev/null 2>&1 || :

%preun
if [ $1 -eq 0 ]; then
    systemctl disable --now monster-ctrl-profile.service >/dev/null 2>&1 || :
    systemctl disable --now monster-ctrl-fanprofile.service >/dev/null 2>&1 || :
fi

%postun
systemctl daemon-reload >/dev/null 2>&1 || :

%files
%license LICENSE
%doc README.md
/usr/bin/monsterctl
/usr/bin/openmonster
/usr/share/openmonster/monstergui.py
/usr/share/openmonster/modes.py
/usr/share/openmonster/compat.json
/usr/share/doc/openmonster/uyumluluk.md
/usr/share/openmonster/assets/github.svg
/usr/share/applications/openmonster.desktop
/usr/share/icons/hicolor/*/apps/openmonster.png
/usr/share/icons/hicolor/scalable/apps/openmonster.svg
%config(noreplace) /etc/modprobe.d/monster-ctrl.conf
%config(noreplace) /etc/modules-load.d/monster-ctrl.load
%config(noreplace) /etc/openmonster/kbd.conf
%config(noreplace) /etc/logrotate.d/openmonster
/etc/udev/rules.d/70-openmonster-kbd.rules
/usr/lib/systemd/system-sleep/50-openmonster
%{_unitdir}/monster-ctrl-fanprofile.service
%{_unitdir}/monster-ctrl-profile.service

%changelog
* Mon Dec 28 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.7.1-1
- Add `monsterctl report` diagnostic report (probe + doctor + hardware
  profile, no serial/MAC/username) and GUI copy/save report buttons in
  System > Tools for model compatibility feedback.
- Add GitHub compatibility issue template and README feedback section.

* Mon Dec 28 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.7.0-1
- Add Clevo backend via /dev/tuxedo_io ioctls (fan manual/auto/curve)
  and standard charge_control_end_threshold battery limit; generic
  hwmon/nvidia-smi temperature fallback; multi-zone ITE8291 RGB
  (rgb:kbd_backlight* all zones); improved model compatibility notes.
- Add opt-in package installation helper for v4l-utils and acpi_call
  from configured distro repositories; no AUR/third-party repos.
- Update docs/uyumluluk.md and README supported/partial/unsupported
  Monster model matrix.

* Mon Dec 28 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.6.0-1
- Add read-only hardware probe (`monsterctl probe --json`), compatibility
  model database and `doctor` compatibility report.
- Add first-run hardware scan wizard (SetupWizardDialog): automatically
  detects Uniwill EC/INOU0000, hwmon, LEDs, RAPL, input devices and
  dependencies; asks for chassis/EC family and explicit risk consent when
  unverified; defaults to safe mode; writes per-user hardware.json and
  root hardware.conf capability profile.
- Gate fan/battery/extras/RGB writes in helper and service with
  capability flags; defer uniwill-laptop/tuxedo_keyboard module loading
  until an approved profile exists (legacy upgrades preserved).
- Add compatibility documentation (docs/uyumluluk.md) and optional module
  loading helpers.

* Mon Dec 28 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.5.1-1
- Enable the physical performance/mode key (Uniwill WMI KEY_F14,
  TUXEDO KEY_F6) to cycle through the modes shown on the Modlar screen
  in display order, skipping Automatic. The feature is enabled by
  default and can be disabled from the Modlar page; EC/key double
  events are debounced.

* Mon Dec 28 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.5.0-1
- Add dedicated Modlar screen as first sidebar item (Ctrl+1) with
  onboarding-only first launch, responsive 3/2/1-column card grid,
  full-width automatic rules banner, active/resolved badges and
  persistent status/preview bar; remember last page with migration.
- Monitor page gets compact active-mode chip + quick switch menu;
  battery and power cards are visible on first screen again.
- Sidebar 7 pages with Ctrl+1..7; mode shortcuts remain Ctrl+Alt+1..9.

* Mon Dec 28 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.4.2-1
- Redesign Controls and System pages with icon tabs (Cooling,
  Performance, Lights & Display, Battery; Storage, Webcam, Extras,
  Tools), move battery charge profile to Battery tab, fix clipped
  sidebar icons (22x22 logical canvas), remember active section tabs.
- UX follow-up fixes: primary focus ring, disabled sliders, Turkish
  confirmation buttons, compact editor height, global auto-rules
  wording, contextual accessible names.

* Mon Dec 28 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.4.1-1
- Add webcam power on/off via USB authorized, keyboard idle backlight
  timeout, UI/UX accessibility/contrast fixes (dark dialogs, focused
  controls, disabled states, card eliding/menu/shortcuts, 5-tab mode
  editor, inline validation, preview countdown).
- Add supervision of input events in service for idle backlight and
  extras apply CLI command.

* Sun Dec 27 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.4.0-1
- Add v2 mode/profile system: built-in modes (Guc Tasarrufu, Ofis,
  Dengeli, Performans, Eglence, Yazilimci, Oyun, En Yuksek Performans),
  automatic AC/battery/game rules, migration from v1 profiles with
  backup, dashboard mode cards, service-applied mode runtime config
  with flock/state.json, and deterministic autoprofile --check.

* Sun Dec 27 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.3.1-1
- Fix keyboard color reverting to turquoise after suspend/resume: write
  color and brightness to both LED interfaces (rgb:kbd_backlight and
  uniwill:multicolor:kbd_backlight) so the uniwill-laptop driver's cached
  teal state cannot override the chosen color on resume.
- Log sleep/resume hook runs to /run/openmonster-sleep.log.
- Fix automatic profiles overriding manual/EC-auto fan selection when the
  GUI opens: skip auto apply while manual_mode is active and do not apply a
  profile on the first auto check; restore persisted last settings (fan,
  power limits, CPU governor/EPP/frequency/cores, profile label) into the
  controls page at startup.
- Add per-section "Sifirla" reset buttons (Fan -> EC auto, keyboard -> white
  100%, battery limit off, power limits -> Dengeli defaults, CPU default
  governor/EPP/100%/all cores, display 100%, webcam driver defaults, profiles
  -> default profiles).

* Sun Dec 27 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.3.0-1
- Add keep-screen-awake feature via systemd-inhibit (idle:sleep):
  monsterctl awake <sure>|off|status [--json], GUI System page control with
  countdown and manual 1-1440 minute duration, tray quick durations.
- Persist last selected duration in settings.
- Add GitHub icon shortcut in sidebar and tray menu.

* Sat Dec 26 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.2.2-1
- Fix keyboard color persistence: make /etc/openmonster/kbd.conf the single
  source of truth and sync it into GUI settings at startup and on change.
- Persist monsterctl kbd color/brightness/on/off changes to kbd.conf.
- Fix mislabeled green preset: "Yesil" is now pure green (0,255,0) instead of
  teal (0,255,120); turquoise preset remains separate.

* Mon Dec 21 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.2.1-1
- Usability: single-instance second launch brings the existing window to
  front via a local socket; live keyboard LED status line; Ctrl+1..6/F5/Ctrl+Q
  shortcuts; window geometry and last-page memory; log copy/clear/diagnostics
  buttons and auto-scroll; current color as color-picker initial value.

* Sun Dec 20 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.2.0-1
- Add monsterctl doctor diagnostics, JSON output for status/monitor/kbd,
  interactive TUI, hotkey commands and TCC conflict management.
- Persist keyboard animations, reapply settings after suspend/resume,
  log metrics CSV, add game process profile binding.
- Tray live summary, enhanced cleanup (orphans/flatpak/docker), update
  configuration backups and CI smoke tests.

* Sun Dec 20 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.1.3-1
- Fix keyboard RGB on Monster/Tongfang laptops: use the working
  rgb:kbd_backlight LED (tuxedo_keyboard) with uniwill fallback and verify
  brightness writes.
- Persist keyboard color/brightness in /etc/openmonster/kbd.conf and apply
  at boot via monster-ctrl-profile.service.
- Add udev rule granting the video group write access to the keyboard LED;
  tray/UI keyboard controls and animations no longer need the root helper.
- Prevent duplicate GUI instances with a lock file.
- Avoid conflicts with TUXEDO Control Center when both are installed.

* Sun Oct 25 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.1.2-1
- Make the update page state explicit: current/latest, update available,
  and package-not-ready states now show a clear button label.
- Keep the install button enabled whenever a matching release asset exists.

* Sun Oct 25 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.1.1-1
- Load acpi_call and uniwill-laptop modules from the profile service.
- Restart the profile service on package upgrade so fan RPM/duty works
  immediately without a reboot.
- Refresh README screenshots with working fan telemetry.

* Sun Oct 25 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.1.0-1
- Webcam controls and persistent automatic profile daemon.
- Settings are applied at boot and on AC/battery changes.

* Fri Oct 23 2026 Talha Yuksek <talha.yuksek@hotmail.com> - 1.0.0-1
- Initial package.
