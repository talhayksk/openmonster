#!/usr/bin/env bash
# v2 mod runtime sözleşmesi: autoprofile --check donanıma yazmadan çözer.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[ -x ./monsterctl ] || make >/dev/null
TMP="$(mktemp -d "${TMPDIR:-/tmp}/openmonster-modes.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

python3 - "$TMP" <<'PY'
import json, os, sys
sys.path.insert(0, os.path.join(os.getcwd(), "gui"))
import modes
caps = {"max_pl_w": 45, "max_pl4_w": 215, "logical_cpus": 20}
store = modes.default_store(caps)
open(os.path.join(sys.argv[1], "auto.conf"), "w").write(
    modes.compile_runtime(store, {"webcam": None}))
store["active"] = "builtin:performance"
open(os.path.join(sys.argv[1], "perf.conf"), "w").write(
    modes.compile_runtime(store, {"webcam": None}))
store["active"] = "u:deadbeef"
store["modes"].append({
    "id": "u:deadbeef", "name": "Ekstra", "icon": "custom",
    "color": "#4f8cff",
    "keyboard": {"color": [0, 255, 0], "brightness_pct": 80},
    "battery": {"charge_profile": "balanced"},
    "extras": {"fn_lock": 1, "super_key": 0, "touchpad_toggle": 0,
               "usb_powershare": 1, "ac_auto_boot": 0},
})
open(os.path.join(sys.argv[1], "extra.conf"), "w").write(
    modes.compile_runtime(store, {"webcam": None}))
store["active"] = "auto"
for r in store["auto"]["rules"]:
    if r["when"] == "game":
        r["on_battery"] = True
open(os.path.join(sys.argv[1], "game_bat.conf"), "w").write(
    modes.compile_runtime(store, {"webcam": None}))
# Eski v1 formatı hala okunmalı.
open(os.path.join(sys.argv[1], "v1.conf"), "w").write("""# eski v1
enabled=1
manual=1
last_name=Manuel fan
last_fan_mode=manual
last_fan=55
last_pl1_w=27
last_pl2_w=27
last_governor=powersave
last_epp=balance_performance
last_max_freq=100
""")
PY

check() {
    local conf="$1" src="$2" game="$3"
    ./monsterctl autoprofile --check --config "$TMP/$conf" --source "$src" --game "$game"
}

assert_out() {
    local out="$1"; shift
    while [ $# -gt 0 ]; do
        if ! grep -qxF "$1" <<<"$out"; then
            echo "Eksik satir: $1" >&2
            echo "--- cikti ---" >&2
            printf '%s\n' "$out" >&2
            exit 1
        fi
        shift
    done
}

out="$(check auto.conf ac 0)"
assert_out "$out" "VERSION=2" "ACTIVE=auto" "RESOLVED=builtin:balanced" \
    "SOURCE=ac" "GAME=0"
out="$(check auto.conf bat 0)"
assert_out "$out" "VERSION=2" "ACTIVE=auto" "RESOLVED=builtin:eco" \
    "SOURCE=bat" "GAME=0"
out="$(check auto.conf ac 1)"
assert_out "$out" "RESOLVED=builtin:gaming" "SOURCE=ac" "GAME=1"
out="$(check auto.conf bat 1)"
assert_out "$out" "RESOLVED=builtin:eco" "SOURCE=bat" "GAME=1"
out="$(check game_bat.conf bat 1)"
assert_out "$out" "RESOLVED=builtin:gaming"
out="$(check perf.conf bat 1)"
assert_out "$out" "ACTIVE=builtin:performance" "RESOLVED=builtin:performance"
out="$(check extra.conf ac 0)"
assert_out "$out" "RESOLVED=u:deadbeef" \
    "      ek: kbd_color=0,255,0 kbd_brightness=80 charge_profile=balanced fn_lock=1 super_key=0 touchpad_toggle=0 usb_powershare=1 ac_auto_boot=0"
out="$(check v1.conf ac 0)"
assert_out "$out" "VERSION=1" "RESOLVED_NAME=Manuel fan" "RESOLVED=legacy:last"

# Bozuk config sifir disi donmeli.
printf 'version=2\nactive=auto\nrule_ac=builtin:yok\nmode_count=0\n' >"$TMP/bad.conf"
if ./monsterctl autoprofile --check --config "$TMP/bad.conf" >/dev/null 2>&1; then
    echo "Bozuk/cozumlenemeyen config 0 dondu" >&2
    exit 1
fi
echo "autoprofile v2 check testleri tamam."
