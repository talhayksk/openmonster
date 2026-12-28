#!/usr/bin/env python3
"""monsterctl probe / hardware yetenek testleri (donanimsiz, fixture sysfs)."""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "monsterctl"
TMPROOT = Path(tempfile.mkdtemp(prefix="openmonster-probe-", dir="/tmp/opencode"))


def write(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_root(base):
    """Tam Uniwill/Tongfang (Abra A5 V19.3 benzeri) fixture."""
    write(base / "etc/os-release", 'PRETTY_NAME="Test Linux"\n')
    for key, val in (("sys_vendor", "MONSTER"),
                     ("product_name", "ABRA A5 V19.3"),
                     ("board_name", "ABRA A5 V19.3"),
                     ("bios_version", "N.1.07MON02")):
        write(base / "sys/class/dmi/id" / key, val + "\n")
    for mod in ("acpi_call", "uniwill_laptop", "uniwill_wmi",
                "tuxedo_keyboard", "tuxedo_io", "nvidia"):
        (base / "sys/module" / mod).mkdir(parents=True, exist_ok=True)
    write(base / "proc/acpi/call", "0x20\n")
    inou = base / "sys/devices/platform/INOU0000:00"
    inou.mkdir(parents=True, exist_ok=True)
    for extra in ("fn_lock", "super_key_enable", "touchpad_toggle_enable",
                  "usb_powershare_high", "ac_auto_boot"):
        write(inou / extra, "0\n")
    write(base / "sys/class/hwmon/hwmon0/name", "uniwill\n")
    for led in ("rgb:kbd_backlight", "uniwill:multicolor:kbd_backlight"):
        d = base / "sys/class/leds" / led
        write(d / "brightness", "4\n")
        write(d / "max_brightness", "4\n")
        write(d / "multi_intensity", "0 255 0\n")
        write(d / "multi_max_intensity", "255\n")
    (base / "sys/class/powercap/intel-rapl:0").mkdir(parents=True, exist_ok=True)
    write(base / "sys/devices/system/cpu/cpufreq/policy0/scaling_governor",
          "powersave\n")
    write(base /
          "sys/devices/system/cpu/cpufreq/policy0/energy_performance_preference",
          "balance_performance\n")
    write(base / "sys/devices/system/cpu/cpu1/online", "1\n")
    write(base / "sys/class/backlight/intel_backlight/brightness", "50000\n")
    write(base / "sys/class/power_supply/BAT0/capacity", "100\n")
    write(base /
          "sys/devices/platform/tuxedo_keyboard/charging_profile/charging_profile",
          "balanced\n")
    write(base / "sys/bus/usb/devices/1-1/authorized", "1\n")
    # TUXEDO Keyboard: KEY_F6 = 64 -> word index 1, bit 0; words yuksekten dusuge
    write(base / "sys/class/input/event22/device/name", "TUXEDO Keyboard\n")
    write(base / "sys/class/input/event22/device/capabilities/key", "1 0\n")
    # Uniwill WMI hotkeys: KEY_F14 = 184 -> word index 2, bit 56
    write(base / "sys/class/input/event23/device/name",
          "Uniwill WMI hotkeys\n")
    write(base / "sys/class/input/event23/device/capabilities/key",
          "100000000000000 0 0\n")
    bindir = base / "fakebin"
    bindir.mkdir(parents=True, exist_ok=True)
    v4l2 = bindir / "v4l2-ctl"
    write(v4l2, "#!/bin/sh\nexit 0\n")
    v4l2.chmod(0o755)
    return base


def run_probe(root, extra_env=None):
    env = os.environ.copy()
    env["MONSTER_PROBE_ROOT"] = str(root)
    bindir = root / "fakebin"
    if bindir.exists():
        # Host'taki v4l2-ctl'den bagimsiz deterministik sonuc.
        env["PATH"] = f"{bindir}:/nonexistent"
    if extra_env:
        env.update(extra_env)
    out = subprocess.check_output([str(BIN), "probe", "--json"], env=env)
    return json.loads(out.decode("utf-8"))


def snapshot(root):
    data = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            data[str(p.relative_to(root))] = p.read_bytes()
    return data


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="case-", dir=TMPROOT))

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def test_full_uniwill_profile_and_read_only(self):
        root = make_root(self.base)
        before = snapshot(root)
        data = run_probe(root)
        self.assertEqual(snapshot(root), before, "probe fixture'i degistirdi")
        self.assertEqual(data["schema"], 1)
        self.assertEqual(data["dmi"]["product_name"], "ABRA A5 V19.3")
        self.assertTrue(data["backends"]["uniwill"]["available"])
        self.assertEqual(data["backends"]["uniwill"]["ecrr_test"], "ok")
        self.assertEqual(data["backends"]["uniwill"]["support5"], 0x20)
        self.assertFalse(data["backends"]["clevo"]["driver_detected"])
        feat = data["features"]
        self.assertEqual(feat["fan"]["support"], "yes")
        self.assertTrue(feat["fan"]["write_safe"])
        self.assertTrue(feat["fan"]["hwmon"])
        self.assertEqual(feat["charge_limit"]["support"], "yes")
        self.assertTrue(feat["charge_limit"]["write_safe"])
        self.assertEqual(feat["charge_profile"]["support"], "yes")
        self.assertEqual(feat["keyboard_rgb"]["support"], "yes")
        self.assertEqual(feat["keyboard_rgb"]["mode"], "single_zone")
        self.assertEqual(feat["keyboard_rgb"]["zones"], 1)
        self.assertEqual(feat["mode_key"]["support"], "yes")
        self.assertIn("TUXEDO Keyboard", feat["mode_key"]["devices"])
        self.assertIn("Uniwill WMI hotkeys", feat["mode_key"]["devices"])
        for extra in ("fn_lock", "super_key", "touchpad_toggle",
                      "usb_powershare", "ac_auto_boot"):
            self.assertTrue(feat["extras"][extra])
        self.assertEqual(feat["rapl"]["support"], "yes")
        self.assertTrue(feat["cpu"]["governor"])
        self.assertTrue(feat["cpu"]["epp"])
        self.assertTrue(feat["cpu"]["cores"])
        self.assertEqual(feat["display_brightness"]["support"], "yes")
        self.assertEqual(feat["webcam_controls"]["support"], "yes")
        self.assertEqual(feat["webcam_power"]["support"], "yes")
        self.assertEqual(feat["battery"]["support"], "yes")
        deps = {d["name"]: d for d in data["dependencies"]}
        self.assertTrue(deps["acpi_call"]["present"])
        self.assertTrue(deps["uniwill-laptop"]["present"])
        self.assertTrue(deps["tuxedo_keyboard"]["present"])
        self.assertTrue(deps["tuxedo_io"]["present"])
        self.assertTrue(deps["v4l2-ctl"]["present"])
        self.assertTrue(deps["nvidia"]["present"])
        self.assertEqual(data["questions"], [])

    def test_clevo_backend_available_via_tuxedo_io(self):
        root = make_root(self.base)
        shutil.rmtree(root / "sys/devices/platform/INOU0000:00")
        (root / "sys/module/clevo_wmi").mkdir(parents=True, exist_ok=True)
        write(root / "dev/tuxedo_io", "fixture\n")
        write(root /
              "sys/class/power_supply/BAT0/charge_control_end_threshold", "80\n")
        write(root / "sys/class/dmi/id/product_name", "ABRA A7 V13.2\n")
        shutil.rmtree(root / "sys/class/input")
        data = run_probe(root)
        self.assertFalse(data["backends"]["uniwill"]["available"])
        self.assertEqual(data["backends"]["uniwill"]["ecrr_test"], "skipped")
        self.assertTrue(data["backends"]["clevo"]["driver_detected"])
        self.assertTrue(data["backends"]["clevo"]["available"])
        feat = data["features"]
        self.assertEqual(feat["fan"]["support"], "yes")
        self.assertTrue(feat["fan"]["write_safe"])
        self.assertEqual(feat["charge_limit"]["support"], "yes")
        self.assertEqual(feat["charge_limit"]["value"], 80)
        self.assertEqual(feat["charge_limit"]["source"], "sysfs")
        self.assertFalse(any(feat["extras"].values()))
        self.assertEqual(feat["rapl"]["support"], "yes")
        self.assertEqual(feat["display_brightness"]["support"], "yes")
        self.assertEqual(feat["mode_key"]["support"], "no")
        qids = [q["id"] for q in data["questions"]]
        self.assertIn("backend", qids)

    def test_clevo_without_tuxedo_io_is_safe_only(self):
        root = make_root(self.base)
        shutil.rmtree(root / "sys/devices/platform/INOU0000:00")
        (root / "sys/module/clevo_wmi").mkdir(parents=True, exist_ok=True)
        (root / "dev/tuxedo_io").unlink(missing_ok=True)
        shutil.rmtree(root / "sys/class/input")
        data = run_probe(root)
        self.assertFalse(data["backends"]["clevo"]["available"])
        feat = data["features"]
        self.assertEqual(feat["fan"]["support"], "no")
        self.assertFalse(feat["fan"]["write_safe"])
        self.assertEqual(feat["charge_limit"]["support"], "no")
        self.assertFalse(feat["charge_limit"]["write_safe"])

    def test_multi_zone_rgb_supported(self):
        root = make_root(self.base)
        zone1 = root / "sys/class/leds/rgb:kbd_backlight_1"
        write(zone1 / "brightness", "4\n")
        write(zone1 / "multi_intensity", "0 255 0\n")
        data = run_probe(root)
        rgb = data["features"]["keyboard_rgb"]
        self.assertEqual(rgb["support"], "yes")
        self.assertEqual(rgb["mode"], "multi_zone")
        self.assertEqual(rgb["zones"], 2)
        self.assertTrue(rgb["write_safe"])

    def test_missing_dependencies_and_old_model_question(self):
        root = make_root(self.base)
        (root / "proc/acpi/call").unlink()
        shutil.rmtree(root / "sys/module/acpi_call")
        shutil.rmtree(root / "sys/module/tuxedo_keyboard")
        (root / "fakebin/v4l2-ctl").unlink()
        # Eski model: KEY_F14/F6 yok
        write(root / "sys/class/input/event22/device/capabilities/key", "0 0\n")
        write(root / "sys/class/input/event23/device/capabilities/key", "0 0 0\n")
        data = run_probe(root)
        deps = {d["name"]: d for d in data["dependencies"]}
        self.assertFalse(deps["acpi_call"]["present"])
        self.assertFalse(deps["tuxedo_keyboard"]["present"])
        self.assertFalse(deps["v4l2-ctl"]["present"])
        feat = data["features"]
        self.assertFalse(feat["fan"]["write_safe"])
        self.assertEqual(feat["mode_key"]["support"], "no")
        self.assertEqual(feat["webcam_controls"]["support"], "no")
        self.assertEqual(data["features"]["keyboard_rgb"]["support"], "yes")

    def test_hardware_conf_apply_validation(self):
        conf = self.base / "hardware.conf"
        env = os.environ.copy()
        env["MONSTER_HARDWARE_CONF"] = str(conf)
        st = subprocess.check_output(
            [str(BIN), "hardware", "status"], env=env).decode()
        self.assertIn("present=0", st)
        self.assertIn("backend=generic", st)
        self.assertIn("kmod_tuxedo_io=0", st)
        text = ("backend=uniwill\nsafe_mode=0\nmanual_override=1\n"
                "kmod_uniwill=0\nkmod_tuxedo_keyboard=0\n"
                "cap_fan_curve=1\ncap_fan_manual=1\ncap_fan_auto=1\n"
                "cap_charge_limit=1\ncap_charge_profile=1\ncap_rgb=1\n"
                "cap_mode_key=1\n"
                "cap_extras=fn_lock,super_key,touchpad_toggle\n")
        b64 = base64.b64encode(text.encode()).decode()
        subprocess.check_call(
            [str(BIN), "hardware", "apply", b64], env=env,
            stdout=subprocess.DEVNULL)
        self.assertTrue(conf.exists())
        st = subprocess.check_output(
            [str(BIN), "hardware", "status"], env=env).decode()
        self.assertIn("backend=uniwill", st)
        self.assertIn("safe_mode=0", st)
        self.assertIn("manual_override=1", st)
        self.assertIn("fan_curve=1", st)
        self.assertIn("extras=0x7", st)
        bad = base64.b64encode(b"backend=uniwill\nkotu_anahtar=1\n").decode()
        r = subprocess.run([str(BIN), "hardware", "apply", bad], env=env,
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("kotu_anahtar", conf.read_text())
        # Izin verilmeyen paket adi reddedilmeli (paket yoneticisi cagrilmaz).
        r = subprocess.run([str(BIN), "hardware", "pkg-install", "kotu-paket"],
                           env=env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("izin verilmeyen paket", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
