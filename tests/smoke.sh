#!/usr/bin/env bash
# OpenMonster hizli duman testleri (donanim gerektirmeyen kontroller).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "==> C derleme"
make clean >/dev/null 2>&1 || true
make >/dev/null

echo "==> Python sozdizimi"
python3 -m py_compile gui/monstergui.py gui/modes.py

echo "==> surum"
ver="$(./monsterctl --version | head -1)"
echo "  $ver"
echo "$ver" | grep -q 'v1\.6\.0'

echo "==> yardim"
./monsterctl --help >/dev/null 2>&1 || true

echo "==> doctor --json (donanim yoksa da gecerli JSON)"
doc="$(./monsterctl doctor --json 2>/dev/null || true)"
if ! printf '%s' "$doc" | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert "ok" in d and "led" in d and "service_active" in d and "tcc_conflict" in d
'; then
    echo "doctor JSON gecersiz" >&2
    exit 1
fi

echo "==> monitor --json --once"
mon="$(./monsterctl monitor --json --once 2>/dev/null || true)"
if [ -n "$mon" ]; then
    printf '%s\n' "$mon" | python3 -c '
import json, sys
for line in sys.stdin:
    line = line.strip()
    if line:
        d = json.loads(line)
        assert "cpu_temp" in d and "battery" in d
'
fi

echo "==> extras status"
./monsterctl extras status | grep -q '^touchpad_toggle='

echo "==> awake status --json"
aw="$(./monsterctl awake status --json 2>/dev/null || true)"
if ! printf '%s' "$aw" | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert "active" in d
'; then
    echo "awake JSON gecersiz" >&2
    exit 1
fi

echo "==> Python yardimci fonksiyonlar (PyQt6 olmadan AST/parse kontrolu)"
python3 - <<'PY'
import ast
src = open("gui/monstergui.py", encoding="utf-8").read()
tree = ast.parse(src)
names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
for want in ("kbd_led_dir", "kbd_apply_direct", "load_kbd_settings",
             "game_running_py", "run_doctor", "disable_tcc",
             "select_mode", "_refresh_mode_ui", "_rebuild_mode_cards",
             "_open_mode_editor", "_copy_mode",
             "_delete_mode", "_reset_mode", "_extras_card",
             "_preview_mode_candidate", "_clear_mode_preview",
             "_rebuild_mode_shortcuts", "_page_modes",
             "_layout_mode_cards", "_show_monitor_mode_menu",
             "_open_modes_page", "_mode_key_toggled",
             "_suppress_tcc_shortcut", "build_hardware_plan",
             "hardware_conf_text", "match_compat_model",
             "SetupWizardDialog",
             "ModeEditorDialog",
             "_restore_ui_from_last_settings",
             "reset_fan", "reset_kbd", "reset_battery",
             "reset_power_limits", "reset_cpu", "reset_display",
             "reset_webcam", "reset_profiles"):
    assert want in names, f"eksik fonksiyon: {want}"
print("  GUI fonksiyonlari mevcut")
PY

echo "==> mod v2 testleri"
python3 tests/test_modes.py >/dev/null 2>&1
./tests/test_modes.sh >/dev/null
echo "==> donanim tarama / yetenek testleri"
python3 tests/test_probe.py >/dev/null 2>&1

echo "==> paketleme dosyalari"
test -f gui/modes.py
test -f docs/uyumluluk.md
test -f etc/openmonster-compat.json
python3 -c 'import json; d=json.load(open("etc/openmonster-compat.json")); assert d["schema"]==1 and d["models"]'
test -f etc/70-openmonster-kbd.rules
test -f etc/50-openmonster-sleep
test -f etc/kbd.conf
test -f packaging/rpm/openmonster.spec
echo "Smoke testler tamam."
