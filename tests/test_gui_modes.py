#!/usr/bin/env python3
"""GUI mod kartları / v2 geçişi PyQt6 offscreen testleri (donanımsız)."""
import copy
import json
import os
import sys
import tempfile
import time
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
        for want in ("u:last-v1", "builtin:balanced",
                     "builtin:performance", "builtin:gaming",
                     "builtin:eco", "builtin:office", "builtin:turbo"):
            self.assertIn(want, app.mode_cards)
        self.assertTrue(hasattr(app, "auto_banner"))
        self.assertEqual(app.mode_store["active"], "u:last-v1")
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
        self.assertEqual(app.auto_banner.property("active"), "true")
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
        # Önizleme çipi her iki sayfada amber kutu içinde görünür.
        for box, lbl, btn in (
                (app.modes_preview_box, app.modes_preview_lbl,
                 app.preview_stop_btn),
                (app.monitor_preview_box, app.monitor_preview_lbl,
                 app.monitor_preview_stop)):
            self.assertFalse(box.isHidden())
            self.assertEqual(box.objectName(), "previewBox")
            self.assertIn("Önizleme", lbl.text())
            self.assertIn("kalan", lbl.text())
            self.assertEqual(btn.text(), "Bitir")
        app.helper.sent.clear()
        app._clear_mode_preview()
        self.assertFalse(app._preview_active)
        self.assertEqual(app.helper.sent[0][0], ["preview", "clear"])
        self.assertTrue(app.modes_preview_box.isHidden())
        self.assertTrue(app.monitor_preview_box.isHidden())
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


    def test_modes_page_onboarding_and_page_migration(self):
        # Eski last_page=0 (İzleme) -> yeni düzende 1'e (İzleme) taşınır.
        with open(m.SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"last_page": 0, "manual_mode": True}, f)
        app = self._make_app()
        self.assertEqual(app.settings.get("page_layout"), 2)
        self.assertEqual(app.settings.get("last_page"), 1)
        self.assertEqual(app.stack.currentIndex(), 0)  # ilk açılış Modlar
        self.assertEqual(app.page_title.text(), "Modlar")
        # Sayfadan ayrılınca onboarding tamamlanır ve hedef sayfa kaydedilir.
        app._go(1)
        self.assertTrue(app.settings.get("modes_onboarded"))
        self.assertEqual(app.settings.get("last_page"), 1)
        self.assertEqual(app.page_title.text(), "İzleme")
        self.assertTrue(app.monitor_mode_btn.text().startswith("Mod: "))
        # Sonraki açılışta son sayfa açılır (Modlar zorla açılmaz).
        app.close()
        app2 = self._make_app()
        self.assertEqual(app2.stack.currentIndex(), 1)
        self.assertEqual(app2.page_title.text(), "İzleme")
        self.assertEqual(app2.ctl_tabs.count(), 4)
        self.assertEqual(app2.sys_tabs.count(), 4)
        app2.close()

    def _probe_report(self, uniwill=True, rgb="yes"):
        return {
            "schema": 1,
            "dmi": {"sys_vendor": "MONSTER", "product_name": "ABRA A5 V19.3",
                    "board_name": "ABRA A5 V19.3", "bios_version": "N.1.07MON02"},
            "backends": {
                "uniwill": {"available": uniwill, "inou": uniwill,
                            "ecrr_test": "ok" if uniwill else "skipped"},
                "clevo": {"driver_detected": not uniwill, "available": False},
            },
            "features": {
                "fan": {"support": "yes" if uniwill else "no",
                        "write_safe": uniwill, "hwmon": uniwill},
                "charge_limit": {"support": "yes" if uniwill else "no",
                                 "write_safe": uniwill},
                "charge_profile": {"support": "yes" if uniwill else "no"},
                "keyboard_rgb": {"support": rgb, "mode": "single_zone",
                                 "zones": 1, "write_safe": rgb == "yes"},
                "mode_key": {"support": "yes" if uniwill else "no",
                             "devices": ["TUXEDO Keyboard"] if uniwill else []},
                "extras": {k: uniwill for k in
                           ("fn_lock", "super_key", "touchpad_toggle",
                            "usb_powershare", "ac_auto_boot")},
                "rapl": {"support": "yes"},
                "cpu": {"governor": True, "epp": True, "cores": True},
                "display_brightness": {"support": "yes"},
                "webcam_controls": {"support": "yes"},
                "webcam_power": {"support": "yes"},
                "battery": {"support": "yes"},
            },
            "dependencies": [
                {"name": "acpi_call", "present": True},
                {"name": "tuxedo_keyboard", "present": True},
            ],
        }

    def test_hardware_plan_verified_clevo_and_manual_override(self):
        models = m.load_compat_models()
        rep = self._probe_report(True)
        entry = m.match_compat_model(rep, models)
        self.assertIsNotNone(entry)
        self.assertEqual(entry["id"], "monster-abra-a5-v19.3")
        plan = m.build_hardware_plan(rep, entry, {})
        self.assertEqual(plan["mode"], "full")
        self.assertFalse(plan["manual_needed"])
        self.assertTrue(plan["caps"]["fan_curve"])
        self.assertTrue(plan["caps"]["charge_limit"])
        self.assertTrue(plan["caps"]["rgb"])
        self.assertTrue(plan["caps"]["mode_key"])
        self.assertTrue(all(plan["caps"]["extras"].values()))
        conf = m.hardware_conf_text(plan)
        self.assertIn("backend=uniwill", conf)
        self.assertIn("safe_mode=0", conf)
        self.assertIn("cap_fan_curve=1", conf)
        self.assertIn("cap_extras=fn_lock,super_key,touchpad_toggle,"
                      "usb_powershare,ac_auto_boot", conf)

        clevo = self._probe_report(False)
        clevo["dmi"]["product_name"] = "ABRA A7 V13.2"
        entry2 = m.match_compat_model(clevo, models)
        self.assertEqual(entry2["id"], "monster-abra-a7-v13.2")
        plan2 = m.build_hardware_plan(clevo, entry2, {})
        self.assertEqual(plan2["mode"], "safe")
        self.assertTrue(plan2["manual_needed"])
        self.assertFalse(plan2["caps"]["fan_manual"])
        self.assertFalse(plan2["caps"]["charge_limit"])
        self.assertFalse(any(plan2["caps"]["extras"].values()))

        # Bilinmeyen Uniwill: onay olmadan guvenli; onayla deneysel.
        rep3 = self._probe_report(True)
        rep3["dmi"]["product_name"] = "ABRA A5 V99.9"
        entry3 = m.match_compat_model(rep3, models)
        self.assertIsNone(entry3)
        plan3 = m.build_hardware_plan(rep3, entry3, {})
        self.assertEqual(plan3["mode"], "safe")
        self.assertTrue(plan3["manual_needed"])
        self.assertFalse(plan3["caps"]["fan_curve"])
        plan4 = m.build_hardware_plan(rep3, entry3, {
            "ec_family": "uniwill", "confirm_ec": True,
            "chassis": "GM5AGXX",
        })
        self.assertEqual(plan4["mode"], "experimental")
        self.assertTrue(plan4["manual_override"])
        self.assertTrue(plan4["caps"]["fan_curve"])
        self.assertTrue(plan4["caps"]["charge_limit"])
        self.assertEqual(plan4["chassis"], "GM5AGXX")

        # Bilinen catismali model tuxedo_keyboard yuklemez.
        t5 = self._probe_report(True)
        t5["dmi"]["product_name"] = "TULPAR T5 V21.4"
        entry5 = m.match_compat_model(t5, models)
        self.assertEqual(entry5["id"], "monster-tulpar-t5-v21.4")
        plan5 = m.build_hardware_plan(t5, entry5, {
            "ec_family": "uniwill", "confirm_ec": True})
        self.assertFalse(plan5["kmod_tuxedo_keyboard"])

    def _pump(self, seconds=0.12):
        end = time.time() + seconds
        while time.time() < end:
            QAPP.processEvents()
            time.sleep(0.01)

    def _wizard_probe_report(self, uniwill=True, product="ABRA A5 V19.3"):
        return {
            "schema": 1,
            "dmi": {"sys_vendor": "MONSTER", "product_name": product,
                    "board_name": product, "bios_version": "TEST"},
            "backends": {
                "uniwill": {"available": uniwill, "inou": uniwill,
                            "acpi_call_path": True,
                            "ecrr_test": "ok" if uniwill else "skipped",
                            "support5": 0x20,
                            "reason": None if uniwill else "INOU0000 bulunamadi"},
                "clevo": {"driver_detected": not uniwill, "available": False},
                "ecmg_tongfang": {"available": False},
            },
            "features": {
                "fan": {"support": "yes" if uniwill else "no",
                        "write_safe": uniwill, "hwmon": uniwill,
                        "reason": None if uniwill else "Uniwill EC yok"},
                "charge_limit": {"support": "yes" if uniwill else "no",
                                 "write_safe": uniwill, "value": 0,
                                 "reason": None if uniwill else "EC yok"},
                "charge_profile": {"support": "yes" if uniwill else "no",
                                   "write_safe": uniwill},
                "keyboard_rgb": {"support": "yes" if uniwill else "no",
                                 "mode": "single_zone" if uniwill else "none",
                                 "zones": 1 if uniwill else 0,
                                 "write_safe": uniwill, "reason": None},
                "mode_key": {"support": "yes" if uniwill else "no",
                             "devices": ["TUXEDO Keyboard"] if uniwill else []},
                "extras": {k: uniwill for k in
                           ("fn_lock", "super_key", "touchpad_toggle",
                            "usb_powershare", "ac_auto_boot")},
                "rapl": {"support": "yes"},
                "cpu": {"governor": True, "epp": True, "cores": True},
                "display_brightness": {"support": "yes"},
                "webcam_controls": {"support": "yes"},
                "webcam_power": {"support": "yes"},
                "battery": {"support": "yes"},
            },
            "dependencies": [
                {"name": "acpi_call", "present": True, "kind": "module",
                 "hint": ""},
                {"name": "uniwill-laptop", "present": uniwill, "kind": "module",
                 "hint": "Uniwill sysfs"},
                {"name": "tuxedo_keyboard", "present": uniwill,
                 "kind": "module", "hint": "RGB"},
                {"name": "v4l2-ctl", "present": True, "kind": "binary",
                 "hint": "webcam"},
                {"name": "nvidia", "present": True, "kind": "module",
                 "hint": "GPU"},
            ],
            "questions": [],
        }

    def _install_wizard_fake_helper(self, app, report, fail_apply=False):
        sent = []
        def fake_send(args, title=None, cb=None):
            sent.append(list(args))
            if not args:
                return
            if args[0] == "probe" and cb:
                cb([json.dumps(report)])
            elif args[0] == "hardware" and args[1] == "apply" and cb:
                if fail_apply:
                    cb(["hardware.conf yazilamadi"])
                else:
                    cb(["Donanim profili kaydedildi: /etc/openmonster/hardware.conf "
                        "(backend=uniwill, safe_mode=0)"])
            elif args[0] == "hardware" and args[1] == "modprobe" and cb:
                cb(["Modul yuklendi: " + (args[2] if len(args) > 2 else "?")])
        app.helper.send = fake_send
        return sent

    def test_setup_wizard_full_flow(self):
        app = self._make_app()
        app.settings.pop("setup_done", None)
        report = self._wizard_probe_report(True)
        sent = self._install_wizard_fake_helper(app, report)
        dlg = m.SetupWizardDialog(app)
        dlg.show()
        dlg._scan_timer.stop()
        dlg.start_scan()
        QAPP.processEvents()
        self.assertEqual(dlg.stack.currentIndex(), 1)
        self.assertIsNotNone(dlg.model_entry)
        self.assertEqual(dlg.model_entry["id"], "monster-abra-a5-v19.3")
        self.assertGreater(dlg.result_table.rowCount(), 5)
        self.assertEqual(dlg.plan["mode"], "full")
        self.assertFalse(dlg.plan["manual_needed"])
        # Ileri -> dogrudan ozet (manuel sayfa atlanir)
        dlg._go_next()
        self.assertEqual(dlg.stack.currentIndex(), 3)
        self.assertIn("Tam uyumlu", dlg.summary_lbl.text())
        dlg._save_plan()
        self.assertEqual(dlg.result(), int(m.QDialog.DialogCode.Accepted))
        import base64 as _b64
        apply_args = next(a for a in sent if a[:2] == ["hardware", "apply"])
        conf = _b64.b64decode(apply_args[2]).decode("utf-8")
        self.assertIn("backend=uniwill", conf)
        self.assertIn("safe_mode=0", conf)
        self.assertIn("cap_fan_curve=1", conf)
        self.assertTrue(app.settings.get("setup_done"))
        self.assertEqual(app.settings.get("hardware_mode"), "full")
        with open(m.hardware_report_path(), encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["plan"]["mode"], "full")
        self.assertEqual(saved["model"]["id"], "monster-abra-a5-v19.3")
        app.close()

    def test_setup_wizard_clevo_safe_and_manual_override(self):
        app = self._make_app()
        # 1) Clevo: varsayilan guvenli mod
        report = self._wizard_probe_report(False, "ABRA A7 V13.2")
        sent = self._install_wizard_fake_helper(app, report)
        dlg = m.SetupWizardDialog(app)
        dlg.show()
        dlg._scan_timer.stop()
        dlg.start_scan()
        QAPP.processEvents()
        self.assertEqual(dlg.stack.currentIndex(), 1)
        self.assertTrue(dlg.plan["manual_needed"])
        self.assertEqual(dlg.plan["mode"], "safe")
        dlg._go_next()
        self.assertEqual(dlg.stack.currentIndex(), 2)  # manuel bilgi
        dlg._go_next()
        self.assertEqual(dlg.stack.currentIndex(), 3)
        self.assertIn("Güvenli mod", dlg.summary_lbl.text())
        dlg._save_plan()
        import base64 as _b64
        conf = _b64.b64decode(
            next(a for a in sent if a[:2] == ["hardware", "apply"])[2]
        ).decode("utf-8")
        self.assertIn("safe_mode=1", conf)
        self.assertIn("cap_fan_curve=0", conf)
        self.assertIn("cap_charge_limit=0", conf)
        self.assertIn("cap_extras=\n", conf)
        dlg.deleteLater()
        # 2) Bilinmeyen Uniwill: manuel onayla deneysel
        report2 = self._wizard_probe_report(True, "ABRA A5 V99.9")
        sent2 = self._install_wizard_fake_helper(app, report2)
        dlg2 = m.SetupWizardDialog(app)
        dlg2.show()
        dlg2._scan_timer.stop()
        dlg2.start_scan()
        QAPP.processEvents()
        dlg2._go_next()
        self.assertEqual(dlg2.stack.currentIndex(), 2)
        dlg2.ec_combo.setCurrentIndex(dlg2.ec_combo.findData("uniwill"))
        dlg2.manual_ec_cb.setChecked(True)
        dlg2.chassis_edit.setText("GM5AGXX")
        dlg2._go_next()
        self.assertEqual(dlg2.stack.currentIndex(), 3)
        self.assertEqual(dlg2.plan["mode"], "experimental")
        self.assertTrue(dlg2.plan["manual_override"])
        self.assertIn("Deneysel", dlg2.summary_lbl.text())
        dlg2._save_plan()
        conf2 = _b64.b64decode(
            next(a for a in sent2 if a[:2] == ["hardware", "apply"])[2]
        ).decode("utf-8")
        self.assertIn("safe_mode=0", conf2)
        self.assertIn("manual_override=1", conf2)
        self.assertIn("cap_fan_curve=1", conf2)
        with open(m.hardware_report_path(), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["plan"]["chassis"], "GM5AGXX")
        app.close()

    def test_setup_wizard_safe_button_and_save_failure(self):
        app = self._make_app()
        report = self._wizard_probe_report(True)
        sent = self._install_wizard_fake_helper(app, report, fail_apply=True)
        dlg = m.SetupWizardDialog(app)
        dlg.show()
        dlg._scan_timer.stop()
        dlg.start_scan()
        QAPP.processEvents()
        dlg._go_next()
        self.assertEqual(dlg.stack.currentIndex(), 3)
        dlg._save_plan()
        self.assertIn("kaydedilemedi", dlg.summary_warn.text())
        self.assertFalse(app.settings.get("setup_done", False))
        # Bu kez basarili kaydet: guvenli mod butonu
        sent2 = self._install_wizard_fake_helper(app, report)
        dlg._save_safe()
        self.assertEqual(dlg.result(), int(m.QDialog.DialogCode.Accepted))
        import base64 as _b64
        conf = _b64.b64decode(
            next(a for a in sent2 if a[:2] == ["hardware", "apply"])[2]
        ).decode("utf-8")
        self.assertIn("safe_mode=1", conf)
        self.assertIn("cap_fan_curve=0", conf)
        app.close()

    def test_hardware_plan_clevo_backend_with_confirmation(self):
        rep = self._probe_report(False)
        rep["dmi"]["product_name"] = "ABRA A7 V13.2"
        rep["backends"]["clevo"] = {"driver_detected": True, "available": True}
        rep["features"]["fan"] = {"support": "yes", "write_safe": True,
                                 "reason": "Clevo /dev/tuxedo_io"}
        rep["features"]["charge_limit"] = {"support": "yes",
                                           "write_safe": True, "source": "sysfs"}
        rep["features"]["extras"] = {k: False for k in
                                     ("fn_lock", "super_key", "touchpad_toggle",
                                      "usb_powershare", "ac_auto_boot")}
        models = m.load_compat_models()
        entry = m.match_compat_model(rep, models)
        self.assertEqual(entry["id"], "monster-abra-a7-v13.2")
        plan_safe = m.build_hardware_plan(rep, entry, {})
        self.assertEqual(plan_safe["mode"], "safe")
        plan = m.build_hardware_plan(rep, entry, {
            "ec_family": "clevo", "confirm_ec": True, "chassis": "NH77DCQ"})
        self.assertEqual(plan["mode"], "experimental")
        self.assertEqual(plan["backend"], "clevo")
        self.assertTrue(plan["kmod_tuxedo_io"])
        self.assertFalse(plan["kmod_uniwill"])
        self.assertTrue(plan["caps"]["fan_curve"])
        self.assertTrue(plan["caps"]["charge_limit"])
        self.assertFalse(any(plan["caps"]["extras"].values()))
        conf = m.hardware_conf_text(plan)
        self.assertIn("backend=clevo", conf)
        self.assertIn("kmod_tuxedo_io=1", conf)
        self.assertIn("kmod_uniwill=0", conf)

    def test_diagnostic_report_copy_to_clipboard(self):
        app = self._make_app()
        lines = ["OpenMonster Tanilama Raporu (v1.7.1)",
                 "== PROBE ==", "{}", "== DOCTOR ==", "{}"]
        def fake_send(args, title=None, cb=None):
            if args and args[0] == "report" and cb:
                cb(list(lines))
        app.helper.send = fake_send
        app.copy_diagnostic_report()
        clipboard = QApplication.clipboard().text()
        self.assertIn("OpenMonster Tanilama Raporu", clipboard)
        self.assertIn("== PROBE ==", clipboard)
        self.assertIn("panoya kopyalandı", app.toast_lbl.text())
        app.close()

    def test_sidebar_order_shortcuts_and_tooltips(self):
        app = self._make_app()
        names = [b.text() for b in app.nav_group.buttons()]
        self.assertEqual(names, ["Modlar", "İzleme", "Kontroller", "Sistem",
                                 "Temizlik", "Güncelleme", "Çıktı"])
        self.assertEqual(app.nav_group.checkedId(), 0)
        for i, btn in enumerate(app.nav_group.buttons()):
            tip = btn.toolTip()
            self.assertIn(f"Ctrl+{i + 1}", tip)
            self.assertIn("Ctrl+Alt+sayı mod uygular", tip)
        # 7 sayfa kısayolu + F5 + Ctrl+Q
        self.assertEqual(len(app._shortcuts), 9)
        app._go(5)
        self.assertEqual(app.page_title.text(), "Güncelleme")
        self.assertEqual(app.stack.currentIndex(), 5)
        app.close()

    def test_responsive_mode_grid_columns(self):
        app = self._make_app()
        app.show()
        QAPP.processEvents()
        for width, cols in ((1280, 3), (1080, 2), (700, 1)):
            app.resize(width, 720)
            QAPP.processEvents()
            app._layout_mode_cards()
            self.assertEqual(app._mode_grid_columns(), cols)
            self.assertEqual(app.mode_grid_cols, cols)
            positions = []
            for w in app.mode_card_widgets[:5]:
                idx = app.mode_grid.indexOf(w)
                self.assertGreaterEqual(idx, 0)
                row, col, _rs, _cs = app.mode_grid.getItemPosition(idx)
                positions.append((row, col))
            self.assertEqual(
                positions,
                [(i // cols, i % cols) for i in range(len(positions))])
        # "+ Yeni mod" kartı ızgaranın sonunda ve başlıkta da düğme var.
        self.assertEqual(app.mode_add_btn.objectName(), "modeAddCard")
        self.assertIs(app.mode_card_widgets[-1], app.mode_add_btn)
        self.assertEqual(app.mode_new_btn.text(), "＋ Yeni mod")
        # Aynı boy: kesikli "+ Yeni mod" kartı diğer kartlarla eşit yükseklikte.
        app.resize(1280, 860)
        QAPP.processEvents()
        app._layout_mode_cards()
        QAPP.processEvents()
        self.assertEqual(app.mode_add_btn.height(), 104)
        self.assertEqual(app.mode_cards["builtin:balanced"][0].height(), 104)
        self.assertIn("font-weight: 600",
                      app.mode_cards["builtin:balanced"][0].title_lbl.styleSheet())
        # 1280'de durum çubuğu ipucu görünür, 700'de gizlenir (kırpılma yok).
        self.assertIn("Ctrl+Alt+1–9", app.mode_status_lbl.text())
        app.resize(700, 720)
        QAPP.processEvents()
        self.assertNotIn("Ctrl+Alt+1–9", app.mode_status_lbl.text())
        app.close()

    def test_mode_card_keyboard_menu_and_focus_after_apply(self):
        from PyQt6.QtCore import QEvent, QPoint, Qt
        from PyQt6.QtGui import QKeyEvent
        app = self._make_app()
        app.show()
        app._go(0)
        QAPP.processEvents()
        card, _mode = app.mode_cards["builtin:gaming"]
        self.assertEqual(card.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        self.assertEqual(card.menu_btn.size().width(), 32)
        self.assertEqual(card.menu_btn.size().height(), 32)
        card.setFocus()
        QAPP.processEvents()
        self.assertIs(QAPP.focusWidget(), card)

        calls = []
        card._apply_cb = lambda: calls.append("apply")
        card._menu_cb = lambda: calls.append("menu")

        def send(key, mods=Qt.KeyboardModifier.NoModifier):
            QApplication.sendEvent(
                card, QKeyEvent(QEvent.Type.KeyPress, key, mods))

        send(Qt.Key.Key_Return)
        send(Qt.Key.Key_Space)
        send(Qt.Key.Key_Menu)
        send(Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(calls, ["apply", "apply", "menu", "menu"])

        # Uygula sonrası kart yeniden kurulsa da odak aynı kartta kalır.
        app.select_mode("builtin:gaming")
        QAPP.processEvents()
        new_card, _mode = app.mode_cards["builtin:gaming"]
        self.assertIsNot(new_card, card)
        self.assertIs(QAPP.focusWidget(), new_card)
        self.assertEqual(new_card.property("active"), "true")
        # Banner'dan Otomatik seçilince odak banner içindeki etkin kontrolde kalır.
        app.select_mode("builtin:gaming")
        QAPP.processEvents()
        app.auto_select_btn.setFocus()
        QAPP.processEvents()
        app.select_mode("auto")
        QAPP.processEvents()
        self.assertIs(QAPP.focusWidget(), app.auto_rules_btn)
        self.assertEqual(app.auto_banner.property("active"), "true")
        app.close()

    def test_monitor_responsive_columns_chip_and_no_clipping(self):
        from PyQt6.QtCore import QPoint
        from PyQt6.QtWidgets import QBoxLayout
        app = self._make_app()
        app.show()
        app._go(1)
        QAPP.processEvents()
        self.assertEqual(app.monitor_mode_btn.height(), 44)
        self.assertGreaterEqual(app.monitor_mode_btn.height(), 44)
        self.assertLessEqual(app.monitor_mode_btn.height(), 48)
        self.assertEqual(app.monitor_mode_menu_btn.height(), 44)
        self.assertEqual(app.monitor_mode_menu_btn.width(), 40)
        app.resize(700, 720)
        QAPP.processEvents()
        self.assertEqual(app._monitor_columns(), 2)
        self.assertEqual(app._monitor_bottom.direction(),
                         QBoxLayout.Direction.TopToBottom)
        for card in app._monitor_gauge_cards:
            right = card.mapTo(app.monitor_content,
                               QPoint(card.width(), 0)).x()
            self.assertLessEqual(right, app.monitor_content.width() + 1)
        # Batarya ve güç kartı dikeyde yer alır, yatayda kırpılmaz.
        app.resize(1080, 700)
        QAPP.processEvents()
        self.assertEqual(app._monitor_columns(), 3)
        self.assertEqual(app._monitor_bottom.direction(),
                         QBoxLayout.Direction.LeftToRight)
        app.close()

    def test_capability_banner_and_mode_key_state(self):
        app = self._make_app()
        models = m.load_compat_models()
        rep_safe = self._wizard_probe_report(False, "ABRA A7 V13.2")
        entry_safe = m.match_compat_model(rep_safe, models)
        app._hw_plan = m.build_hardware_plan(rep_safe, entry_safe, {})
        app._refresh_capability_ui()
        self.assertFalse(app.compat_banner.isHidden())
        self.assertIn("Güvenli mod", app.compat_banner.text())
        self.assertFalse(app.mode_key_cb.isEnabled())
        self.assertFalse(app.mode_key_cb.isChecked())
        self.assertIn("generic", app.hw_summary.text())
        rep_full = self._wizard_probe_report(True)
        entry_full = m.match_compat_model(rep_full, models)
        app._hw_plan = m.build_hardware_plan(rep_full, entry_full, {})
        app._refresh_capability_ui()
        self.assertTrue(app.compat_banner.isHidden())
        self.assertTrue(app.mode_key_cb.isEnabled())
        self.assertIn("Tam uyumlu", app.hw_summary.text())
        app.close()

    def test_tray_and_apply_mode_do_not_force_modes_page(self):
        with open(m.SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"last_page": 0, "manual_mode": True}, f)
        app = m.Main(start_hidden=True)
        for name in ("timer", "_curve_timer", "_toast_timer", "_auto_timer"):
            t = getattr(app, name, None)
            if t is not None:
                t.stop()
        app.helper.kill()
        app.helper = FakeHelper()
        app._service_active_now = lambda: False
        # Eski last_page=0 -> 1 (İzleme); tepsi açılışı Modlar'a zorlamaz.
        self.assertEqual(app.stack.currentIndex(), 1)
        self.assertEqual(app.page_title.text(), "İzleme")
        self.assertFalse(app.settings.get("modes_onboarded", False))
        # --apply-mode da sayfayı değiştirmez ve onboarding'i zorlamaz.
        app.select_mode("builtin:gaming")
        self.assertEqual(app.stack.currentIndex(), 1)
        self.assertEqual(app.page_title.text(), "İzleme")
        app.close()

    def test_physical_mode_key_cycle_toggle_and_debounce(self):
        app = self._make_app()
        # Arayüzde varsayılan olarak açık.
        self.assertTrue(app.mode_key_cb.isChecked())
        ids = [m["id"] for m in app.mode_store["modes"] if m.get("id")]
        self.assertGreaterEqual(len(ids), 2)
        active = app.mode_store["active"]
        self.assertIn(active, ids)
        nxt = ids[(ids.index(active) + 1) % len(ids)]
        app._last_fankey_ts = 0.0
        app.on_helper_event("fankey")
        self.assertEqual(app.mode_store["active"], nxt)
        # Aynı basıştan gelen çift olay (EC + KEY_F14) tek adım ilerletir.
        app.on_helper_event("fankey")
        self.assertEqual(app.mode_store["active"], nxt)
        # KEY_F14 sayısal olay adı da desteklenir.
        app._last_fankey_ts = 0.0
        nxt2 = ids[(ids.index(nxt) + 1) % len(ids)]
        app.on_helper_event("key:184")
        self.assertEqual(app.mode_store["active"], nxt2)
        # Otomatikten ilk manuel moda geçer.
        app.select_mode("auto")
        app._last_fankey_ts = 0.0
        app.on_helper_event("fankey")
        self.assertEqual(app.mode_store["active"], ids[0])
        # Kapatınca olay yok sayılır ve tercih kalıcı olur.
        app.mode_key_cb.setChecked(False)
        active_now = app.mode_store["active"]
        app._last_fankey_ts = 0.0
        app.on_helper_event("fankey")
        self.assertEqual(app.mode_store["active"], active_now)
        with open(m.SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        self.assertIs(saved.get("mode_key_enabled"), False)
        # Tekrar açılınca döngü kaldığı yerden devam eder.
        app.mode_key_cb.setChecked(True)
        expected = ids[(ids.index(active_now) + 1) % len(ids)]
        app._last_fankey_ts = 0.0
        app.on_helper_event("fankey")
        self.assertEqual(app.mode_store["active"], expected)
        app.close()

    def test_mode_editor_auto_data_rules_only(self):
        app = self._make_app()
        caps = modelib.normalize_caps(app.mode_caps)
        dlg = m.ModeEditorDialog(None, None, app.mode_store, caps,
                                 rules_only=True)
        self.assertEqual(dlg.windowTitle(), "Otomatik mod kuralları")
        ids = [mode["id"] for mode in app.mode_store["modes"]
               if mode.get("id")]
        game = dlg.auto_combos["game"]
        game.setCurrentIndex(game.findData(ids[-1]))
        ac = dlg.auto_combos["ac"]
        ac.setCurrentIndex(ac.findData(ids[0]))
        bat = dlg.auto_combos["bat"]
        bat.setCurrentIndex(0)  # — (kullanma)
        dlg.auto_on_battery.setChecked(True)
        rules = dlg.auto_data()
        self.assertEqual([r["when"] for r in rules], ["game", "ac"])
        self.assertEqual(rules[0]["mode"], ids[-1])
        self.assertTrue(rules[0]["on_battery"])
        self.assertEqual(rules[1]["mode"], ids[0])
        self.assertNotIn("on_battery", rules[1])
        dlg.close()
        app.close()

if __name__ == "__main__":
    unittest.main(verbosity=2)
