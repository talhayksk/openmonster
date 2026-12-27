#!/usr/bin/env python3
"""Mod/profil v2 çekirdeği için donanımsız birim testleri."""
import copy
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "gui"))
import modes  # noqa: E402

CAPS = {"max_pl_w": 45, "max_pl4_w": 215, "logical_cpus": 20}


class DefaultStoreTests(unittest.TestCase):
    def test_builtin_catalog_and_default_rules(self):
        store = modes.default_store(CAPS)
        ids = [m["id"] for m in store["modes"]]
        self.assertEqual(store["schema"], 2)
        self.assertEqual(store["active"], "auto")
        for want in ("builtin:eco", "builtin:office", "builtin:balanced",
                     "builtin:performance", "builtin:media",
                     "builtin:developer", "builtin:gaming", "builtin:turbo"):
            self.assertIn(want, ids)
        rules = {r["when"]: r for r in store["auto"]["rules"]}
        self.assertEqual(rules["game"]["mode"], "builtin:gaming")
        self.assertFalse(rules["game"]["on_battery"])
        self.assertEqual(rules["ac"]["mode"], "builtin:balanced")
        self.assertEqual(rules["bat"]["mode"], "builtin:eco")

    def test_builtin_curves_and_limits_are_safe(self):
        store = modes.default_store(CAPS)
        for mode in store["modes"]:
            power = mode.get("power")
            if power:
                for key in ("pl1_w", "pl2_w"):
                    if power.get(key) is not None:
                        self.assertTrue(5 <= power[key] <= 45)
                if power.get("pl4_w") is not None:
                    self.assertTrue(5 <= power["pl4_w"] <= 215)
            fan = mode.get("fan")
            if fan and fan["mode"] == "curve":
                temps = [p[0] for p in fan["curve"]]
                self.assertEqual(temps, sorted(set(temps)))
                for t, _pct in fan["curve"]:
                    self.assertTrue(20 <= t <= 100)


class RuntimeCompileTests(unittest.TestCase):
    def test_compile_only_emits_included_groups(self):
        store = {
            "schema": 2,
            "active": "u:12345678",
            "auto": {"rules": [], "dwell_seconds": 10},
            "modes": [{
                "id": "u:12345678", "name": "Sadece fan",
                "description": "", "icon": "custom", "color": "#4f8cff",
                "tags": [], "builtin": False, "customized": False,
                "fan": {"mode": "manual", "pct": 42},
                "power": None, "cpu": None, "display": None,
                "keyboard": None, "battery": None, "extras": None,
            }],
        }
        store = modes.normalize_store(store, CAPS)
        text = modes.compile_runtime(store, {"webcam": None})
        self.assertIn("version=2", text)
        self.assertIn("active=u:12345678", text)
        self.assertIn("mode_count=1", text)
        self.assertIn("mode_0_fan_mode=manual", text)
        self.assertIn("mode_0_fan=42", text)
        # Dokunulmayan gruplar conf'a hiç yazılmaz.
        for absent in ("mode_0_pl1_w", "mode_0_brightness",
                       "mode_0_governor", "mode_0_epp",
                       "mode_0_max_freq", "mode_0_cores"):
            self.assertNotIn(absent, text)

    def test_compile_auto_rules_and_curve(self):
        store = modes.default_store(CAPS)
        text = modes.compile_runtime(store, {"webcam": None})
        self.assertIn("active=auto", text)
        self.assertIn("rule_ac=builtin:balanced", text)
        self.assertIn("rule_bat=builtin:eco", text)
        self.assertIn("rule_game=builtin:gaming", text)
        self.assertIn("game_on_battery=0", text)
        self.assertRegex(text, r"mode_\d+_curve=40:30,50:40,60:55,70:70,80:85,90:100")
        self.assertNotIn("\n\n", text)

    def test_compile_keyboard_battery_extras(self):
        store = {
            "schema": 2, "active": "u:deadbeef",
            "auto": {"rules": [], "dwell_seconds": 10},
            "modes": [{
                "id": "u:deadbeef", "name": "Ekstra",
                "fan": None, "power": None, "cpu": None, "display": None,
                "keyboard": {"color": [0, 255, 0], "brightness_pct": 80},
                "battery": {"charge_profile": "balanced"},
                "extras": {"fn_lock": 1, "super_key": 0,
                           "touchpad_toggle": 0, "usb_powershare": 1,
                           "ac_auto_boot": 0},
            }],
        }
        store = modes.normalize_store(store, CAPS)
        text = modes.compile_runtime(store, {})
        for want in ("mode_0_kbd_color=0,255,0",
                     "mode_0_kbd_brightness=80",
                     "mode_0_charge_profile=balanced",
                     "mode_0_fn_lock=1", "mode_0_super_key=0",
                     "mode_0_touchpad_toggle=0",
                     "mode_0_usb_powershare=1",
                     "mode_0_ac_auto_boot=0"):
            self.assertIn(want, text)

    def test_keyboard_idle_timeout_setting(self):
        store = modes.default_store(CAPS)
        text = modes.compile_runtime(store, {"webcam": None,
                                             "kbd_idle_timeout_min": 5})
        self.assertIn("kbd_idle_timeout=300", text)
        text0 = modes.compile_runtime(store, {"webcam": None})
        self.assertIn("kbd_idle_timeout=0", text0)

    def test_webcam_and_sanitization(self):
        store = modes.default_store(CAPS)
        store["modes"][0]["name"] = "Ad\nEnjeksiyon=1"
        store = modes.normalize_store(store, CAPS)
        text = modes.compile_runtime(store, {"webcam": {
            "device": "/dev/video0", "controls": {"brightness": 0, "gamma": 300}
        }})
        self.assertNotIn("Ad\n", text)
        self.assertIn("webcam_enabled=1", text)
        self.assertIn("webcam_device=/dev/video0", text)
        self.assertIn("webcam_brightness=0", text)
        self.assertIn("webcam_gamma=300", text)


class RuleResolveTests(unittest.TestCase):
    def setUp(self):
        self.store = modes.default_store(CAPS)

    def test_auto_rules(self):
        self.assertEqual(modes.resolve_active(self.store, True, False),
                         "builtin:balanced")
        self.assertEqual(modes.resolve_active(self.store, False, False),
                         "builtin:eco")
        # Varsayılan oyun kuralı yalnız AC'de.
        self.assertEqual(modes.resolve_active(self.store, True, True),
                         "builtin:gaming")
        self.assertEqual(modes.resolve_active(self.store, False, True),
                         "builtin:eco")

    def test_game_rule_on_battery_opt_in(self):
        self.store["auto"]["rules"] = [
            {"when": "game", "mode": "builtin:gaming", "on_battery": True},
            {"when": "ac", "mode": "builtin:balanced"},
            {"when": "bat", "mode": "builtin:eco"},
        ]
        self.assertEqual(modes.resolve_active(self.store, False, True),
                         "builtin:gaming")

    def test_concrete_active_is_not_overridden(self):
        self.store["active"] = "builtin:performance"
        self.assertEqual(modes.resolve_active(self.store, False, True),
                         "builtin:performance")
        self.store["active"] = "builtin:yok"
        self.assertIsNone(modes.resolve_active(self.store, True, False))


class MigrationTests(unittest.TestCase):
    def _v1_profiles(self):
        return [
            {"name": "Sessiz", "fan": 35, "power": 30, "builtin": True},
            {"name": "Dengeli", "fan": 55, "power": 60, "builtin": True},
            {"name": "Performans", "fan": 85, "power": 100, "builtin": True},
            {"name": "Gece", "fan_mode": "curve", "fan": 40,
             "curve": [[40, 25], [60, 50], [80, 90]],
             "power": 50, "pl4": 50, "brightness": 35,
             "governor": "powersave", "epp": "balance_power",
             "max_freq": 70, "cores": 8,
             "bind": ["ac"]},
            {"name": "Otomatik fan", "fan_mode": "auto", "fan": 0,
             "power": 0, "pl4": 0, "brightness": 0,
             "governor": "", "epp": "", "max_freq": 0, "cores": 0,
             "bind": ["bat"]},
        ]

    def _settings(self):
        return {
            "manual_mode": True,
            "auto_profiles": True,
            "last_settings": {
                "name": "Manuel fan", "fan_mode": "manual", "fan": 55,
                "curve": [[40, 30], [50, 40], [60, 55]],
                "pl1_w": 27, "pl2_w": 27, "pl4_w": 0,
                "brightness": 100, "governor": "powersave",
                "epp": "balance_performance", "max_freq": 100, "cores": 0,
            },
        }

    def test_migrate_v1_lossless_and_rules(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "profiles.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._v1_profiles(), f, ensure_ascii=False)
            store = modes.load_store(path, self._settings(), CAPS)
            self.assertTrue(os.path.exists(path + ".v1.bak"))
            self.assertEqual(store["schema"], 2)
            self.assertEqual(store["active"], "u:last-v1")
            by_id = {m["id"]: m for m in store["modes"]}
            by_name = {m["name"]: m for m in store["modes"]}

            # Legacy builtin Dengeli/Performans -> v2 builtin, değerleri korunur.
            self.assertIn("builtin:balanced", by_id)
            self.assertTrue(by_id["builtin:balanced"]["customized"])
            self.assertEqual(by_id["builtin:balanced"]["fan"]["pct"], 55)
            self.assertEqual(by_id["builtin:balanced"]["power"]["pl1_w"], 27)
            self.assertTrue(by_id["builtin:performance"]["customized"])
            self.assertEqual(by_id["builtin:performance"]["power"]["pl1_w"], 45)

            # Sessiz kullanıcı modu olarak kalır; eski bind'ı kurala döner.
            self.assertIn("Sessiz", by_name)
            self.assertNotIn("builtin:office", {by_name["Sessiz"]["id"]})
            self.assertEqual(by_name["Gece"]["fan"]["mode"], "curve")
            self.assertEqual(by_name["Gece"]["fan"]["curve"],
                             [[40, 25], [60, 50], [80, 90]])
            self.assertEqual(by_name["Gece"]["power"]["pl4_w"], 108)
            self.assertEqual(by_name["Gece"]["cpu"]["online_cpus"], 8)
            self.assertEqual(by_name["Otomatik fan"]["fan"]["mode"], "ec_auto")
            self.assertIsNone(by_name["Otomatik fan"]["power"])
            self.assertIsNone(by_name["Otomatik fan"]["display"])

            # last_settings -> u:last-v1, aktif mod orası.
            self.assertIn("u:last-v1", by_id)
            self.assertEqual(by_id["u:last-v1"]["power"]["pl1_w"], 27)
            self.assertEqual(by_id["u:last-v1"]["fan"]["pct"], 55)

            # İlk eşleşen bind sırası korunur, eksik oyun kuralı varsayılan.
            rules = {r["when"]: r for r in store["auto"]["rules"]}
            self.assertEqual(rules["ac"]["mode"], "builtin:balanced")
            self.assertEqual(rules["bat"]["mode"], by_name["Sessiz"]["id"])
            self.assertEqual(rules["game"]["mode"], "builtin:gaming")
            self.assertFalse(rules["game"]["on_battery"])

            # Yeni v2 builtin katalogu tamamlanır.
            for want in ("builtin:eco", "builtin:office", "builtin:media",
                         "builtin:developer", "builtin:gaming", "builtin:turbo"):
                self.assertIn(want, by_id)

            # İkinci yükleme migration'ı tekrar etmez.
            self.assertTrue(path.endswith("profiles.json"))
            mtime = os.stat(path).st_mtime_ns
            with open(path, "r", encoding="utf-8") as f:
                first = json.load(f)
            second = modes.load_store(path, self._settings(), CAPS)
            self.assertEqual(first["active"], second["active"])
            self.assertEqual(os.stat(path).st_mtime_ns, mtime)

    def test_auto_active_when_auto_and_not_manual(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "profiles.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump([{"name": "Dengeli", "fan": 55, "power": 60,
                            "builtin": True}], f)
            settings = {"manual_mode": False, "auto_profiles": True}
            store = modes.load_store(path, settings, CAPS)
            self.assertEqual(store["active"], "auto")

    def test_corrupt_json_backed_up_and_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "profiles.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write("{bozuk")
            store = modes.load_store(path, {}, CAPS)
            self.assertEqual(store["schema"], 2)
            files = os.listdir(d)
            self.assertTrue(any(f.startswith("profiles.json.bozuk-") for f in files))

    def test_v2_existing_file_not_remigrated(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "profiles.json")
            store = modes.default_store(CAPS)
            store["active"] = "builtin:performance"
            modes.save_store(path, store)
            loaded = modes.load_store(path, {"manual_mode": True}, CAPS)
            self.assertEqual(loaded["active"], "builtin:performance")
            self.assertFalse(os.path.exists(path + ".v1.bak"))


class NormalizationTests(unittest.TestCase):
    def test_clamps_invalid_values_and_drops_unknowns(self):
        raw = {
            "schema": 2, "active": "yok",
            "auto": {"rules": [
                {"when": "ac", "mode": "builtin:balanced"},
                {"when": "ac", "mode": "builtin:eco"},  # yinelenen: ilki kalır
                {"when": "gunes", "mode": "builtin:eco"},
            ], "dwell_seconds": 999},
            "modes": [{
                "id": "builtin:balanced", "name": "Dengeli ",
                "description": "x" * 500, "icon": "bilinmeyen",
                "color": "kirmizi", "tags": ["a", "b", "c", "d", "e"],
                "fan": {"mode": "manual", "pct": 180},
                "power": {"pl1_w": 999, "pl2_w": 1, "pl4_w": 900},
                "cpu": {"governor": "turbo", "epp": "power",
                        "max_freq_pct": 5, "online_cpus": 999},
                "display": {"brightness_pct": 0},
                "keyboard": None, "battery": None, "extras": None,
                "bilinmeyen": 1,
            }],
        }
        store = modes.normalize_store(raw, CAPS)
        self.assertEqual(store["active"], "auto")
        self.assertEqual(store["auto"]["dwell_seconds"], 120)
        self.assertEqual(len([r for r in store["auto"]["rules"] if r["when"] == "ac"]), 1)
        mode = next(m for m in store["modes"] if m["id"] == "builtin:balanced")
        self.assertEqual(mode["name"], "Dengeli")
        self.assertEqual(mode["icon"], "custom")
        self.assertEqual(mode["color"], "#4f8cff")
        self.assertLessEqual(len(mode["description"]), 160)
        self.assertEqual(len(mode["tags"]), 4)
        self.assertEqual(mode["fan"]["pct"], 100)
        self.assertEqual(mode["power"], {"pl1_w": 45, "pl2_w": 5, "pl4_w": 215})
        self.assertEqual(mode["cpu"], {"governor": None, "epp": "power",
                                       "max_freq_pct": 20, "online_cpus": 20})
        self.assertIsNone(mode["display"])
        self.assertNotIn("bilinmeyen", mode)

    def test_last_settings_conversion_roundtrip(self):
        last = {
            "fan_mode": "auto", "fan": 0, "pl1_w": 33, "pl2_w": 40,
            "pl4_w": 0, "brightness": 80, "governor": "powersave",
            "epp": "balance_power", "max_freq": 75, "cores": 0,
        }
        mode = modes.mode_from_last_settings(last, CAPS)
        self.assertEqual(mode["fan"], {"mode": "ec_auto"})
        self.assertEqual(mode["power"]["pl1_w"], 33)
        self.assertEqual(mode["power"]["pl4_w"], None)
        self.assertEqual(mode["cpu"]["online_cpus"], None)
        back = modes.last_from_mode(dict(mode, name="Son ayarlar"), CAPS)
        self.assertEqual(back["fan_mode"], "auto")
        self.assertEqual(back["pl1_w"], 33)
        self.assertEqual(back["max_freq"], 75)
        self.assertEqual(back["brightness"], 80)


if __name__ == "__main__":
    unittest.main(verbosity=2)
