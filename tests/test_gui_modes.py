#!/usr/bin/env python3
"""GUI mod kartları / v2 geçişi PyQt6 offscreen testleri (donanımsız)."""
import json
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONSTER_GUI_NO_ROOT"] = "1"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="openmonster-gui-test-", dir="/tmp/opencode")
os.environ["XDG_CONFIG_HOME"] = TMP
os.environ["HOME"] = TMP
sys.path.insert(0, os.path.join(ROOT, "gui"))
import monstergui as m  # noqa: E402
import modes as modelib  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

QAPP = QApplication.instance() or QApplication(sys.argv)


class FakeHelper:
    active = True

    def __init__(self):
        self.sent = []

    def send(self, args, title=None, cb=None):
        self.sent.append((list(args), title))

    def state(self):
        return None

    def kill(self):
        pass

    def start_job(self):
        pass


class GuiModeTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="case-", dir=TMP)
        os.makedirs(os.path.join(self.dir, "openmonster"), exist_ok=True)
        m.CONFIG_DIR = os.path.join(self.dir, "openmonster")
        m.SETTINGS_FILE = os.path.join(m.CONFIG_DIR, "settings.json")
        m.PROFILES_FILE = os.path.join(m.CONFIG_DIR, "profiles.json")
        m.KBD_CONFIG_FILE = os.path.join(self.dir, "kbd.conf")
        m.MODE_STATE_FILE = os.path.join(self.dir, "state.json")
        m.V4L2_CTL = None
        m.CONFIG_DIR = os.path.dirname(m.SETTINGS_FILE)
        with open(m.PROFILES_FILE, "w", encoding="utf-8") as f:
            json.dump([
                {"name": "Sessiz", "fan": 35, "power": 30, "builtin": True},
                {"name": "Dengeli", "fan": 55, "power": 60, "builtin": True},
                {"name": "Performans", "fan": 85, "power": 100, "builtin": True},
            ], f, ensure_ascii=False)
        with open(m.SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({
                "manual_mode": True, "last_page": 0,
                "last_settings": {
                    "name": "Manuel fan", "fan_mode": "manual", "fan": 55,
                    "curve": [[40, 30], [50, 40], [60, 55]],
                    "pl1_w": 27, "pl2_w": 27, "pl4_w": 0,
                    "brightness": 100, "governor": "powersave",
                    "epp": "balance_performance", "max_freq": 100, "cores": 0,
                },
                "kbd": {"brightness": 100, "color": [0, 255, 0]},
            }, f, ensure_ascii=False)
        with open(m.KBD_CONFIG_FILE, "w", encoding="utf-8") as f:
            f.write("kbd_brightness=100\nkbd_color_r=0\nkbd_color_g=255\nkbd_color_b=0\n")

    def _make_app(self):
        app = m.Main()
        for name in ("timer", "_curve_timer", "_toast_timer", "_auto_timer"):
            t = getattr(app, name, None)
            if t is not None:
                t.stop()
        app.helper.kill()
        app.helper = FakeHelper()
        app._service_active_now = lambda: False
        return app

    def test_migration_cards_and_restore(self):
        app = self._make_app()
        self.assertTrue(os.path.exists(m.PROFILES_FILE + ".v1.bak"))
        self.assertEqual(app.mode_store["schema"], 2)
        self.assertEqual(app.mode_store["active"], "u:last-v1")
        for want in ("auto", "u:last-v1", "builtin:balanced",
                     "builtin:performance", "builtin:gaming",
                     "builtin:eco", "builtin:office", "builtin:turbo"):
            self.assertIn(want, app.mode_cards)
        self.assertEqual(app.profile_lbl.text(), "Mod: Son ayarlar")
        self.assertEqual(app.fan_slider.value(), 55)
        self.assertEqual((app.pl1_spin.value(), app.pl2_spin.value(),
                          app.pl4_spin.value()), (27, 27, 215))
        self.assertGreater(app.cpu_cores.value(), 1)
        self.assertIn("builtin:balanced", {p.get("id") for p in app.profiles})
        app.close()

    def test_select_mode_writes_store_and_runtime(self):
        app = self._make_app()
        app.select_mode("builtin:gaming")
        self.assertEqual(app.mode_store["active"], "builtin:gaming")
        self.assertEqual(app.profile_lbl.text(), "Mod: Oyun")
        self.assertTrue(app.settings["manual_mode"])
        self.assertFalse(app.settings["auto_profiles"])
        self.assertEqual(app.last_settings["pl1_w"], 45)
        self.assertEqual(app.last_settings["pl4_w"], 215)
        self.assertEqual(app.last_settings["fan_mode"], "curve")
        self.assertEqual(app.pl1_spin.value(), 45)
        btn, _mode = app.mode_cards["builtin:gaming"]
        self.assertEqual(btn.property("active"), "true")
        with open(m.PROFILES_FILE, encoding="utf-8") as f:
            save = json.load(f)
        self.assertEqual(save["active"], "builtin:gaming")
        cmds = [a[:2] for a, _t in app.helper.sent]
        self.assertTrue(any(c[0] == "sysconfig" for c in cmds))
        self.assertIn(["autoprofile", "--once"], cmds)
        # Runtime conf v2 olarak üretildi ve oyun modunu içeriyor.
        text = app._build_autoprofile()
        self.assertIn("version=2", text)
        self.assertIn("active=builtin:gaming", text)
        self.assertIn("mode_", text)
        # Servis state.json yazmış gibi davran.
        st = {"ts": 123, "active": "builtin:gaming",
              "resolved": "builtin:gaming", "resolved_name": "Oyun",
              "errors": []}
        with open(m.MODE_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(st, f)
        app._refresh_mode_ui()
        self.assertFalse(app._mode_apply_pending)
        app.close()

    def test_auto_mode_resolved_card_and_toggle(self):
        app = self._make_app()
        app.select_mode("auto")
        self.assertEqual(app.mode_store["active"], "auto")
        self.assertTrue(app.settings["auto_profiles"])
        self.assertFalse(app.settings["manual_mode"])
        st = {"ts": 456, "active": "auto", "resolved": "builtin:balanced",
              "resolved_name": "Dengeli", "errors": []}
        with open(m.MODE_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(st, f)
        app._refresh_mode_ui()
        self.assertEqual(app.profile_lbl.text(), "Mod: Otomatik → Dengeli")
        self.assertEqual(app.mode_cards["auto"][0].property("active"), "true")
        self.assertEqual(
            app.mode_cards["builtin:balanced"][0].property("resolved"), "true")
        # Otomatikten çıkınca son manuel moda döner.
        app._toggle_auto_profiles(False)
        self.assertEqual(app.mode_store["active"], "u:last-v1")
        self.assertEqual(app.profile_lbl.text(), "Mod: Son ayarlar")
        app.close()

    def test_manual_setting_creates_last_mode_and_legacy_edit(self):
        app = self._make_app()
        app._save_last_settings({"name": "Manuel fan", "fan_mode": "manual",
                                 "fan": 60}, manual=True)
        self.assertEqual(app.mode_store["active"], "u:last-v1")
        last = next(m for m in app.mode_store["modes"]
                    if m["id"] == "u:last-v1")
        self.assertEqual(last["fan"], {"mode": "manual", "pct": 60})
        self.assertTrue(app.settings["manual_mode"])
        self.assertFalse(app.settings["auto_profiles"])
        # Eski düzenleme penceresinden gelen değişiklik v2 depoya yansımalı.
        prof = next(p for p in app.profiles if p.get("id") == "builtin:balanced")
        prof["power"] = 80
        prof["bind"] = ["ac"]
        app.profiles.append({
            "name": "Test Profili", "fan_mode": "manual", "fan": 70,
            "curve": [[40, 30], [50, 40], [60, 55]], "power": 50, "pl4": 20,
            "brightness": 75, "governor": "powersave",
            "epp": "balance_power", "max_freq": 80, "cores": 0,
            "bind": [], "builtin": False,
        })
        app._save_profiles()
        by_name = {mode["name"]: mode for mode in app.mode_store["modes"]}
        self.assertEqual(by_name["Dengeli"]["power"]["pl1_w"], 36)
        self.assertTrue(by_name["Dengeli"]["customized"])
        self.assertIn("Test Profili", by_name)
        self.assertEqual(by_name["Test Profili"]["fan"], {"mode": "manual", "pct": 70})
        self.assertEqual(by_name["Test Profili"]["power"]["pl4_w"], 43)
        rules = {r["when"]: r for r in app.mode_store["auto"]["rules"]}
        self.assertEqual(rules["ac"]["mode"], "builtin:balanced")
        app.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
