#!/usr/bin/env python3
"""GUI mod kartları / v2 geçişi PyQt6 offscreen testleri (donanımsız)."""
import copy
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
        self.assertEqual(app.profile_lbl.text(), "Son ayarlar")
        self.assertEqual(app.fan_slider.value(), 55)
        self.assertEqual((app.pl1_spin.value(), app.pl2_spin.value(),
                          app.pl4_spin.value()), (27, 27, 215))
        self.assertGreater(app.cpu_cores.value(), 1)
        self.assertIn("builtin:balanced", {p.get("id") for p in app.profiles})
        # Sistem ekstraları kartı: touchpad kısayolu ve pil şarj profili.
        self.assertIn("touchpad_toggle", app.extra_checks)
        self.assertIn("fn_lock", app.extra_checks)
        self.assertGreaterEqual(app.charge_combo.findData("balanced"), 0)
        app.helper.sent.clear()
        app._extras_apply()
        sent = [a for a, _t in app.helper.sent]
        self.assertTrue(any(a[:2] == ["extras", "apply"] for a in sent))
        apply_cmd = next(a for a in sent if a[:2] == ["extras", "apply"])
        # fn_lock, super_key, touchpad_toggle, usb_powershare, ac_auto_boot, profil
        self.assertEqual(len(apply_cmd), 8)
        # Klavye boşta kapanma ve webcam güç kontrolleri mevcut.
        self.assertTrue(hasattr(app, "kbd_timeout_combo"))
        idx = app.kbd_timeout_combo.findData(5)
        app.kbd_timeout_combo.setCurrentIndex(idx)
        self.assertEqual(app.settings.get("kbd_idle_timeout_min"), 5)
        self.assertIn("kbd_idle_timeout=300", app._build_autoprofile())
        self.assertTrue(hasattr(app, "cam_power_btn"))
        self.assertEqual(
            [app.ctl_tabs.tabText(i) for i in range(app.ctl_tabs.count())],
            ["Soğutma", "Performans", "Işık ve Ekran", "Batarya"])
        self.assertEqual(
            [app.sys_tabs.tabText(i) for i in range(app.sys_tabs.count())],
            ["Depolama", "Webcam", "Ekstralar", "Araçlar"])
        app.close()

    def test_select_mode_writes_store_and_runtime(self):
        app = self._make_app()
        app.select_mode("builtin:gaming")
        self.assertEqual(app.mode_store["active"], "builtin:gaming")
        self.assertEqual(app.profile_lbl.text(), "Oyun")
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
        self.assertEqual(app.profile_lbl.text(), "Otomatik → Dengeli")
        self.assertEqual(app.mode_cards["auto"][0].property("active"), "true")
        self.assertEqual(
            app.mode_cards["builtin:balanced"][0].property("resolved"), "true")
        # Otomatikten çıkınca son manuel moda döner.
        app._toggle_auto_profiles(False)
        self.assertEqual(app.mode_store["active"], "u:last-v1")
        self.assertEqual(app.profile_lbl.text(), "Son ayarlar")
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



    def test_copy_delete_reset_and_active_protection(self):
        app = self._make_app()
        orig_q = m.ask_confirm
        m.ask_confirm = lambda *a, **k: True
        try:
            self._run_copy_delete_reset(app)
        finally:
            m.ask_confirm = orig_q
            app.close()

    def _run_copy_delete_reset(self, app):
        before = len(app.mode_store["modes"])
        app._copy_mode("builtin:balanced")
        self.assertEqual(len(app.mode_store["modes"]), before + 1)
        copy_mode = next(m for m in app.mode_store["modes"]
                         if m["name"] == "Dengeli (kopya)")
        self.assertFalse(copy_mode["builtin"])
        self.assertTrue(copy_mode["id"].startswith("u:"))
        # Kullanıcı modu silinebilir.
        app._delete_mode(copy_mode["id"])
        self.assertFalse(any(m["id"] == copy_mode["id"]
                             for m in app.mode_store["modes"]))
        # Etkin kullanıcı modu silinmeye çalışılırsa korunur.
        active = app.mode_store["active"]
        app._delete_mode(active)
        self.assertTrue(any(m["id"] == active for m in app.mode_store["modes"]))
        # Yerleşik mod düzenlendikten sonra sıfırlanır.
        bal = next(m for m in app.mode_store["modes"]
                   if m["id"] == "builtin:balanced")
        bal["fan"] = {"mode": "manual", "pct": 12}
        bal["customized"] = True
        app._reset_mode("builtin:balanced")
        bal = next(m for m in app.mode_store["modes"]
                   if m["id"] == "builtin:balanced")
        self.assertEqual(bal["fan"]["mode"], "curve")
        self.assertFalse(bal["customized"])
        # Yerleşik mod silinemez.
        app._delete_mode("builtin:eco")
        self.assertTrue(any(m["id"] == "builtin:eco"
                            for m in app.mode_store["modes"]))

    def test_mode_editor_dialog_roundtrip_and_touchpad(self):
        app = self._make_app()
        mode = {
            "id": "u:aaaaaaaa", "name": "Dolu Mod",
            "description": "deneme", "icon": "game", "color": "#112233",
            "tags": ["oyun", "test"],
            "builtin": False, "customized": False,
            "fan": {"mode": "manual", "pct": 66},
            "power": {"pl1_w": 30, "pl2_w": 40, "pl4_w": None},
            "cpu": {"governor": "powersave", "epp": "balance_power",
                    "max_freq_pct": 80, "online_cpus": None},
            "display": {"brightness_pct": 55},
            "keyboard": {"color": [0, 255, 0], "brightness_pct": 70},
            "battery": {"charge_profile": "stationary"},
            "extras": {"touchpad_toggle": 0, "fn_lock": 1},
        }
        preview_seen = []
        dlg = m.ModeEditorDialog(None, mode, app.mode_store,
                                 modelib.normalize_caps(app.mode_caps),
                                 preview_callback=lambda md: preview_seen.append(md))
        dlg.preview_btn.click()
        self.assertEqual(len(preview_seen), 1)
        self.assertEqual(preview_seen[0]["extras"],
                         {"touchpad_toggle": 0, "fn_lock": 1})
        got = dlg.mode_data()
        for key in ("fan", "power", "cpu", "display", "keyboard",
                    "battery", "extras"):
            self.assertEqual(got[key], mode[key], key)
        self.assertEqual(got["name"], "Dolu Mod")
        self.assertEqual(got["tags"], ["oyun", "test"])
        # Yeni mod: tüm alanlar varsayılan "dokunma" ile başlar.
        new_dlg = m.ModeEditorDialog(None, None, app.mode_store,
                                     modelib.normalize_caps(app.mode_caps))
        new_dlg.name.setText("Dokunma Testi")
        self.assertIsNone(new_dlg.mode_data()["fan"])
        self.assertIsNone(new_dlg.mode_data()["extras"])
        new_dlg.grp_fan.setChecked(True)
        new_dlg.fan_mode.setCurrentIndex(new_dlg.fan_mode.findData("manual"))
        new_dlg.fan_spin.setValue(48)
        new_dlg.grp_extras.setChecked(True)
        new_dlg.extra_combos["touchpad_toggle"].setCurrentIndex(
            new_dlg.extra_combos["touchpad_toggle"].findData(0))
        new_dlg.grp_keyboard.setChecked(True)
        new_dlg.kbd_color_chk.setChecked(False)
        new_dlg.kbd_brightness_chk.setChecked(True)
        new_dlg.kbd_brightness_spin.setValue(45)
        made = new_dlg.mode_data()
        self.assertTrue(made["id"].startswith("u:"))
        self.assertEqual(made["fan"], {"mode": "manual", "pct": 48})
        self.assertEqual(made["extras"], {"touchpad_toggle": 0})
        self.assertEqual(made["keyboard"], {"brightness_pct": 45})
        dlg.close(); new_dlg.close()
        app.close()

    def test_open_editor_saves_new_mode_and_rules(self):
        app = self._make_app()
        saved = {}

        class FakeDialog:
            def __init__(self, parent, mode, store, caps, rules_only=False,
                         start_tab=None, preview_callback=None):
                saved["rules_only"] = rules_only
                self.mode = {
                    "id": "u:bbbbbbbb", "name": "Yeni Mod",
                    "description": "test", "icon": "custom",
                    "color": "#4f8cff", "tags": [],
                    "builtin": False, "customized": False,
                    "fan": {"mode": "ec_auto"}, "power": None,
                    "cpu": None, "display": None, "keyboard": None,
                    "battery": None,
                    "extras": {"touchpad_toggle": 0},
                }
            def exec(self):
                return m.QDialog.DialogCode.Accepted
            def mode_data(self):
                return copy.deepcopy(self.mode)
            def auto_data(self):
                return copy.deepcopy(self.mode_store_ref_auto)
        # auto_data sınıf içinden store'a erişemez; basit kapanış kullan.
        orig_cls = m.ModeEditorDialog
        class FakeDialog2(FakeDialog):
            def __init__(self, parent, mode, store, caps, rules_only=False,
                         start_tab=None, preview_callback=None):
                super().__init__(parent, mode, store, caps, rules_only,
                                 start_tab, preview_callback)
                self._rules = json.loads(json.dumps(store.get("auto", {}).get("rules", [])))
            def auto_data(self):
                return copy.deepcopy(self._rules)
        m.ModeEditorDialog = FakeDialog2
        try:
            app._open_mode_editor(None)
        finally:
            m.ModeEditorDialog = orig_cls
        self.assertFalse(saved["rules_only"])
        added = next((x for x in app.mode_store["modes"]
                      if x["id"] == "u:bbbbbbbb"), None)
        self.assertIsNotNone(added)
        self.assertEqual(added["extras"], {"touchpad_toggle": 0})
        app.close()


    def test_preview_command_and_clear(self):
        app = self._make_app()
        app._rebuild_mode_shortcuts()
        self.assertGreaterEqual(len(app._mode_shortcuts), 1)
        mode = {
            "id": "u:cccccccc", "name": "Önizleme Modu",
            "description": "", "icon": "custom", "color": "#4f8cff",
            "tags": [], "builtin": False, "customized": False,
            "fan": {"mode": "manual", "pct": 44},
            "power": None, "cpu": None, "display": None,
            "keyboard": None, "battery": None,
            "extras": {"touchpad_toggle": 0},
        }
        app.helper.sent.clear()
        app._preview_mode_candidate(mode)
        self.assertTrue(app._preview_active)
        self.assertEqual(app.helper.sent[0][0][0], "preview")
        self.assertEqual(app.helper.sent[0][0][2], "60")
        import base64 as _b64
        text = _b64.b64decode(app.helper.sent[0][0][1]).decode("utf-8")
        self.assertIn("active=u:cccccccc", text)
        self.assertIn("mode_", text)
        self.assertIn("mode_10_touchpad_toggle=0", text)
        app.helper.sent.clear()
        app._clear_mode_preview()
        self.assertFalse(app._preview_active)
        self.assertEqual(app.helper.sent[0][0], ["preview", "clear"])
        app.close()



    def test_editor_inline_validation_and_tab_summary(self):
        app = self._make_app()
        dlg = m.ModeEditorDialog(None, None, app.mode_store,
                                 modelib.normalize_caps(app.mode_caps))
        self.assertIn("ayar grubu seçilmedi", dlg.summary_lbl.text())
        dlg.name.setText("Boş Mod")
        self.assertFalse(dlg._validate())
        self.assertTrue(dlg.error_lbl.isVisibleTo(dlg))
        self.assertIn("hiçbir ayarı", dlg.error_lbl.text())
        self.assertEqual(dlg.tabs.currentIndex(), 0)
        dlg.grp_fan.setChecked(True)
        self.assertIn("Fan", dlg.summary_lbl.text())
        self.assertTrue(dlg._validate())
        dlg.close()
        app.close()

if __name__ == "__main__":
    unittest.main(verbosity=2)
