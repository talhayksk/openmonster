#!/usr/bin/env python3
# OpenMonster mod/profil v2 çekirdeği: şema, migrasyon, doğrulama ve runtime derleyici.
# Saf Python (Qt yok) — GUI ve testler tarafından paylaşılır.
# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import hashlib
import json
import os
import re
import shutil
import time

SCHEMA = 2
AUTO_ID = "auto"
DEFAULT_MAX_PL_W = 45
DEFAULT_MAX_PL4_W = 215
DEFAULT_DWELL = 10
DEFAULT_CURVE = [[40, 30], [50, 40], [60, 55], [70, 70], [80, 85], [90, 100]]
GOVERNORS = ("performance", "powersave")
EPPS = ("default", "performance", "balance_performance",
        "balance_power", "power")
CHARGE_PROFILES = ("high_capacity", "balanced", "stationary")
ICONS = ("eco", "office", "balance", "performance", "game",
         "turbo", "code", "media", "auto", "custom")
EXTRA_KEYS = ("fn_lock", "super_key", "touchpad_toggle",
              "usb_powershare", "ac_auto_boot")
ID_RE = re.compile(r"^(builtin:[a-z0-9_-]{1,48}|u:last-v1|u:[0-9a-f]{8})$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

AUTO_MODE = {
    "id": AUTO_ID,
    "name": "Otomatik",
    "description": "AC, pil ve oyun durumuna göre mod seçer",
    "icon": "auto",
    "color": "#8b98ab",
    "builtin": True,
}

BUILTIN_MODES = [
    {
        "id": "builtin:eco", "name": "Güç Tasarrufu", "icon": "eco",
        "color": "#2ec27e",
        "description": "Pilde uzun süre, düşük güç ve sessiz fan",
        "tags": ["pil", "sessiz"], "builtin": True, "customized": False,
        "fan": {"mode": "curve", "curve": [[45, 20], [55, 25], [65, 40], [72, 45], [82, 75], [90, 100]]},
        "power": {"pl1_w": 15, "pl2_w": 20, "pl4_w": None},
        "cpu": {"governor": "powersave", "epp": "power", "max_freq_pct": 55, "online_cpus": None},
        "display": {"brightness_pct": 35},
    },
    {
        "id": "builtin:office", "name": "Ofis", "icon": "office",
        "color": "#38bdf8",
        "description": "Sınırlı performans, düşük fan sesi",
        "tags": ["günlük"], "builtin": True, "customized": False,
        "fan": {"mode": "curve", "curve": [[45, 25], [55, 30], [65, 40], [72, 50], [82, 75], [90, 100]]},
        "power": {"pl1_w": 20, "pl2_w": 25, "pl4_w": None},
        "cpu": {"governor": "powersave", "epp": "balance_power", "max_freq_pct": 70, "online_cpus": None},
        "display": {"brightness_pct": 60},
    },
    {
        "id": "builtin:balanced", "name": "Dengeli", "icon": "balance",
        "color": "#4f8cff",
        "description": "Günlük iş için dengeli güç ve sessiz fan",
        "tags": ["günlük"], "builtin": True, "customized": False,
        "fan": {"mode": "curve", "curve": [[40, 30], [50, 40], [60, 55], [70, 70], [80, 85], [90, 100]]},
        "power": {"pl1_w": 27, "pl2_w": 35, "pl4_w": None},
        "cpu": {"governor": "powersave", "epp": "balance_performance", "max_freq_pct": 100, "online_cpus": None},
        "display": {"brightness_pct": 100},
    },
    {
        "id": "builtin:performance", "name": "Performans", "icon": "performance",
        "color": "#f5a524",
        "description": "Yüksek güç, sabit yüksek fan",
        "tags": ["güç"], "builtin": True, "customized": False,
        "fan": {"mode": "manual", "pct": 85},
        "power": {"pl1_w": 45, "pl2_w": 45, "pl4_w": 215},
        "cpu": {"governor": "performance", "epp": "performance", "max_freq_pct": 100, "online_cpus": None},
        "display": {"brightness_pct": 100},
    },
    {
        "id": "builtin:media", "name": "Eğlence", "icon": "media",
        "color": "#a66cff",
        "description": "Video ve medya için serin, dengeli çalışma",
        "tags": ["medya"], "builtin": True, "customized": False,
        "fan": {"mode": "curve", "curve": [[40, 25], [50, 35], [60, 50], [70, 60], [80, 80], [90, 100]]},
        "power": {"pl1_w": 30, "pl2_w": 40, "pl4_w": None},
        "cpu": {"governor": "powersave", "epp": "balance_performance", "max_freq_pct": 85, "online_cpus": None},
        "display": {"brightness_pct": 90},
    },
    {
        "id": "builtin:developer", "name": "Yazılımcı", "icon": "code",
        "color": "#14b8a6",
        "description": "Derleme ve çoklu görev için güçlü ama serin",
        "tags": ["derleme"], "builtin": True, "customized": False,
        "fan": {"mode": "curve", "curve": [[45, 30], [55, 40], [65, 50], [75, 65], [85, 85], [92, 100]]},
        "power": {"pl1_w": 35, "pl2_w": 45, "pl4_w": None},
        "cpu": {"governor": "powersave", "epp": "balance_performance", "max_freq_pct": 90, "online_cpus": None},
        "display": {"brightness_pct": 70},
    },
    {
        "id": "builtin:gaming", "name": "Oyun", "icon": "game",
        "color": "#f43f5e",
        "description": "Fanı otomatik yönetir, tam güç verir",
        "tags": ["oyun"], "builtin": True, "customized": False,
        "fan": {"mode": "curve", "curve": [[40, 45], [50, 60], [60, 75], [70, 88], [80, 95], [88, 100]]},
        "power": {"pl1_w": 45, "pl2_w": 45, "pl4_w": 215},
        "cpu": {"governor": "performance", "epp": "performance", "max_freq_pct": 100, "online_cpus": None},
        "display": {"brightness_pct": 100},
    },
    {
        "id": "builtin:turbo", "name": "En Yüksek Performans", "icon": "turbo",
        "color": "#ef4444",
        "description": "Turbo mod: en yüksek güç ve maksimum performans",
        "tags": ["turbo"], "builtin": True, "customized": False,
        "fan": {"mode": "manual", "pct": 100},
        "power": {"pl1_w": 45, "pl2_w": 45, "pl4_w": 215},
        "cpu": {"governor": "performance", "epp": "performance", "max_freq_pct": 100, "online_cpus": None},
        "display": {"brightness_pct": 100},
    },
]

V1_BUILTIN_DEFAULTS = {
    "Sessiz": {"pl4": 0, "brightness": 60, "governor": "powersave",
               "epp": "power", "max_freq": 60, "cores": 0, "bind": ["bat"]},
    "Dengeli": {"pl4": 0, "brightness": 100, "governor": "powersave",
                "epp": "balance_performance", "max_freq": 100, "cores": 0,
                "bind": ["ac"]},
    "Performans": {"pl4": 0, "brightness": 100, "governor": "performance",
                   "epp": "performance", "max_freq": 100, "cores": 0,
                   "bind": []},
}


def normalize_caps(caps=None):
    caps = caps if isinstance(caps, dict) else {}
    return {
        "max_pl_w": _clamp_int(caps.get("max_pl_w"), 5, 500, DEFAULT_MAX_PL_W),
        "max_pl4_w": _clamp_int(caps.get("max_pl4_w"), 5, 1000, DEFAULT_MAX_PL4_W),
        "logical_cpus": _clamp_int(caps.get("logical_cpus"), 1, 4096,
                                   os.cpu_count() or 1),
    }


def _clamp_int(value, lo, hi, default=None):
    try:
        if isinstance(value, bool):
            value = int(value)
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _clean_text(value, limit=64):
    text = "".join(" " if (ord(c) < 32 or c in "\r\n\t") else c
                   for c in str(value if value is not None else ""))
    return text.strip()[:limit]


def _safe_id_text(value):
    return _clean_text(value, 64)


def normalize_curve(raw):
    """[[temp,pct],...] → 2-16 nokta, artan sıcaklık; geçersizse varsayılan."""
    pts = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            try:
                t = int(item[0])
                p = int(item[1])
            except (TypeError, ValueError):
                continue
            if 20 <= t <= 100:
                pts.append([t, max(0, min(100, p))])
    pts.sort(key=lambda x: x[0])
    clean = []
    for t, p in pts:
        if clean and t <= clean[-1][0]:
            t = clean[-1][0] + 1
        if t > 100:
            break
        clean.append([t, p])
    if len(clean) < 2:
        return copy.deepcopy(DEFAULT_CURVE)
    return clean[:16]


def _new_user_id(name, used):
    seed = str(name or "mod")
    for i in range(1000):
        h = hashlib.sha256(f"{seed}:{i}".encode("utf-8")).hexdigest()[:8]
        mid = f"u:{h}"
        if mid not in used:
            return mid
    raise RuntimeError("benzersiz mod kimliği üretilemedi")


def _normalize_fan(raw):
    if not isinstance(raw, dict):
        return None
    mode = raw.get("mode")
    if mode == "auto":
        mode = "ec_auto"
    if mode == "ec_auto":
        return {"mode": "ec_auto"}
    if mode == "curve":
        return {"mode": "curve", "curve": normalize_curve(raw.get("curve"))}
    if mode == "manual":
        pct = _clamp_int(raw.get("pct", raw.get("fan", 50)), 0, 100, 50)
        return {"mode": "manual", "pct": pct}
    return None


def _normalize_power(raw, caps):
    if not isinstance(raw, dict):
        return None
    pl1 = raw.get("pl1_w")
    pl2 = raw.get("pl2_w")
    pl4 = raw.get("pl4_w")
    pl1 = _clamp_int(pl1, 5, caps["max_pl_w"], None) if pl1 is not None else None
    pl2 = _clamp_int(pl2, 5, caps["max_pl_w"], None) if pl2 is not None else None
    pl4 = _clamp_int(pl4, 5, caps["max_pl4_w"], None) if pl4 is not None else None
    if pl1 is None and pl2 is None and pl4 is None:
        return None
    return {"pl1_w": pl1, "pl2_w": pl2, "pl4_w": pl4}


def _normalize_cpu(raw, caps):
    if not isinstance(raw, dict):
        return None
    gov = raw.get("governor")
    gov = gov if gov in GOVERNORS else None
    epp = raw.get("epp")
    epp = epp if epp in EPPS else None
    mf = raw.get("max_freq_pct")
    mf = _clamp_int(mf, 20, 100, None) if mf is not None else None
    cores = raw.get("online_cpus")
    cores = (_clamp_int(cores, 1, caps["logical_cpus"], None)
             if cores is not None else None)
    if gov is None and epp is None and mf is None and cores is None:
        return None
    return {"governor": gov, "epp": epp,
            "max_freq_pct": mf, "online_cpus": cores}


def _normalize_display(raw):
    if not isinstance(raw, dict):
        return None
    b = raw.get("brightness_pct")
    if b is None:
        return None
    try:
        if int(float(b)) <= 0:
            return None
    except (TypeError, ValueError):
        return None
    b = _clamp_int(b, 1, 100, None)
    return {"brightness_pct": b} if b is not None else None


def _normalize_keyboard(raw):
    if not isinstance(raw, dict):
        return None
    out = {}
    color = raw.get("color")
    if isinstance(color, (list, tuple)) and len(color) == 3:
        out["color"] = [_clamp_int(x, 0, 255, 255) for x in color]
    if raw.get("brightness_pct") is not None:
        b = _clamp_int(raw.get("brightness_pct"), 0, 100, None)
        if b is not None:
            out["brightness_pct"] = b
    if raw.get("animation"):
        out["animation"] = _clean_text(raw.get("animation"), 24)
    return out or None


def _normalize_battery(raw):
    if not isinstance(raw, dict):
        return None
    out = {}
    if raw.get("charge_profile") in CHARGE_PROFILES:
        out["charge_profile"] = raw["charge_profile"]
    if raw.get("limit_pct") is not None:
        lim = _clamp_int(raw.get("limit_pct"), 10, 100, None)
        if lim is not None:
            out["limit_pct"] = lim
    return out or None


def _normalize_extras(raw):
    if not isinstance(raw, dict):
        return None
    out = {}
    for key in EXTRA_KEYS:
        if key in raw and raw[key] is not None:
            val = raw[key]
            if isinstance(val, bool):
                out[key] = 1 if val else 0
            else:
                n = _clamp_int(val, 0, 1, None)
                if n is not None:
                    out[key] = n
    return out or None


def normalize_mode(raw, caps=None, used_ids=None):
    caps = normalize_caps(caps)
    raw = raw if isinstance(raw, dict) else {}
    used_ids = used_ids if isinstance(used_ids, set) else set()
    name = _clean_text(raw.get("name"), 32) or "Mod"
    mid = raw.get("id")
    if not isinstance(mid, str) or not ID_RE.match(mid):
        mid = _new_user_id(name, used_ids)
    used_ids.add(mid)
    icon = raw.get("icon") if raw.get("icon") in ICONS else "custom"
    color = raw.get("color")
    color = color if isinstance(color, str) and COLOR_RE.match(color) else "#4f8cff"
    tags = []
    if isinstance(raw.get("tags"), list):
        for t in raw["tags"]:
            t = _clean_text(t, 20)
            if t and t not in tags:
                tags.append(t)
            if len(tags) >= 4:
                break
    mode = {
        "id": mid,
        "name": name,
        "description": _clean_text(raw.get("description"), 160),
        "icon": icon,
        "color": color,
        "tags": tags,
        "builtin": bool(raw.get("builtin", mid.startswith("builtin:"))),
        "customized": bool(raw.get("customized", False)),
        "fan": _normalize_fan(raw.get("fan")),
        "power": _normalize_power(raw.get("power"), caps),
        "cpu": _normalize_cpu(raw.get("cpu"), caps),
        "display": _normalize_display(raw.get("display")),
        "keyboard": _normalize_keyboard(raw.get("keyboard")),
        "battery": _normalize_battery(raw.get("battery")),
        "extras": _normalize_extras(raw.get("extras")),
    }
    if isinstance(raw.get("webcam"), dict):
        mode["webcam"] = copy.deepcopy(raw["webcam"])
    return mode


def _normalize_rules(raw_rules, valid_ids):
    out = []
    seen = set()
    if not isinstance(raw_rules, list):
        return out
    for rule in raw_rules:
        if not isinstance(rule, dict):
            continue
        when = rule.get("when")
        mid = rule.get("mode")
        if when not in ("ac", "bat", "game") or when in seen:
            continue
        if not isinstance(mid, str) or mid not in valid_ids:
            continue
        seen.add(when)
        item = {"when": when, "mode": mid}
        if when == "game":
            item["on_battery"] = bool(rule.get("on_battery", False))
        out.append(item)
    return out


def normalize_store(raw, caps=None):
    caps = normalize_caps(caps)
    raw = raw if isinstance(raw, dict) else {}
    used = set()
    modes = []
    seen_names = {}
    for item in raw.get("modes") if isinstance(raw.get("modes"), list) else []:
        if not isinstance(item, dict):
            continue
        mode = normalize_mode(item, caps, used)
        low = mode["name"].casefold()
        if low in seen_names:
            base = mode["name"]
            n = seen_names[low] + 1
            while f"{base} ({n})".casefold() in seen_names:
                n += 1
            mode["name"] = f"{base} ({n})"
            seen_names[mode["name"].casefold()] = 1
        else:
            seen_names[low] = 1
        modes.append(mode)
    if not modes:
        return default_store(caps)
    valid_ids = {m["id"] for m in modes}
    auto_raw = raw.get("auto") if isinstance(raw.get("auto"), dict) else {}
    rules = (_normalize_rules(auto_raw.get("rules"), valid_ids)
             if "rules" in auto_raw else [])
    dwell = auto_raw.get("dwell_seconds", DEFAULT_DWELL)
    dwell = _clamp_int(dwell, 0, 120, DEFAULT_DWELL)
    active = raw.get("active")
    if active != AUTO_ID and active not in valid_ids:
        active = AUTO_ID
    return {
        "schema": SCHEMA,
        "active": active,
        "auto": {"rules": rules, "dwell_seconds": dwell},
        "modes": modes,
    }


def default_store(caps=None):
    caps = normalize_caps(caps)
    raw = {
        "schema": SCHEMA,
        "active": AUTO_ID,
        "auto": {
            "rules": [
                {"when": "game", "mode": "builtin:gaming", "on_battery": False},
                {"when": "ac", "mode": "builtin:balanced"},
                {"when": "bat", "mode": "builtin:eco"},
            ],
            "dwell_seconds": DEFAULT_DWELL,
        },
        "modes": copy.deepcopy(BUILTIN_MODES),
    }
    return normalize_store(raw, caps)


def save_store(path, store):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(store, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


# ---------- v1 -> v2 migrasyon ----------
def _v1_normalize_profile(p):
    if not isinstance(p, dict):
        return None
    name = _clean_text(p.get("name"), 32)
    if not name:
        return None
    base = {}
    if "fan_mode" not in p and p.get("builtin"):
        base = V1_BUILTIN_DEFAULTS.get(name, {})
    fm = p.get("fan_mode")
    if fm == "auto":
        fm = "auto"
    elif fm == "ec_auto":
        fm = "auto"
    elif fm == "curve":
        fm = "curve"
    else:
        fm = "manual"
    fan = _clamp_int(p.get("fan", 50), 0, 100, 50)
    power = _clamp_int(p.get("power", 60), 0, 100, 60)
    pl4 = _clamp_int(p.get("pl4", base.get("pl4", 0)), 0, 100, 0)
    brightness = _clamp_int(p.get("brightness", base.get("brightness", 0)), 0, 100, 0)
    gov = p.get("governor", base.get("governor", ""))
    gov = gov if gov in GOVERNORS else ""
    epp = p.get("epp", base.get("epp", ""))
    epp = epp if epp in EPPS else ""
    mf = _clamp_int(p.get("max_freq", base.get("max_freq", 0)), 0, 100, 0)
    cores = _clamp_int(p.get("cores", base.get("cores", 0)), 0, 1024, 0)
    bind = p.get("bind", base.get("bind", [])) if "bind" in p or base else []
    bind = [x for x in bind if x in ("ac", "bat", "game")] if isinstance(bind, list) else []
    return {
        "name": name, "fan_mode": fm, "fan": fan,
        "curve": normalize_curve(p.get("curve")),
        "power": power, "pl4": pl4, "brightness": brightness,
        "governor": gov, "epp": epp, "max_freq": mf, "cores": cores,
        "bind": bind, "builtin": bool(p.get("builtin", False)),
    }


def _core_from_v1(legacy, caps):
    fan = {"mode": "ec_auto"}
    if legacy["fan_mode"] == "curve":
        fan = {"mode": "curve", "curve": legacy["curve"]}
    elif legacy["fan_mode"] == "manual":
        fan = {"mode": "manual", "pct": legacy["fan"]}
    pl1 = pl2 = pl4 = None
    if legacy["power"] > 0:
        w = max(5, min(caps["max_pl_w"],
                       int(round(caps["max_pl_w"] * legacy["power"] / 100.0))))
        pl1 = pl2 = w
    if legacy["pl4"] > 0:
        pl4 = max(5, min(caps["max_pl4_w"],
                         int(round(caps["max_pl4_w"] * legacy["pl4"] / 100.0))))
    power = None
    if pl1 is not None or pl4 is not None:
        power = {"pl1_w": pl1, "pl2_w": pl2, "pl4_w": pl4}
    cpu = None
    gov = legacy["governor"] if legacy["governor"] in GOVERNORS else None
    epp = legacy["epp"] if legacy["epp"] in EPPS else None
    mf = legacy["max_freq"] if 20 <= legacy["max_freq"] <= 100 else None
    cores = legacy["cores"] if legacy["cores"] >= 1 else None
    if any(x is not None for x in (gov, epp, mf, cores)):
        cpu = {"governor": gov, "epp": epp,
               "max_freq_pct": mf, "online_cpus": cores}
    display = ({"brightness_pct": legacy["brightness"]}
               if legacy["brightness"] > 0 else None)
    return fan, power, cpu, display


def mode_from_last_settings(last, caps=None):
    caps = normalize_caps(caps)
    raw = last if isinstance(last, dict) else {}
    fm = raw.get("fan_mode")
    fm = fm if fm in ("manual", "curve", "auto", "ec_auto") else ""
    fan = None
    if fm == "auto" or fm == "ec_auto":
        fan = {"mode": "ec_auto"}
    elif fm == "curve":
        fan = {"mode": "curve", "curve": normalize_curve(raw.get("curve"))}
    elif fm == "manual":
        fan = {"mode": "manual",
               "pct": _clamp_int(raw.get("fan", 50), 0, 100, 50)}
    pl1 = _clamp_int(raw.get("pl1_w", 0), 0, caps["max_pl_w"], 0)
    pl2 = _clamp_int(raw.get("pl2_w", 0), 0, caps["max_pl_w"], 0)
    pl4 = _clamp_int(raw.get("pl4_w", 0), 0, caps["max_pl4_w"], 0)
    power = None
    if pl1 > 0 or pl2 > 0 or pl4 > 0:
        power = {"pl1_w": pl1 if pl1 > 0 else None,
                 "pl2_w": pl2 if pl2 > 0 else None,
                 "pl4_w": pl4 if pl4 > 0 else None}
    gov = raw.get("governor")
    gov = gov if gov in GOVERNORS else None
    epp = raw.get("epp")
    epp = epp if epp in EPPS else None
    mf = _clamp_int(raw.get("max_freq", 0), 0, 100, 0)
    mf = mf if 20 <= mf <= 100 else None
    cores = _clamp_int(raw.get("cores", 0), 0, caps["logical_cpus"], 0)
    cores = cores if cores >= 1 else None
    cpu = None
    if any(x is not None for x in (gov, epp, mf, cores)):
        cpu = {"governor": gov, "epp": epp,
               "max_freq_pct": mf, "online_cpus": cores}
    brightness = _clamp_int(raw.get("brightness", 0), 0, 100, 0)
    display = {"brightness_pct": brightness} if brightness > 0 else None
    return {"fan": fan, "power": power, "cpu": cpu, "display": display}


def _last_has_values(last):
    if not isinstance(last, dict):
        return False
    if last.get("fan_mode") in ("manual", "curve", "auto", "ec_auto"):
        return True
    for key in ("pl1_w", "pl2_w", "pl4_w", "brightness", "governor",
                "epp", "max_freq", "cores"):
        val = last.get(key)
        if isinstance(val, (int, float)) and val > 0:
            return True
        if isinstance(val, str) and val:
            return True
    return False


def _custom_meta(name, used, index=0):
    colors = ("#4f8cff", "#38bdf8", "#2ec27e", "#f5a524", "#a66cff",
              "#f43f5e", "#14b8a6")
    return {
        "id": _new_user_id(name, used),
        "name": name[:32], "description": "Eski profilden taşındı",
        "icon": "custom", "color": colors[index % len(colors)],
        "tags": ["taşındı"], "builtin": False, "customized": False,
    }


def _builtin_by_id(mid):
    return next((copy.deepcopy(m) for m in BUILTIN_MODES if m["id"] == mid), None)


def migrate_v1(profiles_raw, settings=None, caps=None):
    caps = normalize_caps(caps)
    settings = settings if isinstance(settings, dict) else {}
    profiles_raw = profiles_raw if isinstance(profiles_raw, list) else []
    used = set()
    modes = []
    binds = {}
    ordered_ids = []
    legacy_by_name = {
        "Dengeli": "builtin:balanced",
        "Performans": "builtin:performance",
    }
    for idx, raw in enumerate(profiles_raw):
        legacy = _v1_normalize_profile(raw)
        if not legacy:
            continue
        name = legacy["name"]
        mapped = legacy_by_name.get(name) if legacy.get("builtin") else None
        if mapped:
            mode = _builtin_by_id(mapped)
            if not mode:
                mode = _custom_meta(name, used, idx)
            else:
                mode["customized"] = True
                used.add(mode["id"])
            fan, power, cpu, display = _core_from_v1(legacy, caps)
            mode.update({"fan": fan, "power": power, "cpu": cpu,
                         "display": display, "keyboard": None,
                         "battery": None, "extras": None})
        else:
            meta = _custom_meta(name, used, idx)
            fan, power, cpu, display = _core_from_v1(legacy, caps)
            mode = dict(meta)
            mode.update({"fan": fan, "power": power, "cpu": cpu,
                         "display": display, "keyboard": None,
                         "battery": None, "extras": None})
        if any(m["id"] == mode["id"] for m in modes):
            continue
        used.add(mode["id"])
        modes.append(mode)
        ordered_ids.append((mode["id"], legacy["bind"]))
        if legacy["bind"]:
            binds[mode["id"]] = legacy["bind"]

    rules = {}
    game_on_battery = False
    for mid, bind_list in ordered_ids:
        for when in bind_list:
            if when not in rules:
                rules[when] = mid
                if when == "game":
                    game_on_battery = True

    last_id = None
    last = settings.get("last_settings")
    if _last_has_values(last):
        last_id = "u:last-v1"
        if last_id in used:
            last_id = _new_user_id("Son ayarlar", used)
        used.add(last_id)
        last_mode = {
            "id": last_id, "name": "Son ayarlar",
            "description": "Önceki sürümden taşınan son ayarlar",
            "icon": "custom", "color": "#64748b", "tags": ["taşındı"],
            "builtin": False, "customized": False,
            "keyboard": None, "battery": None, "extras": None,
        }
        last_mode.update(mode_from_last_settings(last, caps))
        modes.append(last_mode)

    for built in BUILTIN_MODES:
        if built["id"] not in used:
            bm = normalize_mode(copy.deepcopy(built), caps, used)
            modes.append(bm)

    valid_ids = {m["id"] for m in modes}
    default_rules = {
        "game": {"when": "game", "mode": "builtin:gaming", "on_battery": False},
        "ac": {"when": "ac", "mode": "builtin:balanced"},
        "bat": {"when": "bat", "mode": "builtin:eco"},
    }
    rules_out = []
    for when in ("game", "ac", "bat"):
        if when in rules and rules[when] in valid_ids:
            item = {"when": when, "mode": rules[when]}
            if when == "game":
                item["on_battery"] = game_on_battery
            rules_out.append(item)
        elif default_rules[when]["mode"] in valid_ids:
            rules_out.append(copy.deepcopy(default_rules[when]))

    auto_on = bool(settings.get("auto_profiles", True))
    manual = bool(settings.get("manual_mode", False))
    if auto_on and not manual:
        active = AUTO_ID
    elif last_id:
        active = last_id
    else:
        active = AUTO_ID
    return normalize_store({
        "schema": SCHEMA,
        "active": active,
        "auto": {"rules": rules_out, "dwell_seconds": DEFAULT_DWELL},
        "modes": modes,
    }, caps)


def load_store(path, settings=None, caps=None):
    caps = normalize_caps(caps)
    settings = settings if isinstance(settings, dict) else {}
    raw = None
    read_error = None
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError) as exc:
            read_error = exc
    if read_error is not None:
        backup = f"{path}.bozuk-{int(time.time())}"
        try:
            shutil.copyfile(path, backup)
        except OSError:
            pass
        store = default_store(caps)
        save_store(path, store)
        return store
    if isinstance(raw, list):
        store = migrate_v1(raw, settings, caps)
        try:
            if not os.path.exists(path + ".v1.bak"):
                shutil.copyfile(path, path + ".v1.bak")
        except OSError:
            pass
        save_store(path, store)
        return store
    if isinstance(raw, dict) and raw.get("schema") == SCHEMA:
        store = normalize_store(raw, caps)
        if store != raw:
            save_store(path, store)
        return store
    if isinstance(raw, dict) and isinstance(raw.get("modes"), list):
        # Şema alanı eksik/ileri sürüm olabilir; normalize etmeyi dene.
        if not raw.get("schema") or raw.get("schema") == SCHEMA:
            store = normalize_store(raw, caps)
            save_store(path, store)
            return store
    store = default_store(caps)
    save_store(path, store)
    return store


# ---------- runtime derleme (v2 autoprofile.conf) ----------
def _clean_line(value, limit=100):
    return _clean_text(value, limit)


def compile_runtime(store, settings=None):
    settings = settings if isinstance(settings, dict) else {}
    store = store if isinstance(store, dict) else {}
    modes = store.get("modes") if isinstance(store.get("modes"), list) else []
    if len(modes) > 32:
        raise ValueError("en fazla 32 mod desteklenir")
    valid_ids = {m.get("id") for m in modes if isinstance(m, dict)}
    active = store.get("active")
    if active != AUTO_ID and active not in valid_ids:
        active = AUTO_ID
    rules = {}
    for rule in (store.get("auto", {}) or {}).get("rules", []) or []:
        if isinstance(rule, dict) and rule.get("mode") in valid_ids:
            rules.setdefault(rule.get("when"), rule)
    lines = [
        "# OpenMonster v2 mod ayarlari (GUI tarafindan yazilir)",
        "version=2",
        "enabled=1",
        f"active={_clean_line(active, 64)}",
        f"rule_ac={_clean_line((rules.get('ac') or {}).get('mode', ''), 64)}",
        f"rule_bat={_clean_line((rules.get('bat') or {}).get('mode', ''), 64)}",
        f"rule_game={_clean_line((rules.get('game') or {}).get('mode', ''), 64)}",
        "game_on_battery=1" if (rules.get("game") or {}).get("on_battery") else "game_on_battery=0",
        "dwell_seconds=" + str(((store.get("auto") or {}).get("dwell_seconds", DEFAULT_DWELL))),
        "kbd_idle_timeout=" + str(_clamp_int(
            (settings.get("kbd_idle_timeout_min", 0) or 0), 0, 1440, 0) * 60),
        f"mode_count={len(modes)}",
    ]
    for i, mode in enumerate(modes):
        if not isinstance(mode, dict):
            continue
        p = f"mode_{i}_"
        lines.append(f"{p}id={_clean_line(mode.get('id', ''), 64)}")
        lines.append(f"{p}name={_clean_line(mode.get('name', ''), 64)}")
        fan = mode.get("fan")
        if isinstance(fan, dict):
            fm = fan.get("mode")
            if fm == "ec_auto":
                lines.append(f"{p}fan_mode=auto")
            elif fm == "curve":
                curve = normalize_curve(fan.get("curve"))
                lines.append(f"{p}fan_mode=curve")
                lines.append(f"{p}curve=" + ",".join(f"{t}:{v}" for t, v in curve))
            elif fm == "manual":
                lines.append(f"{p}fan_mode=manual")
                lines.append(f"{p}fan={_clamp_int(fan.get('pct', 0), 0, 100, 0)}")
        power = mode.get("power")
        if isinstance(power, dict):
            for key in ("pl1_w", "pl2_w", "pl4_w"):
                val = power.get(key)
                if val is not None:
                    lines.append(f"{p}{key}={int(val)}")
        cpu = mode.get("cpu")
        if isinstance(cpu, dict):
            if cpu.get("governor"):
                lines.append(f"{p}governor={_clean_line(cpu['governor'], 24)}")
            if cpu.get("epp"):
                lines.append(f"{p}epp={_clean_line(cpu['epp'], 32)}")
            if cpu.get("max_freq_pct") is not None:
                lines.append(f"{p}max_freq={int(cpu['max_freq_pct'])}")
            if cpu.get("online_cpus") is not None:
                lines.append(f"{p}cores={int(cpu['online_cpus'])}")
        display = mode.get("display")
        if isinstance(display, dict) and display.get("brightness_pct") is not None:
            lines.append(f"{p}brightness={int(display['brightness_pct'])}")
        keyboard = mode.get("keyboard")
        if isinstance(keyboard, dict):
            color = keyboard.get("color")
            if isinstance(color, (list, tuple)) and len(color) == 3:
                lines.append(f"{p}kbd_color={int(color[0])},{int(color[1])},{int(color[2])}")
            if keyboard.get("brightness_pct") is not None:
                lines.append(f"{p}kbd_brightness={int(keyboard['brightness_pct'])}")
        battery = mode.get("battery")
        if isinstance(battery, dict) and battery.get("charge_profile"):
            lines.append(f"{p}charge_profile={_clean_line(battery['charge_profile'], 24)}")
        extras = mode.get("extras")
        if isinstance(extras, dict):
            for key in EXTRA_KEYS:
                if extras.get(key) is not None:
                    lines.append(f"{p}{key}={int(extras[key])}")
    cam = settings.get("webcam")
    if isinstance(cam, dict) and str(cam.get("device", "")).startswith("/dev/") \
            and isinstance(cam.get("controls"), dict):
        lines.append("webcam_enabled=1")
        lines.append(f"webcam_device={_clean_line(cam['device'], 64)}")
        keymap = {
            "white_balance_automatic": "wb_auto",
            "white_balance_temperature": "wb_temp",
            "auto_exposure": "exposure_auto",
            "exposure_time_absolute": "exposure_time",
        }
        allowed = {"brightness", "contrast", "saturation", "gamma", "sharpness",
                   "white_balance_automatic", "white_balance_temperature",
                   "auto_exposure", "exposure_time_absolute"}
        for key, val in cam["controls"].items():
            if key in allowed:
                try:
                    lines.append(f"webcam_{keymap.get(key, key)}={int(val)}")
                except (TypeError, ValueError):
                    continue
    return "\n".join(lines) + "\n"


def resolve_active(store, ac, game):
    store = store if isinstance(store, dict) else {}
    modes = store.get("modes") if isinstance(store.get("modes"), list) else []
    valid = {m.get("id") for m in modes if isinstance(m, dict)}
    active = store.get("active", AUTO_ID)
    if active != AUTO_ID:
        return active if active in valid else None
    rules = {}
    for r in (store.get("auto", {}) or {}).get("rules", []) or []:
        if isinstance(r, dict):
            rules.setdefault(r.get("when"), r)
    if game:
        gr = rules.get("game")
        if gr and (ac or gr.get("on_battery")):
            mid = gr.get("mode")
            if mid in valid:
                return mid
    key = "ac" if ac else "bat"
    r = rules.get(key)
    mid = r.get("mode") if r else None
    return mid if mid in valid else None


# ---------- eski GUI/ProfileDialog uyumluluğu ----------
def last_from_mode(mode, caps=None):
    caps = normalize_caps(caps)
    mode = mode if isinstance(mode, dict) else {}
    fan = mode.get("fan") if isinstance(mode.get("fan"), dict) else {}
    fm = fan.get("mode")
    fan_mode = "auto" if fm == "ec_auto" else (fm if fm in ("manual", "curve") else "")
    pct = _clamp_int(fan.get("pct", 0), 0, 100, 0) if fm == "manual" else 0
    power = mode.get("power") if isinstance(mode.get("power"), dict) else {}
    pl1 = power.get("pl1_w")
    pl2 = power.get("pl2_w")
    pl4 = power.get("pl4_w")
    cpu = mode.get("cpu") if isinstance(mode.get("cpu"), dict) else {}
    display = mode.get("display") if isinstance(mode.get("display"), dict) else {}
    gov = cpu.get("governor") if cpu.get("governor") in GOVERNORS else ""
    epp = cpu.get("epp") if cpu.get("epp") in EPPS else ""
    mf = cpu.get("max_freq_pct") or 0
    cores = cpu.get("online_cpus") or 0
    return {
        "name": _clean_text(mode.get("name") or "Son ayarlar", 32),
        "fan_mode": fan_mode,
        "fan": pct,
        "curve": normalize_curve(fan.get("curve")) if fm == "curve" else copy.deepcopy(DEFAULT_CURVE),
        "pl1_w": int(pl1) if pl1 else 0,
        "pl2_w": int(pl2) if pl2 else 0,
        "pl4_w": int(pl4) if pl4 else 0,
        "brightness": int(display.get("brightness_pct") or 0),
        "governor": gov,
        "epp": epp,
        "max_freq": int(mf),
        "cores": int(cores),
    }


def mode_to_legacy(mode, bind=None, caps=None):
    caps = normalize_caps(caps)
    last = last_from_mode(mode, caps)
    fan = mode.get("fan") if isinstance(mode.get("fan"), dict) else {}
    power = mode.get("power") if isinstance(mode.get("power"), dict) else {}
    pl1 = power.get("pl1_w")
    pl4 = power.get("pl4_w")
    power_pct = 0
    if pl1:
        power_pct = max(1, min(100, int(round(pl1 * 100.0 / caps["max_pl_w"]))))
    pl4_pct = 0
    if pl4:
        pl4_pct = max(1, min(100, int(round(pl4 * 100.0 / caps["max_pl4_w"]))))
    return {
        "id": mode.get("id"),
        "name": mode.get("name") or "Mod",
        "fan_mode": last["fan_mode"] or "manual",
        "fan": last["fan"],
        "curve": last["curve"],
        "power": power_pct,
        "pl4": pl4_pct,
        "brightness": last["brightness"],
        "governor": last["governor"],
        "epp": last["epp"],
        "max_freq": last["max_freq"],
        "cores": last["cores"],
        "bind": list(bind or []),
        "builtin": bool(mode.get("builtin", False)),
        "description": mode.get("description", ""),
        "icon": mode.get("icon", "custom"),
        "color": mode.get("color", "#4f8cff"),
    }


def legacy_profiles(store, caps=None):
    rules = {}
    for r in (store.get("auto", {}) or {}).get("rules", []) or []:
        if isinstance(r, dict) and r.get("mode"):
            rules.setdefault(r["mode"], []).append(r.get("when"))
    out = []
    for mode in store.get("modes", []) if isinstance(store, dict) else []:
        if not isinstance(mode, dict):
            continue
        out.append(mode_to_legacy(mode, rules.get(mode.get("id"), []), caps))
    return out


def sync_store_from_legacy(store, legacy_list, caps=None):
    """ProfileDialog düzenlemelerini v2 depoya yansıt (yalnız değişenleri)."""
    caps = normalize_caps(caps)
    store = normalize_store(store, caps)
    existing = {m["id"]: m for m in store["modes"]}
    used = set(existing)
    old_map = {m["id"]: m for m in legacy_profiles(store, caps)}
    raw_modes = []
    bindings = []
    for legacy in legacy_list if isinstance(legacy_list, list) else []:
        if not isinstance(legacy, dict):
            continue
        name = _clean_text(legacy.get("name"), 32) or "Mod"
        mid = legacy.get("id")
        existing_mode = existing.get(mid)
        if not existing_mode:
            # Aynı adlı mevcut modu koru, yoksa yeni kimlik üret.
            existing_mode = next((m for m in store["modes"]
                                  if m["name"].casefold() == name.casefold()), None)
            if existing_mode:
                mid = existing_mode["id"]
            else:
                mid = _new_user_id(name, used)
                used.add(mid)
        old_legacy = old_map.get(mid)
        cmp_keys = ("name", "fan_mode", "fan", "curve", "power", "pl4",
                    "brightness", "governor", "epp", "max_freq", "cores",
                    "bind", "builtin")
        comparable = {k: legacy.get(k) for k in cmp_keys}
        old_comp = ({k: old_legacy.get(k) for k in cmp_keys}
                    if old_legacy else None)
        if existing_mode and comparable == old_comp:
            mode = copy.deepcopy(existing_mode)
            mode["name"] = name
        else:
            base_mode = copy.deepcopy(existing_mode) if existing_mode else {
                "id": mid, "name": name, "description": "Özel mod",
                "icon": "custom", "color": "#4f8cff",
                "tags": [], "builtin": False, "customized": False,
                "keyboard": None, "battery": None, "extras": None,
            }
            base_mode["name"] = name
            fm = legacy.get("fan_mode") if legacy.get("fan_mode") in ("manual", "curve", "auto") else "manual"
            fan = {"mode": "ec_auto"} if fm == "auto" else (
                {"mode": "curve", "curve": normalize_curve(legacy.get("curve"))}
                if fm == "curve" else
                {"mode": "manual", "pct": _clamp_int(legacy.get("fan", 50), 0, 100, 50)})
            base_mode["fan"] = fan
            power_pct = _clamp_int(legacy.get("power", 0), 0, 100, 0)
            pl4_pct = _clamp_int(legacy.get("pl4", 0), 0, 100, 0)
            pl1 = pl2 = pl4 = None
            if power_pct > 0:
                w = max(5, min(caps["max_pl_w"],
                               int(round(caps["max_pl_w"] * power_pct / 100.0))))
                pl1 = pl2 = w
            if pl4_pct > 0:
                pl4 = max(5, min(caps["max_pl4_w"],
                                 int(round(caps["max_pl4_w"] * pl4_pct / 100.0))))
            base_mode["power"] = ({"pl1_w": pl1, "pl2_w": pl2, "pl4_w": pl4}
                                  if pl1 is not None or pl4 is not None else None)
            gov = legacy.get("governor") if legacy.get("governor") in GOVERNORS else None
            epp = legacy.get("epp") if legacy.get("epp") in EPPS else None
            mf = _clamp_int(legacy.get("max_freq", 0), 0, 100, 0)
            mf = mf if 20 <= mf <= 100 else None
            cores = _clamp_int(legacy.get("cores", 0), 0, caps["logical_cpus"], 0)
            cores = cores if cores >= 1 else None
            base_mode["cpu"] = ({"governor": gov, "epp": epp,
                                 "max_freq_pct": mf, "online_cpus": cores}
                                if any(x is not None for x in (gov, epp, mf, cores)) else None)
            br = _clamp_int(legacy.get("brightness", 0), 0, 100, 0)
            base_mode["display"] = {"brightness_pct": br} if br > 0 else None
            if existing_mode and existing_mode.get("builtin"):
                base_mode["customized"] = True
            else:
                base_mode["builtin"] = False
            mode = normalize_mode(base_mode, caps, used)
        raw_modes.append(mode)
        bind = legacy.get("bind") if isinstance(legacy.get("bind"), list) else []
        bindings.append((mode["id"], [x for x in bind if x in ("ac", "bat", "game")]))

    if not raw_modes:
        raw_modes = default_store(caps)["modes"]
        bindings = []

    old_rules = {r["when"]: r for r in store["auto"]["rules"]}
    rules = []
    seen_when = set()
    for mid, bind_list in bindings:
        for when in bind_list:
            if when not in seen_when:
                item = {"when": when, "mode": mid}
                if when == "game":
                    prev = old_rules.get("game")
                    item["on_battery"] = (prev.get("on_battery", False)
                                          if prev and prev.get("mode") == mid else True)
                rules.append(item)
                seen_when.add(when)
    if not any(r["when"] == "game" for r in rules):
        rules.insert(0, {"when": "game", "mode": "builtin:gaming", "on_battery": False})
    if not any(r["when"] == "ac" for r in rules):
        rules.append({"when": "ac", "mode": "builtin:balanced"})
    if not any(r["when"] == "bat" for r in rules):
        rules.append({"when": "bat", "mode": "builtin:eco"})
    active = store.get("active", AUTO_ID)
    if active != AUTO_ID and active not in {m["id"] for m in raw_modes}:
        active = AUTO_ID
    return normalize_store({
        "schema": SCHEMA,
        "active": active,
        "auto": {"rules": rules,
                 "dwell_seconds": (store.get("auto") or {}).get("dwell_seconds", DEFAULT_DWELL)},
        "modes": raw_modes,
    }, caps)
