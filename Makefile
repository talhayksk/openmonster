CC      := gcc
CFLAGS  := -Wall -Wextra -O2 -std=gnu11
TARGET  := monsterctl
SRC     := src/monsterctl.c
PREFIX  ?= /usr
BINDIR  ?= $(PREFIX)/bin
ICON_SIZES := 16 24 32 48 64 128 256 512

.PHONY: all install uninstall clean gui service package

all: $(TARGET)

$(TARGET): $(SRC)
	$(CC) $(CFLAGS) -o $@ $<

gui: $(TARGET)
	python3 gui/monstergui.py

service: install
	systemctl daemon-reload
	-systemctl disable --now monster-ctrl-fanprofile.service
	systemctl enable --now monster-ctrl-profile.service
	systemctl restart monster-ctrl-profile.service
	@echo "Otomatik profil servisi aktif: systemctl status monster-ctrl-profile"

install: $(TARGET)
	install -Dm0755 $(TARGET) $(DESTDIR)$(BINDIR)/monsterctl
	install -Dm0755 packaging/openmonster $(DESTDIR)$(BINDIR)/openmonster
	install -Dm0644 gui/monstergui.py $(DESTDIR)$(PREFIX)/share/openmonster/monstergui.py
	install -Dm0644 gui/modes.py $(DESTDIR)$(PREFIX)/share/openmonster/modes.py
	install -Dm0644 etc/openmonster-compat.json $(DESTDIR)$(PREFIX)/share/openmonster/compat.json
	install -Dm0644 docs/uyumluluk.md $(DESTDIR)$(PREFIX)/share/doc/openmonster/uyumluluk.md
	install -Dm0644 packaging/openmonster.desktop $(DESTDIR)$(PREFIX)/share/applications/openmonster.desktop
	install -Dm0644 assets/openmonster.svg $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/openmonster.svg
	install -Dm0644 assets/github.svg $(DESTDIR)$(PREFIX)/share/openmonster/assets/github.svg
	for s in $(ICON_SIZES); do \
		install -Dm0644 assets/icons/openmonster-$$s.png \
			$(DESTDIR)$(PREFIX)/share/icons/hicolor/$${s}x$${s}/apps/openmonster.png; \
	done
	install -Dm0644 etc/monster-ctrl.conf $(DESTDIR)/etc/modprobe.d/monster-ctrl.conf
	install -Dm0644 etc/monster-ctrl.load $(DESTDIR)/etc/modules-load.d/monster-ctrl.load
	install -Dm0644 etc/monster-ctrl-fanprofile.service $(DESTDIR)/etc/systemd/system/monster-ctrl-fanprofile.service
	install -Dm0644 etc/monster-ctrl-profile.service $(DESTDIR)/etc/systemd/system/monster-ctrl-profile.service
	install -Dm0644 etc/70-openmonster-kbd.rules $(DESTDIR)/etc/udev/rules.d/70-openmonster-kbd.rules
	install -Dm0755 etc/50-openmonster-sleep $(DESTDIR)/usr/lib/systemd/system-sleep/50-openmonster
	install -Dm0644 etc/monster-metrics.logrotate $(DESTDIR)/etc/logrotate.d/openmonster
	install -d $(DESTDIR)/etc/openmonster
	test -f $(DESTDIR)/etc/openmonster/kbd.conf || install -Dm0664 etc/kbd.conf $(DESTDIR)/etc/openmonster/kbd.conf
	-chgrp video $(DESTDIR)/etc/openmonster/kbd.conf 2>/dev/null || true
	-chmod 0664 $(DESTDIR)/etc/openmonster/kbd.conf 2>/dev/null || true
	install -Dm644 LICENSE $(DESTDIR)$(PREFIX)/share/licenses/openmonster/LICENSE
	@echo "OpenMonster kuruldu."
	@echo "Uygulama: openmonster   |   CLI: sudo monsterctl status"
	@echo "Acilista otomatik ayarlar icin: sudo make service"

uninstall:
	rm -f $(DESTDIR)$(BINDIR)/monsterctl $(DESTDIR)$(BINDIR)/openmonster
	rm -f $(DESTDIR)$(PREFIX)/share/openmonster/monstergui.py
	rm -f $(DESTDIR)$(PREFIX)/share/openmonster/modes.py
	rm -f $(DESTDIR)$(PREFIX)/share/openmonster/compat.json
	rm -f $(DESTDIR)$(PREFIX)/share/doc/openmonster/uyumluluk.md
	rm -f $(DESTDIR)$(PREFIX)/share/applications/openmonster.desktop
	rm -f $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/openmonster.svg
	rm -f $(DESTDIR)$(PREFIX)/share/openmonster/assets/github.svg
	for s in $(ICON_SIZES); do \
		rm -f $(DESTDIR)$(PREFIX)/share/icons/hicolor/$${s}x$${s}/apps/openmonster.png; \
	done
	rm -f $(DESTDIR)/etc/modprobe.d/monster-ctrl.conf $(DESTDIR)/etc/modules-load.d/monster-ctrl.load
	rm -f $(DESTDIR)/etc/systemd/system/monster-ctrl-fanprofile.service
	rm -f $(DESTDIR)/etc/systemd/system/monster-ctrl-profile.service
	rm -f $(DESTDIR)/etc/udev/rules.d/70-openmonster-kbd.rules
	rm -f $(DESTDIR)/usr/lib/systemd/system-sleep/50-openmonster
	rm -f $(DESTDIR)/etc/logrotate.d/openmonster
	rm -f $(DESTDIR)/etc/openmonster/kbd.conf
	@echo "Servisleri kapatmak icin: sudo systemctl disable --now monster-ctrl-profile monster-ctrl-fanprofile"

clean:
	rm -f $(TARGET)
