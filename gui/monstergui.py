#!/usr/bin/env python3
# OpenMonster GUI v1.7.1 (PyQt6): modern koyu tema + ring gostergeli panel
# - Acilista BIR KEZ pkexec sifre penceresi; sonraki komutlar sifresiz (monsterctl helper)
# - Root islemleri proje icindeki guncel binary ile yapilir.
# - Sistem tepsisi: arka planda temizlik / fan / RGB hizli islemleri.
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import re
import ast
import copy
import glob
import json
import math
import time
import random
import shutil
import base64
import hashlib
import subprocess
import sys
import tempfile
import tarfile
import shlex

import modes as modelib

from PyQt6.QtCore import (
    Qt, QTimer, QProcess, QProcessEnvironment, QRectF, QSize, QUrl, QLockFile,
    QByteArray,
)
from PyQt6.QtGui import (
    QFont, QColor, QPainter, QPen, QIcon, QPixmap, QAction, QDesktopServices,
    QKeySequence, QShortcut, QPalette, QFontMetrics,
)
from PyQt6.QtNetwork import (
    QNetworkAccessManager, QNetworkRequest, QNetworkReply,
    QLocalServer, QLocalSocket,
)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QBoxLayout, QGridLayout, QStackedWidget, QSlider,
    QSpinBox, QPlainTextEdit, QButtonGroup, QSizePolicy, QColorDialog,
    QScrollArea, QComboBox, QCheckBox, QSystemTrayIcon, QMenu, QDialog,
    QLineEdit, QFormLayout, QDialogButtonBox, QMessageBox, QTabWidget,
    QProgressBar, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView, QFileDialog,
)

try:
    from PyQt6.QtMultimedia import (
        QCamera, QMediaCaptureSession, QMediaDevices, QVideoSink,
    )
    MULTIMEDIA_OK = True
except ImportError:
    QCamera = QMediaCaptureSession = QMediaDevices = QVideoSink = None
    MULTIMEDIA_OK = False

APP_NAME = "OpenMonster"
APP_ID = "openmonster"
APP_VERSION = "1.7.1"
GITHUB_REPO = "talhayksk/openmonster"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), APP_ID)
PROFILES_FILE = os.path.join(CONFIG_DIR, "profiles.json")
SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")
AUTOSTART_FILE = os.path.join(
    os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
    "autostart", "openmonster.desktop")

HWMON_DIR = "/sys/class/hwmon"
BAT = "/sys/class/power_supply/BAT0"
RAPL = "/sys/class/powercap/intel-rapl:0"
BACKLIGHT_DIR = "/sys/class/backlight"
KBD_CONFIG_FILE = "/etc/openmonster/kbd.conf"
MODE_STATE_FILE = "/run/openmonster/state.json"
EXTRA_SYSFS = (
    ("fn_lock", "Fn tuş davranışı kilidi (Fn+Esc)",
     "/sys/devices/platform/INOU0000:00/fn_lock",
     "Fn tuşu ile fonksiyon tuşları arasında geçiş kilidi."),
    ("super_key", "Süper / Windows tuşu",
     "/sys/devices/platform/INOU0000:00/super_key_enable",
     "Süper (Windows) tuşunu açar veya kapatır."),
    ("touchpad_toggle", "Fn touchpad kısayolu (dokunmatiği kapatmaz)",
     "/sys/devices/platform/INOU0000:00/touchpad_toggle_enable",
     "Uniwill sürücüsünün touchpad değiştirme işlevini açar/kapatır; "
     "dokunmatik yüzeyin kendisini değil, Fn değiştirme işlevini etkiler."),
    ("usb_powershare", "USB güç paylaşımı",
     "/sys/devices/platform/INOU0000:00/usb_powershare_high",
     "Bilgisayar kapalıyken USB bağlantılarına güç vermeyi açar/kapatır."),
    ("ac_auto_boot", "AC ile otomatik açılış",
     "/sys/devices/platform/INOU0000:00/ac_auto_boot",
     "Adaptör takıldığında bilgisayarın otomatik açılmasını açar/kapatır."),
)
CHARGE_PROFILE_PATH = ("/sys/devices/platform/tuxedo_keyboard/"
                       "charging_profile/charging_profile")
KBD_LED_DIRS = (
    "/sys/class/leds/rgb:kbd_backlight",
    "/sys/class/leds/uniwill:multicolor:kbd_backlight",
    "/sys/class/leds/uniwill:rgb:kbd_backlight",
)
CPUFREQ_DIR = "/sys/devices/system/cpu/cpufreq"
CPU_SYS_DIR = "/sys/devices/system/cpu"
V4L2_CTL = shutil.which("v4l2-ctl")
PROJECT_BIN = os.path.join(APP_DIR, "monsterctl")
INSTALLED_BIN = "/usr/local/bin/monsterctl"
PACKAGED_BIN = "/usr/bin/monsterctl"

DEFAULT_CURVE = [[40, 30], [50, 40], [60, 55], [70, 70], [80, 85], [90, 100]]
FAN_SAFETY_TEMP = 70
FAN_SAFETY_MIN_PCT = 40


def _project_or_system(*parts):
    local = os.path.join(APP_DIR, *parts)
    if os.path.exists(local):
        return local
    return os.path.join("/usr/share", APP_ID, *parts)


def app_icon():
    """Logo: once yerel assets, sonra kurulu ikon temasi."""
    for p in (_project_or_system("assets", "icons", "openmonster-256.png"),
              "/usr/share/icons/hicolor/256x256/apps/openmonster.png",
              _project_or_system("assets", "openmonster.svg"),
              "/usr/share/icons/hicolor/scalable/apps/openmonster.svg"):
        if os.path.exists(p):
            return QIcon(p)
    return QIcon.fromTheme(APP_ID)


NAV_ICON_KINDS = ("modes", "monitor", "controls", "system", "cleanup", "update", "log")


def nav_icon(kind, color="#8b98ab"):
    """Menü için küçük çizgi ikonları (harici dosya gerektirmez)."""
    pm = QPixmap(44, 44)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(2.0)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "monitor":
        p.drawRoundedRect(2, 3, 16, 11, 2, 2)
        p.drawLine(7, 18, 13, 18)
        p.drawLine(10, 14, 10, 18)
        p.drawLine(5, 8, 8, 11)
        p.drawLine(8, 11, 11, 6)
        p.drawLine(11, 6, 14, 9)
        p.drawLine(14, 9, 16, 7)
    elif kind == "controls":
        for y, x in ((5, 7), (11, 14), (17, 9)):
            p.drawLine(3, y, 21, y)
            p.drawEllipse(x - 2, y - 2, 4, 4)
    elif kind == "system":
        p.drawRoundedRect(2, 4, 20, 16, 2, 2)
        p.drawEllipse(5, 8, 3, 3)
        p.drawLine(10, 9, 19, 9)
        p.drawLine(10, 13, 17, 13)
        p.drawLine(6, 17, 19, 17)
    elif kind == "cleanup":
        p.drawLine(4, 6, 20, 6)
        p.drawLine(9, 3, 15, 3)
        p.drawLine(9, 3, 9, 6)
        p.drawLine(15, 3, 15, 6)
        p.drawLine(6, 6, 7, 21)
        p.drawLine(18, 6, 17, 21)
        p.drawLine(7, 21, 17, 21)
        p.drawLine(10, 10, 10, 17)
        p.drawLine(14, 10, 14, 17)
    elif kind == "update":
        p.drawArc(QRectF(4, 4, 16, 16), 45 * 16, 280 * 16)
        p.drawLine(17, 2, 21, 5)
        p.drawLine(21, 5, 18, 8)
        p.drawLine(12, 8, 12, 15)
        p.drawLine(9, 12, 12, 15)
        p.drawLine(12, 15, 15, 12)
    elif kind == "modes":
        p.drawRoundedRect(QRectF(3, 4, 18, 6), 1.5, 1.5)
        p.drawRoundedRect(QRectF(3, 12.5, 18, 6), 1.5, 1.5)
        p.drawLine(6, 7, 11, 7)
        p.drawLine(6, 15, 14, 15)
    elif kind == "log":
        p.drawRoundedRect(3, 4, 18, 16, 2, 2)
        p.drawLine(7, 9, 10, 12)
        p.drawLine(10, 12, 7, 15)
        p.drawLine(12, 15, 17, 15)
    elif kind == "fan":
        p.drawEllipse(10, 10, 4, 4)
        for ang in (0, 120, 240):
            p.save()
            p.translate(12, 12)
            p.rotate(ang)
            p.drawRoundedRect(QRectF(-2.2, -10, 4.4, 7), 2.2, 2.2)
            p.restore()
    elif kind == "gauge":
        p.drawArc(QRectF(2.5, 4, 19, 19), 35 * 16, 290 * 16)
        p.drawLine(12, 12, 17, 7)
        p.drawEllipse(QRectF(10.5, 10.5, 3, 3))
    elif kind == "sun":
        p.drawEllipse(QRectF(7, 7, 10, 10))
        for x1, y1, x2, y2 in ((12, 2, 12, 4.5), (12, 19.5, 12, 22),
                               (2, 12, 4.5, 12), (19.5, 12, 22, 12),
                               (4.8, 4.8, 6.5, 6.5), (17.5, 17.5, 19.2, 19.2),
                               (4.8, 19.2, 6.5, 17.5), (17.5, 6.5, 19.2, 4.8)):
            p.drawLine(int(round(x1)), int(round(y1)),
                       int(round(x2)), int(round(y2)))
    elif kind == "battery":
        p.drawRoundedRect(QRectF(2.5, 6.5, 17, 11), 2, 2)
        p.drawLine(21, 10, 21, 14)
        p.drawLine(6, 9, 12, 9)
        p.drawLine(6, 13, 14, 13)
    elif kind == "disk":
        p.drawRoundedRect(QRectF(3, 5, 18, 14), 2, 2)
        p.drawLine(3, 13, 21, 13)
        p.drawLine(15, 9, 18, 9)
        p.drawEllipse(QRectF(6, 15.5, 2.5, 2.5))
    elif kind == "webcam":
        p.drawRoundedRect(QRectF(3.5, 4, 17, 12), 2, 2)
        p.drawEllipse(QRectF(9, 7, 6, 6))
        p.drawLine(12, 16, 12, 19)
        p.drawLine(8, 20, 16, 20)
    elif kind == "extras":
        for x, y in ((4, 4), (13, 4), (4, 13), (13, 13)):
            p.drawRoundedRect(QRectF(x, y, 6, 6), 1.5, 1.5)
    elif kind == "tools":
        p.drawLine(5, 19, 15, 9)
        p.drawArc(QRectF(12, 3.5, 8, 8), 120 * 16, 200 * 16)
        p.drawLine(5, 16, 7, 18)
        p.drawLine(8, 12, 11, 14)
    elif kind == "awake":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawLine(12, 7, 12, 12)
        p.drawLine(12, 12, 16, 14)
    elif kind == "diag":
        p.drawRoundedRect(QRectF(2.5, 4, 19, 16), 2, 2)
        p.drawLine(5, 13, 8, 13)
        p.drawLine(8, 13, 10, 8)
        p.drawLine(10, 8, 13, 17)
        p.drawLine(13, 17, 15, 12)
        p.drawLine(15, 12, 19, 12)
    else:
        p.drawEllipse(QRectF(4, 4, 16, 16))
    p.end()
    return QIcon(pm)

C_BG = "#0b0f16"
C_SIDEBAR = "#0e131c"
C_CARD = "#121826"
C_BORDER = "#1e2736"
C_TEXT = "#e6edf7"
C_MUTED = "#8b98ab"
C_ACCENT = "#4f8cff"
C_ACCENT_FILL = "#2a63cf"
C_ACCENT_FILL_HOVER = "#2f6fe0"
C_OK = "#34d399"
C_WARN = "#fbbf24"
C_HOT = "#f87171"
C_TRACK = "#1c2534"


def monsterctl_bin():
    if os.access(PROJECT_BIN, os.X_OK):
        return PROJECT_BIN
    for p in (PACKAGED_BIN, INSTALLED_BIN):
        if os.access(p, os.X_OK):
            return p
    return "monsterctl"


def rread(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def uniwill_hwmon():
    try:
        for d in sorted(os.listdir(HWMON_DIR)):
            if rread(os.path.join(HWMON_DIR, d, "name")) == "uniwill":
                return os.path.join(HWMON_DIR, d)
    except OSError:
        pass
    return None


def coretemp_max():
    """uniwill hwmon yoksa CPU paket sicakligi icin yedek kaynak."""
    try:
        for d in sorted(os.listdir(HWMON_DIR)):
            base = os.path.join(HWMON_DIR, d)
            if rread(os.path.join(base, "name")) != "coretemp":
                continue
            vals = []
            for p in glob.glob(os.path.join(base, "temp*_input")):
                v = rread(p)
                try:
                    vals.append(float(v) / 1000)
                except (TypeError, ValueError):
                    pass
            if vals:
                return max(vals)
    except OSError:
        pass
    return None


def backlight_device():
    try:
        for d in sorted(os.listdir(BACKLIGHT_DIR)):
            p = os.path.join(BACKLIGHT_DIR, d)
            if os.path.exists(os.path.join(p, "brightness")):
                return p
    except OSError:
        pass
    return None


def backlight_pct():
    d = backlight_device()
    if not d:
        return None
    cur, maxb = rread(os.path.join(d, "brightness")), rread(os.path.join(d, "max_brightness"))
    try:
        return int(cur) * 100 // int(maxb)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def ac_online():
    for p in ("/sys/class/power_supply/AC0/online",
              "/sys/class/power_supply/AC/online",
              "/sys/class/power_supply/ACAD/online",
              "/sys/class/power_supply/ADP1/online"):
        v = rread(p)
        if v is not None:
            return v == "1"
    return None


def rapl_max_w(kind):
    """RAPL constraint'inin teknoloji üst sınırını W olarak döndürür."""
    for i in range(4):
        if rread(f"{RAPL}/constraint_{i}_name") != kind:
            continue
        # Çekirdeğe göre iki farklı sysfs adı var; sırayla dene.
        for attr in ("max_power_limit_uw", "max_power_uw", "power_limit_uw"):
            raw = rread(f"{RAPL}/constraint_{i}_{attr}")
            try:
                watts = int(raw) / 1e6 if raw else 0
            except ValueError:
                watts = 0
            if watts > 0:
                return watts
        return None
    return None


def v4l2_controls(dev):
    """v4l2-ctl --list-ctrls çıktısını {ad: {min,max,step,value,...}} yapar."""
    if not V4L2_CTL or not os.path.exists(dev):
        return {}
    try:
        out = subprocess.run([V4L2_CTL, "-d", dev, "--list-ctrls"],
                             capture_output=True, text=True, timeout=2)
    except (subprocess.SubprocessError, OSError):
        return {}
    if out.returncode != 0:
        return {}
    controls = {}
    for line in out.stdout.splitlines():
        m = re.match(r"\s*([a-z0-9_]+)\s+0x[0-9a-fA-F]+\s+\(([^)]+)\)\s*:\s*(.*)",
                     line)
        if not m:
            continue
        name, kind, rest = m.group(1), m.group(2), m.group(3)
        info = {"type": kind}
        for key in ("min", "max", "step", "default", "value"):
            mm = re.search(rf"\b{key}=(-?\d+)", rest)
            if mm:
                info[key] = int(mm.group(1))
        info["inactive"] = "inactive" in rest
        controls[name] = info
    return controls


def v4l2_devices():
    """Kontrolü olan /dev/video* aygıtlarını (yol, kontroller) döndürür."""
    devices = []
    for dev in sorted(glob.glob("/dev/video*")):
        ctrls = v4l2_controls(dev)
        if ctrls:
            devices.append((dev, ctrls))
    return devices


def v4l2_set(dev, controls):
    """Birden çok V4L2 kontrolünü tek çağrıda uygular. (rc, çıktı) döndürür."""
    if not V4L2_CTL:
        return 127, "v4l2-ctl bulunamadı"
    args = [V4L2_CTL, "-d", dev]
    for key, val in controls.items():
        args.append(f"--set-ctrl={key}={int(val)}")
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=4)
        return out.returncode, (out.stdout + out.stderr).strip()
    except (subprocess.SubprocessError, OSError) as exc:
        return 1, str(exc)


def cpu_total_count():
    n = os.cpu_count() or 1
    return n


def cpu_online_count():
    n = 0
    for i in range(cpu_total_count()):
        v = rread(os.path.join(CPU_SYS_DIR, f"cpu{i}", "online"))
        if v is None or v == "1":
            n += 1
    return n


def cpu_current(attr):
    v = rread(os.path.join(CPUFREQ_DIR, "policy0", attr))
    return v if v else ""


def normalize_curve(raw):
    out = []
    for item in raw or []:
        try:
            t, p = int(item[0]), int(item[1])
        except (TypeError, ValueError, IndexError):
            continue
        if 20 <= t <= 100:
            out.append([t, max(0, min(100, p))])
    out.sort(key=lambda x: x[0])
    clean = []
    for t, p in out:
        if clean and t <= clean[-1][0]:
            t = clean[-1][0] + 1
        if t > 100:
            break
        clean.append([t, p])
    if len(clean) < 2:
        return [list(x) for x in DEFAULT_CURVE]
    return clean[:8]


def mode_caps_now():
    """Bu makinedeki güvenli mod sınırları (RAPL, mantıksal CPU)."""
    return {
        "max_pl_w": int(rapl_max_w("long_term") or 45),
        "max_pl4_w": int(rapl_max_w("peak_power") or 215),
        "logical_cpus": max(1, cpu_total_count()),
    }


def mode_color_icon(color, icon="custom", size=18):
    c = QColor(color if isinstance(color, str) else "")
    if not c.isValid():
        c = QColor(C_ACCENT)
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(c, max(1.6, size / 11.0), Qt.PenStyle.SolidLine,
               Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    s = size / 18.0
    def L(x1, y1, x2, y2):
        p.drawLine(int(round(x1 * s)), int(round(y1 * s)),
                   int(round(x2 * s)), int(round(y2 * s)))
    if icon == "eco":
        p.drawArc(QRectF(3 * s, 4 * s, 12 * s, 9 * s), 200 * 16, 250 * 16)
        L(4, 14, 14, 4)
    elif icon == "office":
        p.drawRoundedRect(QRectF(4 * s, 3 * s, 10 * s, 12 * s), 1.5 * s, 1.5 * s)
        L(6, 6, 8, 6); L(10, 6, 12, 6); L(6, 9, 8, 9); L(10, 9, 12, 9)
        L(9, 12, 9, 15)
    elif icon == "balance":
        L(9, 3, 9, 15); L(3, 6, 15, 6)
        p.drawEllipse(QRectF(3 * s, 8 * s, 4 * s, 3 * s))
        p.drawEllipse(QRectF(11 * s, 8 * s, 4 * s, 3 * s))
    elif icon == "performance":
        for x1, y1, x2, y2 in ((10, 2, 5, 10), (5, 10, 9, 10),
                               (9, 10, 7, 16), (7, 16, 14, 8),
                               (14, 8, 10, 8), (10, 8, 12, 2)):
            L(x1, y1, x2, y2)
    elif icon == "game":
        p.drawRoundedRect(QRectF(2 * s, 5 * s, 14 * s, 8 * s), 4 * s, 4 * s)
        L(5, 9, 8, 9); L(6.5, 7.5, 6.5, 10.5)
        p.drawEllipse(QRectF(11 * s, 7.5 * s, 2 * s, 2 * s))
    elif icon == "turbo":
        L(4, 4, 10, 9); L(10, 9, 4, 14)
        L(9, 4, 15, 9); L(15, 9, 9, 14)
    elif icon == "code":
        L(6, 5, 2.5, 9); L(2.5, 9, 6, 13)
        L(12, 5, 15.5, 9); L(15.5, 9, 12, 13)
        L(10, 4, 8, 14)
    elif icon == "media":
        L(5, 4, 5, 14); L(5, 4, 14, 9); L(14, 9, 5, 14)
    elif icon == "auto":
        p.drawArc(QRectF(3 * s, 3 * s, 12 * s, 12 * s), 40 * 16, 280 * 16)
        L(12, 2.5, 15, 4); L(15, 4, 14, 7)
    else:
        for x1, y1, x2, y2 in ((9, 2.5, 11, 7), (11, 7, 16, 7),
                               (16, 7, 12, 10.5), (12, 10.5, 14, 15.5),
                               (14, 15.5, 9, 12.5), (9, 12.5, 4, 15.5),
                               (4, 15.5, 6, 10.5), (6, 10.5, 2, 7),
                               (2, 7, 7, 7), (7, 7, 9, 2.5)):
            L(x1, y1, x2, y2)
    p.end()
    return QIcon(pm)


def curve_pct(curve, temp):
    pts = curve or DEFAULT_CURVE
    if temp <= pts[0][0]:
        return pts[0][1]
    for i in range(1, len(pts)):
        if temp <= pts[i][0]:
            t0, d0 = pts[i - 1]
            t1, d1 = pts[i]
            return d0 + (d1 - d0) * (temp - t0) / max(1, t1 - t0)
    return pts[-1][1]


def temp_color(c):
    if c is None:
        return C_MUTED
    if c >= 80:
        return C_HOT
    if c >= 60:
        return C_WARN
    return C_OK


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def nvidia_stats():
    """NVIDIA GPU: ad, yuk %, bellek, sicaklik, guc, cekirdek frekansi."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,"
             "temperature.gpu,power.draw,clocks.sm", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=1.5)
        line = out.stdout.strip().splitlines()[0]
        name, util, mused, mtotal, temp, power, clock = [x.strip() for x in line.split(",")]
        return {"name": name, "util": _num(util), "mem_used": _num(mused),
                "mem_total": _num(mtotal), "temp": _num(temp), "power": _num(power),
                "clock": _num(clock)}
    except (subprocess.SubprocessError, OSError, IndexError, ValueError):
        return None


def cpu_freq_ghz():
    """Cekirdeklerin anlik en yuksek frekansi (GHz)."""
    vals = []
    try:
        for d in os.listdir("/sys/devices/system/cpu"):
            if not re.fullmatch(r"cpu\d+", d):
                continue
            v = rread(f"/sys/devices/system/cpu/{d}/cpufreq/scaling_cur_freq")
            if v:
                try:
                    vals.append(int(v))
                except ValueError:
                    pass
    except OSError:
        pass
    return max(vals) / 1e6 if vals else None


# ---------- disk ----------
DISK = "/dev/nvme0n1p7"
_disk_prev = None


def human(n):
    n = float(n)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u != "GB" else f"{n:.1f} {u}"
        n /= 1024


def human_bytes(size):
    size = float(max(0, size))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def disk_info():
    global _disk_prev
    info = {"model": "", "temp": None, "usage": None, "free_gb": None,
            "total_gb": None, "read_mbs": None, "write_mbs": None}
    try:
        info["model"] = (rread("/sys/class/nvme/nvme0/model") or "NVMe").strip()
    except OSError:
        info["model"] = "Disk"
    for p in glob.glob("/sys/class/nvme/nvme0/hwmon*/temp1_input"):
        v = rread(p)
        if v:
            info["temp"] = int(v) / 1000
            break
    try:
        st = os.statvfs("/")
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = total - st.f_bfree * st.f_frsize
        info["usage"] = used * 100.0 / total if total else None
        info["free_gb"] = free / 1e9
        info["total_gb"] = total / 1e9
    except OSError:
        pass
    try:
        with open("/proc/diskstats") as f:
            for line in f:
                parts = line.split()
                if len(parts) > 9 and parts[2] == "nvme0n1":
                    rs, ws = int(parts[5]), int(parts[9])
                    now = time.monotonic()
                    if _disk_prev:
                        dt, prs, pws = _disk_prev
                        if now > dt:
                            info["read_mbs"] = (rs - prs) * 512 / (now - dt) / 1e6
                            info["write_mbs"] = (ws - pws) * 512 / (now - dt) / 1e6
                    _disk_prev = (now, rs, ws)
                    break
    except (OSError, ValueError):
        pass
    return info


def dir_bytes(path, timeout=12):
    if not os.path.exists(path):
        return 0
    try:
        out = subprocess.run(["du", "-sb", path], capture_output=True,
                             text=True, timeout=timeout)
        return int(out.stdout.split()[0])
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return 0


def journal_bytes():
    try:
        out = subprocess.run(["journalctl", "--disk-usage", "--no-pager"],
                             capture_output=True, text=True, timeout=8)
        m = re.search(r"take up\s+([\d.,]+)\s*([KMGT])", out.stdout)
        if not m:
            return 0
        mult = {"K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}[m.group(2)]
        return int(float(m.group(1).replace(",", ".")) * mult)
    except (subprocess.SubprocessError, OSError, ValueError):
        return 0


def rm_children(path):
    freed = 0
    if not os.path.isdir(path):
        return 0
    try:
        names = os.listdir(path)
    except OSError:
        return 0
    for name in names:
        p = os.path.join(path, name)
        try:
            if os.path.isdir(p) and not os.path.islink(p):
                freed += dir_bytes(p)
                shutil.rmtree(p, ignore_errors=True)
            else:
                freed += os.path.getsize(p)
                os.unlink(p)
        except OSError:
            pass
    return freed


def ram_stats():
    """(kullanim %, kullanilan GB, toplam GB) veya None."""
    info = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                info[k] = int(v.split()[0])
    except (OSError, ValueError):
        return None
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", info.get("MemFree", 0))
    if total <= 0:
        return None
    used = total - avail
    return used * 100.0 / total, used / 1024 / 1024, total / 1024 / 1024


def cpu_name_short():
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    name = line.split(":", 1)[1].strip()
                    name = re.sub(r"\s*@\s*[\d.]+GHz", "", name)
                    name = name.replace("Intel(R) ", "").replace("Core(TM) ", "")
                    name = re.sub(r"^\d+(st|nd|rd|th)\s+Gen\s+", "", name)
                    return name.strip()
    except OSError:
        pass
    return ""


def gpu_name_short(name):
    if not name:
        return ""
    for prefix in ("NVIDIA ", "GeForce ", "AMD ", "Radeon "):
        name = name.replace(prefix, "")
    name = name.replace(" Laptop GPU", "").replace(" GPU", "")
    return re.sub(r"\s+", " ", name).strip()


# ---------- kalici ayarlar ----------
DEFAULT_PROFILES = [
    {"name": "Sessiz", "fan_mode": "manual", "fan": 35,
     "curve": [list(x) for x in DEFAULT_CURVE], "power": 30, "pl4": 0,
     "brightness": 60, "governor": "powersave", "epp": "power",
     "max_freq": 60, "cores": 0, "bind": ["bat"], "builtin": True},
    {"name": "Dengeli", "fan_mode": "manual", "fan": 55,
     "curve": [list(x) for x in DEFAULT_CURVE], "power": 60, "pl4": 0,
     "brightness": 100, "governor": "powersave", "epp": "balance_performance",
     "max_freq": 100, "cores": 0, "bind": ["ac"], "builtin": True},
    {"name": "Performans", "fan_mode": "manual", "fan": 85,
     "curve": [list(x) for x in DEFAULT_CURVE], "power": 100, "pl4": 0,
     "brightness": 100, "governor": "performance", "epp": "performance",
     "max_freq": 100, "cores": 0, "bind": [], "builtin": True},
]


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def load_profiles():
    data = load_json(PROFILES_FILE, None)
    if not isinstance(data, list) or not data:
        return [dict(p) for p in DEFAULT_PROFILES]
    out = []
    for p in data:
        if not isinstance(p, dict):
            continue
        try:
            name = str(p.get("name", "")).strip()
            fan = max(0, min(100, int(p.get("fan", 50))))
            power = max(0, min(100, int(p.get("power", 60))))
        except (TypeError, ValueError):
            continue
        if not name:
            continue
        legacy = "fan_mode" not in p
        base = None
        if legacy and p.get("builtin"):
            base = next((d for d in DEFAULT_PROFILES
                         if d.get("name") == name and d.get("builtin")), None)
        base = base or {}
        bind = [x for x in ((p["bind"] if "bind" in p else base.get("bind")) or [])
                if x in ("ac", "bat", "game")]
        fan_mode = p.get("fan_mode") if p.get("fan_mode") in ("manual", "curve") else "manual"
        try:
            pl4 = max(0, min(100, int(p.get("pl4", base.get("pl4", 0)))))
            brightness = max(0, min(100, int(p.get(
                "brightness", base.get("brightness", 0)))))
            max_freq = max(0, min(100, int(p.get(
                "max_freq", base.get("max_freq", 0)))))
            cores = max(0, int(p.get("cores", base.get("cores", 0))))
        except (TypeError, ValueError):
            pl4 = brightness = max_freq = cores = 0
        governor = p.get("governor", base.get("governor", ""))
        if governor not in ("performance", "powersave"):
            governor = ""
        epp = p.get("epp", base.get("epp", ""))
        if epp not in ("default", "performance", "balance_performance",
                       "balance_power", "power"):
            epp = ""
        out.append({
            "name": name, "fan_mode": fan_mode, "fan": fan,
            "curve": normalize_curve(p.get("curve")), "power": power,
            "pl4": pl4, "brightness": brightness,
            "governor": governor, "epp": epp,
            "max_freq": max_freq, "cores": cores, "bind": bind,
            "builtin": bool(p.get("builtin", False)),
        })
    return out or [dict(p) for p in DEFAULT_PROFILES]


def load_settings():
    data = load_json(SETTINGS_FILE, {})
    return data if isinstance(data, dict) else {}


def _safe_int(value, lo, hi, default=0):
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


def load_last_settings(settings):
    """Son uygulanan ayarları (açılışta da geçerli olacak şekilde) oku."""
    raw = settings.get("last_settings")
    if not isinstance(raw, dict):
        raw = {}
    mode = raw.get("fan_mode")
    if mode not in ("manual", "curve", "auto"):
        mode = ""
    governor = raw.get("governor", "")
    if governor not in ("performance", "powersave"):
        governor = ""
    epp = raw.get("epp", "")
    if epp not in ("default", "performance", "balance_performance",
                   "balance_power", "power"):
        epp = ""
    return {
        "name": str(raw.get("name") or "Son ayarlar")[:64],
        "fan_mode": mode,
        "fan": _safe_int(raw.get("fan", 0), 0, 100),
        "curve": normalize_curve(raw.get("curve")),
        "pl1_w": _safe_int(raw.get("pl1_w", 0), 0, 500),
        "pl2_w": _safe_int(raw.get("pl2_w", 0), 0, 500),
        "pl4_w": _safe_int(raw.get("pl4_w", 0), 0, 500),
        "brightness": _safe_int(raw.get("brightness", 0), 0, 100),
        "governor": governor,
        "epp": epp,
        "max_freq": _safe_int(raw.get("max_freq", 0), 0, 100),
        "cores": _safe_int(raw.get("cores", 0), 0, 1024),
    }


def save_settings(data):
    return save_json(SETTINGS_FILE, data)


# ---------- donanim uyumlulugu / ilk kurulum ----------
def hardware_report_path():
    return os.path.join(CONFIG_DIR, "hardware.json")


def load_hardware_report():
    data = load_json(hardware_report_path(), None)
    return data if isinstance(data, dict) else {}


def save_hardware_report(report):
    return save_json(hardware_report_path(), report)


def load_compat_models():
    for path in (os.path.join(APP_DIR, "etc", "openmonster-compat.json"),
                 "/usr/share/openmonster/compat.json"):
        data = load_json(path, None)
        if isinstance(data, dict) and isinstance(data.get("models"), list):
            return data["models"]
    return []


def _norm_dmi(value):
    return " ".join(str(value or "").upper().split())


def match_compat_model(report, models=None):
    if models is None:
        models = load_compat_models()
    dmi = report.get("dmi") if isinstance(report, dict) else {}
    if not isinstance(dmi, dict):
        return None
    sv = _norm_dmi(dmi.get("sys_vendor"))
    pn = _norm_dmi(dmi.get("product_name"))
    if not sv or not pn:
        return None
    prefix_match = None
    for model in models or []:
        if not isinstance(model, dict):
            continue
        mm = model.get("match") or {}
        if _norm_dmi(mm.get("sys_vendor")) != sv:
            continue
        if mm.get("product_name") and _norm_dmi(mm["product_name"]) == pn:
            return model
        if mm.get("product_prefix") and pn.startswith(_norm_dmi(mm["product_prefix"])):
            if prefix_match is None:
                prefix_match = model
    return prefix_match


def build_hardware_plan(report, model_entry=None, user=None):
    """Probe raporu + model kaydi + kullanici onayindan yetenek plani uret."""
    report = report if isinstance(report, dict) else {}
    user = user if isinstance(user, dict) else {}
    backends = report.get("backends") or {}
    features = report.get("features") or {}
    uw = backends.get("uniwill") or {}
    clv = backends.get("clevo") or {}
    uw_ok = bool(uw.get("available"))
    clevo_ok = bool(clv.get("available"))
    detected_backend = ("uniwill" if uw_ok else
                        ("clevo" if clevo_ok else "unknown"))
    verified = bool(model_entry and model_entry.get("verified"))
    model_backend = (model_entry or {}).get("backend") or "unknown"
    avoid_tux = bool((model_entry or {}).get("avoid_tuxedo_keyboard"))
    choice = str(user.get("ec_family") or "auto")
    safe_req = bool(user.get("safe_mode", False))
    confirm_ec = bool(user.get("confirm_ec", False))

    if choice in ("auto", ""):
        if detected_backend != "unknown":
            desired = detected_backend
        elif model_backend in ("uniwill", "clevo"):
            desired = model_backend
        else:
            desired = "generic"
    elif choice in ("uniwill", "clevo"):
        desired = choice
    else:
        desired = "generic"
    avail = {"uniwill": uw_ok, "clevo": clevo_ok}
    desired_avail = bool(avail.get(desired, False))

    fan_f = features.get("fan") or {}
    fan_support = fan_f.get("support", "no")
    charge_f = features.get("charge_limit") or {}
    charge_ok = charge_f.get("support") == "yes"
    charge_profile_ok = (features.get("charge_profile") or {}).get("support") == "yes"
    rgb_f = features.get("keyboard_rgb") or {}
    rgb_support = rgb_f.get("support", "no")
    mode_key_ok = (features.get("mode_key") or {}).get("support") == "yes"
    extras_raw = features.get("extras") or {}

    manual_needed = not (verified and model_backend in ("uniwill", "clevo")
                         and model_backend == desired and desired_avail)

    ec_allowed = False
    manual_override = False
    if not safe_req:
        if (verified and desired in ("uniwill", "clevo")
                and desired == model_backend and desired_avail):
            ec_allowed = True
        elif confirm_ec and desired in ("uniwill", "clevo"):
            ec_allowed = True
            manual_override = not (verified and desired == model_backend
                                   and desired_avail)

    allow_ec_writes = ec_allowed and not safe_req
    caps_fan = allow_ec_writes and (
        fan_support in ("yes", "partial") or manual_override)
    caps_charge_limit = allow_ec_writes and (charge_ok or manual_override)
    caps_charge_profile = (bool(charge_profile_ok) and not safe_req
                           and (ec_allowed or verified))
    caps_rgb = rgb_support == "yes"
    caps_mode_key = mode_key_ok and not avoid_tux
    caps_extras = {}
    for key in modelib.EXTRA_KEYS:
        caps_extras[key] = bool(allow_ec_writes and extras_raw.get(key))

    backend_kind = desired if allow_ec_writes else "generic"
    kmod_uniwill = bool(allow_ec_writes and backend_kind == "uniwill")
    kmod_tuxedo_io = bool(allow_ec_writes and backend_kind == "clevo")
    kmod_tuxkb = bool((caps_rgb or caps_mode_key) and not avoid_tux)

    warnings = []
    for note in (model_entry or {}).get("notes") or []:
        warnings.append(str(note))
    if not model_entry:
        warnings.append("Bu model uyumluluk veritabaninda yok; yetenekler canli taramaya gore belirlendi.")
    elif not verified:
        warnings.append("Bu model dogrulanmis olarak isaretli degil; EC ozellikleri icin onay gerekir.")
    if safe_req:
        warnings.append("Guvenli mod secildi: yalnizca genel ozellikler etkin.")
    elif not allow_ec_writes:
        warnings.append("EC yazimlari kapali; yalnizca genel ozellikler etkin.")
    if backend_kind == "clevo":
        warnings.append("Clevo backend (deneysel): fan /dev/tuxedo_io, batarya standart charge_control_end_threshold, RGB sysfs.")
    if backend_kind == "uniwill":
        if not uw_ok:
            warnings.append("Uniwill EC arayuzu algilanmadi; yazimlar basarisiz olabilir.")
    if manual_override and allow_ec_writes:
        warnings.append("Manuel EC onayi verildi (deneysel); risk kullanicida.")
    if avoid_tux:
        warnings.append("Bu modelde tuxedo_keyboard yuklenmedi (bilinen mod tusu/EC cakismasi).")
    if rgb_support == "partial":
        warnings.append("Klavye RGB kismen algilandi: " + str(rgb_f.get("reason") or "sinirli destek") + ".")
    wanted_deps = {"v4l2-ctl"}
    if desired == "uniwill":
        wanted_deps.update(("acpi_call", "uniwill-laptop", "tuxedo_keyboard"))
    elif desired == "clevo":
        wanted_deps.update(("tuxedo_io", "tuxedo_keyboard"))
    missing = [str(d.get("name")) for d in (report.get("dependencies") or [])
               if isinstance(d, dict) and not d.get("present")
               and str(d.get("name")) in wanted_deps]
    if missing:
        warnings.append("Eksik bagimliliklar: " + ", ".join(missing))

    if allow_ec_writes and verified and not manual_override:
        mode = "full"
    elif allow_ec_writes:
        mode = "experimental"
    else:
        mode = "safe"

    chassis = str(user.get("chassis") or (model_entry or {}).get("chassis") or "").strip()
    return {
        "schema": 1,
        "mode": mode,
        "backend": backend_kind,
        "detected_backend": detected_backend,
        "model_id": (model_entry or {}).get("id"),
        "product_name": (report.get("dmi") or {}).get("product_name", ""),
        "chassis": chassis,
        "verified": verified,
        "manual_needed": manual_needed,
        "manual_override": bool(manual_override),
        "safe_mode": mode == "safe",
        "kmod_uniwill": kmod_uniwill,
        "kmod_tuxedo_keyboard": kmod_tuxkb,
        "kmod_tuxedo_io": kmod_tuxedo_io,
        "caps": {
            "fan_curve": caps_fan,
            "fan_manual": caps_fan,
            "fan_auto": caps_fan,
            "charge_limit": caps_charge_limit,
            "charge_profile": caps_charge_profile,
            "rgb": caps_rgb,
            "mode_key": caps_mode_key,
            "extras": caps_extras,
        },
        "warnings": warnings,
        "user": {
            "chassis": chassis,
            "ec_family": choice,
            "confirm_ec": confirm_ec,
            "safe_mode": safe_req,
        },
        "dependencies": report.get("dependencies") or [],
    }


def hardware_conf_text(plan):
    caps = plan.get("caps") or {}
    extras = caps.get("extras") or {}
    lines = [
        "# OpenMonster donanim yetenek profili (ilk kurulum taramasi)",
        f"backend={plan.get('backend', 'generic')}",
        f"safe_mode={1 if plan.get('safe_mode') else 0}",
        f"manual_override={1 if plan.get('manual_override') else 0}",
        f"kmod_uniwill={1 if plan.get('kmod_uniwill') else 0}",
        f"kmod_tuxedo_keyboard={1 if plan.get('kmod_tuxedo_keyboard') else 0}",
        f"kmod_tuxedo_io={1 if plan.get('kmod_tuxedo_io') else 0}",
        f"cap_fan_curve={1 if caps.get('fan_curve') else 0}",
        f"cap_fan_manual={1 if caps.get('fan_manual') else 0}",
        f"cap_fan_auto={1 if caps.get('fan_auto') else 0}",
        f"cap_charge_limit={1 if caps.get('charge_limit') else 0}",
        f"cap_charge_profile={1 if caps.get('charge_profile') else 0}",
        f"cap_rgb={1 if caps.get('rgb') else 0}",
        f"cap_mode_key={1 if caps.get('mode_key') else 0}",
        "cap_extras=" + ",".join(k for k in modelib.EXTRA_KEYS if extras.get(k)),
    ]
    return "\n".join(lines) + "\n"


# ---------- klavye RGB (dogrudan sysfs; udev ile video grubu yazabilir) ----------
def kbd_led_dirs():
    out = []
    for d in KBD_LED_DIRS:
        if os.path.exists(os.path.join(d, "brightness")):
            out.append(d)
    try:
        for name in sorted(os.listdir("/sys/class/leds")):
            if not name.startswith("rgb:kbd_backlight"):
                continue
            d = os.path.join("/sys/class/leds", name)
            if d not in out and os.path.exists(os.path.join(d, "brightness")):
                out.append(d)
    except OSError:
        pass
    return out


def kbd_led_dir():
    dirs = kbd_led_dirs()
    return dirs[0] if dirs else None


def load_kbd_settings(settings):
    raw = settings.get("kbd") if isinstance(settings, dict) else None
    if not isinstance(raw, dict):
        raw = {}
    color = raw.get("color")
    if not isinstance(color, (list, tuple)) or len(color) != 3:
        color = [255, 255, 255]
    color = [_safe_int(x, 0, 255) for x in color]
    return {
        "brightness": _safe_int(raw.get("brightness", 100), 0, 100, 100),
        "color": color,
    }


ANIM_MODES = ("rainbow", "breathe", "heartbeat", "fire", "fade", "strobe")
ANIM_LABELS = ("Gökkuşağı", "Nefes", "Kalp atışı", "Ateş", "Renk geçişi", "Çakar")
GAME_PROCESS_NAMES = ("gamescope", "wine64", "wine", "wine-preloader",
                      "wine64-preloader", "proton")


def game_running_py():
    try:
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                with open(f"/proc/{entry}/comm", encoding="utf-8",
                          errors="ignore") as fh:
                    comm = fh.read().strip()
            except OSError:
                continue
            for name in GAME_PROCESS_NAMES:
                if comm == name or (len(name) > 15 and comm.startswith(name[:15])):
                    return True
    except OSError:
        pass
    return False


def awake_state_path():
    rt = os.environ.get("XDG_RUNTIME_DIR")
    if rt:
        return os.path.join(rt, "openmonster-awake.state")
    return os.path.join(tempfile.gettempdir(),
                        f"openmonster-awake-{os.getuid()}.state")


def _awake_pid_alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            cmd = fh.read().replace(b"\0", b" ").decode("utf-8", "ignore")
    except OSError:
        return False
    return "systemd-inhibit" in cmd and "OpenMonster" in cmd


def awake_status_py():
    path = awake_state_path()
    data = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if "=" in line:
                    k, v = line.strip().split("=", 1)
                    data[k] = v
    except OSError:
        return {"active": False}
    try:
        pid = int(data.get("pid", 0))
        end = int(data.get("end", 0))
        minutes = int(data.get("minutes", 0))
    except ValueError:
        return {"active": False}
    now = int(time.time())
    if pid <= 0 or end <= now or not _awake_pid_alive(pid):
        try:
            os.unlink(path)
        except OSError:
            pass
        return {"active": False}
    return {"active": True, "pid": pid, "end": end,
            "minutes": minutes, "remaining": max(0, end - now)}


def kbd_conf_read_file():
    """Tek dogruluk kaynagi /etc/openmonster/kbd.conf dosyasini oku."""
    out = {"brightness": None, "color": None}
    vals = {}
    try:
        with open(KBD_CONFIG_FILE, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                if key in ("kbd_brightness", "kbd_color_r", "kbd_color_g",
                           "kbd_color_b"):
                    try:
                        vals[key] = int(val.strip())
                    except ValueError:
                        pass
    except OSError:
        return out
    if "kbd_brightness" in vals and 0 <= vals["kbd_brightness"] <= 100:
        out["brightness"] = vals["kbd_brightness"]
    if all(k in vals for k in ("kbd_color_r", "kbd_color_g", "kbd_color_b")):
        col = [vals["kbd_color_r"], vals["kbd_color_g"], vals["kbd_color_b"]]
        if all(0 <= c <= 255 for c in col):
            out["color"] = col
    return out


def _kbd_write_one(d, color, pct, turn_on_if_off):
    try:
        if color is not None:
            r, g, b = (max(0, min(255, int(x))) for x in color)
            mx = (255, 255, 255)
            raw = rread(os.path.join(d, "multi_max_intensity"))
            if raw:
                try:
                    vals = [int(x) for x in raw.split()]
                    if len(vals) == 3 and all(v > 0 for v in vals):
                        mx = tuple(vals)
                except ValueError:
                    pass
            sr, sg, sb = r * mx[0] // 255, g * mx[1] // 255, b * mx[2] // 255
            if r > 0 and sr == 0:
                sr = 1
            if g > 0 and sg == 0:
                sg = 1
            if b > 0 and sb == 0:
                sb = 1
            with open(os.path.join(d, "multi_intensity"), "w", encoding="ascii") as f:
                f.write(f"{sr} {sg} {sb}")
        maxb = _safe_int(rread(os.path.join(d, "max_brightness")) or 4, 1, 4096, 4)
        if pct is not None:
            pct = max(0, min(100, int(pct)))
            bri = maxb * pct // 100
            if pct > 0 and bri < 1:
                bri = 1
            with open(os.path.join(d, "brightness"), "w", encoding="ascii") as f:
                f.write(str(bri))
        elif color is not None and turn_on_if_off:
            cur = _safe_int(rread(os.path.join(d, "brightness")) or 0, 0, 4096, 0)
            if cur == 0:
                with open(os.path.join(d, "brightness"), "w", encoding="ascii") as f:
                    f.write(str(maxb))
        return True
    except OSError:
        return False


def kbd_apply_direct(color=None, pct=None, turn_on_if_off=True):
    """Tum klavye LED arayuzlerine yaz (rgb + uniwill). Ilk arayuz sonucu doner."""
    dirs = kbd_led_dirs()
    if not dirs:
        return False
    results = [_kbd_write_one(d, color, pct, turn_on_if_off) for d in dirs]
    return results[0]


def parse_version(value):
    """'v1.2.3' / '1.2.3-beta' -> (1, 2, 3); geçersizse ()."""
    m = re.match(r"^[vV]?(\d+)\.(\d+)\.(\d+)", str(value or "").strip())
    if not m:
        return ()
    return tuple(int(x) for x in m.groups())


def distro_family():
    """Paket yöneticisine göre debian / rpm / arch / portable döndürür."""
    ids = ""
    try:
        with open("/etc/os-release", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith(("ID=", "ID_LIKE=")):
                    ids += " " + line.split("=", 1)[1].strip().strip('"').lower()
    except OSError:
        pass
    if any(x in ids for x in ("arch", "manjaro", "cachyos", "endeavouros")) \
            and shutil.which("pacman"):
        return "arch"
    if any(x in ids for x in ("debian", "ubuntu", "linuxmint", "pop",
                              "elementary", "zorin")) and shutil.which("apt-get"):
        return "debian"
    if any(x in ids for x in ("fedora", "rhel", "centos", "rocky", "almalinux",
                              "opensuse", "suse")) and (
            shutil.which("dnf") or shutil.which("zypper")):
        return "rpm"
    for family, cmd in (("arch", "pacman"), ("debian", "apt-get"),
                        ("rpm", "dnf")):
        if shutil.which(cmd):
            return family
    return "portable"


def update_asset_kind(name):
    low = (name or "").lower()
    if low.endswith(".deb"):
        return "deb"
    if low.endswith(".rpm"):
        return "rpm"
    if low.endswith(".pkg.tar.zst"):
        return "arch"
    if low.endswith(".tar.gz") and "portable" in low:
        return "portable"
    return ""


def autostart_enabled():
    return os.path.exists(AUTOSTART_FILE)


def set_autostart(enabled):
    if not enabled:
        try:
            os.unlink(AUTOSTART_FILE)
        except OSError:
            pass
        return True
    os.makedirs(os.path.dirname(AUTOSTART_FILE), exist_ok=True)
    exe = shutil.which("openmonster")
    if exe:
        cmd = f"{exe} --tray"
    else:
        cmd = f"{sys.executable} {os.path.abspath(__file__)} --tray"
    desktop = f"""[Desktop Entry]
Type=Application
Name={APP_NAME}
Comment=Arka planda baslar, fan / RGB / temizlik menusu sistem tepsisinde
Exec={cmd}
Icon={APP_ID}
Terminal=false
X-GNOME-Autostart-enabled=true
"""
    try:
        with open(AUTOSTART_FILE, "w", encoding="utf-8") as f:
            f.write(desktop)
        return True
    except OSError:
        return False


class CurveEditor(QWidget):
    """Sürüklenebilir sıcaklık→fan eğrisi. 20-100 °C aralığında çalışır."""

    def __init__(self, points=None, parent=None):
        super().__init__(parent)
        self._pts = normalize_curve(points)
        self._drag = -1
        self.setMinimumHeight(190)
        self.setMouseTracking(True)
        self.setToolTip("Noktaları sürükleyerek eğriyi değiştirin. "
                        "70 °C üstünde en az %40 fan güvenlik tabanı uygulanır.")

    def points(self):
        return [list(p) for p in self._pts]

    def _plot(self):
        return QRectF(38, 14, max(40.0, self.width() - 52.0),
                      max(60.0, self.height() - 42.0))

    def _to_px(self, t, p):
        r = self._plot()
        x = r.left() + (t - 20) / 80.0 * r.width()
        y = r.bottom() - p / 100.0 * r.height()
        return x, y

    def _from_px(self, x, y, idx):
        r = self._plot()
        t = 20 + (x - r.left()) / max(1.0, r.width()) * 80.0
        p = (r.bottom() - y) / max(1.0, r.height()) * 100.0
        lo = self._pts[idx - 1][0] + 1 if idx > 0 else 20
        hi = self._pts[idx + 1][0] - 1 if idx + 1 < len(self._pts) else 100
        return [max(lo, min(hi, int(round(t)))), max(0, min(100, int(round(p))))]

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self.isEnabled():
            p.setOpacity(0.42)
        r = self._plot()
        p.fillRect(self.rect(), QColor(C_CARD))
        p.setPen(QPen(QColor(C_BORDER), 1))
        for v in (20, 40, 60, 80, 100):
            x, _ = self._to_px(v, 0)
            p.drawLine(int(x), int(r.top()), int(x), int(r.bottom()))
        for v in (0, 25, 50, 75, 100):
            _, y = self._to_px(20, v)
            p.drawLine(int(r.left()), int(y), int(r.right()), int(y))
        p.setPen(QColor(C_MUTED))
        f = p.font()
        f.setPointSizeF(8.0)
        p.setFont(f)
        for v in (20, 40, 60, 80, 100):
            x, _ = self._to_px(v, 0)
            p.drawText(QRectF(x - 14, r.bottom() + 4, 28, 16),
                       int(Qt.AlignmentFlag.AlignCenter), str(v))
        for v in (0, 50, 100):
            _, y = self._to_px(20, v)
            p.drawText(QRectF(2, y - 7, 32, 14),
                       int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                       str(v))

        p.setPen(QPen(QColor(C_ACCENT), 2.4))
        for i in range(1, len(self._pts)):
            x0, y0 = self._to_px(*self._pts[i - 1])
            x1, y1 = self._to_px(*self._pts[i])
            p.drawLine(int(x0), int(y0), int(x1), int(y1))
        for i, (t, v) in enumerate(self._pts):
            x, y = self._to_px(t, v)
            col = QColor(C_OK) if i != self._drag else QColor(C_WARN)
            p.setBrush(col)
            p.setPen(QPen(QColor(C_BG), 2))
            p.drawEllipse(QRectF(x - 5, y - 5, 10, 10))

    def _hit(self, pos):
        best, dist = -1, 18.0
        for i, (t, v) in enumerate(self._pts):
            x, y = self._to_px(t, v)
            d = math.hypot(pos.x() - x, pos.y() - y)
            if d < dist:
                best, dist = i, d
        return best

    def mousePressEvent(self, ev):
        self._drag = self._hit(ev.position())
        if self._drag >= 0:
            self.update()

    def mouseMoveEvent(self, ev):
        if self._drag < 0:
            return
        self._pts[self._drag] = self._from_px(
            ev.position().x(), ev.position().y(), self._drag)
        self.update()

    def mouseReleaseEvent(self, _ev):
        self._drag = -1
        self.update()


class ProfileDialog(QDialog):
    """Profil 2.0: fan eğrisi, güç, ekran ve AC/pil otomasyonu."""

    def __init__(self, parent=None, profile=None):
        super().__init__(parent)
        prof = profile or {}
        self.setWindowTitle("Profil")
        self.setModal(True)
        self.setMinimumSize(540, 640)

        outer = QVBoxLayout(self)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)

        # --- genel ---
        general = QWidget()
        gf = QFormLayout(general)
        gf.setContentsMargins(16, 16, 16, 16)
        self.name = QLineEdit(prof.get("name", ""))
        self.name.setPlaceholderText("örn. Gece modu")
        gf.addRow("Profil adı", self.name)

        bindbox = QWidget()
        bl = QHBoxLayout(bindbox)
        bl.setContentsMargins(0, 0, 0, 0)
        self.bind_ac = QCheckBox("AC takılıyken")
        self.bind_bat = QCheckBox("Pilde")
        self.bind_game = QCheckBox("Oyun çalışırken")
        self.bind_ac.setChecked("ac" in (prof.get("bind") or []))
        self.bind_bat.setChecked("bat" in (prof.get("bind") or []))
        self.bind_game.setChecked("game" in (prof.get("bind") or []))
        self.bind_game.setToolTip(
            "Wine/Proton/gamescope gibi bir oyun süreci algılandığında uygulanır.")
        bl.addWidget(self.bind_ac)
        bl.addWidget(self.bind_bat)
        bl.addWidget(self.bind_game)
        bl.addStretch()
        gf.addRow("Otomatik uygula", bindbox)

        self.power = QSpinBox()
        self.power.setRange(0, 100)
        self.power.setSuffix(" %")
        self.power.setSpecialValueText("Değiştirme")
        self.power.setValue(int(prof.get("power", 60)))
        gf.addRow("Güç limiti", self.power)

        self.pl4 = QSpinBox()
        self.pl4.setRange(0, 100)
        self.pl4.setSuffix(" %")
        self.pl4.setSpecialValueText("Değiştirme")
        self.pl4.setValue(int(prof.get("pl4", 0)))
        gf.addRow("PL4 (tepe) limiti", self.pl4)

        self.brightness = QSpinBox()
        self.brightness.setRange(0, 100)
        self.brightness.setSuffix(" %")
        self.brightness.setSpecialValueText("Değiştirme")
        self.brightness.setValue(int(prof.get("brightness", 0)))
        gf.addRow("Ekran parlaklığı", self.brightness)

        self.governor = QComboBox()
        for label, val in (("Değiştirme", ""), ("performance", "performance"),
                           ("powersave", "powersave")):
            self.governor.addItem(label, val)
        self.governor.setCurrentIndex(max(0, self.governor.findData(prof.get("governor", ""))))
        gf.addRow("CPU governor", self.governor)

        self.epp = QComboBox()
        for label, val in (("Değiştirme", ""), ("default", "default"),
                           ("performance", "performance"),
                           ("balance_performance", "balance_performance"),
                           ("balance_power", "balance_power"), ("power", "power")):
            self.epp.addItem(label, val)
        self.epp.setCurrentIndex(max(0, self.epp.findData(prof.get("epp", ""))))
        gf.addRow("EPP", self.epp)

        self.max_freq = QSpinBox()
        self.max_freq.setRange(0, 100)
        self.max_freq.setSuffix(" %")
        self.max_freq.setSpecialValueText("Değiştirme")
        self.max_freq.setValue(int(prof.get("max_freq", 0)))
        gf.addRow("Maks. frekans", self.max_freq)

        self.cores = QSpinBox()
        self.cores.setRange(0, cpu_total_count())
        self.cores.setSpecialValueText("Değiştirme")
        self.cores.setValue(int(prof.get("cores", 0)))
        gf.addRow("Çekirdek sayısı", self.cores)

        note = QLabel("AC/pil/oyun için işaretlenen profiller otomatik uygulanır. "
                      "Oyun profili, oyun süreci algılandığında AC/pil profilinin "
                      "önüne geçer. Aynı kaynak için ilk eşleşen profil kazanır.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        gf.addRow(note)
        self.tabs.addTab(general, "Genel")

        # --- fan ---
        fanpage = QWidget()
        ff = QVBoxLayout(fanpage)
        ff.setContentsMargins(16, 16, 16, 16)
        form = QFormLayout()
        self.fan_mode = QComboBox()
        self.fan_mode.addItem("Manuel sabit hız", "manual")
        self.fan_mode.addItem("Sıcaklık eğrisi", "curve")
        self.fan_mode.addItem("Otomatik (EC)", "auto")
        self.fan_mode.setCurrentIndex(max(0, self.fan_mode.findData(
            prof.get("fan_mode", "manual"))))
        form.addRow("Fan modu", self.fan_mode)
        self.fan = QSpinBox()
        self.fan.setRange(0, 100)
        self.fan.setSuffix(" %")
        self.fan.setValue(int(prof.get("fan", 55)))
        form.addRow("Sabit fan hızı", self.fan)
        ff.addLayout(form)
        self.curve = CurveEditor(prof.get("curve") or DEFAULT_CURVE)
        ff.addWidget(self.curve, 1)
        ff.addWidget(self._hint("Eğri, en sıcak CPU/GPU sensörüne göre uygulanır. "
                                "70 °C üstünde %40 altına inilmez."))
        self.fan_mode.currentIndexChanged.connect(self._sync_fan_mode)
        self.tabs.addTab(fanpage, "Fan eğrisi")
        self._sync_fan_mode()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.name.setFocus()

    def _hint(self, text):
        l = QLabel(text)
        l.setObjectName("muted")
        l.setWordWrap(True)
        return l

    def _sync_fan_mode(self):
        curve = self.fan_mode.currentData() == "curve"
        self.fan.setEnabled(not curve)
        self.curve.setEnabled(curve)

    def _accept(self):
        if not self.name.text().strip():
            show_message(self, "Profil", "Profil adı boş olamaz.",
                         QMessageBox.Icon.Warning)
            return
        if self.fan_mode.currentData() == "curve":
            pts = self.curve.points()
            if len(pts) < 2:
                show_message(self, "Profil", "Fan eğrisi en az 2 nokta içermeli.",
                             QMessageBox.Icon.Warning)
                return
        self.accept()

    def values(self):
        bind = []
        if self.bind_ac.isChecked():
            bind.append("ac")
        if self.bind_bat.isChecked():
            bind.append("bat")
        if self.bind_game.isChecked():
            bind.append("game")
        return {
            "name": self.name.text().strip(),
            "fan_mode": self.fan_mode.currentData() or "manual",
            "fan": self.fan.value(),
            "curve": self.curve.points(),
            "power": self.power.value(),
            "pl4": self.pl4.value(),
            "brightness": self.brightness.value(),
            "governor": self.governor.currentData() or "",
            "epp": self.epp.currentData() or "",
            "max_freq": self.max_freq.value(),
            "cores": self.cores.value(),
            "bind": bind,
            "builtin": False,
        }


class ModeEditorDialog(QDialog):
    """Mod v2 editörü: tüm işlev grupları ve otomatik kurallar."""

    ICON_ITEMS = (
        ("eco", "Güç Tasarrufu (yaprak)"),
        ("office", "Ofis (bina)"),
        ("balance", "Dengeli (terazi)"),
        ("performance", "Performans (yıldırım)"),
        ("game", "Oyun (kol)"),
        ("turbo", "Turbo (roket)"),
        ("code", "Yazılımcı (kod)"),
        ("media", "Eğlence (medya)"),
        ("auto", "Otomatik (döngü)"),
        ("custom", "Özel"),
    )
    EXTRA_ROWS = (
        ("fn_lock", "Fn tuş davranışı kilidi",
         "Fn tuşu ile fonksiyon tuşları arasında geçiş kilidi (Fn+Esc)."),
        ("super_key", "Süper / Windows tuşu",
         "Süper (Windows) tuşunu açar veya kapatır."),
        ("touchpad_toggle", "Fn touchpad kısayolu",
         "Dokunmatiği kapatmaz; Uniwill sürücüsünün Fn ile touchpad "
         "değiştirme işlevini açar/kapatır."),
        ("usb_powershare", "USB güç paylaşımı",
         "Bilgisayar kapalıyken USB bağlantılarına güç vermeyi açar/kapatır."),
        ("ac_auto_boot", "AC ile otomatik açılış",
         "Adaptör takıldığında bilgisayarın otomatik açılmasını açar/kapatır."),
    )

    def __init__(self, parent=None, mode=None, store=None, caps=None,
                 rules_only=False, start_tab=None, preview_callback=None):
        super().__init__(parent)
        self.preview_callback = preview_callback
        self.store = copy.deepcopy(store) if isinstance(store, dict) else {}
        self.caps = modelib.normalize_caps(caps)
        self.original = copy.deepcopy(mode) if isinstance(mode, dict) else {}
        self.mode_id = str(self.original.get("id") or "")
        self.rules_only = bool(rules_only)
        self.used_ids = {m.get("id") for m in self.store.get("modes", [])
                         if isinstance(m, dict)}
        if self.mode_id:
            self.used_ids.discard(self.mode_id)
        self.setWindowTitle(
            "Otomatik mod kuralları" if self.rules_only
            else ("Modu düzenle" if self.mode_id else "Yeni mod"))
        self.setModal(True)
        self.setMinimumSize(560, 460)
        try:
            scr = QApplication.primaryScreen().availableGeometry()
            self.resize(min(740, max(600, int(scr.width() * 0.68))),
                        min(640, max(440, int(scr.height() * 0.58))))
        except Exception:
            self.resize(700, 660)
        self._preview_timer = None
        self._preview_end = 0.0

        outer = QVBoxLayout(self)
        self.error_lbl = QLabel("")
        self.error_lbl.setProperty("error", "true")
        self.error_lbl.setWordWrap(True)
        self.error_lbl.hide()
        outer.addWidget(self.error_lbl)
        self.summary_lbl = None
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        if not self.rules_only:
            self.summary_lbl = QLabel("")
            self.summary_lbl.setObjectName("muted")
            self.summary_lbl.setWordWrap(True)
            outer.insertWidget(1, self.summary_lbl)
            gen = self._build_general_tab()
            self.tabs.addTab(gen, "Genel")
            fan = self._build_fan_tab()
            power = self._build_power_tab()
            cpu = self._build_cpu_tab()
            self.tabs.addTab(self._combined_page([fan, power, cpu]),
                             "Performans")
            disp = self._build_display_tab()
            kbd = self._build_keyboard_tab()
            self.tabs.addTab(self._combined_page([disp, kbd]), "Görüntü")
            bat = self._build_battery_tab()
            ext = self._build_extras_tab()
            self.tabs.addTab(self._combined_page([bat, ext]), "Sistem")
            for chk in (self.grp_fan, self.grp_power, self.grp_cpu,
                        self.grp_display, self.grp_keyboard,
                        self.grp_battery, self.grp_extras):
                chk.toggled.connect(self._update_inclusion_summary)
            self._update_inclusion_summary()
        self.tabs.addTab(self._build_auto_tab(), "Otomatik kurallar")
        if self.rules_only:
            self.tabs.tabBar().hide()
            self.tabs.setDocumentMode(True)
        if start_tab is not None and 0 <= int(start_tab) < self.tabs.count():
            self.tabs.setCurrentIndex(int(start_tab))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Kaydet")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("İptal")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        brow = QHBoxLayout()
        if not self.rules_only and self.preview_callback is not None:
            self.preview_btn = QPushButton("Test et (60 sn)")
            self.preview_btn.setObjectName("secondary")
            self.preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.preview_btn.setToolTip(
                "Kaydetmeden önce bu modun ayarlarını 60 saniye dene; "
                "süre dolunca veya iptalde kayıtlı moda dönülür.")
            self.preview_btn.clicked.connect(self._test_preview)
            brow.addWidget(self.preview_btn)
        brow.addStretch()
        brow.addWidget(buttons)
        outer.addLayout(brow)
        if hasattr(self, "name"):
            self.name.setFocus()

    # ---- ortak yardımcılar ----
    def _combined_page(self, pages):
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(4, 4, 4, 4)
        il.setSpacing(10)
        for page in pages:
            il.addWidget(page)
        il.addStretch()
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setWidget(inner)
        return sa

    def _update_inclusion_summary(self, *_args):
        if self.summary_lbl is None or self.rules_only:
            return
        items = []
        for chk, label in (
            (self.grp_fan, "Fan"), (self.grp_power, "Güç"),
            (self.grp_cpu, "CPU"), (self.grp_display, "Ekran"),
            (self.grp_keyboard, "Klavye"), (self.grp_battery, "Batarya"),
            (self.grp_extras, "Ekstralar"),
        ):
            if chk.isChecked():
                items.append(label)
        self.summary_lbl.setText(
            "Bu modun içeriği: " + (", ".join(items) if items else
                                    "henüz ayar grubu seçilmedi"))

    def _tab_for_group(self, group):
        return {
            "general": 0, "fan": 1, "power": 1, "cpu": 1,
            "display": 2, "keyboard": 2, "battery": 3, "extras": 3,
            "auto": 4,
        }.get(group, 0)

    def _show_error(self, text, group=None, widget=None):
        self.error_lbl.setText(text)
        self.error_lbl.show()
        if group is not None:
            self.tabs.setCurrentIndex(self._tab_for_group(group))
        if widget is not None:
            widget.setFocus()
        return False

    def _group_tab(self, title, checked):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        chk = QCheckBox(title)
        chk.setChecked(bool(checked))
        lay.addWidget(chk)
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 4, 0, 0)
        bl.setSpacing(8)
        lay.addWidget(box, 1)
        box.setEnabled(chk.isChecked())
        chk.toggled.connect(box.setEnabled)
        return page, chk, box, bl

    def _hint(self, text):
        l = QLabel(text)
        l.setObjectName("muted")
        l.setWordWrap(True)
        return l

    def _pick_color(self, current, title):
        c = QColorDialog.getColor(QColor(current), self, title)
        if c.isValid():
            return c.name()
        return None

    def _update_color_btn(self, btn, color, text=None):
        btn.setIcon(mode_color_icon(color, self.icon_combo.currentData() if hasattr(self, "icon_combo") else "custom", 18))
        btn.setText(text or color)

    # ---- sekmeler ----
    def _build_general_tab(self):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(16, 14, 16, 14)
        self.name = QLineEdit(self.original.get("name", ""))
        self.name.setPlaceholderText("örn. Gece modu, Ofis, Yazılımcı")
        self.name.setMaxLength(32)
        form.addRow("Mod adı", self.name)
        self.desc = QLineEdit(self.original.get("description", ""))
        self.desc.setPlaceholderText("Kısa açıklama (kart ipucunda görünür)")
        self.desc.setMaxLength(160)
        form.addRow("Açıklama", self.desc)
        self.icon_combo = QComboBox()
        for val, label in self.ICON_ITEMS:
            self.icon_combo.addItem(label, val)
        idx = self.icon_combo.findData(self.original.get("icon", "custom"))
        self.icon_combo.setCurrentIndex(max(0, idx))
        form.addRow("Simge", self.icon_combo)
        self._color = str(self.original.get("color") or "#4f8cff")
        if not re.match(r"^#[0-9a-fA-F]{6}$", self._color):
            self._color = "#4f8cff"
        self.color_btn = QPushButton()
        self.color_btn.setObjectName("segS")
        self.color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_color_btn(self.color_btn, self._color)
        self.color_btn.clicked.connect(self._pick_color_clicked)
        self.icon_combo.currentIndexChanged.connect(
            lambda _i: self._update_color_btn(self.color_btn, self._color))
        form.addRow("Renk", self.color_btn)
        tags = self.original.get("tags") if isinstance(self.original.get("tags"), list) else []
        self.tags_edit = QLineEdit(", ".join(tags))
        self.tags_edit.setPlaceholderText("virgülle en fazla 4 etiket")
        form.addRow("Etiketler", self.tags_edit)
        return page

    def _pick_color_clicked(self):
        new = self._pick_color(self._color, "Mod rengi seç")
        if new:
            self._color = new
            self._update_color_btn(self.color_btn, new)

    def _build_fan_tab(self):
        fan = self.original.get("fan") if isinstance(self.original.get("fan"), dict) else {}
        page, self.grp_fan, _box, bl = self._group_tab(
            "Fan ayarlarını bu moda dahil et", bool(fan))
        form = QFormLayout()
        self.fan_mode = QComboBox()
        self.fan_mode.addItem("EC otomatik (EC'nin kendi sıcaklık eğrisi)", "ec_auto")
        self.fan_mode.addItem("Sıcaklık eğrisi", "curve")
        self.fan_mode.addItem("Manuel sabit hız", "manual")
        idx = self.fan_mode.findData(fan.get("mode", "ec_auto"))
        self.fan_mode.setCurrentIndex(max(0, idx))
        form.addRow("Fan modu", self.fan_mode)
        self.fan_spin = QSpinBox()
        self.fan_spin.setRange(0, 100)
        self.fan_spin.setSuffix(" %")
        self.fan_spin.setValue(int(fan.get("pct", 55) or 0))
        form.addRow("Sabit fan hızı", self.fan_spin)
        bl.addLayout(form)
        self.fan_curve = CurveEditor(fan.get("curve") or DEFAULT_CURVE)
        bl.addWidget(self.fan_curve, 1)
        bl.addWidget(self._hint("Eğri, en sıcak CPU/GPU sensörüne göre uygulanır; "
                                "70 °C üstünde güvenlik için en az %40 fan zorunludur."))
        self.fan_mode.currentIndexChanged.connect(self._sync_fan_mode)
        self._sync_fan_mode()
        return page

    def _sync_fan_mode(self):
        md = self.fan_mode.currentData()
        self.fan_spin.setEnabled(md == "manual")
        self.fan_curve.setEnabled(md == "curve")

    def _build_power_tab(self):
        power = self.original.get("power") if isinstance(self.original.get("power"), dict) else None
        page, self.grp_power, _box, bl = self._group_tab(
            "Güç limitlerini (PL1/PL2/PL4) bu moda dahil et", power is not None)
        self.power_checks = {}
        self.power_spins = {}
        form = QFormLayout()
        max1 = self.caps["max_pl_w"]
        max4 = self.caps["max_pl4_w"]
        defaults = {"pl1_w": min(27, max1), "pl2_w": min(35, max1), "pl4_w": 215 if max4 >= 215 else max4}
        for key, label, hi, default_checked in (
            ("pl1_w", "PL1 (sürekli)", max1, True),
            ("pl2_w", "PL2 (kısa süreli)", max1, True),
            ("pl4_w", "PL4 (tepe)", max4, False),
        ):
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            chk = QCheckBox("Uygula")
            spin = QSpinBox()
            spin.setRange(5, hi)
            spin.setSuffix(" W")
            if power is not None and power.get(key) is not None:
                chk.setChecked(True)
                spin.setValue(int(max(5, min(hi, int(power[key])))))
            else:
                chk.setChecked(power is None and default_checked)
                spin.setValue(int(max(5, min(hi, defaults[key]))))
            chk.toggled.connect(spin.setEnabled)
            spin.setEnabled(chk.isChecked())
            rl.addWidget(chk)
            rl.addWidget(spin)
            rl.addStretch()
            form.addRow(label, row)
            self.power_checks[key] = chk
            self.power_spins[key] = spin
        bl.addLayout(form)
        bl.addWidget(self._hint(
            f"Kapalı bırakılan alanlara dokunulmaz. Bu makinede güvenli üst sınırlar: "
            f"PL1/PL2 {max1} W, PL4 {max4} W."))
        return page

    def _build_cpu_tab(self):
        cpu = self.original.get("cpu") if isinstance(self.original.get("cpu"), dict) else None
        page, self.grp_cpu, _box, bl = self._group_tab(
            "CPU performans ayarlarını bu moda dahil et", cpu is not None)
        cpu = cpu or {}
        form = QFormLayout()
        self.cpu_gov = QComboBox()
        self.cpu_gov.addItem("Değiştirme", None)
        for val in ("powersave", "performance"):
            self.cpu_gov.addItem(val, val)
        idx = self.cpu_gov.findData(cpu.get("governor"))
        self.cpu_gov.setCurrentIndex(max(0, idx))
        form.addRow("Governor", self.cpu_gov)
        self.cpu_epp = QComboBox()
        self.cpu_epp.addItem("Değiştirme", None)
        for val in ("default", "performance", "balance_performance",
                    "balance_power", "power"):
            self.cpu_epp.addItem(val, val)
        idx = self.cpu_epp.findData(cpu.get("epp"))
        self.cpu_epp.setCurrentIndex(max(0, idx))
        form.addRow("EPP", self.cpu_epp)
        maxf = cpu.get("max_freq_pct")
        self.cpu_max_chk = QCheckBox("Maksimum frekansı sınırla")
        self.cpu_max_chk.setChecked(maxf is not None)
        self.cpu_max_spin = QSpinBox()
        self.cpu_max_spin.setRange(20, 100)
        self.cpu_max_spin.setSuffix(" %")
        self.cpu_max_spin.setValue(int(maxf) if maxf is not None else 100)
        self.cpu_max_chk.toggled.connect(self.cpu_max_spin.setEnabled)
        self.cpu_max_spin.setEnabled(self.cpu_max_chk.isChecked())
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.cpu_max_chk)
        rl.addWidget(self.cpu_max_spin)
        rl.addStretch()
        form.addRow("Maks. frekans", row)
        cores = cpu.get("online_cpus")
        self.cpu_cores_chk = QCheckBox("Çevrimiçi CPU sayısını sınırla")
        self.cpu_cores_chk.setChecked(cores is not None)
        self.cpu_cores_spin = QSpinBox()
        self.cpu_cores_spin.setRange(1, self.caps["logical_cpus"])
        self.cpu_cores_spin.setValue(int(max(1, min(self.caps["logical_cpus"],
                                                    int(cores or self.caps["logical_cpus"])))))
        self.cpu_cores_chk.toggled.connect(self.cpu_cores_spin.setEnabled)
        self.cpu_cores_spin.setEnabled(self.cpu_cores_chk.isChecked())
        row2 = QWidget()
        rl2 = QHBoxLayout(row2)
        rl2.setContentsMargins(0, 0, 0, 0)
        rl2.addWidget(self.cpu_cores_chk)
        rl2.addWidget(self.cpu_cores_spin)
        rl2.addStretch()
        form.addRow("Çekirdek", row2)
        bl.addLayout(form)
        bl.addWidget(self._hint("Çekirdek sayısı mantıksal CPU sayısıdır "
                                f"(bu makinede {self.caps['logical_cpus']}); "
                                "dahili modlarda önerilmez."))
        return page

    def _build_display_tab(self):
        display = self.original.get("display") if isinstance(self.original.get("display"), dict) else None
        page, self.grp_display, _box, bl = self._group_tab(
            "Ekran parlaklığını bu moda dahil et", display is not None)
        form = QFormLayout()
        self.display_spin = QSpinBox()
        self.display_spin.setRange(1, 100)
        self.display_spin.setSuffix(" %")
        value = display.get("brightness_pct") if display else 100
        self.display_spin.setValue(int(value or 100))
        form.addRow("Parlaklık", self.display_spin)
        bl.addLayout(form)
        return page

    def _build_keyboard_tab(self):
        kb = self.original.get("keyboard") if isinstance(self.original.get("keyboard"), dict) else None
        page, self.grp_keyboard, _box, bl = self._group_tab(
            "Klavye ışığı ayarlarını bu moda dahil et", kb is not None)
        kb = kb or {}
        self.kbd_animation = kb.get("animation")
        self.kbd_color = list(kb.get("color") or [255, 255, 255])
        if len(self.kbd_color) != 3:
            self.kbd_color = [255, 255, 255]
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        self.kbd_color_chk = QCheckBox("Renk uygula")
        self.kbd_color_chk.setChecked(("color" in kb) if kb else True)
        self.kbd_color_btn = QPushButton()
        self.kbd_color_btn.setObjectName("segS")
        self.kbd_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_kbd_color_btn()
        self.kbd_color_btn.clicked.connect(self._pick_kbd_color)
        self.kbd_color_chk.toggled.connect(self.kbd_color_btn.setEnabled)
        self.kbd_color_btn.setEnabled(self.kbd_color_chk.isChecked())
        rl.addWidget(self.kbd_color_chk)
        rl.addWidget(self.kbd_color_btn)
        rl.addStretch()
        bl.addWidget(row)
        row2 = QWidget()
        rl2 = QHBoxLayout(row2)
        rl2.setContentsMargins(0, 0, 0, 0)
        self.kbd_brightness_chk = QCheckBox("Parlaklık uygula")
        self.kbd_brightness_chk.setChecked(
            ("brightness_pct" in kb) if kb else True)
        self.kbd_brightness_spin = QSpinBox()
        self.kbd_brightness_spin.setRange(0, 100)
        self.kbd_brightness_spin.setSuffix(" %")
        self.kbd_brightness_spin.setValue(int(kb.get("brightness_pct", 100)))
        self.kbd_brightness_chk.toggled.connect(self.kbd_brightness_spin.setEnabled)
        self.kbd_brightness_spin.setEnabled(self.kbd_brightness_chk.isChecked())
        rl2.addWidget(self.kbd_brightness_chk)
        rl2.addWidget(self.kbd_brightness_spin)
        rl2.addStretch()
        bl.addWidget(row2)
        bl.addWidget(self._hint(
            "Renk ve parlaklık iki klavye LED arayüzüne de (rgb + uniwill) "
            "senkron yazılır. Animasyonlar Klavye kartından yönetilir."))
        return page

    def _update_kbd_color_btn(self):
        r, g, b = self.kbd_color
        color = f"#{int(r):02x}{int(g):02x}{int(b):02x}"
        self.kbd_color_btn.setIcon(mode_color_icon(color, "custom", 16))
        self.kbd_color_btn.setText(color.upper())

    def _pick_kbd_color(self):
        c = QColorDialog.getColor(QColor(*self.kbd_color), self, "Klavye rengi seç")
        if c.isValid():
            self.kbd_color = [c.red(), c.green(), c.blue()]
            self._update_kbd_color_btn()

    def _build_battery_tab(self):
        bat = self.original.get("battery") if isinstance(self.original.get("battery"), dict) else None
        page, self.grp_battery, _box, bl = self._group_tab(
            "Pil şarj profilini bu moda dahil et", bool(bat and bat.get("charge_profile")))
        bat = bat or {}
        form = QFormLayout()
        self.charge_profile = QComboBox()
        self.charge_profile.addItem("Yüksek Kapasiteli (Hızlı Şarj)", "high_capacity")
        self.charge_profile.addItem("Dengeli Şarj", "balanced")
        self.charge_profile.addItem("Sabit Mod (Yavaş Şarj)", "stationary")
        idx = self.charge_profile.findData(bat.get("charge_profile", "balanced"))
        self.charge_profile.setCurrentIndex(max(0, idx))
        form.addRow("Şarj profili", self.charge_profile)
        bl.addLayout(form)
        bl.addWidget(self._hint(
            "Pil şarj profili tuxedo_keyboard sürücüsü üzerinden uygulanır. "
            "Batarya şarj limiti (%) Kontroller sayfasındaki Batarya kartında kalır."))
        return page

    def _build_extras_tab(self):
        ex = self.original.get("extras") if isinstance(self.original.get("extras"), dict) else None
        page, self.grp_extras, _box, bl = self._group_tab(
            "Sistem ekstralarını bu moda dahil et", ex is not None)
        ex = ex or {}
        form = QFormLayout()
        self.extra_combos = {}
        for key, label, tip in self.EXTRA_ROWS:
            combo = QComboBox()
            combo.addItem("Dokunma", None)
            combo.addItem("Açık", 1)
            combo.addItem("Kapalı", 0)
            idx = combo.findData(ex.get(key))
            combo.setCurrentIndex(max(0, idx))
            combo.setToolTip(tip)
            form.addRow(label, combo)
            self.extra_combos[key] = combo
        bl.addLayout(form)
        bl.addWidget(self._hint(
            "Dokunma seçilen ekstralara mod uygulanırken müdahale edilmez. "
            "Fn touchpad kısayolu ayarı dokunmatik yüzeyi değil, Uniwill "
            "sürücüsünün Fn touchpad değiştirme işlevini etkiler."))
        return page

    def _build_auto_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        lay.addWidget(self._hint(
            "Buradaki kurallar tüm modlar için ortaktır: “Otomatik” mod "
            "seçiliyken AC, pil ve oyun durumuna göre hangi modun uygulanacağını "
            "belirler. Oyun kuralı diğerlerinden önce gelir."))
        auto = self.store.get("auto") if isinstance(self.store.get("auto"), dict) else {}
        rules = {r.get("when"): r for r in (auto.get("rules") or [])
                 if isinstance(r, dict)}
        modes = [m for m in self.store.get("modes", []) if isinstance(m, dict)]
        self.auto_combos = {}
        form = QFormLayout()
        for when, label in (("game", "Oyun çalışırken"),
                            ("ac", "AC takılıyken"),
                            ("bat", "Pilde")):
            combo = QComboBox()
            combo.addItem("— (kullanma)", "")
            for m in modes:
                combo.addItem(m.get("name", m.get("id", "Mod")), m.get("id", ""))
            rule = rules.get(when) or {}
            idx = combo.findData(rule.get("mode", ""))
            combo.setCurrentIndex(max(0, idx))
            form.addRow(label, combo)
            self.auto_combos[when] = combo
        lay.addLayout(form)
        self.auto_on_battery = QCheckBox(
            "Oyun modunu pilde de uygula (varsayılan: yalnız AC)")
        self.auto_on_battery.setChecked(bool((rules.get("game") or {}).get("on_battery", False)))
        lay.addWidget(self.auto_on_battery)
        lay.addWidget(self._hint(
            "Oyun algılama gamescope/wine/proton süreçlerine bakar; kısa süreli "
            "açılışlarda modun zıplamaması için 10 saniyelik bekleme uygulanır."))
        lay.addStretch()
        return page

    # ---- doğrulama ve sonuç ----
    def _validate(self):
        self.error_lbl.hide()
        self.error_lbl.setText("")
        if self.rules_only:
            return True
        name = self.name.text().strip()
        if not name:
            return self._show_error("Mod adı boş olamaz.", "general", self.name)
        others = [m for m in self.store.get("modes", [])
                  if isinstance(m, dict) and m.get("id") != self.mode_id]
        if any(str(m.get("name", "")).casefold() == name.casefold()
               for m in others):
            return self._show_error(f"'{name}' adlı bir mod zaten var.",
                                    "general", self.name)
        groups = (self.grp_fan.isChecked(), self.grp_power.isChecked(),
                  self.grp_cpu.isChecked(), self.grp_display.isChecked(),
                  self.grp_keyboard.isChecked(), self.grp_battery.isChecked(),
                  self.grp_extras.isChecked())
        if not any(groups):
            return self._show_error(
                "Bu mod hiçbir ayarı değiştirmiyor. En az bir ayar grubu seçin.",
                "general", self.grp_fan)
        if self.grp_fan.isChecked() and self.fan_mode.currentData() == "curve":
            if len(self.fan_curve.points()) < 2:
                return self._show_error("Fan eğrisi en az 2 nokta içermeli.",
                                        "fan", self.fan_curve)
        if self.grp_power.isChecked():
            if not any(c.isChecked() for c in self.power_checks.values()):
                return self._show_error(
                    "Güç grubu açıkken en az bir limit seçin.", "power",
                    self.grp_power)
        if self.grp_keyboard.isChecked():
            if (not self.kbd_color_chk.isChecked()
                    and not self.kbd_brightness_chk.isChecked()):
                return self._show_error(
                    "Klavye grubu açıkken renk veya parlaklık seçin.",
                    "keyboard", self.kbd_color_chk)
        if self.grp_extras.isChecked():
            if all(c.currentData() is None for c in self.extra_combos.values()):
                return self._show_error(
                    "Ekstralar grubu açıkken en az bir ayar seçin.",
                    "extras", self.grp_extras)
        return True

    def _accept(self):
        if self._validate():
            self.accept()

    def _test_preview(self):
        if not self._validate():
            return
        if self.preview_callback is not None:
            self.preview_callback(self.mode_data())
            self._preview_end = time.monotonic() + 60
            if self._preview_timer is None:
                self._preview_timer = QTimer(self)
                self._preview_timer.timeout.connect(self._update_preview_btn)
            self._preview_timer.start(1000)
            self._update_preview_btn()

    def _update_preview_btn(self):
        if not hasattr(self, "preview_btn"):
            return
        rem = int(self._preview_end - time.monotonic())
        if rem <= 0:
            if self._preview_timer:
                self._preview_timer.stop()
            self.preview_btn.setText("Test et (60 sn)")
            return
        self.preview_btn.setText(
            f"Önizleme: {rem // 60}:{rem % 60:02d} kalan (yenile)")

    def auto_data(self):
        rules = []
        for when in ("game", "ac", "bat"):
            combo = getattr(self, "auto_combos", {}).get(when)
            if combo is None:
                continue
            mid = combo.currentData()
            if not mid:
                continue
            item = {"when": when, "mode": mid}
            if when == "game":
                item["on_battery"] = bool(self.auto_on_battery.isChecked())
            rules.append(item)
        return rules

    def mode_data(self):
        mode = copy.deepcopy(self.original) if self.original else {}
        mode["name"] = self.name.text().strip()
        mode["description"] = self.desc.text().strip()
        mode["icon"] = self.icon_combo.currentData() or "custom"
        mode["color"] = self._color
        tags = []
        for t in re.split(r"[,;]", self.tags_edit.text()):
            t = t.strip()
            if t and t not in tags:
                tags.append(t)
            if len(tags) >= 4:
                break
        mode["tags"] = tags
        mode.setdefault("builtin", self.mode_id.startswith("builtin:"))
        mode.setdefault("customized", bool(self.original.get("customized", False)))
        if self.grp_fan.isChecked():
            fm = self.fan_mode.currentData()
            if fm == "curve":
                mode["fan"] = {"mode": "curve", "curve": self.fan_curve.points()}
            elif fm == "manual":
                mode["fan"] = {"mode": "manual", "pct": self.fan_spin.value()}
            else:
                mode["fan"] = {"mode": "ec_auto"}
        else:
            mode["fan"] = None
        if self.grp_power.isChecked():
            p = {}
            for key, chk in self.power_checks.items():
                p[key] = self.power_spins[key].value() if chk.isChecked() else None
            mode["power"] = p if any(v is not None for v in p.values()) else None
        else:
            mode["power"] = None
        if self.grp_cpu.isChecked():
            cpu = {
                "governor": self.cpu_gov.currentData(),
                "epp": self.cpu_epp.currentData(),
                "max_freq_pct": (self.cpu_max_spin.value()
                                 if self.cpu_max_chk.isChecked() else None),
                "online_cpus": (self.cpu_cores_spin.value()
                                if self.cpu_cores_chk.isChecked() else None),
            }
            mode["cpu"] = cpu if any(v is not None for v in cpu.values()) else None
        else:
            mode["cpu"] = None
        if self.grp_display.isChecked():
            mode["display"] = {"brightness_pct": self.display_spin.value()}
        else:
            mode["display"] = None
        if self.grp_keyboard.isChecked():
            kb = {}
            if self.kbd_color_chk.isChecked():
                kb["color"] = list(self.kbd_color)
            if self.kbd_brightness_chk.isChecked():
                kb["brightness_pct"] = self.kbd_brightness_spin.value()
            if self.kbd_animation:
                kb["animation"] = self.kbd_animation
            mode["keyboard"] = kb or None
        else:
            mode["keyboard"] = None
        if self.grp_battery.isChecked():
            bat = {"charge_profile": self.charge_profile.currentData() or "balanced"}
            if isinstance(self.original.get("battery"), dict) and \
                    self.original["battery"].get("limit_pct") is not None:
                bat["limit_pct"] = self.original["battery"]["limit_pct"]
            mode["battery"] = bat
        else:
            mode["battery"] = None
        if self.grp_extras.isChecked():
            ex = {}
            for key, combo in self.extra_combos.items():
                val = combo.currentData()
                if val is not None:
                    ex[key] = val
            mode["extras"] = ex or None
        else:
            mode["extras"] = None
        if not mode.get("id"):
            mode = modelib.normalize_mode(mode, self.caps, self.used_ids)
        else:
            mode = modelib.normalize_mode(mode, self.caps, self.used_ids)
        return mode


QSS = f"""
QMainWindow, QWidget#rootRoot {{
    background: {C_BG};
}}
QWidget {{
    color: {C_TEXT};
    font-family: 'Noto Sans', 'DejaVu Sans', sans-serif;
    font-size: 13px;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QWidget#pageBody {{
    background: transparent;
}}
QLabel {{
    background: transparent;
}}
QLabel#toast {{
    background: rgba(18, 24, 38, 242);
    border: 1px solid {C_BORDER};
    border-left: 4px solid {C_OK};
    border-radius: 10px;
    padding: 12px 24px;
    font-size: 14px;
    font-weight: 700;
}}
QLabel#toast[ok="false"] {{
    border-left: 4px solid {C_HOT};
}}
QFrame#sidebar {{
    background: {C_SIDEBAR};
    border-right: 1px solid {C_BORDER};
}}
QFrame#card {{
    background: {C_CARD};
    border: 1px solid {C_BORDER};
    border-radius: 14px;
}}
QLabel#brand {{
    font-size: 15px;
    font-weight: 700;
    color: {C_TEXT};
    letter-spacing: 1px;
}}
QLabel#brandsub {{
    font-size: 11px;
    color: {C_MUTED};
    letter-spacing: 2px;
}}
QLabel#pageTitle {{
    font-size: 22px;
    font-weight: 700;
}}
QLabel#pageSub {{
    font-size: 12px;
    color: {C_MUTED};
}}
QLabel#cardTitle {{
    font-size: 12px;
    color: {C_MUTED};
    letter-spacing: 1px;
    font-weight: 600;
}}
QLabel#bigValue {{
    font-size: 26px;
    font-weight: 700;
}}
QLabel#muted {{
    color: {C_MUTED};
    font-size: 12px;
}}
QLabel[error="true"] {{
    color: #f87171;
    font-size: 12px;
    font-weight: 600;
}}
QToolTip {{
    background: #121826;
    color: {C_TEXT};
    border: 1px solid #2b3950;
    padding: 4px 6px;
}}
QDialog, QMessageBox, QInputDialog, QColorDialog {{
    background: {C_BG};
    color: {C_TEXT};
}}
QMessageBox QLabel {{
    color: {C_TEXT};
}}
QLabel#camPreview {{
    background: #070b12;
    border: 1px solid {C_BORDER};
    border-radius: 10px;
    color: {C_MUTED};
    font-size: 12px;
}}
QLabel#pillOk {{
    color: {C_OK};
    background: rgba(52, 211, 153, 0.10);
    border: 1px solid rgba(52, 211, 153, 0.35);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#pillBad {{
    color: {C_HOT};
    background: rgba(248, 113, 113, 0.10);
    border: 1px solid rgba(248, 113, 113, 0.35);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#pillInfo {{
    color: #9cc2ff;
    background: rgba(79, 140, 255, 0.12);
    border: 1px solid rgba(79, 140, 255, 0.35);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#nav {{
    text-align: left;
    padding: 11px 16px;
    border: none;
    border-radius: 10px;
    color: {C_MUTED};
    font-size: 13px;
    font-weight: 600;
    background: transparent;
}}
QPushButton#nav:hover {{
    background: #141c29;
    color: {C_TEXT};
}}
QPushButton#nav:checked {{
    background: #16233a;
    color: #9cc2ff;
}}
QPushButton#primary {{
    background: {C_ACCENT_FILL};
    color: #ffffff;
    border: 2px solid transparent;
    border-radius: 9px;
    padding: 8px 16px;
    font-weight: 600;
}}
QPushButton#primary:hover {{ background: {C_ACCENT_FILL_HOVER}; }}
QPushButton#primary:focus {{ border: 2px solid #9cc2ff; }}
QPushButton#primary:disabled {{ background: #23314a; color: #6d7c93; }}
QPushButton#secondary {{
    background: #141d2c;
    color: {C_TEXT};
    border: 1px solid #2b3950;
    border-radius: 9px;
    padding: 8px 14px;
    font-weight: 600;
}}
QPushButton#secondary:hover {{ background: #1b2638; border-color: {C_ACCENT}; }}
QPushButton#secondary:disabled {{ background: #0d121b; color: #63718a; border-color: #1e2736; }}
QPushButton#ghost {{
    background: transparent;
    color: {C_TEXT};
    border: 1px solid {C_BORDER};
    border-radius: 9px;
    padding: 8px 16px;
    font-weight: 600;
}}
QPushButton#ghost:hover {{ background: #171f2d; border-color: #2b3950; }}
QPushButton#seg {{
    background: #0f1520;
    color: {C_MUTED};
    border: 1px solid {C_BORDER};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton#segS {{
    background: #0f1520;
    color: {C_MUTED};
    border: 1px solid {C_BORDER};
    border-radius: 8px;
    padding: 5px 9px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#segS:hover {{ color: {C_TEXT}; border-color: #2b3950; }}
QPushButton#modeCard {{
    text-align: left;
    padding: 10px 32px 10px 12px;
    border: 1px solid {C_BORDER};
    border-radius: 12px;
    background: #101722;
    color: {C_TEXT};
    font-size: 13px;
    font-weight: 600;
}}
QPushButton#modeCard:hover {{
    background: #141d2c;
    border-color: #2f4f7f;
}}
QPushButton#modeCard[active="true"] {{
    background: #16233a;
    border: 2px solid {C_ACCENT};
    color: #ffffff;
}}
QPushButton#modeCard[resolved="true"] {{
    border: 1px solid {C_OK};
}}
QFrame#modeCardBox {{
    background: #101722;
    border: 1px solid {C_BORDER};
    border-radius: 12px;
}}
QFrame#modeCardBox:hover {{
    background: #141d2c;
    border-color: #2f4f7f;
}}
QFrame#modeCardBox[active="true"] {{
    background: #16233a;
    border: 2px solid {C_ACCENT};
    border-left: 4px solid {C_ACCENT};
}}
QFrame#modeCardBox[resolved="true"] {{
    border: 2px solid {C_OK};
}}
QFrame#modeCardBox:focus {{
    border: 2px solid #9cc2ff;
}}
QLabel#modeBadge {{
    color: #9cc2ff;
    background: rgba(79, 140, 255, 0.12);
    border: 1px solid rgba(79, 140, 255, 0.35);
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#modeApply {{
    background: #141d2c;
    color: {C_TEXT};
    border: 1px solid #2b3950;
    border-radius: 7px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#modeApply:hover {{ background: #1b2638; border-color: {C_ACCENT}; }}
QPushButton#modeApply:focus {{ border: 2px solid #9cc2ff; }}
QPushButton#modeApply:disabled {{ background: #0d121b; color: #63718a; border-color: #1e2736; }}
QPushButton#modeAddCard {{
    background: transparent;
    color: {C_MUTED};
    border: 1px dashed #2b3950;
    border-radius: 12px;
    padding: 10px 14px;
    text-align: left;
    font-weight: 600;
}}
QPushButton#modeAddCard:hover {{ background: #141d2c; color: {C_TEXT}; border-color: {C_ACCENT}; }}
QPushButton#modeAddCard:focus {{ border: 2px solid #9cc2ff; }}
QFrame#autoBanner {{
    background: #101722;
    border: 1px solid {C_BORDER};
    border-radius: 14px;
}}
QFrame#autoBanner[active="true"] {{
    background: #16233a;
    border: 2px solid {C_ACCENT};
}}
QPushButton#modeChip {{
    text-align: left;
    background: #16233a;
    color: {C_TEXT};
    border: 1px solid #2f4f7f;
    border-radius: 10px;
    padding: 6px 12px;
    font-weight: 600;
}}
QPushButton#modeChip:hover {{ background: #1b2c49; border-color: {C_ACCENT}; }}
QPushButton#modeChip:focus {{ border: 2px solid #9cc2ff; }}
QFrame#modeStatusBar {{
    background: #0d131d;
    border: 1px solid {C_BORDER};
    border-radius: 10px;
}}
QLabel#modeStatusText {{
    color: #a9b8cf;
    font-size: 12px;
}}
QLabel#compatBanner {{
    color: {C_WARN};
    background: rgba(251, 191, 36, 0.08);
    border: 1px solid rgba(251, 191, 36, 0.35);
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 12px;
    font-weight: 600;
}}
QFrame#previewBox {{
    background: rgba(251, 191, 36, 0.10);
    border: 1px solid rgba(251, 191, 36, 0.45);
    border-radius: 10px;
}}
QLabel#previewText {{
    color: {C_WARN};
    background: transparent;
    border: none;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#previewStop {{
    background: transparent;
    color: {C_WARN};
    border: 1px solid rgba(251, 191, 36, 0.45);
    border-radius: 7px;
    padding: 2px 10px;
    font-size: 12px;
    font-weight: 700;
}}
QPushButton#previewStop:hover {{ background: rgba(251, 191, 36, 0.16); }}
QPushButton#previewStop:focus {{ border: 2px solid #9cc2ff; }}
QScrollArea#modeStrip {{
    background: transparent;
    border: none;
}}
QWidget#modeStripBody {{
    background: transparent;
}}
QPushButton#cardMenu {{
    background: transparent;
    border: none;
    border-radius: 7px;
    color: {C_MUTED};
    font-size: 14px;
    font-weight: 700;
    padding: 0px;
}}
QPushButton#cardMenu:hover {{
    background: #1b2638;
    color: {C_TEXT};
}}
QPushButton#modeCard:disabled, QPushButton#ghost:disabled,
QPushButton#seg:disabled, QPushButton#segS:disabled {{
    background: #0d121b;
    color: #63718a;
    border-color: #1e2736;
}}
QComboBox {{
    background: #0f1520;
    color: {C_TEXT};
    border: 1px solid {C_BORDER};
    border-radius: 8px;
    padding: 5px 10px;
    min-width: 90px;
}}
QComboBox QAbstractItemView {{
    background: {C_CARD};
    color: {C_TEXT};
    selection-background-color: #1d2b45;
    border: 1px solid {C_BORDER};
    outline: none;
}}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView::item {{ padding: 4px 8px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #2b3950;
    background: #0f1520;
}}
QCheckBox::indicator:hover {{ border-color: {C_ACCENT}; }}
QCheckBox::indicator:checked {{ background: {C_ACCENT_FILL}; border-color: {C_ACCENT_FILL}; }}
QCheckBox::indicator:disabled {{ background: #0d121b; border-color: #26313f; }}
QCheckBox::indicator:checked:disabled {{ background: #26313f; border-color: #2b3950; }}
QPushButton#seg:hover {{ color: {C_TEXT}; }}
QPushButton#seg:checked {{
    background: #1b2c49;
    color: #9cc2ff;
    border-color: #2f4f7f;
}}
QSlider::groove:horizontal {{
    height: 6px;
    background: {C_TRACK};
    border-radius: 3px;
}}
QSlider::sub-page:horizontal {{
    background: {C_ACCENT};
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background: #ffffff;
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
}}
QSpinBox {{
    background: #0f1520;
    border: 1px solid {C_BORDER};
    border-radius: 8px;
    padding: 5px 8px;
    selection-background-color: {C_ACCENT};
}}
QSpinBox:focus {{ border-color: #9cc2ff; }}
QComboBox:disabled, QSpinBox:disabled, QLineEdit:disabled,
QPlainTextEdit:disabled {{
    background: #0d121b;
    color: #63718a;
    border-color: #1e2736;
}}
QCheckBox:disabled, QLabel:disabled {{
    color: #63718a;
}}
QSlider:disabled {{
    color: #63718a;
}}
QSlider::groove:horizontal:disabled {{
    background: #141b26;
}}
QSlider::sub-page:horizontal:disabled {{
    background: #26313f;
}}
QSlider::handle:horizontal:disabled {{
    background: #63718a;
}}
QAbstractButton:focus, QComboBox:focus, QCheckBox:focus, QSlider:focus,
QTabBar::tab:focus {{
    border: 2px solid #9cc2ff;
}}
QPushButton#nav:focus, QPushButton#ghost:focus, QPushButton#seg:focus,
QPushButton#segS:focus, QPushButton#secondary:focus, QPushButton#cardMenu:focus {{
    border: 2px solid #9cc2ff;
}}
QPushButton#modeCard:focus {{
    border: 2px solid #9cc2ff;
}}
QPlainTextEdit {{
    background: #070b12;
    border: 1px solid {C_BORDER};
    border-radius: 10px;
    color: #9fd0ff;
    font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace;
    font-size: 12px;
    padding: 8px;
}}
QProgressBar {{
    background: {C_TRACK};
    border: 1px solid {C_BORDER};
    border-radius: 7px;
    text-align: center;
    color: {C_TEXT};
    font-size: 10px;
    min-height: 14px;
    max-height: 14px;
}}
QProgressBar::chunk {{
    background: {C_ACCENT};
    border-radius: 6px;
}}
QScrollBar:vertical {{
    background: transparent; width: 8px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #26313f; border-radius: 4px; min-height: 24px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{
    background: transparent; height: 8px; margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #26313f; border-radius: 4px; min-width: 24px;
}}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QLineEdit {{
    background: #0f1520;
    border: 1px solid {C_BORDER};
    border-radius: 8px;
    padding: 6px 9px;
    selection-background-color: {C_ACCENT};
}}
QLineEdit:focus {{ border-color: {C_ACCENT}; }}
QMenu {{
    background: {C_CARD};
    color: {C_TEXT};
    border: 1px solid {C_BORDER};
    border-radius: 8px;
    padding: 6px;
}}
QMenu::item {{
    padding: 7px 22px 7px 14px;
    border-radius: 6px;
}}
QMenu::item:selected {{ background: #1d2b45; }}
QMenu::separator {{ height: 1px; background: {C_BORDER}; margin: 5px 8px; }}
QTabWidget::pane {{
    border: 1px solid {C_BORDER};
    border-radius: 10px;
    background: {C_CARD};
    margin-top: 6px;
}}
QTabWidget#sectionTabs::pane {{
    background: transparent;
    border: none;
    margin-top: 4px;
}}
QTabWidget#sectionTabs QTabBar::tab {{
    padding: 9px 18px;
    font-size: 13px;
    min-width: 110px;
}}
QTabWidget#sectionTabs QTabBar::tab:selected {{
    background: #16233a;
    color: #9cc2ff;
    border-color: #2f4f7f;
}}
QTabBar::tab {{
    background: #0f1520;
    color: {C_MUTED};
    border: 1px solid {C_BORDER};
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 7px 16px;
    margin-right: 4px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    background: #1b2c49;
    color: #9cc2ff;
    border-color: #2f4f7f;
}}
QTabBar::tab:hover {{ color: {C_TEXT}; }}
QDialogButtonBox QPushButton {{
    background: #0f1520;
    color: {C_TEXT};
    border: 1px solid {C_BORDER};
    border-radius: 8px;
    padding: 7px 18px;
    min-width: 84px;
    font-weight: 600;
}}
QDialogButtonBox QPushButton:hover {{ background: #171f2d; border-color: #2b3950; }}
QDialogButtonBox QPushButton:default {{
    background: {C_ACCENT_FILL};
    color: #ffffff;
    border: 2px solid transparent;
}}
QDialogButtonBox QPushButton:default:hover {{ background: {C_ACCENT_FILL_HOVER}; }}
QDialogButtonBox QPushButton:focus {{ border: 2px solid #9cc2ff; }}
QDialog QPushButton#ghost {{ background: #141d2c; }}
"""


def ask_confirm(parent, title, text, yes_text="Evet", no_text="Vazgeç"):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    yes = box.addButton(yes_text, QMessageBox.ButtonRole.AcceptRole)
    no = box.addButton(no_text, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(no)
    box.exec()
    return box.clickedButton() is yes


def show_message(parent, title, text, icon=QMessageBox.Icon.Information):
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(text)
    box.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
    box.exec()


def dark_palette():
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: C_BG,
        QPalette.ColorRole.WindowText: C_TEXT,
        QPalette.ColorRole.Base: "#0f1520",
        QPalette.ColorRole.AlternateBase: C_CARD,
        QPalette.ColorRole.Text: C_TEXT,
        QPalette.ColorRole.Button: "#121826",
        QPalette.ColorRole.ButtonText: C_TEXT,
        QPalette.ColorRole.ToolTipBase: "#121826",
        QPalette.ColorRole.ToolTipText: C_TEXT,
        QPalette.ColorRole.PlaceholderText: C_MUTED,
        QPalette.ColorRole.Highlight: C_ACCENT_FILL,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.BrightText: "#ffffff",
        QPalette.ColorRole.Link: "#9cc2ff",
        QPalette.ColorRole.Mid: C_BORDER,
        QPalette.ColorRole.Dark: "#070b12",
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor("#63718a"))
    return pal


def apply_app_theme(app):
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    app.setStyleSheet(QSS)


class Gauge(QWidget):
    """Yuvarlak (ring) gosterge: deger + alt metin + baslik."""

    def __init__(self, title, unit="", vmax=100.0, parent=None):
        super().__init__(parent)
        self.title = title
        self.unit = unit
        self.vmax = vmax
        self.value = 0.0
        self.text = "-"
        self.sub = ""
        self.color = QColor(C_ACCENT)
        self.setMinimumSize(118, 118)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_title(self, title):
        if title != self.title:
            self.title = title
            self.update()

    def set_sub(self, sub):
        if sub != self.sub:
            self.sub = sub
            self.update()

    def set(self, value, text=None, color=None, sub=None):
        if value is not None:
            self.value = max(0.0, min(float(value), self.vmax))
        self.text = text if text is not None else f"{self.value:.0f}"
        if color:
            self.color = QColor(color)
        self.sub = sub if sub is not None else self.sub
        self.update()

    def sizeHint(self):
        return QSize(230, 230)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipRect(self.rect())

        # Halkayi her zaman kartin icine sigdir: kucuk kenardan pay birak.
        side = max(48, min(self.width(), self.height()) - 28)
        rect = QRectF((self.width() - side) / 2.0, (self.height() - side) / 2.0,
                      side, side)

        w = max(7, min(18, side // 14))
        # arka halka
        p.setPen(QPen(QColor(C_TRACK), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 0, 360 * 16)
        # deger yayi (ustten saat yonunun tersine)
        span = int(-360 * 16 * (self.value / self.vmax)) if self.vmax else 0
        if span:
            p.setPen(QPen(self.color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(rect, 90 * 16, span)

        # buyuk deger - tam ekranda da mantikli bir ust sinirla
        p.setPen(QColor(C_TEXT))
        f = QFont(self.font())
        f.setPixelSize(max(16, min(58, side // 4)))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.drawText(QRectF(rect.left(), rect.top() + side * 0.23, rect.width(), side * 0.34),
                   Qt.AlignmentFlag.AlignCenter, self.text)

        # birim / alt bilgi - uzun metin kirpilmak yerine "..." ile kisaltilir
        p.setPen(QColor(C_MUTED))
        f2 = QFont(self.font())
        f2.setPixelSize(max(9, min(16, side // 14)))
        p.setFont(f2)
        fm2 = p.fontMetrics()
        sub = fm2.elidedText(self.sub or self.unit, Qt.TextElideMode.ElideRight,
                             int(rect.width() * 0.86))
        p.drawText(QRectF(rect.left(), rect.top() + side * 0.57, rect.width(), side * 0.17),
                   Qt.AlignmentFlag.AlignCenter, sub)

        # baslik
        p.setPen(QColor(C_MUTED))
        f3 = QFont(self.font())
        f3.setPixelSize(max(9, min(15, side // 15)))
        f3.setWeight(QFont.Weight.DemiBold)
        p.setFont(f3)
        fm = p.fontMetrics()
        title = fm.elidedText(self.title, Qt.TextElideMode.ElideRight,
                              int(rect.width() * 0.90))
        p.drawText(QRectF(rect.left(), rect.bottom() - side * 0.25, rect.width(), side * 0.18),
                   Qt.AlignmentFlag.AlignCenter, title)


class ProgressBar(QFrame):
    """Ince yuvarlak dolum cubugu (batarya)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pct = 0
        self.color = C_OK
        self.setFixedHeight(6)
        self.setStyleSheet(f"background:{C_TRACK}; border-radius:3px;")
        self.fill = QFrame(self)
        self.fill.setFixedHeight(6)
        self.fill.setStyleSheet(f"background:{self.color}; border-radius:3px;")
        self._fit()

    def set_pct(self, pct=None, color=None):
        if pct is not None:
            self.pct = max(0, min(100, int(pct)))
        if color:
            self.color = color
            self.fill.setStyleSheet(f"background:{self.color}; border-radius:3px;")
        self._fit()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._fit()

    def _fit(self):
        self.fill.resize(int(self.width() * self.pct / 100), 6)


class ModeScrollArea(QScrollArea):
    def wheelEvent(self, ev):
        dy = ev.angleDelta().y()
        if dy:
            bar = self.horizontalScrollBar()
            bar.setValue(bar.value() - dy // 2)
            ev.accept()
            return
        super().wheelEvent(ev)


class Card(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")


class ModeCard(Card):
    """Dikey mod kartı: ikon, ad, özet, ⋯ menüsü ve Uygula düğmesi."""

    def __init__(self, mode, parent=None):
        super().__init__(parent)
        self.mode = mode
        self._apply_cb = None
        self._menu_cb = None
        self.setObjectName("modeCardBox")
        self.setMinimumHeight(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 10, 10)
        lay.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(28, 28)
        self.icon_lbl.setPixmap(mode_color_icon(
            mode.get("color", C_ACCENT), mode.get("icon", "custom"), 28).pixmap(28, 28))
        top.addWidget(self.icon_lbl, 0, Qt.AlignmentFlag.AlignTop)
        tv = QVBoxLayout()
        tv.setSpacing(2)
        self.title_lbl = QLabel(mode.get("name", "Mod"))
        self.title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.title_lbl.setStyleSheet("font-size: 15px; font-weight: 600;")
        self.summary_lbl = QLabel()
        self.summary_lbl.setObjectName("muted")
        self.summary_lbl.setWordWrap(True)
        tv.addWidget(self.title_lbl)
        tv.addWidget(self.summary_lbl)
        top.addLayout(tv, 1)
        self.menu_btn = QPushButton("⋯")
        self.menu_btn.setObjectName("cardMenu")
        self.menu_btn.setFixedSize(32, 32)
        self.menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_btn.setToolTip("Mod menüsü: düzenle, kopyala, sil")
        self.menu_btn.setAccessibleName(f"Mod menüsü: {mode.get('name', 'Mod')}")
        top.addWidget(self.menu_btn, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        bot = QHBoxLayout()
        bot.setSpacing(8)
        self.badge_lbl = QLabel()
        self.badge_lbl.setObjectName("modeBadge")
        self.badge_lbl.hide()
        bot.addWidget(self.badge_lbl)
        bot.addStretch()
        self.apply_btn = QPushButton("Uygula")
        self.apply_btn.setObjectName("modeApply")
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.setAccessibleName(f"{mode.get('name', 'Mod')} modunu uygula")
        bot.addWidget(self.apply_btn)
        lay.addLayout(bot)

    def update_state(self, active, resolved, summary_text):
        self.summary_lbl.setText(summary_text)
        if active:
            self.badge_lbl.setText("● Aktif")
            self.badge_lbl.show()
        elif resolved:
            self.badge_lbl.setText("Otomatik seçimi")
            self.badge_lbl.show()
        else:
            self.badge_lbl.hide()
        self.apply_btn.setText("Aktif" if active else "Uygula")
        self.apply_btn.setAccessibleName(
            (f"{self.mode.get('name', 'Mod')} modunu yeniden uygula" if active
             else f"{self.mode.get('name', 'Mod')} modunu uygula"))
        self.setProperty("active", "true" if active else "false")
        self.setProperty("resolved", "true" if resolved else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()
        desc = f"{summary_text}."
        if active:
            desc += " Şu an seçili."
        if resolved:
            desc += " Otomatik mod tarafından seçiliyor."
        desc += " Menü için ⋯ düğmesini veya sağ tıkı kullanın."
        self.setAccessibleName(
            f"Mod: {self.mode.get('name', 'Mod')}" + (", aktif" if active else ""))
        self.setAccessibleDescription(desc)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self._apply_cb:
            child = self.childAt(ev.position().toPoint())
            if not isinstance(child, QPushButton):
                self._apply_cb()
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev):
        key = ev.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if self._apply_cb:
                self._apply_cb()
            ev.accept()
            return
        if (key == Qt.Key.Key_Menu
                or (key == Qt.Key.Key_F10
                    and ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)):
            if self._menu_cb:
                self._menu_cb()
            ev.accept()
            return
        super().keyPressEvent(ev)


class CameraPreview(QLabel):
    """Sabit yükseklikte kamera önizlemesi.

    QLabel'e pixmap verildiğinde sizeHint pixmap boyutuna döner; bu da
    layout'un her karede büyümesine yol açar. Sabit sizeHint ile bunu önlüyoruz.
    """

    def __init__(self, parent=None):
        super().__init__("Kamera kapalı", parent)
        self.setObjectName("camPreview")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(230)
        self.setMinimumWidth(320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(640, 230)

    def minimumSizeHint(self):
        return QSize(320, 230)


def make_title(text):
    l = QLabel(text)
    l.setObjectName("cardTitle")
    return l


class Helper(QProcess):
    """monsterctl helper ile kalici root baglantisi (tek sifre)."""

    READY = "helper ready"

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.buf = ""
        self.active = False
        self.pending = []       # (title, args)
        self.current = None
        self.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.readyReadStandardOutput.connect(self._read)
        self.finished.connect(self._finished)

    # ---- yasam dongusu ----
    def start_job(self):
        if self.state() != QProcess.ProcessState.NotRunning:
            return
        self.app.set_root_status(None, "bağlanıyor…")
        self.app.log("Root yardimci baslatiliyor (sifre bir kez sorulur)...")
        self.buf = ""
        self.start("pkexec", [monsterctl_bin(), "helper"])

    def _finished(self, code, status):
        self.active = False
        self.current = None
        self.app.set_root_status(False)
        self.app.log(f"Root yardimci kapandi (kod {code}). "
                     "'Root'a bağlan' ile tekrar deneyin.")
        self.pending.clear()

    def _read(self):
        data = bytes(self.readAllStandardOutput()).decode("utf-8", "replace")
        self.buf += data
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self._line(line.rstrip("\r"))

    def _line(self, line):
        if line == self.READY:
            self.active = True
            self.app.set_root_status(True)
            self.app.log("Root bağlantısı hazır — artık şifre sorulmayacak.")
            self._next()
            return
        if line.startswith("EVENT "):
            self.app.on_helper_event(line[6:].strip())
            return
        if line.startswith("RC "):
            rc = line[3:].strip()
            if self.current:
                title, lines, cb = self.current
                if title:
                    out = "\n".join(lines) if lines else "tamam"
                    self.app.log(f"[{title}] (kod {rc})\n{out}")
                    self.app.toast(("✓ " if rc == "0" else f"✗ (kod {rc}) ") + title, rc == "0")
                elif cb:
                    cb(lines)
                self.current = None
            self._next()
            return
        if self.current:
            self.current[1].append(line)
        elif line.strip():
            self.app.log(line)

    # ---- komut gonderimi ----
    def send(self, args, title=None, cb=None):
        """title=None -> sessiz (log'a yazmaz); cb(lines) yanit gelince cagrilir."""
        if not self.active:
            if title:
                self.app.log(f"[{title}] root baglantisi yok — once 'Root'a baglan'.")
            return
        self.pending.append((title, [str(a) for a in args], cb))
        self._next()

    def _next(self):
        if self.current or not self.pending or not self.active:
            return
        title, args, cb = self.pending.pop(0)
        self.current = (title, [], cb)
        self.write((" ".join(args) + "\n").encode())
        self.waitForBytesWritten(100)


class SetupWizardDialog(QDialog):
    """Ilk kurulum donanim taramasi ve yetenek onayi sihirbazi."""

    STATUS_ICON = {"yes": "✅", "partial": "⚠️", "no": "❌", "unknown": "❓"}

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.models = load_compat_models()
        self.report = None
        self.model_entry = None
        self.plan = None
        self._retry = 0
        self._scan_generation = 0
        self._scanning = False
        self.setWindowTitle("OpenMonster — Donanım Kurulumu")
        self.setModal(True)
        self.resize(840, 660)
        self.setMinimumSize(700, 560)
        self._build_ui()
        self._scan_timer = QTimer(self)
        self._scan_timer.setSingleShot(True)
        self._scan_timer.timeout.connect(self.start_scan)
        self._scan_timer.start(70)

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        title = QLabel("Donanım Kurulumu")
        title.setStyleSheet("font-size: 22px; font-weight: 700;")
        sub = QLabel(
            "İlk kurulumda sistem ve donanım salt-okunur taranır; yalnızca "
            "algılanan ve onaylanan özellikler etkinleştirilir.")
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(sub)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        # 0 — tarama
        p0 = QWidget()
        l0 = QVBoxLayout(p0)
        l0.setContentsMargins(0, 8, 0, 0)
        l0.setSpacing(10)
        self.scan_status = QLabel("Hazırlanıyor…")
        self.scan_status.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.scan_status.setWordWrap(True)
        self.scan_detail = QLabel(
            "DMI modeli, çekirdek modülleri, INOU0000/ECRR erişimi, "
            "hwmon, LED, RAPL, giriş cihazları ve bağımlılıklar kontrol edilir. "
            "Tarama sırasında EC'ye yazma yapılmaz.")
        self.scan_detail.setObjectName("muted")
        self.scan_detail.setWordWrap(True)
        l0.addWidget(self.scan_status)
        l0.addWidget(self.scan_detail)
        self.scan_retry_btn = QPushButton("Yeniden Tara")
        self.scan_retry_btn.setObjectName("secondary")
        self.scan_retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_retry_btn.clicked.connect(lambda: self.start_scan())
        l0.addWidget(self.scan_retry_btn, 0, Qt.AlignmentFlag.AlignLeft)
        l0.addStretch()
        self.stack.addWidget(p0)

        # 1 — sonuç
        p1 = QWidget()
        l1 = QVBoxLayout(p1)
        l1.setContentsMargins(0, 4, 0, 0)
        l1.setSpacing(10)
        self.result_head = QLabel("")
        self.result_head.setWordWrap(True)
        self.result_head.setStyleSheet("font-size: 14px; font-weight: 600;")
        l1.addWidget(self.result_head)
        self.result_table = QTableWidget(0, 3)
        self.result_table.setHorizontalHeaderLabels(
            ["Özellik", "Durum", "Ayrıntı"])
        self.result_table.verticalHeader().setVisible(False)
        self.result_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.result_table.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection)
        self.result_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.result_table.setShowGrid(False)
        hdr = self.result_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.result_table.setMinimumHeight(240)
        l1.addWidget(self.result_table, 1)
        self.deps_lbl = QLabel("")
        self.deps_lbl.setObjectName("muted")
        self.deps_lbl.setWordWrap(True)
        self.deps_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        l1.addWidget(self.deps_lbl)
        self.deps_btn_row = QHBoxLayout()
        self.deps_btn_row.setSpacing(8)
        l1.addLayout(self.deps_btn_row)
        self.stack.addWidget(p1)

        # 2 — eksik / manuel bilgi
        p2 = QWidget()
        l2 = QVBoxLayout(p2)
        l2.setContentsMargins(0, 4, 0, 0)
        l2.setSpacing(10)
        self.manual_head = QLabel("")
        self.manual_head.setWordWrap(True)
        self.manual_head.setStyleSheet("font-size: 14px; font-weight: 600;")
        l2.addWidget(self.manual_head)
        form = QFormLayout()
        form.setSpacing(8)
        self.dmi_lbl = QLabel("")
        self.dmi_lbl.setObjectName("muted")
        self.dmi_lbl.setWordWrap(True)
        form.addRow("Algılanan sistem", self.dmi_lbl)
        self.chassis_edit = QLineEdit()
        self.chassis_edit.setPlaceholderText("Örn. GM5AGFO, GM5MG0Y, NH77DCQ")
        self.chassis_edit.setToolTip(
            "Kasa/barebone kodu (BIOS, etiket veya destek sayfasından). "
            "Bilmiyorsanız boş bırakabilirsiniz.")
        form.addRow("Kasa / barebone kodu", self.chassis_edit)
        self.ec_combo = QComboBox()
        for label, val in (
                ("Otomatik (Algılanan backend)", "auto"),
                ("Uniwill / Tongfang (INOU0000)", "uniwill"),
                ("Tongfang ECMG (yeni nesil)", "ecmg_tongfang"),
                ("Clevo", "clevo"),
                ("Bilmiyorum / güvenli mod", "unknown")):
            self.ec_combo.addItem(label, val)
        form.addRow("EC / kasa ailesi", self.ec_combo)
        l2.addLayout(form)
        self.manual_ec_cb = QCheckBox(
            "EC özelliklerini (fan, batarya, ekstralar) deneysel etkinleştir "
            "— risk bende")
        self.manual_ec_cb.setToolTip(
            "Kapalı bırakılırsa güvenli mod uygulanır: yalnızca CPU/RAPL/"
            "ekran/webcam gibi genel özellikler açık kalır.")
        l2.addWidget(self.manual_ec_cb)
        self.manual_warn = QLabel("")
        self.manual_warn.setWordWrap(True)
        self.manual_warn.setStyleSheet(f"color: {C_WARN};")
        l2.addWidget(self.manual_warn)
        l2.addStretch()
        self.stack.addWidget(p2)

        # 3 — özet
        p3 = QWidget()
        l3 = QVBoxLayout(p3)
        l3.setContentsMargins(0, 4, 0, 0)
        l3.setSpacing(10)
        self.summary_lbl = QLabel("")
        self.summary_lbl.setWordWrap(True)
        self.summary_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.summary_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        l3.addWidget(self.summary_lbl)
        self.summary_warn = QLabel("")
        self.summary_warn.setWordWrap(True)
        self.summary_warn.setStyleSheet(f"color: {C_WARN};")
        l3.addWidget(self.summary_warn)
        l3.addStretch()
        self.stack.addWidget(p3)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.back_btn = QPushButton("Geri")
        self.back_btn.setObjectName("ghost")
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self._go_back)
        foot.addWidget(self.back_btn)
        foot.addStretch()
        self.safe_btn = QPushButton("Güvenli modda başla")
        self.safe_btn.setObjectName("ghost")
        self.safe_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.safe_btn.clicked.connect(self._save_safe)
        foot.addWidget(self.safe_btn)
        self.next_btn = QPushButton("İleri")
        self.next_btn.setObjectName("primary")
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.clicked.connect(self._go_next)
        foot.addWidget(self.next_btn)
        self.save_btn = QPushButton("Kaydet ve Başla")
        self.save_btn.setObjectName("primary")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(lambda: self._save_plan())
        foot.addWidget(self.save_btn)
        lay.addLayout(foot)
        self._go_page(0)

    # ---- gezinme ----
    def _go_page(self, idx):
        idx = max(0, min(3, int(idx)))
        self.stack.setCurrentIndex(idx)
        self.back_btn.setVisible(idx > 0)
        self.next_btn.setVisible(idx < 3)
        if idx == 0:
            self.next_btn.setEnabled(bool(self.report) and not self._scanning)
        elif idx == 1:
            self.next_btn.setEnabled(bool(self.plan))
        elif idx == 2:
            self.next_btn.setEnabled(bool(self.report))
            self.next_btn.setText("Özet")
        if idx != 2:
            self.next_btn.setText("İleri")
        self.save_btn.setVisible(idx == 3)
        self.safe_btn.setVisible(idx in (2, 3) and bool(self.report))

    def _go_back(self):
        idx = self.stack.currentIndex()
        if idx == 3:
            self._go_page(2 if self._need_manual_page() else 1)
        elif idx == 2:
            self._go_page(1)
        elif idx == 1:
            self._go_page(0)

    def _go_next(self):
        idx = self.stack.currentIndex()
        if idx == 0:
            if self.report:
                self._recompute_plan()
                self._go_page(1)
        elif idx == 1:
            self._populate_manual()
            self._recompute_plan()
            self._go_page(2 if self._need_manual_page() else 3)
        elif idx == 2:
            self._recompute_plan()
            self._go_page(3)

    def _need_manual_page(self):
        if not self.report:
            return True
        return bool(self.plan and self.plan.get("manual_needed"))

    # ---- tarama ----
    def start_scan(self):
        self._scan_generation += 1
        gen = self._scan_generation
        self.report = None
        self.model_entry = None
        self.plan = None
        self._scanning = True
        self._go_page(0)
        self.scan_status.setText("Taranıyor…")
        self.scan_detail.setText(
            "Root yardımcısı üzerinden donanım salt-okunur taranıyor. "
            "Bir pkexec onayı çıkarsa lütfen onaylayın.")
        self.next_btn.setEnabled(False)
        if self.app.helper.active:
            self._send_probe(gen)
        else:
            self.app.helper.start_job()
            self._wait_helper(0, gen)

    def _wait_helper(self, attempt, gen):
        if gen != self._scan_generation or not self.isVisible():
            return
        if self.app.helper.active:
            self._send_probe(gen)
            return
        if attempt >= 25:
            self._unprivileged_scan(gen)
            return
        self.scan_status.setText("Root yardımcısı bekleniyor…")
        self.scan_detail.setText(
            "Ekrandaki root (pkexec) onayını verin. Onay verilmezse "
            "kısmi/salt-okunur tarama ile güvenli mod önerilir.")
        QTimer.singleShot(400, lambda: self._wait_helper(attempt + 1, gen))

    def _send_probe(self, gen):
        self.scan_status.setText("Donanım taranıyor…")
        self.app.helper.send(
            ["probe", "--json"],
            cb=lambda lines: self._on_probe_lines(lines, gen))

    def _on_probe_lines(self, lines, gen):
        if not self.isVisible() or gen != self._scan_generation:
            return
        data = None
        for line in reversed(lines or []):
            line = str(line).strip()
            if line.startswith("{"):
                try:
                    data = json.loads(line)
                    break
                except ValueError:
                    pass
        if not isinstance(data, dict):
            self.scan_status.setText("Tarama başarısız")
            self.scan_detail.setText(
                "Donanım bilgisi okunamadı. Yeniden taramayı deneyin; "
                "gerekirse güvenli modla devam edin.")
            self._scanning = False
            self.next_btn.setEnabled(False)
            return
        self._handle_probe(data, partial=False)

    def _unprivileged_scan(self, gen):
        if gen != self._scan_generation or not self.isVisible():
            return
        try:
            res = subprocess.run([monsterctl_bin(), "probe", "--json"],
                                 capture_output=True, text=True, timeout=4)
            data = json.loads((res.stdout or "").strip().splitlines()[-1])
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            data = None
        if not isinstance(data, dict):
            self.scan_status.setText("Tarama yapılamadı")
            self.scan_detail.setText(
                "Root bağlantısı kurulamadı ve yerel tarama da başarısız.")
            self._scanning = False
            self.next_btn.setEnabled(False)
            return
        self._handle_probe(data, partial=True)

    def _handle_probe(self, data, partial=False):
        self._scanning = False
        self.report = data
        self.model_entry = match_compat_model(data, self.models)
        self._partial = bool(partial)
        self._populate_result()
        self._populate_manual()
        self._recompute_plan()
        self._go_page(1)

    # ---- sonuç tablosu ----
    def _populate_result(self):
        data = self.report or {}
        dmi = data.get("dmi") or {}
        vend = str(dmi.get("sys_vendor") or "?")
        prod = str(dmi.get("product_name") or "?")
        if self.model_entry:
            ch = self.model_entry.get("chassis") or "-"
            if self.model_entry.get("verified"):
                self.result_head.setText(
                    f"Model tanındı: {vend} {prod} · {ch} (doğrulanmış)")
            else:
                self.result_head.setText(
                    f"Model tanındı ancak doğrulanmamış: {vend} {prod} · {ch}")
        else:
            self.result_head.setText(
                f"Model uyumluluk veritabanında yok: {vend} {prod}")
        rows = self._feature_rows(data)
        self.result_table.setRowCount(len(rows))
        for r, (name, icon, detail) in enumerate(rows):
            self.result_table.setItem(r, 0, QTableWidgetItem(name))
            it = QTableWidgetItem(icon)
            it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.result_table.setItem(r, 1, it)
            self.result_table.setItem(r, 2, QTableWidgetItem(detail))
        self.result_table.resizeRowsToContents()
        self._populate_deps(data)

    def _feature_rows(self, data):
        feats = data.get("features") or {}
        backs = data.get("backends") or {}
        uw = backs.get("uniwill") or {}
        dmi = data.get("dmi") or {}
        rows = []
        if self._partial:
            rows.append(("Tarama", "⚠️",
                         "Root bağlantısı yok: kısmi/salt-okunur tarama"))
        model_icon = "✅" if (self.model_entry and self.model_entry.get("verified")) else (
            "⚠️" if self.model_entry else "❓")
        chassis = (self.model_entry or {}).get("chassis") or "-"
        rows.append(("Model / kasa",
                     model_icon,
                     f"{dmi.get('sys_vendor', '?')} {dmi.get('product_name', '?')}"
                     f" · {chassis} · kesinlik: "
                     f"{'doğrulanmış' if model_icon == '✅' else ('doğrulanmamış' if model_icon == '⚠️' else 'bilinmiyor')}"))
        uw_reason = uw.get("reason") or ""
        rows.append(("Uniwill EC (INOU0000 + ECRR)",
                     "✅" if uw.get("available") else "❌",
                     "ECRR okundu" if uw.get("available") else uw_reason))
        clv = backs.get("clevo") or {}
        rows.append(("Clevo EC (/dev/tuxedo_io)",
                     "✅" if clv.get("available") else
                     ("⚠️" if clv.get("driver_detected") else "❌"),
                     "tuxedo_io hazir" if clv.get("available")
                     else str(clv.get("reason") or "-")))
        fan = feats.get("fan") or {}
        fan_detail = fan.get("reason") or ("hwmon uniwill" if fan.get("hwmon") else "hazır")
        rows.append(("Fan kontrolü",
                     self.STATUS_ICON.get(fan.get("support", "no"), "❌"),
                     fan_detail))
        cl = feats.get("charge_limit") or {}
        rows.append(("Batarya şarj limiti",
                     self.STATUS_ICON.get(cl.get("support", "no"), "❌"),
                     cl.get("reason") or ("EC 0x07B9" if cl.get("support") == "yes" else "-")))
        cp = feats.get("charge_profile") or {}
        rows.append(("Batarya şarj profili",
                     self.STATUS_ICON.get(cp.get("support", "no"), "❌"),
                     "tuxedo_keyboard charging_profile" if cp.get("support") == "yes" else "-"))
        rgb = feats.get("keyboard_rgb") or {}
        rgb_sup = rgb.get("support", "no")
        rows.append(("Klavye RGB",
                     self.STATUS_ICON.get(rgb_sup, "❌"),
                     f"mod={rgb.get('mode', '-')} bölge={rgb.get('zones', 0)}"
                     + (f" · {rgb.get('reason')}" if rgb.get("reason") else "")))
        mk = feats.get("mode_key") or {}
        devs = ", ".join(mk.get("devices") or []) or "cihaz yok"
        rows.append(("Fiziksel mod tuşu",
                     self.STATUS_ICON.get(mk.get("support", "no"), "❌"),
                     devs))
        ex = feats.get("extras") or {}
        n_ex = sum(1 for v in ex.values() if v)
        rows.append(("Sistem ekstraları",
                     "✅" if n_ex == 5 else ("⚠️" if n_ex else "❌"),
                     f"{n_ex}/5 algılandı: " +
                     (", ".join(k for k, v in ex.items() if v) or "-")))
        rapl = (feats.get("rapl") or {}).get("support") == "yes"
        cpu = feats.get("cpu") or {}
        rows.append(("CPU / RAPL",
                     "✅" if rapl or cpu.get("governor") else "❌",
                     f"RAPL={'var' if rapl else 'yok'} · governor={bool(cpu.get('governor'))}"
                     f" · EPP={bool(cpu.get('epp'))}"))
        disp = (feats.get("display_brightness") or {}).get("support") == "yes"
        rows.append(("Ekran parlaklığı", "✅" if disp else "❌",
                     "backlight sysfs" if disp else "bulunamadı"))
        wc = (feats.get("webcam_controls") or {}).get("support") == "yes"
        wp = (feats.get("webcam_power") or {}).get("support") == "yes"
        rows.append(("Webcam",
                     "✅" if (wc or wp) else "❌",
                     f"kontroller={'var' if wc else 'yok'} · güç={'var' if wp else 'yok'}"))
        bat = (feats.get("battery") or {}).get("support") == "yes"
        rows.append(("Batarya izleme", "✅" if bat else "❌",
                     "BAT0" if bat else "bulunamadı"))
        return rows

    def _populate_deps(self, data):
        while self.deps_btn_row.count():
            it = self.deps_btn_row.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        missing = [d for d in (data.get("dependencies") or [])
                   if isinstance(d, dict) and not d.get("present")]
        if not missing:
            self.deps_lbl.setText("Tüm isteğe bağlı bağımlılıklar mevcut.")
            return
        lines = ["Eksik bağımlılıklar:"]
        mods = ("acpi_call", "uniwill-laptop", "tuxedo_keyboard",
                "tuxedo_io", "clevo_wmi", "uniwill_wmi")
        for dep in missing:
            name = str(dep.get("name", "?"))
            hint = str(dep.get("hint", ""))
            if dep.get("kind") == "module" and name in mods:
                lines.append(f"• {name} modülü yok — {hint}")
                btn = QPushButton(f"{name} modülünü yükle")
                btn.setObjectName("secondary")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, m=name: self._load_module(m))
                self.deps_btn_row.addWidget(btn)
                if name == "acpi_call":
                    pbtn = QPushButton("acpi_call paketini kur")
                    pbtn.setObjectName("secondary")
                    pbtn.setCursor(Qt.CursorShape.PointingHandCursor)
                    pbtn.clicked.connect(
                        lambda _=False: self._install_package("acpi_call"))
                    self.deps_btn_row.addWidget(pbtn)
                elif name in ("uniwill-laptop", "tuxedo_keyboard", "tuxedo_io"):
                    lines.append("  (tuxedo-drivers paketi gerekir; TUXEDO deposu/AUR)")
            elif name == "v4l2-ctl":
                lines.append("• v4l2-ctl yok — v4l-utils paketi gerekli.")
                pbtn = QPushButton("v4l-utils paketini kur")
                pbtn.setObjectName("secondary")
                pbtn.setCursor(Qt.CursorShape.PointingHandCursor)
                pbtn.clicked.connect(
                    lambda _=False: self._install_package("v4l-utils"))
                self.deps_btn_row.addWidget(pbtn)
            else:
                lines.append(f"• {name} yok — {hint}")
        self.deps_btn_row.addStretch()
        self.deps_lbl.setText("\n".join(lines))

    def _load_module(self, mod):
        if not self.app.helper.active:
            self.app.helper.start_job()
            self.deps_lbl.setText(
                "Root bağlantısı bekleniyor… Onaydan sonra modülü tekrar yükleyin.")
            return
        self.app.log(f"Donanım bağımlılığı yükleniyor: {mod} (modprobe)")
        self.app.helper.send(
            ["hardware", "modprobe", mod],
            cb=lambda lines: self._on_module_loaded(mod, lines))

    def _on_module_loaded(self, mod, lines):
        ok = any("Modul yuklendi" in str(l) for l in (lines or []))
        self.app.log(f"{mod}: " + ("yüklendi, yeniden taranıyor" if ok
                                   else "yüklenemedi"))
        QTimer.singleShot(50, self.start_scan)

    def _install_package(self, pkg):
        if not self.app.helper.active:
            self.app.helper.start_job()
            self.deps_lbl.setText(
                "Root bağlantısı bekleniyor… Onaydan sonra paketi tekrar kurun.")
            return
        label = "v4l-utils" if pkg == "v4l-utils" else "acpi_call"
        if not ask_confirm(
                self, "Paket kur",
                f"'{label}' paketi sistem paket yöneticisiyle kurulacak "
                "(mevcut depolardan; AUR/üçüncü taraf depo eklenmez). "
                "Devam edilsin mi?", "Kur", "Vazgeç"):
            return
        self.app.log(f"Paket kuruluyor: {label}")
        self.deps_lbl.setText(f"Paket kuruluyor: {label}…")
        self.app.helper.send(
            ["hardware", "pkg-install", pkg],
            cb=lambda lines: self._on_package_installed(pkg, lines))

    def _on_package_installed(self, pkg, lines):
        ok = any("Paket kuruldu" in str(l) for l in (lines or []))
        self.app.log(f"Paket {pkg}: " + ("kuruldu, yeniden taranıyor" if ok
                                         else "kurulamadı"))
        if ok:
            QTimer.singleShot(50, self.start_scan)
        else:
            self.deps_lbl.setText(
                f"Paket kurulamadı: {pkg}. Paket adını/depoyu kontrol edip "
                "elle kurun, ardından Yeniden Tara'ya basın.")

    # ---- manuel bilgi ----
    def _populate_manual(self):
        data = self.report or {}
        dmi = data.get("dmi") or {}
        self.dmi_lbl.setText(
            f"{dmi.get('sys_vendor', '?')} {dmi.get('product_name', '?')} · "
            f"anakart: {dmi.get('board_name', '?')} · BIOS: "
            f"{dmi.get('bios_version', '?')}")
        if self.model_entry and not self.chassis_edit.text().strip():
            self.chassis_edit.setText(str(self.model_entry.get("chassis") or ""))
        if self.model_entry:
            if self.model_entry.get("verified"):
                self.manual_head.setText(
                    "Bu model doğrulanmış; bilgileri isterseniz güncelleyebilirsiniz.")
            else:
                self.manual_head.setText(
                    "Bu model doğrulanmamış. Kasa/EC bilgisini kontrol edin; "
                    "emin değilseniz güvenli modda kalın.")
        else:
            self.manual_head.setText(
                "Bu model uyumluluk veritabanında bulunamadı. Kasa/EC ailesini "
                "girebilir veya güvenli modda kalabilirsiniz.")
        self.ec_combo.setCurrentIndex(0)
        self.manual_ec_cb.setChecked(False)
        self._update_manual_warn()

    def _update_manual_warn(self, *_):
        data = self.report or {}
        backs = data.get("backends") or {}
        uw = backs.get("uniwill") or {}
        clv = backs.get("clevo") or {}
        uw_ok = bool(uw.get("available"))
        clv_ok = bool(clv.get("available"))
        choice = self.ec_combo.currentData()
        if self.manual_ec_cb.isChecked():
            if choice in ("ecmg_tongfang", "unknown") or (
                    choice == "auto" and not (uw_ok or clv_ok)):
                self.manual_warn.setText(
                    "Seçilen backend bu sürümde desteklenmiyor veya "
                    "algılanamadı; güvenli mod uygulanacak. Desteklenen "
                    "backend'ler: Uniwill (INOU0000) ve Clevo (tuxedo_io).")
            elif (choice == "uniwill" and not uw_ok) or (
                    choice == "clevo" and not clv_ok):
                self.manual_warn.setText(
                    "Seçilen backend canlı taramada doğrulanamadı; manuel "
                    "onayla deneysel yazım denenecek. Emin değilseniz kapatın.")
            elif not (self.model_entry and self.model_entry.get("verified")):
                self.manual_warn.setText(
                    "Model doğrulanmamış: fan/batarya/ekstra yazımları "
                    "deneysel olacak. Emin değilseniz güvenli modda kalın.")
            else:
                self.manual_warn.setText("")
        else:
            self.manual_warn.setText(
                "Güvenli mod: yalnızca CPU, RAPL, ekran, webcam, temizlik gibi "
                "genel özellikler açık; EC yazımları kapalı.")

    def _collect_user(self):
        return {
            "chassis": self.chassis_edit.text().strip(),
            "ec_family": self.ec_combo.currentData() or "auto",
            "confirm_ec": bool(self.manual_ec_cb.isChecked()),
            "safe_mode": False,
        }

    def _recompute_plan(self, extra=None):
        user = self._collect_user()
        if isinstance(extra, dict):
            user.update(extra)
        self.plan = build_hardware_plan(self.report, self.model_entry, user)
        self._render_summary()

    def _render_summary(self):
        plan = self.plan or {}
        caps = plan.get("caps") or {}
        ex = caps.get("extras") or {}
        mode_txt = {
            "full": "✅ Tam uyumlu",
            "experimental": "⚠️ Deneysel / manuel onaylı",
            "safe": "⛔ Güvenli mod",
        }.get(plan.get("mode"), "❓")
        def row(label, on):
            return f"<tr><td>{label}</td><td>{'✅ Açık' if on else '❌ Kapalı'}</td></tr>"
        ex_on = [k for k, v in ex.items() if v]
        html = [
            f"<h3>{mode_txt}</h3>",
            f"<p><b>Model:</b> {plan.get('product_name') or '?'} &nbsp; "
            f"<b>Kasa:</b> {plan.get('chassis') or '-'} &nbsp; "
            f"<b>Backend:</b> {plan.get('backend')} "
            f"(algılanan: {plan.get('detected_backend')})</p>",
            "<table cellspacing='4'>",
            row("Fan kontrolü", caps.get("fan_curve")),
            row("Batarya şarj limiti", caps.get("charge_limit")),
            row("Batarya şarj profili", caps.get("charge_profile")),
            row("Klavye RGB", caps.get("rgb")),
            row("Fiziksel mod tuşu", caps.get("mode_key")),
            f"<tr><td>Ekstralar</td><td>{'✅ ' + ', '.join(ex_on) if ex_on else '❌ Kapalı'}</td></tr>",
            f"<tr><td>Modüller</td><td>uniwill-laptop={'yüklenecek' if plan.get('kmod_uniwill') else 'hayır'}, "
            f"tuxedo_io={'yüklenecek' if plan.get('kmod_tuxedo_io') else 'hayır'}, "
            f"tuxedo_keyboard={'yüklenecek' if plan.get('kmod_tuxedo_keyboard') else 'hayır'}</td></tr>",
            "</table>",
        ]
        if plan.get("manual_override"):
            html.append("<p><b>Manuel risk onayı:</b> evet</p>")
        self.summary_lbl.setText("".join(html))
        warns = plan.get("warnings") or []
        self.summary_warn.setText(
            ("Uyarılar:\n• " + "\n• ".join(warns)) if warns else "")

    # ---- kaydet ----
    def _save_plan(self, extra=None, safe=False):
        if not isinstance(self.report, dict) or not self.report:
            return
        if safe:
            self.manual_ec_cb.setChecked(False)
            extra = dict(extra or {})
            extra["safe_mode"] = True
            extra["confirm_ec"] = False
        self._recompute_plan(extra)
        plan = self.plan
        if not self.app.helper.active:
            self.app.helper.start_job()
            self.summary_warn.setText(
                "Kaydetmek için root bağlantısı gerekli. Ekrandaki pkexec "
                "onayından sonra 'Kaydet ve Başla' düğmesine tekrar basın.")
            return
        conf = hardware_conf_text(plan)
        payload = base64.b64encode(conf.encode("utf-8")).decode("ascii")
        self.save_btn.setEnabled(False)
        self.safe_btn.setEnabled(False)
        self.app.helper.send(
            ["hardware", "apply", payload],
            cb=lambda lines: self._on_saved(lines, plan, conf))

    def _save_safe(self):
        self._save_plan(safe=True)

    def _on_saved(self, lines, plan, conf):
        self.save_btn.setEnabled(True)
        self.safe_btn.setEnabled(True)
        ok = any("Donanim profili kaydedildi" in str(l) for l in (lines or []))
        if not ok:
            self.summary_warn.setText(
                "Donanım profili kaydedilemedi. Root bağlantısını kontrol edip "
                "tekrar deneyin.")
            return
        report = dict(self.report or {})
        report["plan"] = plan
        report["plan_conf"] = conf
        report["saved_at"] = int(time.time())
        report["app_version"] = APP_VERSION
        report["model"] = {
            "id": (self.model_entry or {}).get("id"),
            "chassis": (self.model_entry or {}).get("chassis"),
            "verified": bool(self.model_entry and self.model_entry.get("verified")),
            "backend": (self.model_entry or {}).get("backend"),
        }
        save_hardware_report(report)
        self.app._hw_report = report
        self.app._hw_plan = plan
        self.app.settings["setup_done"] = True
        self.app.settings["hardware_backend"] = plan.get("backend")
        self.app.settings["hardware_mode"] = plan.get("mode")
        self.app.settings["hardware_checked_at"] = int(time.time())
        save_settings(self.app.settings)
        if not (plan.get("caps") or {}).get("mode_key"):
            self.app.settings["mode_key_enabled"] = False
            save_settings(self.app.settings)
        self.app.log(
            f"Donanım kurulumu tamamlandı: mod={plan.get('mode')} "
            f"backend={plan.get('backend')} kasa={plan.get('chassis') or '-'}")
        self.app.toast("Donanım kurulumu tamamlandı")
        self.app._refresh_capability_ui()
        if hasattr(self.app, "sync_autoprofile"):
            self.app.sync_autoprofile()
        self.accept()


class Main(QMainWindow):
    def _prepare_page_layout(self):
        if _safe_int(self.settings.get("page_layout", 0), 0, 99, 0) < 2:
            if "last_page" in self.settings:
                old = _safe_int(self.settings.get("last_page", 0), 0, 5, 0)
                self.settings["last_page"] = old + 1
            self.settings["page_layout"] = 2
            self.settings.setdefault("modes_onboarded", False)
            save_settings(self.settings)

    def __init__(self, start_hidden=False):
        super().__init__()
        self.setWindowTitle("Monster Kontrol Merkezi")
        self.setWindowIcon(app_icon())
        QApplication.instance().setWindowIcon(app_icon())
        self.resize(1080, 700)
        self.setMinimumSize(680, 560)
        self.helper = Helper(self)
        self.start_hidden = start_hidden
        self.settings = load_settings()
        self._hw_report = load_hardware_report()
        self._hw_plan = (self._hw_report.get("plan")
                         if isinstance(self._hw_report.get("plan"), dict) else None)
        self._setup_dialog = None
        self._prepare_page_layout()
        self.mode_caps = mode_caps_now()
        self.mode_store = modelib.load_store(PROFILES_FILE, self.settings,
                                             self.mode_caps)
        self.profiles = modelib.legacy_profiles(self.mode_store, self.mode_caps)
        self.mode_cards = {}
        self._mode_state = None
        self._last_mode_state_ts = None
        self._mode_apply_pending = False
        self._preview_active = False
        self._preview_until_ts = None
        self._preview_name = ""
        self._mode_shortcuts = []
        geo = self.settings.get("window_geometry")
        if isinstance(geo, str) and geo:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geo.encode("ascii")))
            except (ValueError, TypeError):
                pass
        self.last_settings = load_last_settings(self.settings)
        self.kbd = load_kbd_settings(self.settings)
        self._sync_kbd_from_conf(update_ui=False, persist=True)
        self._kbd_warned = False
        self.kbd_animation = str(self.settings.get("animation") or "")
        if self.kbd_animation not in ANIM_MODES:
            self.kbd_animation = ""
        self.tray_summary_action = None
        self._net = QNetworkAccessManager(self)
        self._update_reply = None
        self._download_reply = None
        self._checksum_reply = None
        self._update_meta = None
        self._update_asset = None
        self._update_checksums_url = None
        self._update_tmp = None
        self._update_portable_dir = None
        self._update_proc = None
        self._update_proc_log = []
        self._update_checked = False
        self._update_available = False
        self._update_busy = False
        self.nav_update_btn = None
        self._tray_update_action = None
        self._pending_autoprofile = None
        self._waiting = []          # root baglantisi kurulunca calisacak isler
        self._quitting = False
        self._tray_note_shown = False
        self._max_pl_w = None
        self._max_pl4_w = None
        self._cpu_title = None
        self._gpu_title = None
        self._pkg_w = None
        self._pkg_busy = False
        self._tick = 0
        self._profile_idx = -1
        self._anim_timer = None
        self._anim_hue = 0
        self._anim_breath = 0.0
        self._anim_mode = "rainbow"
        self._anim_t0 = 0.0
        self._active_curve = None
        self._curve_last_pct = None
        self._last_cpu_temp = None
        self._last_gpu_temp = None
        self._active_profile = None

        root = QWidget()
        root.setObjectName("rootRoot")
        self.setCentralWidget(root)
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        lay.addWidget(self._sidebar())

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(22, 18, 22, 28)
        bl.setSpacing(12)

        # ust baslik
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.page_title = QLabel("Modlar")
        self.page_title.setObjectName("pageTitle")
        self.page_sub = QLabel("Mod kartları — tek tıkla uygula")
        self.page_sub.setObjectName("pageSub")
        titles.addWidget(self.page_title)
        titles.addWidget(self.page_sub)
        head.addLayout(titles)
        head.addStretch()
        self.profile_lbl = QLabel("Mod: —")
        self.profile_lbl.setObjectName("pillInfo")
        self.profile_lbl.setToolTip("Etkin mod; Modlar sayfasından değiştirebilirsiniz.")
        head.addWidget(self.profile_lbl)
        self.pill = QLabel("● Root pasif")
        self.pill.setObjectName("pillBad")
        head.addWidget(self.pill)
        self.fs_btn = QPushButton("Tam ekran")
        self.fs_btn.setObjectName("segS")
        self.fs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fs_btn.setToolTip("Tam ekran (F11) — çıkmak için Esc")
        self.fs_btn.clicked.connect(self._toggle_fullscreen)
        head.addWidget(self.fs_btn)
        bl.addLayout(head)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._page_modes())
        self.stack.addWidget(self._page_monitor())
        self.stack.addWidget(self._page_controls())
        self.stack.addWidget(self._page_system())
        self.stack.addWidget(self._page_cleanup())
        self.stack.addWidget(self._page_update())
        self.stack.addWidget(self._page_log())
        bl.addWidget(self.stack, 1)
        lay.addWidget(body, 1)

        if os.environ.get("MONSTER_GUI_NO_ROOT") != "1" and not start_hidden:
            QTimer.singleShot(600, self.helper.start_job)
        self._restore_ui_from_last_settings()
        self._init_toast()
        self._refresh_mode_ui()
        self._refresh_capability_ui()
        self._init_tray()
        self._init_shortcuts()
        env_page = os.environ.get("MONSTER_GUI_PAGE")
        if env_page is not None:
            start = _safe_int(env_page, 0, 6, 0)
        elif (not start_hidden
              and not self.settings.get("modes_onboarded", False)):
            start = 0
        else:
            start = _safe_int(self.settings.get("last_page", 1), 0, 6, 1)
        self._skip_initial_page_save = bool(
            start == 0 and not start_hidden
            and not self.settings.get("modes_onboarded", False))
        btn = self.nav_group.button(start)
        if btn:
            btn.setChecked(True)
        self._initial_nav = True
        self._go(start)
        self._initial_nav = False
        self._skip_initial_page_save = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)
        self._curve_timer = QTimer(self)
        self._curve_timer.setInterval(3000)
        self._curve_timer.timeout.connect(self._curve_tick)
        # Webcam ve klavye ayarları GUI açılışında da uygulanır (root servisi olmasa bile).
        QTimer.singleShot(1800, self._webcam_apply_saved)
        QTimer.singleShot(500, self._kbd_apply_saved)
        # Açılışta sessiz güncelleme kontrolü (varsayılan açık).
        if self.settings.get("auto_update_check", True):
            QTimer.singleShot(4200, lambda: self._update_check(silent=True))
        self.refresh()
        QTimer.singleShot(300, self._suppress_tcc_shortcut)
        QTimer.singleShot(650, self._maybe_open_setup)
        if self.start_hidden and getattr(self, "tray", None) and self.tray.isVisible():
            self.tray.showMessage(APP_NAME, "Arka planda çalışıyor. Menü için simgeye sağ tıklayın.",
                                  QSystemTrayIcon.MessageIcon.Information, 3500)

    # ---------- merkezi bildirim ----------
    def _init_toast(self):
        self.toast_lbl = QLabel(self.centralWidget())
        self.toast_lbl.setObjectName("toast")
        self.toast_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toast_lbl.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self.toast_lbl.hide)

    def _place_toast(self):
        cw = self.centralWidget()
        y = cw.height() - self.toast_lbl.height() - 22
        self.toast_lbl.move(max(0, (cw.width() - self.toast_lbl.width()) // 2),
                            max(8, y))

    def toast(self, text, ok=True):
        if not self.isVisible() and getattr(self, "tray", None) and self.tray.isVisible():
            self.tray.showMessage(
                APP_NAME, text,
                QSystemTrayIcon.MessageIcon.Information if ok
                else QSystemTrayIcon.MessageIcon.Warning, 2500)
            return
        self.toast_lbl.setProperty("ok", "true" if ok else "false")
        self.toast_lbl.style().unpolish(self.toast_lbl)
        self.toast_lbl.style().polish(self.toast_lbl)
        self.toast_lbl.setText(text)
        self.toast_lbl.adjustSize()
        self._place_toast()
        self.toast_lbl.show()
        self.toast_lbl.raise_()
        self._toast_timer.start(1800)

    def showEvent(self, ev):
        super().showEvent(ev)
        if not getattr(self, "_mode_initial_scroll_done", False):
            self._mode_initial_scroll_done = True
            QTimer.singleShot(160, self._scroll_mode_into_view)
            QTimer.singleShot(650, self._scroll_mode_into_view)
        QTimer.singleShot(350, self._maybe_open_setup)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if getattr(self, "toast_lbl", None) and self.toast_lbl.isVisible():
            self._place_toast()
        if hasattr(self, "mode_grid"):
            self._layout_mode_cards()
        if hasattr(self, "_monitor_grid"):
            self._layout_monitor_cards()
        if hasattr(self, "page_sub"):
            self.page_sub.setVisible(self.width() >= 820)
        hint_wide = self.width() >= 900
        if (hasattr(self, "mode_status_lbl")
                and getattr(self, "_status_hint_wide", None) != hint_wide):
            self._status_hint_wide = hint_wide
            self._refresh_mode_ui()

    # ---------- sistem tepsisi (arka plan) ----------
    def _init_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(f"{APP_NAME} — Monster Kontrol Merkezi")
        self.tray.activated.connect(self._tray_activated)
        self.tray_menu = QMenu(self)
        self._rebuild_tray_menu()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        else:
            self.tray.hide()

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def show_window(self):
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        if (os.environ.get("MONSTER_GUI_NO_ROOT") != "1"
                and not self.helper.active
                and self.helper.state() == QProcess.ProcessState.NotRunning):
            QTimer.singleShot(250, self.helper.start_job)

    def _color_icon(self, color):
        pm = QPixmap(16, 16)
        pm.fill(QColor(color))
        return QIcon(pm)

    def _update_kb_status(self):
        if not hasattr(self, "kb_status"):
            return
        d = kbd_led_dir()
        if not d:
            self.kb_status.setText("Klavye LED arayüzü bulunamadı.")
            return
        mx = _safe_int(rread(os.path.join(d, "max_brightness")) or 4, 1, 4096, 4)
        bri = _safe_int(rread(os.path.join(d, "brightness")) or 0, 0, 4096, 0)
        pct = bri * 100 // mx if mx else 0
        col = rread(os.path.join(d, "multi_intensity")) or "-"
        anim = ""
        if self._anim_timer and self.kbd_animation in ANIM_MODES:
            anim = " · animasyon: " + ANIM_LABELS[ANIM_MODES.index(self.kbd_animation)]
        warn = "" if os.access(os.path.join(d, "brightness"), os.W_OK) else \
            " · yazma izni yok (root gerekli)"
        self.kb_status.setText(
            f"Aktif: %{pct} ({bri}/{mx}) · R G B: {col}{anim}{warn}")

    def _update_tray_summary(self):
        if not getattr(self, "tray_summary_action", None):
            return
        c = self._last_cpu_temp
        if c is None:
            c = coretemp_max()
        fans = []
        hw = uniwill_hwmon()
        if hw:
            for i in (1, 2):
                v = rread(os.path.join(hw, f"fan{i}_input"))
                if v and v.isdigit():
                    fans.append(int(v))
        cap = rread(BAT + "/capacity")
        parts = []
        active_id = self.mode_store.get("active", modelib.AUTO_ID)
        if active_id == modelib.AUTO_ID:
            st = self._read_mode_state()
            res = (st.get("resolved") if isinstance(st, dict)
                   and st.get("active") == modelib.AUTO_ID else None)
            mode_name = ("Otomatik → " + (self._mode_name(res) or res)) if res else "Otomatik"
        else:
            mode_name = self._mode_name(active_id) or active_id
        if mode_name:
            parts.append(f"Mod {mode_name}")
        if c is not None:
            parts.append(f"CPU {c:.0f}°C")
        if fans:
            parts.append(f"Fan {sum(fans) // len(fans)} rpm")
        if cap:
            parts.append(f"Batarya %{cap}")
        if awake_status_py().get("active"):
            parts.append("Ekran açık")
        text = "  ·  ".join(parts) if parts else "OpenMonster"
        self.tray_summary_action.setText(text)
        if getattr(self, "tray", None):
            self.tray.setToolTip(f"{APP_NAME} — {text}")

    def _rebuild_tray_menu(self):
        m = self.tray_menu
        m.clear()
        self.tray_summary_action = m.addAction("OpenMonster")
        self.tray_summary_action.setEnabled(False)
        m.addSeparator()
        m.addAction("Kontrol merkezini aç", self.show_window)
        m.addAction("Modlar ekranı", self._open_modes_page)
        m.addAction("Root bağlantısını kur / yenile", self.helper.start_job)
        m.addSeparator()

        mm = m.addMenu("Modlar")
        active_id = self.mode_store.get("active", modelib.AUTO_ID)
        auto_act = mm.addAction("Otomatik")
        auto_act.setCheckable(True)
        auto_act.setChecked(active_id == modelib.AUTO_ID)
        auto_act.triggered.connect(lambda _=False: self.select_mode(modelib.AUTO_ID))
        mm.addSeparator()
        idx = 0
        for mode in self.mode_store.get("modes", []):
            mid = mode.get("id")
            if not mid:
                continue
            label = mode.get("name", "Mod")
            if idx < 9:
                label += f"\tCtrl+Alt+{idx + 1}"
            idx += 1
            act = mm.addAction(label)
            act.setCheckable(True)
            act.setChecked(active_id == mid)
            act.triggered.connect(
                lambda _=False, mode_id=mid: self.select_mode(mode_id))
            mm.addAction(act)
        m.addAction("EC otomatik fan", self.fan_ec_auto)
        m.addSeparator()
        m.addAction("RAM temizle", self.tray_clean_ram)
        m.addAction("Sistem temizle", self.tray_clean_system)

        km = m.addMenu("Klavye rengi")
        cur_color = list(self.kbd.get("color", [255, 255, 255]))
        for name, rgb in (("Beyaz", (255, 255, 255)), ("Mavi", (0, 80, 255)),
                          ("Yeşil", (0, 255, 0)), ("Kırmızı", (255, 40, 40)),
                          ("Turkuaz", (0, 220, 255)), ("Mor", (200, 0, 255))):
            act = km.addAction(self._color_icon(QColor(*rgb)), name)
            act.setCheckable(True)
            act.setChecked(cur_color == list(rgb))
            act.triggered.connect(
                lambda _=False, r=rgb[0], g=rgb[1], b=rgb[2], nm=name:
                self.set_kbd_color(r, g, b, nm, tray=True))
        km.addSeparator()
        km.addAction("Kapat", lambda: self.set_kbd_brightness(0, tray=True))

        am = m.addMenu("Klavye animasyonu")
        labels = ("Gökkuşağı", "Nefes", "Kalp atışı", "Ateş", "Renk geçişi", "Çakar")
        for label, mode in zip(labels, self.ANIM_MODES):
            act = am.addAction(label)
            act.setCheckable(True)
            act.setChecked(bool(self._anim_timer and self.kbd_animation == mode))
            act.triggered.connect(lambda _=False, md=mode, lb=label:
                                  self._start_anim(md, lb))
        am.addSeparator()
        am.addAction("Durdur", lambda: self._stop_anim())

        awm = m.addMenu("Ekranı açık tut")
        for label, mins in (("30 dakika", 30), ("1 saat", 60),
                            ("2 saat", 120), ("3 saat", 180)):
            act = awm.addAction(label)
            act.triggered.connect(lambda _=False, mins=mins:
                                  self.start_awake(mins, tray=True))
        awm.addSeparator()
        awm.addAction("Durdur", lambda: self.stop_awake(tray=True))

        m.addSeparator()
        auto = m.addAction("Açılışta arka planda başlat")
        auto.setCheckable(True)
        auto.setChecked(autostart_enabled())
        auto.triggered.connect(self._toggle_autostart)
        self._tray_update_action = m.addAction(
            "Güncelleme •" if self._update_available else "Güncelleme kontrol et",
            self._open_update_page)
        m.addAction(QIcon(_project_or_system("assets", "github.svg")),
                    "GitHub deposu", self._open_github)
        m.addAction(f"Hakkında · v{APP_VERSION}", self._about)
        m.addSeparator()
        m.addAction("Çıkış", self.quit_app)
        self.tray.setContextMenu(m)

    def _open_github(self):
        QDesktopServices.openUrl(QUrl("https://github.com/talhayksk/openmonster"))

    def _open_update_page(self):
        self.show_window()
        btn = self.nav_group.button(5)
        if btn:
            btn.setChecked(True)
        self._go(5)

    def _toggle_autostart(self, checked):
        if set_autostart(checked):
            self.toast("Açılışta arka planda başlayacak" if checked
                       else "Otomatik başlatma kapatıldı")
        else:
            self.toast("Otomatik başlatma ayarlanamadı", ok=False)
        self._rebuild_tray_menu()

    def _about(self):
        show_message(
            self, f"{APP_NAME} hakkında",
            f"<b>{APP_NAME}</b> v{APP_VERSION}<br>"
            "Monster/Uniwill laptoplar için Linux kontrol merkezi.<br><br>"
            "Fan, klavye RGB, batarya limiti, CPU güç limitleri, webcam, sistem "
            "temizliği ve GitHub güncellemeleri tek yerden.<br><br>"
            "Modlar: fan, güç limitleri, CPU, ekran, klavye, pil şarj profili ve "
            "sistem ekstralarını tek tıkla uygulayan kartlar (Ctrl+Alt+1–9).<br><br>"
            "Kalıcı ayarlar: root servisi açılışta ve AC/pil değişiminde "
            "seçili modu otomatik uygular.<br><br>"
            f"<a href='https://github.com/talhayksk/openmonster'>"
            "github.com/talhayksk/openmonster</a>")

    def run_root(self, args, title=None, cb=None):
        """Root gerektiren islemi baglanti varsa hemen, yoksa baglaninca calistir."""
        if self.helper.active:
            self.helper.send(args, title, cb=cb)
            return
        self._waiting.append(([str(a) for a in args], title, cb))
        self.log("İşlem kuyruğa alındı; root bağlantısı kurulunca çalışacak.")
        if self.helper.state() == QProcess.ProcessState.NotRunning:
            self.helper.start_job()

    def _flush_waiting(self):
        waiting, self._waiting = self._waiting, []
        for args, title, cb in waiting:
            self.helper.send(args, title, cb=cb)

    # ---------- kalıcı otomatik ayarlar ----------
    def _profile_runtime(self, prof):
        """Profil yüzdesini, açılışta doğrudan yazılacak watt değerine çevir."""
        power = _safe_int(prof.get("power", 0), 0, 100)
        pl4 = _safe_int(prof.get("pl4", 0), 0, 100)
        max1 = rapl_max_w("long_term") or self._max_pl_w or 0
        max4 = rapl_max_w("peak_power") or self._max_pl4_w or 0
        pl1 = max(5, int(round(max1 * power / 100.0))) if power > 0 and max1 else 0
        pl4w = max(5, int(round(max4 * pl4 / 100.0))) if pl4 > 0 and max4 else 0
        mode = prof.get("fan_mode", "manual")
        if mode not in ("manual", "curve", "auto"):
            mode = "manual"
        return {
            "name": str(prof.get("name", ""))[:64].replace("\n", " "),
            "fan_mode": mode,
            "fan": _safe_int(prof.get("fan", 0), 0, 100),
            "curve": normalize_curve(prof.get("curve")),
            "pl1_w": pl1,
            "pl2_w": pl1,
            "pl4_w": pl4w,
            "brightness": _safe_int(prof.get("brightness", 0), 0, 100),
            "governor": prof.get("governor", "")
            if prof.get("governor") in ("performance", "powersave") else "",
            "epp": prof.get("epp", "")
            if prof.get("epp") in ("default", "performance", "balance_performance",
                                   "balance_power", "power") else "",
            "max_freq": _safe_int(prof.get("max_freq", 0), 0, 100),
            "cores": _safe_int(prof.get("cores", 0), 0, 1024),
        }

    def _last_present(self):
        p = self.last_settings
        return bool(p.get("fan_mode") or p.get("pl1_w") or p.get("pl2_w")
                    or p.get("pl4_w") or p.get("brightness") or p.get("governor")
                    or p.get("epp") or p.get("max_freq") or p.get("cores"))

    def _append_autoprofile(self, lines, prefix, data):
        def clean(value):
            return str(value if value is not None else "").replace("\n", " ").replace("\r", " ")

        lines.append(f"{prefix}_name={clean(data.get('name', ''))}")
        mode = data.get("fan_mode", "")
        lines.append(f"{prefix}_fan_mode={mode}")
        if mode == "curve":
            curve = normalize_curve(data.get("curve"))
            lines.append(f"{prefix}_curve=" + ",".join(f"{t}:{p}" for t, p in curve))
        lines.append(f"{prefix}_fan={_safe_int(data.get('fan', 0), 0, 100)}")
        for key in ("pl1_w", "pl2_w", "pl4_w"):
            lines.append(f"{prefix}_{key}={_safe_int(data.get(key, 0), 0, 500)}")
        lines.append(f"{prefix}_brightness={_safe_int(data.get('brightness', 0), 0, 100)}")
        lines.append(f"{prefix}_governor={clean(data.get('governor', ''))}")
        lines.append(f"{prefix}_epp={clean(data.get('epp', ''))}")
        lines.append(f"{prefix}_max_freq={_safe_int(data.get('max_freq', 0), 0, 100)}")
        lines.append(f"{prefix}_cores={_safe_int(data.get('cores', 0), 0, 1024)}")

    def _build_autoprofile(self):
        return modelib.compile_runtime(self.mode_store, self.settings)

    def sync_autoprofile(self, apply_now=False):
        """Ayarlari root yardimcisina base64 olarak gonder; servis mtime ile alir."""
        try:
            text = self._build_autoprofile()
        except (OSError, TypeError, ValueError) as exc:
            self.log(f"Otomatik ayar dosyası hazırlanamadı: {exc}")
            return
        self._pending_autoprofile = text
        if not self.helper.active:
            return
        payload = base64.b64encode(text.encode("utf-8")).decode("ascii")
        self.helper.send(["sysconfig", payload])
        if (apply_now or self._mode_apply_pending) and not self._service_active_now():
            self.helper.send(["autoprofile", "--once"])
        self._pending_autoprofile = None

    def _sync_last_mode_to_store(self, activate=True):
        """Son manuel ayarları u:last-v1 moduna yansıt ve gerekirse etkinleştir."""
        caps = self.mode_caps
        modes = self.mode_store.setdefault("modes", [])
        mode = next((m for m in modes if m.get("id") == "u:last-v1"), None)
        created = False
        if mode is None:
            mode = {
                "id": "u:last-v1", "name": "Son ayarlar",
                "description": "Kontrol kartlarından yapılan son manuel ayarlar",
                "icon": "custom", "color": "#64748b", "tags": ["manuel"],
                "builtin": False, "customized": False,
                "keyboard": None, "battery": None, "extras": None,
            }
            modes.append(mode)
            created = True
        core = modelib.mode_from_last_settings(self.last_settings, caps)
        mode.update(core)
        if activate:
            self.mode_store["active"] = "u:last-v1"
        self.mode_store = modelib.normalize_store(self.mode_store, caps)
        modelib.save_store(PROFILES_FILE, self.mode_store)
        return created

    def _save_last_settings(self, updates, manual=True):
        self.last_settings.update(updates)
        if not self.last_settings.get("name"):
            self.last_settings["name"] = "Son ayarlar"
        self.settings["last_settings"] = dict(self.last_settings)
        self._sync_last_mode_to_store(activate=bool(manual))
        active = self.mode_store.get("active", "auto")
        self.settings["manual_mode"] = (active != "auto")
        self.settings["auto_profiles"] = (active == "auto")
        if not save_settings(self.settings):
            self.toast("Ayarlar dosyası yazılamadı", ok=False)
        self.profiles = modelib.legacy_profiles(self.mode_store, self.mode_caps)
        self._rebuild_mode_cards()
        self._rebuild_profile_buttons()
        if hasattr(self, "tray_menu"):
            self._rebuild_tray_menu()
        self.sync_autoprofile()

    # ---------- klavye kalıcı ayarları ----------
    def _persist_kbd(self):
        self.settings["kbd"] = {
            "brightness": int(self.kbd.get("brightness", 100)),
            "color": list(self.kbd.get("color", [255, 255, 255])),
        }
        save_settings(self.settings)
        r, g, b = self.kbd.get("color", [255, 255, 255])
        text = (
            "# OpenMonster klavye ayarlari (video grubu yazabilir)\n"
            f"kbd_brightness={int(self.kbd.get('brightness', 100))}\n"
            f"kbd_color_r={int(r)}\n"
            f"kbd_color_g={int(g)}\n"
            f"kbd_color_b={int(b)}\n"
        )
        try:
            with open(KBD_CONFIG_FILE, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as exc:
            self.log(f"Klavye ayar dosyası yazılamadı ({KBD_CONFIG_FILE}): {exc}")

    def _sync_kbd_from_conf(self, update_ui=True, persist=False):
        """kbd.conf'u tek dogruluk kaynagi olarak GUI ayarlarina isle."""
        kc = kbd_conf_read_file()
        changed = False
        if kc["brightness"] is not None and kc["brightness"] != self.kbd.get("brightness"):
            self.kbd["brightness"] = kc["brightness"]
            changed = True
        if kc["color"] is not None and list(kc["color"]) != list(self.kbd.get("color", [])):
            self.kbd["color"] = list(kc["color"])
            changed = True
        if changed and persist:
            self.settings["kbd"] = {
                "brightness": int(self.kbd.get("brightness", 100)),
                "color": list(self.kbd.get("color", [255, 255, 255])),
            }
            save_settings(self.settings)
        if changed and update_ui:
            pct = int(self.kbd.get("brightness", 100))
            if hasattr(self, "kb_slider"):
                self.kb_slider.blockSignals(True)
                self.kb_slider.setValue(pct)
                self.kb_slider.blockSignals(False)
            if hasattr(self, "kb_val"):
                self.kb_val.setText(f"%{pct}")
        return changed

    def _kbd_apply_saved(self):
        self._sync_kbd_from_conf(update_ui=True, persist=True)
        if self.kbd_animation in ANIM_MODES:
            self._start_anim(self.kbd_animation,
                             ANIM_LABELS[ANIM_MODES.index(self.kbd_animation)],
                             persist=False)
            return
        kbd_apply_direct(color=tuple(self.kbd.get("color", [255, 255, 255])),
                         pct=int(self.kbd.get("brightness", 100)))

    def _set_saved_animation(self, mode):
        self.kbd_animation = mode if mode in ANIM_MODES else ""
        if self.kbd_animation:
            self.settings["animation"] = self.kbd_animation
        else:
            self.settings.pop("animation", None)
        save_settings(self.settings)

    def _kbd_root_fallback(self, args, extra_args, title):
        self.run_root(args, title)
        if extra_args:
            self.run_root(extra_args, title)

    def set_kbd_color(self, r, g, b, name=None, tray=False):
        if self._anim_timer:
            self._stop_anim(quiet=True)
        self._set_saved_animation("")
        r, g, b = (max(0, min(255, int(x))) for x in (r, g, b))
        pct = int(self.kbd.get("brightness", 100))
        if pct <= 0:
            pct = 100
        self.kbd["color"] = [r, g, b]
        self.kbd["brightness"] = pct
        if hasattr(self, "kb_slider"):
            self.kb_slider.blockSignals(True)
            self.kb_slider.setValue(pct)
            self.kb_slider.blockSignals(False)
        if hasattr(self, "kb_val"):
            self.kb_val.setText(f"%{pct}")
        self._persist_kbd()
        title = f"Klavye {name}" if name else "Klavye rengi"
        if kbd_apply_direct(color=(r, g, b), pct=pct):
            self._kbd_warned = False
            self.log(f"[{title}] R={r} G={g} B={b} (%{pct})")
            self._update_kb_status()
            if tray:
                self.toast(f"✓ {title}", ok=True)
        else:
            self.log(f"{title}: doğrudan LED yazılamadı, root yardımcısı deneniyor.")
            self._kbd_root_fallback(["kbd", "color", r, g, b], ["kbd", pct], title)

    def set_kbd_brightness(self, pct, name=None, tray=False):
        if self._anim_timer:
            self._stop_anim(quiet=True)
        self._set_saved_animation("")
        pct = max(0, min(100, int(pct)))
        self.kbd["brightness"] = pct
        if hasattr(self, "kb_slider"):
            self.kb_slider.blockSignals(True)
            self.kb_slider.setValue(pct)
            self.kb_slider.blockSignals(False)
        if hasattr(self, "kb_val"):
            self.kb_val.setText(f"%{pct}")
        self._persist_kbd()
        title = name or "Klavye parlaklık"
        if kbd_apply_direct(pct=pct):
            self._kbd_warned = False
            self.log(f"[{title}] %{pct}")
            self._update_kb_status()
            if tray:
                self.toast(f"✓ {title}", ok=True)
        else:
            self.log(f"{title}: doğrudan LED yazılamadı, root yardımcısı deneniyor.")
            self._kbd_root_fallback(["kbd", pct], None, title)

    def _restore_ui_from_last_settings(self):
        """Kayitli son ayarlari acilista arayuz kontrollerine yansit."""
        raw = self.settings.get("last_settings")
        if not isinstance(raw, dict):
            return
        ls = self.last_settings or {}

        def positive(key, lo, hi):
            try:
                val = int(ls.get(key, 0))
            except (TypeError, ValueError):
                return 0
            return max(lo, min(hi, val)) if val > 0 else 0

        fan = positive("fan", 0, 100)
        if fan and hasattr(self, "fan_slider"):
            self.fan_slider.setValue(fan)
            self.fan_val.setText(f"%{fan}")
        for attr, key in (("pl1_spin", "pl1_w"), ("pl2_spin", "pl2_w"),
                          ("pl4_spin", "pl4_w")):
            v = positive(key, 5, 255)
            if v and hasattr(self, attr):
                getattr(self, attr).setValue(v)
        if hasattr(self, "cpu_gov"):
            gov = ls.get("governor")
            if gov in ("performance", "powersave"):
                idx = self.cpu_gov.findData(gov)
                if idx >= 0:
                    self.cpu_gov.setCurrentIndex(idx)
        if hasattr(self, "cpu_epp"):
            epp = ls.get("epp")
            if epp in ("default", "performance", "balance_performance",
                       "balance_power", "power"):
                idx = self.cpu_epp.findData(epp)
                if idx >= 0:
                    self.cpu_epp.setCurrentIndex(idx)
        mf = positive("max_freq", 20, 100)
        if mf and hasattr(self, "cpu_maxfreq"):
            self.cpu_maxfreq.setValue(mf)
        cores = positive("cores", 1, 1024)
        if cores and hasattr(self, "cpu_cores"):
            self.cpu_cores.setValue(min(cores, cpu_total_count()))

    def _display_apply(self):
        pct = self.display_slider.value()
        self._cmd(["display", "brightness", pct], "Ekran parlaklığı")
        self._save_last_settings({"name": "Manuel ekran", "brightness": pct}, manual=True)

    def tray_clean_ram(self):
        self.run_root(["cleanup", "ram"], None, cb=self._ram_done)

    def tray_clean_system(self):
        self.run_cleanup(keys=["cache", "thumb", "trash", "pkg", "journal", "syscache"])

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_F11:
            self._toggle_fullscreen()
            return
        if ev.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self.showNormal()
            return
        super().keyPressEvent(ev)

    def quit_app(self):
        self._quitting = True
        self._save_window_state()
        self._stop_anim(clear_saved=False)
        self._webcam_stop_preview()
        try:
            if self.helper.state() != QProcess.ProcessState.NotRunning:
                self.helper.write(b"quit\n")
                self.helper.waitForFinished(400)
                if self.helper.state() != QProcess.ProcessState.NotRunning:
                    self.helper.kill()
        except (OSError, RuntimeError):
            pass
        if hasattr(self, "tray"):
            self.tray.hide()
        QApplication.instance().quit()

    # ---------- sidebar ----------
    def _sidebar(self):
        s = QFrame()
        s.setObjectName("sidebar")
        s.setFixedWidth(200)
        l = QVBoxLayout(s)
        l.setContentsMargins(14, 20, 14, 16)
        l.setSpacing(6)

        brandrow = QHBoxLayout()
        brandrow.setSpacing(9)
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(34, 34))
        logo.setFixedSize(34, 34)
        brandbox = QVBoxLayout()
        brandbox.setSpacing(0)
        brand = QLabel("MONSTER")
        brand.setObjectName("brand")
        sub = QLabel("KONTROL MERKEZİ")
        sub.setObjectName("brandsub")
        brandbox.addWidget(brand)
        brandbox.addWidget(sub)
        brandrow.addWidget(logo)
        brandrow.addLayout(brandbox)
        brandrow.addStretch()
        l.addLayout(brandrow)
        l.addSpacing(22)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        names = ["Modlar", "İzleme", "Kontroller", "Sistem", "Temizlik",
                 "Güncelleme", "Çıktı"]
        for i, name in enumerate(names):
            kind = NAV_ICON_KINDS[i]
            b = QPushButton(name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setIcon(nav_icon(kind, C_MUTED))
            b.setIconSize(QSize(22, 22))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, idx=i: self._go(idx))
            b.toggled.connect(
                lambda checked, btn=b, k=kind:
                btn.setIcon(nav_icon(k, "#9cc2ff" if checked else C_MUTED)))
            b.setToolTip(
                f"{name} sayfasını aç (Ctrl+{i + 1}) · "
                "Ctrl+Alt+sayı mod uygular")
            self.nav_group.addButton(b, i)
            l.addWidget(b)
            if i == 0:
                b.setChecked(True)
            if i == 5:
                self.nav_update_btn = b
        l.addStretch()

        gh = QPushButton(" GitHub")
        gh.setObjectName("ghost")
        gh.setIcon(QIcon(_project_or_system("assets", "github.svg")))
        gh.setIconSize(QSize(18, 18))
        gh.setCursor(Qt.CursorShape.PointingHandCursor)
        gh.setToolTip("GitHub deposunu aç: github.com/talhayksk/openmonster")
        gh.clicked.connect(self._open_github)
        l.addWidget(gh)

        self.autostart_cb = QCheckBox("Açılışta arka planda")
        self.autostart_cb.setChecked(autostart_enabled())
        self.autostart_cb.setToolTip("Oturum açıldığında sistem tepsisinde başlat")
        self.autostart_cb.toggled.connect(self._toggle_autostart)
        l.addWidget(self.autostart_cb)

        self.connect_btn = QPushButton("Root'a bağlan")
        self.connect_btn.setObjectName("ghost")
        self.connect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_btn.setToolTip(
            "Fan/EC/paket işlemleri için tek seferlik yönetici şifresi ister. "
            "Klavye ve izleme şifresiz çalışır.")
        self.connect_btn.clicked.connect(self.helper.start_job)
        l.addWidget(self.connect_btn)
        note = QLabel("Şifre yalnızca bir kez sorulur.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        l.addWidget(note)
        return s

    def _init_shortcuts(self):
        self._shortcuts = []
        for i in range(7):
            sc = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            sc.activated.connect(lambda idx=i: self._go(idx))
            self._shortcuts.append(sc)
        for seq, fn in (("F5", self.refresh), ("Ctrl+Q", self.quit_app)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(fn)
            self._shortcuts.append(sc)

    def _save_window_state(self):
        try:
            geo = bytes(self.saveGeometry().toBase64()).decode("ascii")
        except (ValueError, TypeError):
            return
        if self.settings.get("window_geometry") != geo:
            self.settings["window_geometry"] = geo
            save_settings(self.settings)

    def _go(self, idx):
        idx = max(0, min(6, int(idx)))
        prev = self.stack.currentIndex()
        if (prev == 0 and idx != 0
                and not getattr(self, "_initial_nav", False)
                and not self.settings.get("modes_onboarded", False)):
            self.settings["modes_onboarded"] = True
            save_settings(self.settings)
        # Kamera yalnızca webcam/system sayfasındayken açık kalsın (gizlilik).
        if idx != 3:
            self._webcam_stop_preview()
        self.stack.setCurrentIndex(idx)
        if (self.settings.get("last_page") != idx
                and not os.environ.get("MONSTER_GUI_PAGE")
                and not getattr(self, "_skip_initial_page_save", False)):
            self.settings["last_page"] = idx
            save_settings(self.settings)
        # Programatik gezinmede de menü seçimini senkron tut.
        if hasattr(self, "nav_group"):
            btn = self.nav_group.button(idx)
            if btn is not None:
                if not btn.isChecked():
                    btn.setChecked(True)
                if self.isVisible() and not btn.hasFocus():
                    btn.setFocus(Qt.FocusReason.OtherFocusReason)
        self.page_title.setText(
            ["Modlar", "İzleme", "Kontroller", "Sistem", "Temizlik",
             "Güncelleme", "Çıktı"][idx])
        self.page_sub.setText([
            "Mod kartları — tek tıkla uygula",
            "Canlı durum — 2 saniyede bir yenilenir",
            "Fan, klavye ışığı, batarya, güç ve ekran denetimleri",
            "Disk sağlığı, webcam ayarları ve sistem ekstraları",
            "RAM, paket önbelleği, journal ve kullanıcı önbellekleri",
            "GitHub sürümlerini denetle, indir ve kur",
            "Root işlemlerinin günlüğü",
        ][idx])
        self._update_section_subtitle()
        if (idx == 5 and not self._update_checked
                and not self._update_busy):
            QTimer.singleShot(350, lambda: self._update_check(silent=False))

    # ---------- mod kartları / v2 profiller ----------
    def _mode_by_id(self, mid):
        if mid == modelib.AUTO_ID:
            return dict(modelib.AUTO_MODE)
        for m in self.mode_store.get("modes", []):
            if m.get("id") == mid:
                return m
        return None

    def _mode_name(self, mid):
        mode = self._mode_by_id(mid) if mid else None
        return mode.get("name") if mode else None

    def _mode_summary(self, mode):
        if mode.get("id") == modelib.AUTO_ID:
            rules = {r.get("when"): r for r in
                     ((self.mode_store.get("auto") or {}).get("rules") or [])}
            parts = []
            for key, label in (("ac", "AC"), ("bat", "Pil"), ("game", "Oyun")):
                r = rules.get(key)
                nm = self._mode_name(r.get("mode")) if r else None
                if nm:
                    parts.append(f"{label}→{nm}")
            return " · ".join(parts) or "Koşullara göre"
        parts = []
        fan = mode.get("fan")
        if isinstance(fan, dict):
            fm = fan.get("mode")
            if fm == "ec_auto":
                parts.append("EC otomatik")
            elif fm == "curve":
                parts.append("Eğri fan")
            elif fm == "manual":
                parts.append(f"Fan %{fan.get('pct', 0)}")
        power = mode.get("power")
        if isinstance(power, dict) and power.get("pl1_w"):
            parts.append(f"{power['pl1_w']} W")
        cpu = mode.get("cpu")
        if isinstance(cpu, dict) and cpu.get("governor"):
            gov = str(cpu["governor"])
            parts.append({"powersave": "Düşük güç",
                          "performance": "Performans"}.get(gov, gov))
        return " · ".join(parts) if parts else "Seçili ayarlar"

    def _read_mode_state(self):
        try:
            with open(MODE_STATE_FILE, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None

    def _make_preview_chip(self):
        box = QFrame()
        box.setObjectName("previewBox")
        bl = QHBoxLayout(box)
        bl.setContentsMargins(10, 2, 4, 2)
        bl.setSpacing(6)
        lbl = QLabel("")
        lbl.setObjectName("previewText")
        btn = QPushButton("Bitir")
        btn.setObjectName("previewStop")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip("Önizlemeyi bitir ve kayıtlı moda dön")
        btn.clicked.connect(self._clear_mode_preview)
        bl.addWidget(lbl)
        bl.addWidget(btn)
        box.hide()
        return box, lbl, btn

    def _page_modes(self):
        content = QWidget()
        content.setObjectName("pageBody")
        l = QVBoxLayout(content)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.mode_status_bar = QFrame()
        self.mode_status_bar.setObjectName("modeStatusBar")
        sb = QHBoxLayout(self.mode_status_bar)
        sb.setContentsMargins(12, 6, 12, 6)
        sb.setSpacing(6)
        self.mode_status_lbl = QLabel("Seçili mod yükleniyor…")
        self.mode_status_lbl.setObjectName("modeStatusText")
        self.mode_status_lbl.setWordWrap(True)
        sb.addWidget(self.mode_status_lbl, 1)
        top.addWidget(self.mode_status_bar, 1)
        (self.modes_preview_box, self.modes_preview_lbl,
         self.preview_stop_btn) = self._make_preview_chip()
        top.addWidget(self.modes_preview_box)
        self.mode_new_btn = QPushButton("＋ Yeni mod")
        self.mode_new_btn.setObjectName("secondary")
        self.mode_new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode_new_btn.setAccessibleName("Yeni mod oluştur")
        self.mode_new_btn.clicked.connect(lambda: self._open_mode_editor(None))
        top.addWidget(self.mode_new_btn)
        l.addLayout(top)

        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        self.mode_key_cb = QCheckBox("Fiziksel mod tuşu ile sırayla geçiş")
        self.mode_key_cb.setToolTip(
            "Klavyedeki gösterge (fan) tuşuna her basışta Modlar "
            "ekranındaki modları sırayla uygular; Otomatik dahil değildir.")
        self.mode_key_cb.setAccessibleName(
            "Fiziksel mod tuşu ile modlar arasında sırayla geçiş")
        self.mode_key_cb.setChecked(
            bool(self.settings.get("mode_key_enabled", True)))
        self.mode_key_cb.toggled.connect(self._mode_key_toggled)
        key_row.addWidget(self.mode_key_cb)
        key_row.addStretch()
        l.addLayout(key_row)
        self.compat_banner = QLabel("")
        self.compat_banner.setObjectName("compatBanner")
        self.compat_banner.setWordWrap(True)
        self.compat_banner.hide()
        l.addWidget(self.compat_banner)

        self.auto_banner = Card()
        self.auto_banner.setObjectName("autoBanner")
        bl = QHBoxLayout(self.auto_banner)
        bl.setContentsMargins(16, 12, 14, 12)
        bl.setSpacing(12)
        auto_icon = QLabel()
        auto_icon.setFixedSize(32, 32)
        auto_icon.setPixmap(mode_color_icon(
            modelib.AUTO_MODE["color"], "auto", 32).pixmap(32, 32))
        bl.addWidget(auto_icon, 0, Qt.AlignmentFlag.AlignTop)
        tv = QVBoxLayout()
        tv.setSpacing(2)
        self.auto_banner_title = QLabel("Otomatik")
        self.auto_banner_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        self.auto_banner_rules = QLabel("")
        self.auto_banner_rules.setObjectName("muted")
        self.auto_banner_rules.setWordWrap(True)
        self.auto_banner_now = QLabel("")
        self.auto_banner_now.setObjectName("muted")
        tv.addWidget(self.auto_banner_title)
        tv.addWidget(self.auto_banner_rules)
        tv.addWidget(self.auto_banner_now)
        bl.addLayout(tv, 1)
        self.auto_banner_badge = QLabel("● Aktif")
        self.auto_banner_badge.setObjectName("modeBadge")
        self.auto_banner_badge.hide()
        bl.addWidget(self.auto_banner_badge, 0, Qt.AlignmentFlag.AlignTop)
        bv = QVBoxLayout()
        bv.setSpacing(6)
        self.auto_select_btn = QPushButton("Otomatik modu seç")
        self.auto_select_btn.setObjectName("modeApply")
        self.auto_select_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_select_btn.setAccessibleName("Otomatik modu seç")
        self.auto_select_btn.clicked.connect(
            lambda: self.select_mode(modelib.AUTO_ID))
        self.auto_rules_btn = QPushButton("Kuralları düzenle")
        self.auto_rules_btn.setObjectName("modeApply")
        self.auto_rules_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_rules_btn.setAccessibleName("Otomatik mod kurallarını düzenle")
        self.auto_rules_btn.clicked.connect(self._open_auto_rules_editor)
        bv.addWidget(self.auto_select_btn)
        bv.addWidget(self.auto_rules_btn)
        bl.addLayout(bv)
        l.addWidget(self.auto_banner)

        self.mode_grid_host = QWidget()
        self.mode_grid_host.setObjectName("modeGridHost")
        self.mode_grid = QGridLayout(self.mode_grid_host)
        self.mode_grid.setContentsMargins(0, 0, 0, 0)
        self.mode_grid.setSpacing(14)
        l.addWidget(self.mode_grid_host)
        l.addStretch()

        sa = QScrollArea()
        sa.setObjectName("modesPage")
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setWidget(content)
        self.modes_scroll = sa
        self._rebuild_mode_cards()
        return sa

    def _rebuild_mode_cards(self):
        if not hasattr(self, "mode_grid"):
            return
        while self.mode_grid.count():
            item = self.mode_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.mode_cards = {}
        self.mode_card_widgets = []
        for mode in self.mode_store.get("modes", []):
            mid = mode.get("id")
            if not mid:
                continue
            card = ModeCard(mode)
            card._apply_cb = lambda mode_id=mid: self.select_mode(mode_id)
            card.apply_btn.clicked.connect(
                lambda _=False, mode_id=mid: self.select_mode(mode_id))
            card._menu_cb = lambda c=card, mode_id=mid: self._mode_card_menu(
                mode_id, c.mapToGlobal(QPoint(8, c.height())))
            card.menu_btn.clicked.connect(
                lambda _=False, mode_id=mid, btn=card.menu_btn:
                self._mode_card_menu(mode_id, btn.mapToGlobal(btn.rect().bottomLeft())))
            card.customContextMenuRequested.connect(
                lambda pos, mode_id=mid, c=card:
                self._mode_card_menu(mode_id, c.mapToGlobal(pos)))
            self.mode_cards[mid] = (card, mode)
            self.mode_card_widgets.append(card)
        add_btn = QPushButton("＋ Yeni mod\nTüm ayarları tek modda topla")
        add_btn.setObjectName("modeAddCard")
        add_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        add_btn.setFixedHeight(104)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setIcon(mode_color_icon("#64748b", "custom", 24))
        add_btn.setIconSize(QSize(24, 24))
        add_btn.setToolTip("Yeni bir mod oluştur ve Modlar ekranına ekle")
        add_btn.setAccessibleName("Yeni mod oluştur")
        add_btn.clicked.connect(lambda: self._open_mode_editor(None))
        self.mode_add_btn = add_btn
        self.mode_card_widgets.append(add_btn)
        self._layout_mode_cards()
        self._rebuild_mode_shortcuts()
        self._refresh_mode_ui()
        focus_id = getattr(self, "_focus_mode_after_rebuild", None)
        if focus_id:
            self._focus_mode_after_rebuild = None
            if focus_id == modelib.AUTO_ID:
                if (hasattr(self, "auto_rules_btn")
                        and hasattr(self, "stack")
                        and self.stack.currentIndex() == 0):
                    self.auto_rules_btn.setFocus(
                        Qt.FocusReason.OtherFocusReason)
            else:
                item = self.mode_cards.get(focus_id)
                if item is not None:
                    item[0].setFocus(Qt.FocusReason.OtherFocusReason)
                    card = item[0]
                    QTimer.singleShot(0, lambda c=card, mid=focus_id:
                                      self._focus_mode_card(c, mid))
        QTimer.singleShot(80, self._scroll_mode_into_view)

    def _focus_mode_card(self, card, mode_id):
        item = self.mode_cards.get(mode_id) if hasattr(self, "mode_cards") else None
        if item is not None and item[0] is card and card.isVisible():
            card.setFocus(Qt.FocusReason.OtherFocusReason)

    def _mode_grid_columns(self):
        width = max(0, self.width())
        if width >= 1200:
            return 3
        if width >= 720:
            return 2
        return 1

    def _layout_mode_cards(self):
        if not hasattr(self, "mode_grid") or not hasattr(self, "mode_card_widgets"):
            return
        while self.mode_grid.count():
            self.mode_grid.takeAt(0)
        cols = self._mode_grid_columns()
        self.mode_grid_cols = cols
        for i, widget in enumerate(self.mode_card_widgets):
            self.mode_grid.addWidget(widget, i // cols, i % cols)
        for c in range(3):
            self.mode_grid.setColumnStretch(c, 1 if c < cols else 0)

    def _scroll_mode_into_view(self, mode_id=None):
        if not hasattr(self, "modes_scroll"):
            return
        mid = mode_id or self.mode_store.get("active", modelib.AUTO_ID)
        if mid == modelib.AUTO_ID:
            self.modes_scroll.ensureWidgetVisible(self.auto_banner, 16, 16)
            return
        item = self.mode_cards.get(mid) if hasattr(self, "mode_cards") else None
        if item:
            self.modes_scroll.ensureWidgetVisible(item[0], 16, 16)

    def _show_monitor_mode_menu(self):
        menu = QMenu(self)
        active_id = self.mode_store.get("active", modelib.AUTO_ID)
        auto_act = menu.addAction("Otomatik")
        auto_act.setCheckable(True)
        auto_act.setChecked(active_id == modelib.AUTO_ID)
        auto_act.triggered.connect(
            lambda _=False: self.select_mode(modelib.AUTO_ID))
        menu.addSeparator()
        for idx, mode in enumerate(self.mode_store.get("modes", [])):
            mid = mode.get("id")
            if not mid:
                continue
            label = mode.get("name", "Mod")
            if idx < 9:
                label += f"\tCtrl+Alt+{idx + 1}"
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(active_id == mid)
            act.triggered.connect(
                lambda _=False, mode_id=mid: self.select_mode(mode_id))
        menu.addSeparator()
        menu.addAction("Modlar ekranı…", self._open_modes_page)
        menu.exec(self.monitor_mode_menu_btn.mapToGlobal(
            self.monitor_mode_menu_btn.rect().bottomLeft()))

    def _open_modes_page(self):
        if not self.isVisible():
            self.show_window()
        self._go(0)

    # ---- donanim uyumlulugu / ilk kurulum ----
    def _cap_enabled(self, name):
        plan = self._hw_plan
        if not isinstance(plan, dict):
            return True
        caps = plan.get("caps") or {}
        if name in caps:
            return bool(caps.get(name))
        if name in (caps.get("extras") or {}):
            return bool(caps["extras"][name])
        return True

    def _refresh_capability_ui(self):
        plan = self._hw_plan if isinstance(self._hw_plan, dict) else None
        mode = (plan or {}).get("mode")
        labels = {"full": "Tam uyumlu", "experimental": "Deneysel",
                  "safe": "Güvenli mod"}
        warn = ""
        if plan:
            warns = plan.get("warnings") or []
            warn = str(warns[0]) if warns else ""
        if hasattr(self, "compat_banner"):
            if plan and mode != "full":
                txt = (f"⚠ {labels.get(mode, mode)}: "
                       + (warn or "Bazı EC özellikleri devre dışı."))
                txt += "  ·  Sistem > Araçlar’dan yeniden tarayabilirsiniz."
                self.compat_banner.setText(txt)
                self.compat_banner.show()
            else:
                self.compat_banner.hide()
        if hasattr(self, "mode_key_cb"):
            allowed = True if not plan else bool(
                (plan.get("caps") or {}).get("mode_key"))
            base_tip = ("Klavyedeki gösterge (fan) tuşuna her basışta Modlar "
                        "ekranındaki modları sırayla uygular; Otomatik dahil "
                        "değildir.")
            if allowed:
                self.mode_key_cb.setEnabled(True)
                self.mode_key_cb.setToolTip(base_tip)
            else:
                self.mode_key_cb.blockSignals(True)
                self.mode_key_cb.setChecked(False)
                self.mode_key_cb.blockSignals(False)
                self.mode_key_cb.setEnabled(False)
                self.mode_key_cb.setToolTip(
                    "Bu donanım profilinde fiziksel mod tuşu algılanmadı.")
        if hasattr(self, "hw_summary"):
            if plan:
                chassis = plan.get("chassis") or "-"
                self.hw_summary.setText(
                    f"Profil: {labels.get(mode, mode)} · Backend: "
                    f"{plan.get('backend')} · Kasa: {chassis} · "
                    f"Model: {plan.get('product_name') or '?'}")
            else:
                self.hw_summary.setText(
                    "Henüz donanım taraması yapılmadı. İlk kurulumda veya "
                    "aşağıdaki düğmeyle tarama yapılır.")

    def _maybe_open_setup(self):
        if os.environ.get("MONSTER_GUI_NO_ROOT") == "1":
            return
        if self.settings.get("setup_done", False):
            return
        if not self.isVisible():
            return
        if self._setup_dialog is not None and self._setup_dialog.isVisible():
            return
        self.open_setup_wizard()

    def open_setup_wizard(self):
        if self._setup_dialog is not None:
            try:
                if self._setup_dialog.isVisible():
                    self._setup_dialog.raise_()
                    self._setup_dialog.activateWindow()
                    return
            except RuntimeError:
                self._setup_dialog = None
        dlg = SetupWizardDialog(self)
        self._setup_dialog = dlg
        dlg.finished.connect(lambda _=0, d=dlg: self._setup_closed(d))
        dlg.show()

    def _setup_closed(self, dlg):
        try:
            if self._setup_dialog is not dlg:
                return
            self._setup_dialog = None
            self._refresh_capability_ui()
        finally:
            dlg.deleteLater()

    def copy_diagnostic_report(self):
        self._request_diagnostic_report(save=False)

    def save_diagnostic_report(self):
        self._request_diagnostic_report(save=True)

    def _request_diagnostic_report(self, save=False):
        if not self.helper.active:
            self.helper.start_job()
            self.toast("Rapor için root bağlantısı gerekli", ok=False)
            self.log("Tanılama raporu: root bağlantısı bekleniyor.")
            return
        self.helper.send(
            ["report"],
            cb=lambda lines: self._finish_diagnostic_report(lines, save))

    def _finish_diagnostic_report(self, lines, save=False):
        text = "\n".join(str(x) for x in (lines or [])).strip()
        if not text:
            self.toast("Tanılama raporu alınamadı", ok=False)
            return
        if save:
            path, _flt = QFileDialog.getSaveFileName(
                self, "Tanılama raporunu kaydet",
                os.path.join(os.path.expanduser("~"),
                             "openmonster-tanilama.txt"),
                "Metin dosyası (*.txt);;Tüm dosyalar (*)")
            if not path:
                return
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text + "\n")
            except OSError as exc:
                self.toast(f"Rapor kaydedilemedi: {exc}", ok=False)
                return
            self.log(f"Tanılama raporu kaydedildi: {path}")
            self.toast("Tanılama raporu kaydedildi")
        else:
            QApplication.clipboard().setText(text)
            self.log("Tanılama raporu panoya kopyalandı "
                     "(seri numarası/MAC/kullanıcı adı içermez).")
            self.toast("Tanılama raporu panoya kopyalandı")

    def _refresh_mode_ui(self):
        store = self.mode_store
        active = store.get("active", "auto")
        state = self._read_mode_state()
        resolved_id = None
        errors = []
        if isinstance(state, dict) and state.get("active") == active:
            resolved_id = state.get("resolved")
            errors = state.get("errors") or []
            ts = state.get("ts")
            if (ts != self._last_mode_state_ts
                    and hasattr(self, "logview") and hasattr(self, "toast_lbl")):
                self._last_mode_state_ts = ts
                if errors:
                    msg = "; ".join(str(e) for e in errors[:2])
                    self.log(f"Mod uygulanırken hata: {msg}")
                    self.toast(f"Mod kısmen uygulandı: {msg}", ok=False)
                elif self._mode_apply_pending:
                    name = self._mode_name(active)
                    if active == "auto" and resolved_id:
                        name = f"Otomatik → {self._mode_name(resolved_id)}"
                    self.log(f"Mod uygulandı: {name}")
                    self.toast(f"✓ {name}", ok=True)
                elif active == "auto" and resolved_id:
                    self.log(f"Otomatik mod: {self._mode_name(resolved_id) or resolved_id}")
                self._mode_apply_pending = False
        if not resolved_id and active != "auto":
            resolved_id = active
        if not resolved_id and active == "auto":
            resolved_id = modelib.resolve_active(
                store, ac_online() == 1, game_running_py())

        active_name = ("Otomatik → " + (self._mode_name(resolved_id) or "?")) \
            if active == "auto" else (self._mode_name(active) or active)

        if hasattr(self, "auto_banner"):
            is_auto_active = (active == modelib.AUTO_ID)
            rn = self._mode_name(resolved_id) if resolved_id else None
            self.auto_banner_rules.setText(
                "Kurallar: " + self._mode_summary(dict(modelib.AUTO_MODE)))
            if is_auto_active:
                self.auto_banner_now.setText(
                    "Şu an: " + (rn if rn else "çözümlenemedi"))
            else:
                self.auto_banner_now.setText("Şu an seçili değil")
            self.auto_banner.setProperty(
                "active", "true" if is_auto_active else "false")
            self.auto_banner_badge.setVisible(is_auto_active)
            self.auto_select_btn.setText(
                "Aktif" if is_auto_active else "Otomatik modu seç")
            self.auto_select_btn.setEnabled(not is_auto_active)
            self.auto_banner.style().unpolish(self.auto_banner)
            self.auto_banner.style().polish(self.auto_banner)
            self.auto_banner.update()

        for mid, (card, mode) in getattr(self, "mode_cards", {}).items():
            is_active = (mid == active)
            is_resolved = (active == "auto" and mid == resolved_id)
            summary = self._mode_summary(mode)
            card.update_state(is_active, is_resolved, summary)
            idx = next((i for i, m in enumerate(self.mode_store.get("modes", []))
                        if m.get("id") == mid), None)
            shortcut = f"Ctrl+Alt+{idx + 1}" if idx is not None and idx < 9 else ""
            tip_parts = [mode.get("description") or mode.get("name", mid)]
            tip_parts.append("⋯ veya sağ tık: düzenle, kopyala, sil")
            if shortcut:
                tip_parts.append(f"{shortcut}: bu modu uygula")
            card.setToolTip("\n".join(tip_parts))
            card.menu_btn.setAccessibleName(
                f"Mod menüsü: {mode.get('name', mid)}")

        if active == "auto":
            rn = self._mode_name(resolved_id) if resolved_id else None
            self.profile_lbl.setText(
                f"Otomatik → {rn}" if rn else "Otomatik")
        else:
            self.profile_lbl.setText(f"{self._mode_name(active) or '—'}")

        preview_rem = 0
        preview_txt = ""
        if self._preview_active and self._preview_until_ts:
            rem = int(self._preview_until_ts - time.time())
            if rem <= 0:
                self._preview_active = False
                self._preview_until_ts = None
                self._preview_name = ""
                st_txt = f"Önizleme süresi doldu; kayıtlı mod: {active_name}"
            else:
                preview_rem = rem
                preview_txt = (f"Önizleme: {self._preview_name or active_name} • "
                               f"kalan {rem // 60}:{rem % 60:02d}")
                st_txt = preview_txt
        else:
            st_txt = ""
        if not st_txt:
            if self._mode_apply_pending:
                st_txt = f"Mod uygulanıyor: {active_name}…"
            elif errors:
                st_txt = "Kısmen uygulandı: " + "; ".join(str(e) for e in errors[:2])
            elif isinstance(state, dict) and state.get("active") == active:
                ts = state.get("ts")
                try:
                    stamp = time.strftime("%H:%M", time.localtime(int(ts)))
                except (TypeError, ValueError, OSError):
                    stamp = ""
                st_txt = f"✓ {active_name} uygulandı" + (f" • {stamp}" if stamp else "")
            else:
                st_txt = f"Seçili mod: {active_name}"
        hint_wide = self.width() >= 900
        self._status_hint_wide = hint_wide
        hint = ("  ·  Karta tıkla: uygula · ⋯: düzenle · Ctrl+Alt+1–9"
                if hint_wide else "")
        if preview_txt:
            status_txt = f"Önizleme sürüyor · kayıtlı mod: {active_name}"
        else:
            status_txt = st_txt
        if hasattr(self, "mode_status_lbl"):
            self.mode_status_lbl.setText(status_txt + hint)
        preview_on = bool(preview_txt)
        for attr in ("modes_preview_box", "monitor_preview_box"):
            box = getattr(self, attr, None)
            if box is not None:
                box.setVisible(preview_on)
        for attr in ("modes_preview_lbl", "monitor_preview_lbl"):
            lbl = getattr(self, attr, None)
            if lbl is not None:
                lbl.setText(preview_txt if preview_on else "")

        if hasattr(self, "monitor_mode_btn"):
            active_mode = self._mode_by_id(active) or dict(modelib.AUTO_MODE)
            self.monitor_mode_btn.setIcon(mode_color_icon(
                active_mode.get("color", C_ACCENT),
                active_mode.get("icon", "custom"), 18))
            self.monitor_mode_btn.setText(f"Mod: {active_name}")
            self.monitor_mode_btn.setAccessibleName(
                f"Etkin mod: {active_name}. Modlar ekranını açar")
        if hasattr(self, "auto_profile_cb"):
            self.auto_profile_cb.blockSignals(True)
            self.auto_profile_cb.setChecked(active == "auto")
            self.auto_profile_cb.blockSignals(False)

    def _service_active_now(self):
        try:
            r = subprocess.run(
                ["systemctl", "is-active", "--quiet",
                 "monster-ctrl-profile.service"], timeout=1.5)
            return r.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def select_mode(self, mode_id):
        if mode_id != modelib.AUTO_ID and self._mode_by_id(mode_id) is None:
            return
        caps = mode_caps_now()
        self.mode_caps = caps
        self.settings["modes_onboarded"] = True
        self.mode_store["active"] = mode_id
        if mode_id != modelib.AUTO_ID:
            mode = self._mode_by_id(mode_id)
            self.last_settings = modelib.last_from_mode(mode, caps)
            self.last_settings["name"] = mode.get("name") or "Son ayarlar"
            self.settings["last_settings"] = dict(self.last_settings)
            self.settings["manual_mode"] = True
            self.settings["auto_profiles"] = False
            save_settings(self.settings)
            self._restore_ui_from_last_settings()
        else:
            self.settings["manual_mode"] = False
            self.settings["auto_profiles"] = True
            save_settings(self.settings)
        self.mode_store = modelib.normalize_store(self.mode_store, caps)
        if not modelib.save_store(PROFILES_FILE, self.mode_store):
            self.toast("Profiller yazılamadı", ok=False)
        self.profiles = modelib.legacy_profiles(self.mode_store, caps)
        self._focus_mode_after_rebuild = mode_id
        self._rebuild_mode_cards()
        self._rebuild_profile_buttons()
        if hasattr(self, "tray_menu"):
            self._rebuild_tray_menu()
        self._mode_apply_pending = True
        self.sync_autoprofile()
        if (not self.helper.active
                and os.environ.get("MONSTER_GUI_NO_ROOT") != "1"
                and self.helper.state() == QProcess.ProcessState.NotRunning):
            self.helper.start_job()
        self.log(f"Mod seçildi: {self._mode_name(mode_id) or mode_id}")
        self.toast(f"Mod: {self._mode_name(mode_id) or mode_id}")

    def _preview_mode_candidate(self, mode):
        if not isinstance(mode, dict):
            return
        caps = mode_caps_now()
        self.mode_caps = caps
        store = copy.deepcopy(self.mode_store)
        used = {m.get("id") for m in store.get("modes", [])
                if isinstance(m, dict) and m.get("id") != mode.get("id")}
        normalized = modelib.normalize_mode(copy.deepcopy(mode), caps, used)
        modes = store.setdefault("modes", [])
        replaced = False
        for i, m in enumerate(modes):
            if m.get("id") == normalized.get("id"):
                modes[i] = normalized
                replaced = True
                break
        if not replaced:
            modes.append(normalized)
        store["active"] = normalized.get("id")
        store = modelib.normalize_store(store, caps)
        try:
            text = modelib.compile_runtime(store, self.settings)
        except (OSError, TypeError, ValueError) as exc:
            self.toast(f"Önizleme hazırlanamadı: {exc}", ok=False)
            return
        payload = base64.b64encode(text.encode("utf-8")).decode("ascii")
        self._preview_active = True
        self._preview_until_ts = time.time() + 60
        self._preview_name = normalized.get("name", "Mod")
        self.log(f"Mod önizleme: {normalized.get('name', 'Mod')} (60 sn)")
        self.run_root(["preview", payload, "60"], "Mod önizleme (60 sn)")
        self.toast(f"60 sn deneme: {normalized.get('name', 'Mod')}", ok=True)
        self._refresh_mode_ui()

    def _clear_mode_preview(self):
        if not self._preview_active:
            return
        self._preview_active = False
        self._preview_until_ts = None
        self._preview_name = ""
        self.run_root(["preview", "clear"])
        self.log("Mod önizlemesi temizlendi.")
        self._refresh_mode_ui()

    def _persist_modes_store(self, apply_active=False, toast_text=None):
        caps = mode_caps_now()
        self.mode_caps = caps
        self.mode_store = modelib.normalize_store(self.mode_store, caps)
        if not modelib.save_store(PROFILES_FILE, self.mode_store):
            self.toast("Mod dosyası yazılamadı", ok=False)
        self.profiles = modelib.legacy_profiles(self.mode_store, caps)
        active = self.mode_store.get("active", modelib.AUTO_ID)
        self.settings["manual_mode"] = (active != modelib.AUTO_ID)
        self.settings["auto_profiles"] = (active == modelib.AUTO_ID)
        if apply_active and active != modelib.AUTO_ID:
            mode = self._mode_by_id(active)
            if mode:
                self.last_settings = modelib.last_from_mode(mode, caps)
                self.last_settings["name"] = mode.get("name") or "Son ayarlar"
                self.settings["last_settings"] = dict(self.last_settings)
                self._restore_ui_from_last_settings()
        save_settings(self.settings)
        self._rebuild_mode_cards()
        self._rebuild_profile_buttons()
        if hasattr(self, "tray_menu"):
            self._rebuild_tray_menu()
        if apply_active:
            self._mode_apply_pending = True
        self.sync_autoprofile()
        if (apply_active and not self.helper.active
                and os.environ.get("MONSTER_GUI_NO_ROOT") != "1"
                and self.helper.state() == QProcess.ProcessState.NotRunning):
            self.helper.start_job()
        if toast_text:
            self.toast(toast_text, ok=True)

    def _open_mode_editor(self, mode_id=None, rules_only=False, start_tab=None):
        caps = mode_caps_now()
        mode = None
        if not rules_only and mode_id is not None:
            mode = self._mode_by_id(mode_id)
            if mode is None:
                return
            mode = copy.deepcopy(mode)
        dlg = ModeEditorDialog(self, mode, self.mode_store, caps,
                               rules_only=rules_only, start_tab=start_tab,
                               preview_callback=self._preview_mode_candidate)
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        if self._preview_active:
            self._clear_mode_preview()
        if not accepted:
            return
        rules = dlg.auto_data()
        active = self.mode_store.get("active", modelib.AUTO_ID)
        if rules_only:
            self.mode_store.setdefault("auto", {})["rules"] = rules
            self._persist_modes_store(
                apply_active=(active == modelib.AUTO_ID),
                toast_text="Otomatik kurallar kaydedildi")
            return
        new_mode = dlg.mode_data()
        self.settings["modes_onboarded"] = True
        modes = self.mode_store.setdefault("modes", [])
        idx = next((i for i, m in enumerate(modes)
                    if m.get("id") == new_mode.get("id")), None)
        existing = modes[idx] if idx is not None else None
        if existing is None:
            new_mode["builtin"] = False
            new_mode["customized"] = False
            modes.append(new_mode)
        else:
            if existing.get("builtin"):
                new_mode["builtin"] = True
                new_mode["customized"] = True
            else:
                new_mode["builtin"] = False
                new_mode["customized"] = bool(existing.get("customized", False))
            modes[idx] = new_mode
        self.mode_store.setdefault("auto", {})["rules"] = rules
        affects = (active == modelib.AUTO_ID or active == new_mode.get("id"))
        self._persist_modes_store(
            apply_active=affects,
            toast_text=f"Mod kaydedildi: {new_mode.get('name', 'Mod')}")
        if new_mode.get("id"):
            QTimer.singleShot(50, lambda mid=new_mode["id"]:
                              self._scroll_mode_into_view(mid))

    def _open_auto_rules_editor(self):
        self._open_mode_editor(rules_only=True)

    def _copy_mode(self, mode_id):
        mode = self._mode_by_id(mode_id)
        if mode is None or mode_id == modelib.AUTO_ID:
            return
        modes = self.mode_store.get("modes", [])
        other_names = {str(m.get("name", "")).casefold() for m in modes}
        base = str(mode.get("name", "Mod"))[:22].strip()
        name = f"{base} (kopya)"
        n = 2
        while name.casefold() in other_names:
            suffix = f" (kopya {n})"
            name = base[:32 - len(suffix)] + suffix
            n += 1
        clone = copy.deepcopy(mode)
        clone.pop("id", None)
        clone["name"] = name
        clone["builtin"] = False
        clone["customized"] = False
        used = {m.get("id") for m in modes}
        caps = mode_caps_now()
        normalized = modelib.normalize_mode(clone, caps, used)
        norm = copy.deepcopy(normalized)
        norms = []
        inserted = False
        for m in modes:
            norms.append(m)
            if m.get("id") == mode_id:
                norms.append(norm)
                inserted = True
        if not inserted:
            norms.append(norm)
        self.mode_store["modes"] = norms
        self._persist_modes_store(
            apply_active=(self.mode_store.get("active") == modelib.AUTO_ID
                          and any(r.get("mode") == mode_id for r in
                                  (self.mode_store.get("auto") or {}).get("rules", []))),
            toast_text=f"Mod kopyalandı: {name}")

    def _delete_mode(self, mode_id):
        mode = self._mode_by_id(mode_id)
        if mode is None or mode_id == modelib.AUTO_ID:
            return
        if mode.get("builtin") or str(mode_id).startswith("builtin:"):
            self.toast("Yerleşik mod silinemez; sıfırlayabilirsiniz", ok=False)
            return
        if self.mode_store.get("active") == mode_id:
            self.toast("Etkin mod silinemez; önce başka bir mod seçin", ok=False)
            return
        rules = [r for r in (self.mode_store.get("auto") or {}).get("rules", [])
                 if r.get("mode") == mode_id]
        effect = ""
        if rules:
            when_labels = {"ac": "AC takılıyken", "bat": "Pilde",
                           "game": "Oyun çalışırken"}
            defaults = {"ac": "Dengeli", "bat": "Güç Tasarrufu", "game": "Oyun"}
            parts = [f"{when_labels.get(r.get('when'), r.get('when'))} → "
                     f"{defaults.get(r.get('when'), 'varsayılan mod')}"
                     for r in rules]
            effect = ("\n\nOtomatik modda bu moda bağlı kurallar varsayılana "
                      "dönecek:\n• " + "\n• ".join(parts))
        if not ask_confirm(self, "Modu sil",
                           f"'{mode.get('name', mode_id)}' modu silinsin mi?{effect}",
                           "Sil", "Vazgeç"):
            return
        self.mode_store["modes"] = [
            m for m in self.mode_store.get("modes", [])
            if m.get("id") != mode_id]
        defaults = {"game": "builtin:gaming", "ac": "builtin:balanced",
                    "bat": "builtin:eco"}
        valid = {m.get("id") for m in self.mode_store.get("modes", [])}
        rules = []
        for r in (self.mode_store.get("auto") or {}).get("rules", []):
            if r.get("mode") == mode_id:
                repl = defaults.get(r.get("when"))
                if repl not in valid:
                    continue
                r = dict(r)
                r["mode"] = repl
            rules.append(r)
        self.mode_store.setdefault("auto", {})["rules"] = rules
        self._persist_modes_store(
            apply_active=(self.mode_store.get("active") == modelib.AUTO_ID),
            toast_text=f"Mod silindi: {mode.get('name', mode_id)}")

    def _reset_mode(self, mode_id):
        mode = self._mode_by_id(mode_id)
        if mode is None or not (mode.get("builtin") or str(mode_id).startswith("builtin:")):
            return
        default = next((copy.deepcopy(m) for m in modelib.BUILTIN_MODES
                        if m.get("id") == mode_id), None)
        if default is None:
            return
        if not ask_confirm(
                self, "Modu sıfırla",
                f"'{mode.get('name', mode_id)}' yerleşik modunun özelleştirmeleri "
                "silinecek ve varsayılan ayarlarına dönecek. Devam edilsin mi?",
                "Sıfırla", "Vazgeç"):
            return
        caps = mode_caps_now()
        default = modelib.normalize_mode(default, caps, set())
        default["builtin"] = True
        default["customized"] = False
        modes = self.mode_store.get("modes", [])
        for i, m in enumerate(modes):
            if m.get("id") == mode_id:
                modes[i] = default
                break
        active = self.mode_store.get("active", modelib.AUTO_ID)
        self._persist_modes_store(
            apply_active=(active == mode_id or active == modelib.AUTO_ID),
            toast_text=f"Mod varsayılana döndü: {default.get('name', mode_id)}")

    def _rebuild_mode_shortcuts(self):
        for sc in getattr(self, "_mode_shortcuts", []):
            try:
                sc.setEnabled(False)
                sc.deleteLater()
            except RuntimeError:
                pass
        self._mode_shortcuts = []
        modes = self.mode_store.get("modes", [])
        for i, mode in enumerate(modes[:9]):
            mid = mode.get("id")
            if not mid:
                continue
            sc = QShortcut(QKeySequence(f"Ctrl+Alt+{i + 1}"), self)
            sc.activated.connect(
                lambda mode_id=mid: self.select_mode(mode_id))
            self._mode_shortcuts.append(sc)

    def _mode_card_menu(self, mode_id, global_pos):
        menu = QMenu(self)
        if mode_id == modelib.AUTO_ID:
            edit = menu.addAction("Otomatik kuralları düzenle")
            select = menu.addAction("Otomatik modu seç")
            anchor = menu.exec(global_pos)
            if anchor is edit:
                self._open_auto_rules_editor()
            elif anchor is select:
                self.select_mode(modelib.AUTO_ID)
            return
        edit = menu.addAction("Düzenle")
        copy_act = menu.addAction("Kopyala")
        menu.addSeparator()
        reset = None
        delete = None
        mode = self._mode_by_id(mode_id)
        if mode and mode.get("builtin"):
            reset = menu.addAction("Varsayılana sıfırla")
        else:
            delete = menu.addAction("Sil")
        act = menu.exec(global_pos)
        if act is edit:
            self._open_mode_editor(mode_id)
        elif act is copy_act:
            self._copy_mode(mode_id)
        elif reset is not None and act is reset:
            self._reset_mode(mode_id)
        elif delete is not None and act is delete:
            self._delete_mode(mode_id)

    # ---------- Izleme ----------
    def _page_monitor(self):
        content = QWidget()
        content.setObjectName("pageBody")
        l = QVBoxLayout(content)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(12)
        mrow = QHBoxLayout()
        mrow.setSpacing(8)
        self.monitor_mode_btn = QPushButton("Mod: —")
        self.monitor_mode_btn.setObjectName("modeChip")
        self.monitor_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.monitor_mode_btn.setIconSize(QSize(18, 18))
        self.monitor_mode_btn.setFixedHeight(44)
        self.monitor_mode_btn.setToolTip("Modlar ekranını aç (Ctrl+1)")
        self.monitor_mode_btn.clicked.connect(self._open_modes_page)
        mrow.addWidget(self.monitor_mode_btn)
        self.monitor_mode_menu_btn = QPushButton("▾")
        self.monitor_mode_menu_btn.setObjectName("segS")
        self.monitor_mode_menu_btn.setFixedSize(40, 44)
        self.monitor_mode_menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.monitor_mode_menu_btn.setToolTip("Hızlı mod geçişi")
        self.monitor_mode_menu_btn.setAccessibleName("Hızlı mod menüsü")
        self.monitor_mode_menu_btn.clicked.connect(self._show_monitor_mode_menu)
        mrow.addWidget(self.monitor_mode_menu_btn)
        mrow.addStretch()
        (self.monitor_preview_box, self.monitor_preview_lbl,
         self.monitor_preview_stop) = self._make_preview_chip()
        mrow.addWidget(self.monitor_preview_box)
        l.addLayout(mrow)

        grid = QGridLayout()
        grid.setSpacing(14)
        self.g_cpu = Gauge("CPU", "°C", 100)
        self.g_gpu = Gauge("GPU", "°C", 100)
        self.g_gpu_load = Gauge("GPU YÜK", "%", 100)
        self.g_fan1 = Gauge("FAN 1 · CPU", "rpm", 100)
        self.g_fan2 = Gauge("FAN 2 · GPU", "rpm", 100)
        self.g_ram = Gauge("RAM", "%", 100)
        gauges = (self.g_cpu, self.g_gpu, self.g_gpu_load,
                  self.g_fan1, self.g_fan2, self.g_ram)
        self._monitor_grid = grid
        self._monitor_gauge_cards = []
        for g in gauges:
            card = Card()
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 10, 10, 10)
            cl.addWidget(g, 1)
            if g is self.g_ram:
                rb = QPushButton("RAM temizle")
                rb.setObjectName("ghost")
                rb.setCursor(Qt.CursorShape.PointingHandCursor)
                rb.clicked.connect(self.clean_ram)
                cl.addWidget(rb)
            self._monitor_gauge_cards.append(card)
        for r in range(4):
            grid.setRowStretch(r, 0)

        self._monitor_bottom = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._monitor_bottom.setSpacing(14)
        self._monitor_bottom.addWidget(self._battery_card(), 1)
        self._monitor_bottom.addWidget(self._pl_card(), 1)
        self._layout_monitor_cards()
        l.addLayout(grid, 1)
        l.addLayout(self._monitor_bottom)

        # Kucuk ekranlarda da tasmasin: kaydirilabilir sayfa
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setWidget(content)
        self.monitor_content = content
        self.monitor_scroll = sa
        return sa

    def _monitor_columns(self):
        return 3 if self.width() >= 860 else 2

    def _layout_monitor_cards(self):
        if not hasattr(self, "_monitor_grid"):
            return
        while self._monitor_grid.count():
            self._monitor_grid.takeAt(0)
        cols = self._monitor_columns()
        self._monitor_grid_cols = cols
        cards = self._monitor_gauge_cards
        for i, card in enumerate(cards):
            self._monitor_grid.addWidget(card, i // cols, i % cols)
        for c in range(3):
            self._monitor_grid.setColumnStretch(c, 1 if c < cols else 0)
        rows = (len(cards) + cols - 1) // cols
        for r in range(4):
            self._monitor_grid.setRowStretch(r, 1 if r < rows else 0)
        if hasattr(self, "_monitor_bottom"):
            self._monitor_bottom.setDirection(
                QBoxLayout.Direction.TopToBottom if self.width() < 920
                else QBoxLayout.Direction.LeftToRight)

    def _battery_card(self):
        card = Card()
        l = QVBoxLayout(card)
        l.setContentsMargins(16, 14, 16, 14)
        l.addWidget(make_title("BATARYA"))
        h = QHBoxLayout()
        self.bat_val = QLabel("%–")
        self.bat_val.setObjectName("bigValue")
        self.bat_state = QLabel("okunuyor...")
        self.bat_state.setObjectName("muted")
        h.addWidget(self.bat_val)
        h.addStretch()
        h.addWidget(self.bat_state)
        l.addLayout(h)
        self.bat_bar = ProgressBar()
        l.addWidget(self.bat_bar)
        return card

    def _pl_card(self):
        card = Card()
        l = QVBoxLayout(card)
        l.setContentsMargins(16, 14, 16, 14)
        l.addWidget(make_title("GÜÇ LİMİTLERİ"))
        h = QHBoxLayout()
        h.setSpacing(22)
        self.pl1_val = QLabel("PL1 –")
        self.pl2_val = QLabel("PL2 –")
        self.pl4_val = QLabel("PL4 –")
        for w in (self.pl1_val, self.pl2_val, self.pl4_val):
            w.setStyleSheet("font-size: 20px; font-weight: 700;")
            h.addWidget(w)
        h.addStretch()
        l.addLayout(h)
        self.pl_note = QLabel("intel-rapl / package-0")
        self.pl_note.setObjectName("muted")
        l.addWidget(self.pl_note)
        return card

    # ---------- Kontroller ----------
    def _add_scroll_tab(self, tabs, title, icon_kind, tooltip):
        body = QWidget()
        body.setObjectName("pageBody")
        grid = QGridLayout(body)
        grid.setContentsMargins(14, 14, 14, 14)
        grid.setSpacing(14)
        grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setWidget(body)
        idx = tabs.addTab(sa, nav_icon(icon_kind, C_MUTED), title)
        tabs.setTabToolTip(idx, tooltip)
        return grid

    def _update_tab_icons(self, tabs, kinds):
        cur = tabs.currentIndex()
        for i, kind in enumerate(kinds):
            if i < tabs.count():
                tabs.setTabIcon(i, nav_icon(
                    kind, "#9cc2ff" if i == cur else C_MUTED))

    def _section_tab_changed(self, tabs, kinds, key, idx):
        self._update_tab_icons(tabs, kinds)
        if self.settings.get(key) != idx:
            self.settings[key] = idx
            save_settings(self.settings)
            if hasattr(self, "page_sub"):
                self._update_section_subtitle()

    def _init_section_tab(self, tabs, kinds, key):
        idx = _safe_int(self.settings.get(key, 0), 0, len(kinds) - 1, 0)
        tabs.blockSignals(True)
        tabs.setCurrentIndex(idx)
        tabs.blockSignals(False)
        self._update_tab_icons(tabs, kinds)
        tabs.currentChanged.connect(
            lambda i, t=tabs, ks=kinds, k=key:
            self._section_tab_changed(t, ks, k, i))

    def _update_section_subtitle(self):
        if not hasattr(self, "stack"):
            return
        idx = self.stack.currentIndex()
        if idx == 2 and hasattr(self, "ctl_tabs"):
            tips = ("Fan hızı ve EC otomatik fan",
                    "CPU güç limitleri, governor/EPP ve frekans",
                    "Klavye ışığı ve ekran parlaklığı",
                    "Batarya şarj limiti ve pil şarj profili")
            self.page_sub.setText(tips[self.ctl_tabs.currentIndex()]
                                  if 0 <= self.ctl_tabs.currentIndex() < len(tips)
                                  else "Kontroller")
        elif idx == 3 and hasattr(self, "sys_tabs"):
            tips = ("Disk sağlığı, kullanım ve okuma/yazma",
                    "Kamera gücü, görüntü ayarları ve önizleme",
                    "Sistem ekstraları (anlık uygulama)",
                    "Ekranı açık tut ve tanılama")
            self.page_sub.setText(tips[self.sys_tabs.currentIndex()]
                                  if 0 <= self.sys_tabs.currentIndex() < len(tips)
                                  else "Sistem")

    def _charge_profile_card(self):
        card = Card()
        l = QVBoxLayout(card)
        l.setContentsMargins(18, 16, 18, 16)
        l.setSpacing(8)
        l.addLayout(self._title_row(
            "PİL ŞARJ PROFİLİ", self.reset_charge_profile,
            "Dengeli şarj profiline dön"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.charge_combo = QComboBox()
        self.charge_combo.addItem("Yüksek Kapasiteli (Hızlı Şarj)", "high_capacity")
        self.charge_combo.addItem("Dengeli Şarj", "balanced")
        self.charge_combo.addItem("Sabit Mod (Yavaş Şarj)", "stationary")
        self.charge_combo.setToolTip(
            "tuxedo_keyboard sürücüsünün pil şarj profili; batarya şarj "
            "limiti (%) diğer kartta kalır.")
        row.addWidget(self.charge_combo, 1)
        apply_btn = QPushButton("Profili uygula")
        apply_btn.setObjectName("primary")
        apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_btn.setAccessibleName("Pil şarj profilini uygula")
        apply_btn.clicked.connect(lambda: self._charge_profile_apply())
        self.charge_profile_apply_btn = apply_btn
        row.addWidget(apply_btn)
        l.addLayout(row)
        l.addWidget(self._hint(
            "Hızlı şarj / dengeli / sabit yavaş şarj. Batarya şarj limiti (%) "
            "ile bağımsızdır."))
        self._charge_profile_refresh()
        return card

    def _charge_profile_refresh(self):
        if not hasattr(self, "charge_combo"):
            return
        val = rread(CHARGE_PROFILE_PATH)
        exists = os.path.exists(CHARGE_PROFILE_PATH)
        self.charge_combo.setEnabled(exists)
        if hasattr(self, "charge_profile_apply_btn"):
            self.charge_profile_apply_btn.setEnabled(exists)
        if val is not None:
            idx = self.charge_combo.findData(val.strip())
            if idx >= 0:
                self.charge_combo.setCurrentIndex(idx)

    def _charge_profile_apply(self, profile=None):
        if not hasattr(self, "charge_combo"):
            return
        profile = profile or self.charge_combo.currentData() or "balanced"
        self.run_root(["extras", "charge-profile", profile],
                      "Pil şarj profili")
        QTimer.singleShot(900, self._charge_profile_refresh)

    def reset_charge_profile(self):
        self._charge_profile_apply("balanced")

    def _page_controls(self):
        page = QWidget()
        page.setObjectName("pageBody")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.ctl_tabs = QTabWidget()
        self.ctl_tabs.setObjectName("sectionTabs")
        self.ctl_tabs.setDocumentMode(True)
        outer.addWidget(self.ctl_tabs)
        ctl_kinds = ["fan", "gauge", "sun", "battery"]
        cool_grid = self._add_scroll_tab(
            self.ctl_tabs, "Soğutma", "fan",
            "Fan hızı, fan grubu ve EC otomatik fan")
        perf_grid = self._add_scroll_tab(
            self.ctl_tabs, "Performans", "gauge",
            "CPU güç limitleri, governor/EPP, frekans ve çekirdek")
        light_grid = self._add_scroll_tab(
            self.ctl_tabs, "Işık ve Ekran", "sun",
            "Klavye ışığı/animasyonları ve ekran parlaklığı")
        bat_grid = self._add_scroll_tab(
            self.ctl_tabs, "Batarya", "battery",
            "Batarya şarj limiti ve pil şarj profili")

        # Fan
        fan = Card()
        fl = QVBoxLayout(fan)
        fl.setContentsMargins(18, 16, 18, 16)
        fl.addLayout(self._title_row(
            "FAN", self.reset_fan, "Fanı EC otomatiğine sıfırla"))
        seg = QHBoxLayout()
        seg.setSpacing(8)
        self.fan_group = QButtonGroup(self)
        for i, (val, txt) in enumerate((("main", "Ana"), ("secondary", "İkincil"), ("both", "Her ikisi"))):
            b = QPushButton(txt)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setProperty("val", val)
            self.fan_group.addButton(b, i)
            seg.addWidget(b)
            if i == 2:
                b.setChecked(True)
        fl.addLayout(seg)
        self.fan_slider = QSlider(Qt.Orientation.Horizontal)
        self.fan_slider.setRange(0, 100)
        self.fan_slider.setValue(60)
        self.fan_val = QLabel("%60")
        self.fan_val.setStyleSheet("font-size: 18px; font-weight: 700;")
        fl.addWidget(self.fan_slider)
        h = QHBoxLayout()
        h.addWidget(self.fan_val)
        h.addStretch()
        b1 = QPushButton("Fanı uygula")
        b1.setObjectName("primary")
        b1.setCursor(Qt.CursorShape.PointingHandCursor)
        b1.setAccessibleName("Fan hızını uygula")
        b1.clicked.connect(self.fan_apply)
        b2 = QPushButton("EC otomatik fan")
        b2.setObjectName("ghost")
        b2.setCursor(Qt.CursorShape.PointingHandCursor)
        b2.setToolTip("Fanı EC'nin kendi sıcaklık eğrisine bırakır (mod seçimini değiştirmez).")
        b2.clicked.connect(self.fan_ec_auto)
        h.addWidget(b2)
        h.addWidget(b1)
        fl.addLayout(h)
        fl.addWidget(self._hint(
            "Manuel modda %30 altına inmek ısınma riski taşır. Fan, güç, CPU ve "
            "ekranı birlikte uygulamak için İzleme sayfasındaki mod kartlarını kullanın."))
        self.fan_slider.valueChanged.connect(lambda v: self.fan_val.setText(f"%{v}"))
        cool_grid.addWidget(fan, 0, 0)
        cool_grid.setColumnStretch(0, 1)

        # Klavye
        kb = Card()
        kl = QVBoxLayout(kb)
        kl.setContentsMargins(18, 16, 18, 16)
        kl.addLayout(self._title_row(
            "KLAVYE IŞIĞI", self.reset_kbd,
            "Klavyeyi beyaz %100'e sıfırla (animasyonu durdurur)"))
        self.kb_slider = QSlider(Qt.Orientation.Horizontal)
        self.kb_slider.setRange(0, 100)
        _kb_init = int(self.kbd.get("brightness", 100))
        self.kb_slider.setValue(_kb_init)
        self.kb_val = QLabel(f"%{_kb_init}")
        self.kb_val.setStyleSheet("font-size: 18px; font-weight: 700;")
        self.kb_slider.valueChanged.connect(lambda v: self.kb_val.setText(f"%{v}"))
        kl.addWidget(self.kb_slider)
        self.kb_status = QLabel("Klavye durumu okunuyor…")
        self.kb_status.setObjectName("muted")
        self.kb_status.setWordWrap(True)
        kl.addWidget(self.kb_status)
        hh = QHBoxLayout()
        hh.addWidget(self.kb_val)
        hh.addStretch()
        kb_apply = QPushButton("Parlaklığı uygula")
        kb_apply.setObjectName("primary")
        kb_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        kb_apply.setAccessibleName("Klavye parlaklığını uygula")
        kb_apply.clicked.connect(self.kb_apply)
        hh.addWidget(kb_apply)
        kl.addLayout(hh)
        colors = QHBoxLayout()
        colors.setSpacing(8)
        for (r, g, b, name) in ((255, 255, 255, "Beyaz"), (0, 80, 255, "Mavi"),
                                (0, 255, 0, "Yeşil"), (255, 40, 40, "Kırmızı"),
                                (0, 220, 255, "Turkuaz"), (200, 0, 255, "Mor")):
            b_ = QPushButton()
            b_.setFixedSize(30, 30)
            b_.setCursor(Qt.CursorShape.PointingHandCursor)
            b_.setToolTip(name)
            b_.setStyleSheet(
                f"QPushButton {{ background: rgb({r},{g},{b}); border-radius: 15px;"
                f" border: 2px solid #1e2736; }}"
                f"QPushButton:hover {{ border-color: #ffffff; }}")
            b_.clicked.connect(lambda _=False, r=r, g=g, b=b, nm=name:
                               self.set_kbd_color(r, g, b, nm))
            colors.addWidget(b_)
        colors.addStretch()
        kl.addLayout(colors)
        krow = QHBoxLayout()
        krow.setSpacing(8)
        pick = QPushButton("Renk seç…")
        pick.setObjectName("ghost")
        pick.setCursor(Qt.CursorShape.PointingHandCursor)
        pick.clicked.connect(self.pick_color)
        krow.addWidget(pick)
        krow.addStretch()
        off = QPushButton("Kapat")
        off.setObjectName("ghost")
        off.clicked.connect(lambda: self.set_kbd_brightness(0))
        krow.addWidget(off)
        kl.addLayout(krow)
        arow = QHBoxLayout()
        arow.setSpacing(8)
        alab = QLabel("Animasyon:")
        alab.setObjectName("muted")
        arow.addWidget(alab)
        self.anim_combo = QComboBox()
        for label in ("Gökkuşağı", "Nefes", "Kalp atışı", "Ateş", "Renk geçişi", "Çakar"):
            self.anim_combo.addItem(label)
        arow.addWidget(self.anim_combo, 1)
        kl.addLayout(arow)
        trow = QHBoxLayout()
        trow.setSpacing(8)
        tlab = QLabel("Boşta kapanma:")
        tlab.setObjectName("muted")
        trow.addWidget(tlab)
        self.kbd_timeout_combo = QComboBox()
        for label, mins in (("Asla", 0), ("1 dk", 1), ("5 dk", 5),
                            ("15 dk", 15), ("30 dk", 30), ("60 dk", 60)):
            self.kbd_timeout_combo.addItem(label, mins)
        try:
            _cur_timeout = int(self.settings.get("kbd_idle_timeout_min", 0) or 0)
        except (TypeError, ValueError):
            _cur_timeout = 0
        _idx = self.kbd_timeout_combo.findData(_cur_timeout)
        self.kbd_timeout_combo.setCurrentIndex(_idx if _idx >= 0 else 0)
        self.kbd_timeout_combo.setToolTip(
            "Klavye ve fare boşta kaldığında klavye ışığını kapatır; "
            "hareket veya tuşla geri açar.")
        self.kbd_timeout_combo.currentIndexChanged.connect(self._kbd_timeout_changed)
        trow.addWidget(self.kbd_timeout_combo, 1)
        kl.addLayout(trow)
        abrow = QHBoxLayout()
        abrow.setSpacing(8)
        abrow.addStretch()
        ab = QPushButton("Başlat")
        ab.setObjectName("segS")
        ab.setCursor(Qt.CursorShape.PointingHandCursor)
        ab.clicked.connect(self._start_anim_combo)
        abrow.addWidget(ab)
        stop = QPushButton("Durdur")
        stop.setObjectName("segS")
        stop.setCursor(Qt.CursorShape.PointingHandCursor)
        stop.clicked.connect(lambda: self._stop_anim())
        abrow.addWidget(stop)
        kl.addLayout(abrow)
        light_grid.addWidget(kb, 0, 0)

        # Batarya
        bat = Card()
        bl = QVBoxLayout(bat)
        bl.setContentsMargins(18, 16, 18, 16)
        bl.addLayout(self._title_row(
            "BATARYA ŞARJ LİMİTİ", self.reset_battery,
            "Şarj limitini kapat (tam şarj)"))
        hb = QHBoxLayout()
        self.bat_spin = QSpinBox()
        self.bat_spin.setRange(10, 100)
        self.bat_spin.setValue(80)
        self.bat_spin.setSuffix(" %")
        hb.addWidget(self.bat_spin)
        hb.addStretch()
        bl.addLayout(hb)
        presets = QHBoxLayout()
        presets.setSpacing(8)
        for label, pct in (("Tam", 100), ("Dengeli %90", 90), ("Sabit %80", 80)):
            pb = QPushButton(label)
            pb.setObjectName("ghost")
            pb.setCursor(Qt.CursorShape.PointingHandCursor)
            pb.clicked.connect(lambda _=False, v=pct: self._battery_preset(v))
            presets.addWidget(pb)
        presets.addStretch()
        bl.addLayout(presets)
        hb2 = QHBoxLayout()
        hb2.setSpacing(8)
        hb2.addStretch()
        offb = QPushButton("Limiti kapat")
        offb.setObjectName("ghost")
        offb.setCursor(Qt.CursorShape.PointingHandCursor)
        offb.clicked.connect(lambda: self._cmd(["battery", "off"], "Batarya limiti kapat"))
        applyb = QPushButton("Limiti uygula")
        applyb.setObjectName("primary")
        applyb.setCursor(Qt.CursorShape.PointingHandCursor)
        applyb.setAccessibleName("Batarya şarj limitini uygula")
        applyb.clicked.connect(lambda: self._cmd(["battery", self.bat_spin.value()], "Batarya limiti"))
        hb2.addWidget(offb)
        hb2.addWidget(applyb)
        bl.addLayout(hb2)
        bl.addWidget(self._hint("Batarya ömrü için %60–80 aralığı idealdir."))
        bat_grid.addWidget(bat, 0, 0)
        bat_grid.addWidget(self._charge_profile_card(), 0, 1)
        bat_grid.setColumnStretch(0, 1)
        bat_grid.setColumnStretch(1, 1)

        # Guc
        pw = Card()
        pl = QVBoxLayout(pw)
        pl.setContentsMargins(18, 16, 18, 16)
        pl.addLayout(self._title_row(
            "CPU GÜÇ LİMİTLERİ", self.reset_power_limits,
            "Güç limitlerini güvenli varsayılan değerlere döndür"))
        hp = QHBoxLayout()
        _caps = mode_caps_now()
        _max1 = max(5, int(_caps["max_pl_w"]))
        _max4 = max(5, int(_caps["max_pl4_w"]))
        self.pl1_spin = QSpinBox()
        self.pl1_spin.setRange(5, _max1)
        self.pl1_spin.setValue(min(115, _max1))
        self.pl1_spin.setPrefix("PL1  ")
        self.pl1_spin.setSuffix(" W")
        self.pl2_spin = QSpinBox()
        self.pl2_spin.setRange(5, _max1)
        self.pl2_spin.setValue(min(115, _max1))
        self.pl2_spin.setPrefix("PL2  ")
        self.pl2_spin.setSuffix(" W")
        self.pl4_spin = QSpinBox()
        self.pl4_spin.setRange(5, _max4)
        self.pl4_spin.setValue(min(215, _max4))
        self.pl4_spin.setPrefix("PL4  ")
        self.pl4_spin.setSuffix(" W")
        hp.addWidget(self.pl1_spin)
        hp.addWidget(self.pl2_spin)
        hp.addWidget(self.pl4_spin)
        hp.addStretch()
        pl.addLayout(hp)
        hp2 = QHBoxLayout()
        hp2.addStretch()
        ab = QPushButton("Gücü uygula")
        ab.setObjectName("primary")
        ab.setCursor(Qt.CursorShape.PointingHandCursor)
        ab.setAccessibleName("Güç limitlerini uygula")
        ab.clicked.connect(self.apply_power_limits)
        hp2.addWidget(ab)
        pl.addLayout(hp2)
        pl.addWidget(self._hint("PL1 sürekli, PL2 kısa süreli boost, PL4 tepe güç tavanıdır."))
        perf_grid.addWidget(pw, 0, 0)

        # CPU performans
        cpu = Card()
        cl = QVBoxLayout(cpu)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.addLayout(self._title_row(
            "CPU PERFORMANS", self.reset_cpu,
            "Governor/EPP, maks. frekans ve çekirdek sayısını varsayılana döndür"))
        cf = QFormLayout()
        cf.setContentsMargins(0, 0, 0, 0)
        self.cpu_gov = QComboBox()
        self.cpu_gov.addItem("powersave", "powersave")
        self.cpu_gov.addItem("performance", "performance")
        idx = self.cpu_gov.findData(cpu_current("scaling_governor"))
        self.cpu_gov.setCurrentIndex(max(0, idx))
        cf.addRow("Governor", self.cpu_gov)

        self.cpu_epp = QComboBox()
        for val in ("default", "performance", "balance_performance",
                    "balance_power", "power"):
            self.cpu_epp.addItem(val, val)
        idx = self.cpu_epp.findData(cpu_current("energy_performance_preference"))
        self.cpu_epp.setCurrentIndex(max(0, idx))
        cf.addRow("EPP", self.cpu_epp)

        self.cpu_maxfreq = QSpinBox()
        self.cpu_maxfreq.setRange(20, 100)
        self.cpu_maxfreq.setSuffix(" %")
        mf = rread(os.path.join(CPUFREQ_DIR, "policy0", "scaling_max_freq"))
        bf = rread(os.path.join(CPUFREQ_DIR, "policy0", "cpuinfo_max_freq"))
        try:
            self.cpu_maxfreq.setValue(max(20, min(100, int(mf) * 100 // int(bf))))
        except (TypeError, ValueError, ZeroDivisionError):
            self.cpu_maxfreq.setValue(100)
        cf.addRow("Maks. frekans", self.cpu_maxfreq)

        self.cpu_cores = QSpinBox()
        self.cpu_cores.setRange(1, cpu_total_count())
        self.cpu_cores.setValue(max(1, cpu_online_count()))
        cf.addRow("Çekirdek", self.cpu_cores)
        cl.addLayout(cf)
        crow = QHBoxLayout()
        crow.addStretch()
        cb = QPushButton("CPU'yu uygula")
        cb.setObjectName("primary")
        cb.setCursor(Qt.CursorShape.PointingHandCursor)
        cb.setAccessibleName("CPU performans ayarlarını uygula")
        cb.clicked.connect(self.apply_cpu_controls)
        crow.addWidget(cb)
        cl.addLayout(crow)
        cl.addWidget(self._hint("Frekans üst sınırı ve çekirdek sayısı anında uygulanır; "
                                "yeniden başlatmada sıfırlanabilir."))
        perf_grid.addWidget(cpu, 0, 1)
        perf_grid.setColumnStretch(0, 1)
        perf_grid.setColumnStretch(1, 1)

        # Ekran
        scr = Card()
        sl = QVBoxLayout(scr)
        sl.setContentsMargins(18, 16, 18, 16)
        sl.addLayout(self._title_row(
            "EKRAN", self.reset_display, "Ekran parlaklığını %100'e döndür"))
        self.display_slider = QSlider(Qt.Orientation.Horizontal)
        self.display_slider.setRange(5, 100)
        cur_bl = backlight_pct()
        self.display_slider.setValue(max(5, cur_bl if cur_bl is not None else 100))
        self.display_val = QLabel(f"%{self.display_slider.value()}")
        self.display_val.setStyleSheet("font-size: 18px; font-weight: 700;")
        self.display_slider.valueChanged.connect(
            lambda v: self.display_val.setText(f"%{v}"))
        sl.addWidget(self.display_slider)
        srow = QHBoxLayout()
        srow.addWidget(self.display_val)
        srow.addStretch()
        sb = QPushButton("Parlaklığı uygula")
        sb.setObjectName("primary")
        sb.setCursor(Qt.CursorShape.PointingHandCursor)
        sb.setAccessibleName("Ekran parlaklığını uygula")
        sb.clicked.connect(self._display_apply)
        srow.addWidget(sb)
        sl.addLayout(srow)
        sl.addWidget(self._hint("Parlaklık profillerde de saklanır; "
                                "AC ve pil için ayrı değer kullanabilirsiniz."))
        light_grid.addWidget(scr, 0, 1)
        light_grid.setColumnStretch(0, 1)
        light_grid.setColumnStretch(1, 1)
        self._init_section_tab(self.ctl_tabs, ctl_kinds, "last_ctl_tab")
        return page

    def _wrap_scroll(self, content):
        content.setObjectName("pageBody")
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setWidget(content)
        return sa

    def _hint(self, text):
        l = QLabel(text)
        l.setObjectName("muted")
        l.setWordWrap(True)
        return l

    def _reset_btn(self, callback, tooltip):
        b = QPushButton("Sıfırla")
        b.setObjectName("segS")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(tooltip)
        b.setAccessibleName(f"Sıfırla: {tooltip}")
        b.clicked.connect(lambda _=False: callback())
        return b

    def _title_row(self, text, callback, tooltip):
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(make_title(text))
        row.addStretch()
        row.addWidget(self._reset_btn(callback, tooltip))
        return row

    def reset_fan(self):
        self.fan_ec_auto()
        self.fan_slider.setValue(60)
        self.fan_val.setText("%60")
        self.toast("Fan EC otomatiğine sıfırlandı")

    def reset_kbd(self):
        self.set_kbd_color(255, 255, 255, "Beyaz")
        self.set_kbd_brightness(100, "Klavye parlaklık")
        self.toast("Klavye beyaz %100'e sıfırlandı")

    def reset_battery(self):
        self.bat_spin.setValue(100)
        self.run_root(["battery", "off"], "Batarya limiti kapatıldı")
        self.toast("Batarya şarj limiti kapatıldı (tam şarj)")

    def reset_power_limits(self):
        pl1 = pl2 = 27
        pl4 = 215
        prof = next((p for p in self.profiles if p.get("name") == "Dengeli"), None)
        if prof:
            rt = self._profile_runtime(prof)
            try:
                p1 = int(rt.get("pl1_w") or 0)
            except (TypeError, ValueError):
                p1 = 0
            if p1 > 0:
                pl1 = max(5, min(255, p1))
                try:
                    p2 = int(rt.get("pl2_w") or p1)
                except (TypeError, ValueError):
                    p2 = p1
                pl2 = max(5, min(255, p2 if p2 > 0 else p1))
            try:
                p4 = int(rt.get("pl4_w") or 0)
            except (TypeError, ValueError):
                p4 = 0
            if p4 > 0:
                pl4 = max(5, min(255, p4))
        self.pl1_spin.setValue(pl1)
        self.pl2_spin.setValue(pl2)
        self.pl4_spin.setValue(pl4)
        self.run_root(["power", pl1, pl2], "Güç limitleri sıfırlandı")
        self.run_root(["power", "pl4", pl4], "PL4 sıfırlandı")
        self._save_last_settings({
            "name": "Varsayılan güç", "pl1_w": pl1, "pl2_w": pl2, "pl4_w": pl4,
        }, manual=True)
        self.toast(f"Güç limitleri varsayılana döndü: {pl1} W / PL4 {pl4} W")

    def reset_cpu(self):
        self.cpu_gov.setCurrentIndex(max(0, self.cpu_gov.findData("powersave")))
        self.cpu_epp.setCurrentIndex(max(0, self.cpu_epp.findData("balance_performance")))
        self.cpu_maxfreq.setValue(100)
        self.cpu_cores.setValue(cpu_total_count())
        self.apply_cpu_controls()
        self.toast("CPU ayarları varsayılana döndü")

    def reset_display(self):
        self.display_slider.setValue(100)
        self._display_apply()
        self.toast("Ekran parlaklığı %100'e döndü")

    def reset_webcam(self):
        if not self._cam_ctrls:
            self.toast("Webcam ayarı bulunamadı", ok=False)
            return
        for key, slider in self.cam_sliders.items():
            ctrl = self._cam_ctrls.get(key)
            if not ctrl or "min" not in ctrl or "max" not in ctrl:
                continue
            lo, hi = int(ctrl["min"]), int(ctrl["max"])
            val = int(ctrl.get("default", ctrl.get("value", lo)))
            val = max(lo, min(hi, val))
            slider.blockSignals(True)
            slider.setValue(val)
            slider.blockSignals(False)
            self.cam_vals[key].setText(str(val))
        wb = self._cam_ctrls.get("white_balance_automatic")
        if wb:
            val = int(wb.get("default", 1))
            self.cam_wb_auto.blockSignals(True)
            self.cam_wb_auto.setChecked(bool(val))
            self.cam_wb_auto.blockSignals(False)
            self.cam_wb_auto.setEnabled(True)
        temp = self._cam_ctrls.get("white_balance_temperature")
        if temp and "min" in temp and "max" in temp:
            lo, hi = int(temp["min"]), int(temp["max"])
            val = int(temp.get("default", temp.get("value", lo)))
            val = max(lo, min(hi, val))
            self.cam_wb_temp.blockSignals(True)
            self.cam_wb_temp.setRange(lo, hi)
            self.cam_wb_temp.setValue(val)
            self.cam_wb_temp.blockSignals(False)
            self.cam_wb_val.setText(f"{val}K")
            self.cam_wb_temp.setEnabled(not self.cam_wb_auto.isChecked())
        self._webcam_apply(silent=True)
        self.toast("Webcam ayarları varsayılana döndü")

    def reset_profiles(self):
        if not ask_confirm(
                self, "Modları sıfırla",
                "Tüm modlar varsayılan kataloğa dönecek ve özel modlar silinecek. "
                "Devam edilsin mi?", "Sıfırla", "Vazgeç"):
            return
        caps = mode_caps_now()
        self.mode_caps = caps
        self.mode_store = modelib.default_store(caps)
        modelib.save_store(PROFILES_FILE, self.mode_store)
        self.profiles = modelib.legacy_profiles(self.mode_store, caps)
        self.settings["manual_mode"] = False
        self.settings["auto_profiles"] = True
        save_settings(self.settings)
        self._rebuild_mode_cards()
        self._rebuild_profile_buttons()
        if hasattr(self, "tray_menu"):
            self._rebuild_tray_menu()
        self.sync_autoprofile()
        self.toast("Modlar varsayılana döndü")

    # ---------- Sistem ----------
    CLEAN_ITEMS = (
        ("pkg", "Paket önbelleği (tümü, yeniden indirilebilir)", "root"),
        ("journal", "Journal logları (20 MB'a indir)", "root"),
        ("syscache", "Sistem önbellekleri (debtap, pkgfile, fwupd)", "root"),
        ("trash", "Çöp kutusu", "user"),
        ("thumb", "Küçük resim önbelleği", "user"),
        ("cache", "Uygulama önbelleği (~/.cache)", "user"),
    )

    SYS_CACHES = ("/var/cache/debtap", "/var/cache/pkgfile", "/var/cache/fwupd")

    def _clean_path(self, key):
        return {
            "trash": os.path.expanduser("~/.local/share/Trash/files"),
            "thumb": os.path.expanduser("~/.cache/thumbnails"),
            "cache": os.path.expanduser("~/.cache"),
        }.get(key)

    # ---------- webcam ----------
    CAM_SLIDERS = (
        ("brightness", "Parlaklık"),
        ("contrast", "Kontrast"),
        ("saturation", "Doygunluk"),
        ("gamma", "Gamma"),
        ("sharpness", "Keskinlik"),
    )

    def _webcam_card(self):
        card = Card()
        l = QVBoxLayout(card)
        l.setContentsMargins(18, 16, 18, 16)
        l.setSpacing(8)
        l.addLayout(self._title_row(
            "WEBCAM", self.reset_webcam, "Webcam ayarlarını sürücü varsayılanına döndür"))

        top = QHBoxLayout()
        top.setSpacing(8)
        devlab = QLabel("Kamera")
        devlab.setObjectName("muted")
        top.addWidget(devlab)
        self.cam_combo = QComboBox()
        self.cam_combo.setSizePolicy(QSizePolicy.Policy.Expanding,
                                     QSizePolicy.Policy.Fixed)
        self.cam_combo.currentIndexChanged.connect(self._webcam_device_changed)
        top.addWidget(self.cam_combo, 1)
        self.cam_refresh_btn = QPushButton("Yenile")
        self.cam_refresh_btn.setObjectName("segS")
        self.cam_refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cam_refresh_btn.clicked.connect(self._webcam_refresh)
        top.addWidget(self.cam_refresh_btn)
        l.addLayout(top)

        prow = QHBoxLayout()
        prow.setSpacing(8)
        self.cam_power_lbl = QLabel("Kamera gücü: …")
        self.cam_power_lbl.setObjectName("muted")
        prow.addWidget(self.cam_power_lbl)
        prow.addStretch()
        self.cam_power_btn = QPushButton("Kamerayı kapat")
        self.cam_power_btn.setObjectName("segS")
        self.cam_power_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cam_power_btn.setToolTip(
            "USB webcam aygıtını güçten keser veya yeniden açar. "
            "Kapalıyken görüntü ve webcam ayarları kullanılamaz.")
        self.cam_power_btn.clicked.connect(self._webcam_power_toggle)
        prow.addWidget(self.cam_power_btn)
        l.addLayout(prow)

        self.cam_status = QLabel("kamera aranıyor…")
        self.cam_status.setObjectName("muted")
        l.addWidget(self.cam_status)

        self.cam_preview = CameraPreview()
        l.addWidget(self.cam_preview)

        self.cam_sliders = {}
        self.cam_vals = {}
        for key, label in self.CAM_SLIDERS:
            row = QHBoxLayout()
            row.setSpacing(10)
            lab = QLabel(label)
            lab.setFixedWidth(82)
            lab.setObjectName("muted")
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, 100)
            slider.setValue(50)
            val = QLabel("–")
            val.setFixedWidth(48)
            val.setAlignment(Qt.AlignmentFlag.AlignRight |
                             Qt.AlignmentFlag.AlignVCenter)
            slider.valueChanged.connect(
                lambda v, w=val: w.setText(str(v)))
            row.addWidget(lab)
            row.addWidget(slider, 1)
            row.addWidget(val)
            l.addLayout(row)
            self.cam_sliders[key] = slider
            self.cam_vals[key] = val

        wbrow = QHBoxLayout()
        wbrow.setSpacing(10)
        self.cam_wb_auto = QCheckBox("Otomatik beyaz dengesi")
        self.cam_wb_auto.toggled.connect(self._webcam_wb_toggled)
        wbrow.addWidget(self.cam_wb_auto)
        wbrow.addStretch()
        l.addLayout(wbrow)

        temrow = QHBoxLayout()
        temrow.setSpacing(10)
        templab = QLabel("WB sıcaklık")
        templab.setFixedWidth(82)
        templab.setObjectName("muted")
        self.cam_wb_temp = QSlider(Qt.Orientation.Horizontal)
        self.cam_wb_temp.setRange(2800, 6500)
        self.cam_wb_temp.setValue(4600)
        self.cam_wb_val = QLabel("–")
        self.cam_wb_val.setFixedWidth(48)
        self.cam_wb_val.setAlignment(Qt.AlignmentFlag.AlignRight |
                                     Qt.AlignmentFlag.AlignVCenter)
        self.cam_wb_temp.valueChanged.connect(
            lambda v: self.cam_wb_val.setText(f"{v}K"))
        temrow.addWidget(templab)
        temrow.addWidget(self.cam_wb_temp, 1)
        temrow.addWidget(self.cam_wb_val)
        l.addLayout(temrow)

        row = QHBoxLayout()
        self.cam_preview_btn = QPushButton("Kamerayı aç")
        self.cam_preview_btn.setObjectName("ghost")
        self.cam_preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cam_preview_btn.clicked.connect(self._webcam_toggle_preview)
        row.addWidget(self.cam_preview_btn)
        row.addStretch()
        self.cam_apply_btn = QPushButton("Webcam'i uygula")
        self.cam_apply_btn.setObjectName("primary")
        self.cam_apply_btn.setAccessibleName("Webcam görüntü ayarlarını uygula")
        self.cam_apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cam_apply_btn.clicked.connect(lambda: self._webcam_apply())
        row.addWidget(self.cam_apply_btn)
        l.addLayout(row)
        l.addWidget(self._hint("Önizleme ile ayarı canlı görün. Kamera ayarları kaydedilir; "
                               "root servisi kuruluysa bilgisayar açılışında da "
                               "otomatik uygulanır."))

        self._cam_devices = {}
        self._cam_ctrls = {}
        self._cam_camera = None
        self._cam_session = None
        self._cam_sink = None
        self._cam_preview_active = False
        if not V4L2_CTL:
            self.cam_status.setText("v4l2-ctl bulunamadı; webcam denetimi devre dışı.")
            self.cam_refresh_btn.setDisabled(True)
            self._webcam_set_controls_enabled(False)
        if not MULTIMEDIA_OK:
            self.cam_preview_btn.setDisabled(True)
            self.cam_preview_btn.setToolTip("QtMultimedia bulunamadı; kamera önizlemesi kapalı.")
            self.cam_preview.setText("Kamera önizlemesi için QtMultimedia gerekli")
        self._webcam_power_refresh()
        if V4L2_CTL:
            QTimer.singleShot(250, self._webcam_refresh)
        return card

    def _webcam_usb_info(self):
        for link in sorted(glob.glob("/sys/class/video4linux/video*/device")):
            try:
                path = os.path.realpath(link)
            except OSError:
                continue
            for _ in range(12):
                if (os.path.exists(os.path.join(path, "authorized"))
                        and os.path.exists(os.path.join(path, "idVendor"))):
                    return path, rread(os.path.join(path, "authorized"))
                parent = os.path.dirname(path)
                if parent == path or parent == "/":
                    break
                path = parent
        stored = rread("/run/openmonster/webcam.usb")
        if stored and os.path.exists(os.path.join(stored, "authorized")):
            return stored, rread(os.path.join(stored, "authorized"))
        return None, None

    def _webcam_power_refresh(self):
        if not hasattr(self, "cam_power_btn"):
            return
        path, val = self._webcam_usb_info()
        if path is None or val is None:
            self.cam_power_lbl.setText("Kamera gücü: bulunamadı")
            self.cam_power_btn.setEnabled(False)
            return
        on = val.strip() == "1"
        self.cam_power_lbl.setText(
            f"Kamera gücü: {'açık' if on else 'kapalı'}")
        self.cam_power_btn.setText("Kamerayı kapat" if on else "Kamerayı aç")
        self.cam_power_btn.setEnabled(True)

    def _webcam_power_toggle(self):
        path, val = self._webcam_usb_info()
        if path is None or val is None:
            self.toast("Webcam USB aygıtı bulunamadı", ok=False)
            return
        turn_on = val.strip() != "1"
        if not turn_on:
            self._webcam_stop_preview()
        action = "on" if turn_on else "off"
        title = "Kamera açıldı" if turn_on else "Kamera kapatıldı"
        self.log(f"Kamera gücü değiştiriliyor: {action}")
        self.run_root(["webcam", "power", action], title,
                      cb=lambda _lines: QTimer.singleShot(1200, self._webcam_power_after))
        QTimer.singleShot(600, self._webcam_power_refresh)

    def _webcam_power_after(self):
        self._webcam_power_refresh()
        if V4L2_CTL:
            self._webcam_refresh()

    def _webcam_set_controls_enabled(self, enabled):
        for slider in self.cam_sliders.values():
            slider.setEnabled(enabled)
        self.cam_wb_auto.setEnabled(enabled)
        self.cam_wb_temp.setEnabled(enabled and not self.cam_wb_auto.isChecked())
        self.cam_apply_btn.setEnabled(enabled)
        self.cam_combo.setEnabled(enabled)
        self.cam_preview_btn.setEnabled(enabled and MULTIMEDIA_OK)
        if not enabled:
            self._webcam_stop_preview()

    def _webcam_refresh(self):
        if not V4L2_CTL:
            return
        if self._cam_preview_active:
            self._webcam_stop_preview()
        devices = v4l2_devices()
        self._cam_devices = {dev: ctrls for dev, ctrls in devices}
        saved = self.settings.get("webcam", {})
        saved_dev = saved.get("device") if isinstance(saved, dict) else None
        self.cam_combo.blockSignals(True)
        self.cam_combo.clear()
        for dev, _ctrls in devices:
            self.cam_combo.addItem(dev, dev)
        if saved_dev:
            idx = self.cam_combo.findData(saved_dev)
            if idx >= 0:
                self.cam_combo.setCurrentIndex(idx)
        self.cam_combo.blockSignals(False)
        if not devices:
            _path, pval = self._webcam_usb_info()
            if pval is not None and pval.strip() == "0":
                self.cam_status.setText("Kamera gücü kapalı; açmak için yukarıdaki düğmeyi kullanın.")
            else:
                self.cam_status.setText("Kamera bulunamadı.")
            self._webcam_set_controls_enabled(False)
            return
        self.cam_status.setText(f"{len(devices)} kamera · {self.cam_combo.currentData()}")
        self._webcam_load_device()

    def _webcam_device_changed(self, _idx):
        if not self._cam_devices:
            return
        if self._cam_preview_active:
            self._webcam_stop_preview()
        self.cam_status.setText(f"{len(self._cam_devices)} kamera · "
                                f"{self.cam_combo.currentData()}")
        self._webcam_load_device()

    def _webcam_load_device(self):
        dev = self.cam_combo.currentData()
        if not dev:
            self._webcam_set_controls_enabled(False)
            return
        ctrls = self._cam_devices.get(dev)
        if ctrls is None:
            ctrls = v4l2_controls(dev)
            if ctrls:
                self._cam_devices[dev] = ctrls
        self._cam_ctrls = ctrls or {}
        saved = self.settings.get("webcam", {})
        saved_ctrls = (saved.get("controls", {})
                       if isinstance(saved, dict) and saved.get("device") == dev
                       else {})

        for key, slider in self.cam_sliders.items():
            ctrl = self._cam_ctrls.get(key)
            if not ctrl or "min" not in ctrl or "max" not in ctrl:
                slider.setEnabled(False)
                self.cam_vals[key].setText("–")
                continue
            lo, hi = int(ctrl["min"]), int(ctrl["max"])
            step = max(1, int(ctrl.get("step", 1)))
            value = saved_ctrls.get(key, ctrl.get("value", ctrl.get("default", lo)))
            value = max(lo, min(hi, int(value)))
            slider.blockSignals(True)
            slider.setRange(lo, hi)
            slider.setSingleStep(step)
            slider.setValue(value)
            slider.blockSignals(False)
            slider.setEnabled(True)
            self.cam_vals[key].setText(str(value))

        wb = self._cam_ctrls.get("white_balance_automatic")
        if wb:
            value = saved_ctrls.get("white_balance_automatic",
                                    wb.get("value", wb.get("default", 1)))
            self.cam_wb_auto.blockSignals(True)
            self.cam_wb_auto.setChecked(bool(value))
            self.cam_wb_auto.blockSignals(False)
            self.cam_wb_auto.setEnabled(True)
        else:
            self.cam_wb_auto.setChecked(False)
            self.cam_wb_auto.setEnabled(False)

        temp = self._cam_ctrls.get("white_balance_temperature")
        if temp and "min" in temp and "max" in temp:
            lo, hi = int(temp["min"]), int(temp["max"])
            value = saved_ctrls.get("white_balance_temperature",
                                    temp.get("value", temp.get("default", lo)))
            value = max(lo, min(hi, int(value)))
            self.cam_wb_temp.blockSignals(True)
            self.cam_wb_temp.setRange(lo, hi)
            if "step" in temp:
                self.cam_wb_temp.setSingleStep(max(1, int(temp["step"])))
            self.cam_wb_temp.setValue(value)
            self.cam_wb_temp.blockSignals(False)
            self.cam_wb_val.setText(f"{value}K")
            self.cam_wb_temp.setEnabled(not self.cam_wb_auto.isChecked())
        else:
            self.cam_wb_temp.setEnabled(False)
            self.cam_wb_val.setText("–")
        self.cam_apply_btn.setEnabled(True)
        self.cam_preview_btn.setEnabled(MULTIMEDIA_OK)

    def _webcam_wb_toggled(self, checked):
        self.cam_wb_temp.setEnabled(not checked and "white_balance_temperature"
                                    in self._cam_ctrls)

    def _webcam_payload(self):
        controls = {}
        for key, slider in self.cam_sliders.items():
            if slider.isEnabled() and key in self._cam_ctrls:
                controls[key] = slider.value()
        if self.cam_wb_auto.isEnabled() and \
                "white_balance_automatic" in self._cam_ctrls:
            controls["white_balance_automatic"] = 1 if self.cam_wb_auto.isChecked() else 0
        if (not self.cam_wb_auto.isChecked()
                and self.cam_wb_temp.isEnabled()
                and "white_balance_temperature" in self._cam_ctrls):
            controls["white_balance_temperature"] = self.cam_wb_temp.value()
        return controls

    def _webcam_apply(self, silent=False):
        dev = self.cam_combo.currentData()
        controls = self._webcam_payload()
        if not dev or not controls:
            if not silent:
                self.toast("Uygulanacak webcam ayarı yok", ok=False)
            return
        rc, out = v4l2_set(dev, controls)
        if rc != 0:
            self.log(f"[Webcam] {out or 'v4l2-ctl hata verdi'}")
            if not silent:
                self.toast("Webcam ayarları uygulanamadı", ok=False)
            return
        self.settings["webcam"] = {"device": dev, "controls": controls}
        save_settings(self.settings)
        self.sync_autoprofile()
        if not silent:
            self.toast(f"Webcam ayarları uygulandı · {dev}")

    def _webcam_apply_saved(self):
        saved = self.settings.get("webcam")
        if not isinstance(saved, dict) or not saved.get("device"):
            return
        if not V4L2_CTL:
            return
        if not self._cam_devices:
            self._webcam_refresh()
        idx = self.cam_combo.findData(saved["device"])
        if idx < 0:
            return
        if self.cam_combo.currentIndex() != idx:
            self.cam_combo.setCurrentIndex(idx)
        self._webcam_load_device()
        self._webcam_apply(silent=True)

    # ---------- webcam önizleme (QtMultimedia) ----------
    def _webcam_qt_device(self, dev):
        if not MULTIMEDIA_OK:
            return None
        try:
            inputs = QMediaDevices.videoInputs()
        except (RuntimeError, OSError):
            return None
        for cam in inputs:
            try:
                cid = bytes(cam.id()).decode("utf-8", "ignore")
            except (TypeError, ValueError):
                cid = ""
            if cid == dev:
                return cam
        idx = self.cam_combo.currentIndex()
        return inputs[idx] if 0 <= idx < len(inputs) else None

    def _webcam_toggle_preview(self):
        if self._cam_preview_active:
            self._webcam_stop_preview()
        else:
            self._webcam_start_preview()

    def _webcam_start_preview(self):
        if not MULTIMEDIA_OK:
            self.toast("Kamera önizlemesi için QtMultimedia gerekli", ok=False)
            return
        if self._cam_preview_active:
            return
        dev = self.cam_combo.currentData()
        if not dev:
            self.toast("Önizleme için kamera bulunamadı", ok=False)
            return
        device = self._webcam_qt_device(dev)
        if device is None:
            self.toast("Kamera QtMultimedia tarafından bulunamadı", ok=False)
            return
        try:
            camera = QCamera(device, self)
            session = QMediaCaptureSession(self)
            sink = QVideoSink(self)
            session.setCamera(camera)
            session.setVideoSink(sink)
            sink.videoFrameChanged.connect(self._webcam_frame)
            camera.errorOccurred.connect(self._webcam_cam_error)
            self._cam_camera = camera
            self._cam_session = session
            self._cam_sink = sink
            self._cam_preview_active = True
            self.cam_preview_btn.setText("Kamerayı kapat")
            self.cam_preview.setText("Kamera başlatılıyor…")
            camera.start()
        except (RuntimeError, TypeError, ValueError) as exc:
            self._webcam_stop_preview()
            self.cam_preview.setText("Kamera açılamadı")
            self.cam_status.setText(f"Kamera hatası: {exc}")
            self.toast("Kamera açılamadı", ok=False)

    def _webcam_stop_preview(self):
        if not getattr(self, "_cam_preview_active", False):
            return
        camera = getattr(self, "_cam_camera", None)
        try:
            if camera is not None:
                camera.stop()
        except (RuntimeError, OSError):
            pass
        for obj in (getattr(self, "_cam_sink", None),
                    getattr(self, "_cam_session", None),
                    camera):
            if obj is not None:
                try:
                    obj.deleteLater()
                except RuntimeError:
                    pass
        self._cam_camera = None
        self._cam_session = None
        self._cam_sink = None
        self._cam_preview_active = False
        self.cam_preview_btn.setText("Kamerayı aç")
        self.cam_preview.setPixmap(QPixmap())
        self.cam_preview.setText("Kamera kapalı")

    def _webcam_cam_error(self, *_args):
        detail = _args[-1] if _args else "bilinmeyen hata"
        self._webcam_stop_preview()
        self.cam_preview.setText("Kamera açılamadı")
        self.cam_status.setText(f"Kamera hatası: {detail}")

    def _webcam_frame(self, frame):
        if not self._cam_preview_active or not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        pix = QPixmap.fromImage(image)
        if pix.isNull():
            return
        rect = self.cam_preview.contentsRect()
        w = max(1, rect.width())
        h = max(1, rect.height())
        self.cam_preview.setPixmap(
            pix.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                       Qt.TransformationMode.SmoothTransformation))

    def _extras_card(self):
        card = Card()
        l = QVBoxLayout(card)
        l.setContentsMargins(18, 16, 18, 16)
        l.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(make_title("SİSTEM EKSTRALARI"))
        head.addStretch()
        ref = QPushButton("Yenile")
        ref.setObjectName("segS")
        ref.setCursor(Qt.CursorShape.PointingHandCursor)
        ref.clicked.connect(self._extras_refresh)
        head.addWidget(ref)
        l.addLayout(head)
        l.addWidget(self._hint(
            "Hemen uygula (kalıcı değil) — Uniwill sürücüsü üzerinden anlık "
            "yazılır. Kalıcı bir moda dahil etmek için mod editörünün Sistem "
            "sekmesini kullanın."))
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        self.extra_checks = {}
        for i, (key, label, path, tip) in enumerate(EXTRA_SYSFS):
            chk = QCheckBox(label)
            chk.setToolTip(tip)
            grid.addWidget(chk, i // 2, i % 2)
            self.extra_checks[key] = (chk, path)
        l.addLayout(grid)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        apply_btn = QPushButton("Ekstraları uygula")
        apply_btn.setObjectName("primary")
        apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_btn.setAccessibleName("Sistem ekstralarını hemen uygula")
        apply_btn.clicked.connect(self._extras_apply)
        self.extras_apply_btn = apply_btn
        row.addWidget(apply_btn)
        l.addLayout(row)
        self._extras_refresh()
        return card

    def _extras_refresh(self):
        for key, (chk, path) in getattr(self, "extra_checks", {}).items():
            val = rread(path)
            exists = os.path.exists(path)
            chk.setEnabled(exists)
            if val is not None:
                chk.setChecked(val.strip() == "1")
            if not exists:
                chk.setToolTip(chk.toolTip().split(" (bu donanimda")[0]
                               + " (bu donanimda yok)")
        if hasattr(self, "charge_combo"):
            val = rread(CHARGE_PROFILE_PATH)
            exists = os.path.exists(CHARGE_PROFILE_PATH)
            self.charge_combo.setEnabled(exists)
            if val is not None:
                idx = self.charge_combo.findData(val.strip())
                if idx >= 0:
                    self.charge_combo.setCurrentIndex(idx)
            self.charge_combo.setToolTip(
                "tuxedo_keyboard sürücüsünün pil şarj profili"
                + ("" if exists else " (bu donanimda yok)"))

    def _extras_apply(self):
        if not getattr(self, "extra_checks", None):
            return
        args = ["extras", "apply"]
        for key, (chk, _path) in self.extra_checks.items():
            args.append("1" if chk.isChecked() else "0")
        cur_prof = (rread(CHARGE_PROFILE_PATH) or "balanced").strip()
        if cur_prof not in ("high_capacity", "balanced", "stationary"):
            cur_prof = "balanced"
        args.append(cur_prof)
        if hasattr(self, "extras_apply_btn"):
            self.extras_apply_btn.setEnabled(False)
        self.log("Sistem ekstraları uygulanıyor…")
        if not self.helper.active:
            self.toast("Ekstralar root bağlantısı kurulunca uygulanacak")
        self.run_root(args, cb=self._extras_done)
        if not self.helper.active and hasattr(self, "extras_apply_btn"):
            self.extras_apply_btn.setEnabled(True)

    def _extras_done(self, lines):
        if hasattr(self, "extras_apply_btn"):
            self.extras_apply_btn.setEnabled(True)
        summary = next((ln for ln in lines if "Sistem ekstralari:" in ln), "")
        failed = any("EXTRAS_FAIL" in ln for ln in lines)
        if not summary:
            summary = "Sistem ekstraları uygulanamadı" if failed else "Sistem ekstraları uygulandı"
        summary = (summary.replace("Sistem ekstralari:", "Sistem ekstraları:")
                   .replace("uygulandi", "uygulandı").replace("atlandi", "atlandı"))
        self.log(summary)
        self.toast(summary, ok=not failed)
        QTimer.singleShot(700, self._extras_refresh)

    def _page_system(self):
        page = QWidget()
        page.setObjectName("pageBody")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.sys_tabs = QTabWidget()
        self.sys_tabs.setObjectName("sectionTabs")
        self.sys_tabs.setDocumentMode(True)
        outer.addWidget(self.sys_tabs)
        sys_kinds = ["disk", "webcam", "extras", "tools"]
        disk_grid = self._add_scroll_tab(
            self.sys_tabs, "Depolama", "disk",
            "Disk kullanımı, sıcaklık ve okuma/yazma hızları")
        webcam_grid = self._add_scroll_tab(
            self.sys_tabs, "Webcam", "webcam",
            "Kamera gücü, görüntü ayarları ve canlı önizleme")
        extras_grid = self._add_scroll_tab(
            self.sys_tabs, "Ekstralar", "extras",
            "Fn kilidi, touchpad kısayolu, USB güç paylaşımı vb.")
        tools_grid = self._add_scroll_tab(
            self.sys_tabs, "Araçlar", "tools",
            "Ekranı açık tut ve tanılama araçları")

        top = QHBoxLayout()
        top.setSpacing(14)
        self.g_diskuse = Gauge("DISK KULLANIM", "%", 100)
        self.g_disktemp = Gauge("DISK SICAKLIK", "°C", 100)
        top.setAlignment(Qt.AlignmentFlag.AlignTop)
        for g in (self.g_diskuse, self.g_disktemp):
            card = Card()
            card.setFixedHeight(220)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 8, 8, 8)
            cl.addWidget(g)
            top.addWidget(card, 1)

        sp = Card()
        sp.setFixedHeight(220)
        sl = QVBoxLayout(sp)
        sl.setContentsMargins(18, 16, 18, 16)
        sl.addWidget(make_title("DISK"))
        self.disk_model = QLabel("NVMe")
        self.disk_model.setStyleSheet("font-size: 15px; font-weight: 700;")
        self.disk_model.setWordWrap(True)
        sl.addWidget(self.disk_model)
        row = QHBoxLayout()
        row.setSpacing(28)
        for cap in ("OKUMA", "YAZMA"):
            box = QVBoxLayout()
            box.setSpacing(0)
            c = QLabel(cap)
            c.setObjectName("muted")
            v = QLabel("–")
            v.setStyleSheet("font-size: 22px; font-weight: 700;")
            box.addWidget(c)
            box.addWidget(v)
            row.addLayout(box)
            if cap == "OKUMA":
                self.disk_read = v
            else:
                self.disk_write = v
        row.addStretch()
        sl.addLayout(row)
        self.disk_free = QLabel("Boş alan: –")
        self.disk_free.setObjectName("muted")
        sl.addWidget(self.disk_free)
        sl.addStretch()
        top.addWidget(sp, 1)
        disk_grid.addLayout(top, 0, 0)
        disk_grid.setColumnStretch(0, 1)

        webcam_grid.addWidget(self._webcam_card(), 0, 0)
        extras_grid.addWidget(self._extras_card(), 0, 0)

        aw = Card()
        al = QVBoxLayout(aw)
        al.setContentsMargins(18, 16, 18, 16)
        al.setSpacing(8)
        al.addWidget(make_title("EKRANI AÇIK TUT"))
        al.addWidget(self._hint(
            "systemd-inhibit ile ekranın kapanmasını ve uykuyu engeller. "
            "Süre dolunca otomatik biter."))
        arow = QHBoxLayout()
        arow.setSpacing(8)
        self.awake_minutes = QSpinBox()
        self.awake_minutes.setRange(1, 1440)
        self.awake_minutes.setSuffix(" dk")
        self.awake_minutes.setValue(_safe_int(self.settings.get("awake_minutes", 120),
                                              1, 1440, 120))
        self.awake_minutes.setToolTip("Ekranın açık kalacağı süre (dakika)")
        arow.addWidget(self.awake_minutes)
        for label, mins in (("30 dk", 30), ("1 sa", 60), ("2 sa", 120), ("3 sa", 180)):
            b = QPushButton(label)
            b.setObjectName("ghost")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, m=mins: self.awake_minutes.setValue(m))
            arow.addWidget(b)
        arow.addStretch()
        self.awake_start_btn = QPushButton("Başlat")
        self.awake_start_btn.setObjectName("primary")
        self.awake_start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.awake_start_btn.clicked.connect(lambda: self.start_awake())
        arow.addWidget(self.awake_start_btn)
        self.awake_stop_btn = QPushButton("Durdur")
        self.awake_stop_btn.setObjectName("ghost")
        self.awake_stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.awake_stop_btn.clicked.connect(lambda: self.stop_awake())
        arow.addWidget(self.awake_stop_btn)
        al.addLayout(arow)
        self.awake_status = QLabel("Ekran açık tutma: kapalı")
        self.awake_status.setObjectName("muted")
        al.addWidget(self.awake_status)
        tools_grid.addWidget(aw, 0, 0)

        diag = Card()
        dl = QVBoxLayout(diag)
        dl.setContentsMargins(18, 16, 18, 16)
        dl.setSpacing(8)
        dl.addWidget(make_title("TANILAMA VE ÇAKIŞMA"))
        dl.addWidget(self._hint(
            "Klavye LED'i, modüller, acpi_call, servis ve TUXEDO Control Center "
            "çakışmasını kontrol eder. Ayrıntılar Çıktı sayfasına yazılır."))
        drow = QHBoxLayout()
        drow.setSpacing(10)
        dbtn = QPushButton("Tanılama çalıştır")
        dbtn.setObjectName("primary")
        dbtn.setCursor(Qt.CursorShape.PointingHandCursor)
        dbtn.clicked.connect(self.run_doctor)
        self.diag_btn = dbtn
        drow.addWidget(dbtn)
        tccbtn = QPushButton("TCC çakışmasını kapat")
        tccbtn.setObjectName("ghost")
        tccbtn.setCursor(Qt.CursorShape.PointingHandCursor)
        tccbtn.clicked.connect(self.disable_tcc)
        drow.addWidget(tccbtn)
        drow.addStretch()
        dl.addLayout(drow)
        tools_grid.addWidget(diag, 1, 0)

        hwcard = Card()
        hl = QVBoxLayout(hwcard)
        hl.setContentsMargins(18, 16, 18, 16)
        hl.setSpacing(8)
        hl.addWidget(make_title("DONANIM TARAMASI / UYUMLULUK"))
        hl.addWidget(self._hint(
            "Model, kasa, EC yetenekleri ve bağımlılıkları salt-okunur tarar. "
            "Desteklenmeyen donanımda fan/batarya/ekstra yazımları güvenli "
            "modda kapalı kalır."))
        self.hw_summary = QLabel("")
        self.hw_summary.setObjectName("muted")
        self.hw_summary.setWordWrap(True)
        hl.addWidget(self.hw_summary)
        hwrow = QHBoxLayout()
        hwrow.setSpacing(10)
        hwbtn = QPushButton("Donanım taramasını yeniden yap")
        hwbtn.setObjectName("secondary")
        hwbtn.setCursor(Qt.CursorShape.PointingHandCursor)
        hwbtn.clicked.connect(self.open_setup_wizard)
        self.hw_rescan_btn = hwbtn
        hwrow.addWidget(hwbtn)
        hwrow.addStretch()
        hl.addLayout(hwrow)
        repr_row = QHBoxLayout()
        repr_row.setSpacing(10)
        self.report_copy_btn = QPushButton("Tanılama raporunu kopyala")
        self.report_copy_btn.setObjectName("secondary")
        self.report_copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.report_copy_btn.setToolTip(
            "Model, backend, yetenekler ve doctor JSON özetini panoya kopyalar. "
            "Seri numarası, MAC ve kullanıcı adı içermez.")
        self.report_copy_btn.clicked.connect(self.copy_diagnostic_report)
        repr_row.addWidget(self.report_copy_btn)
        self.report_save_btn = QPushButton("Raporu kaydet…")
        self.report_save_btn.setObjectName("ghost")
        self.report_save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.report_save_btn.setToolTip(
            "Tanılama raporunu bir metin dosyasına kaydet")
        self.report_save_btn.clicked.connect(self.save_diagnostic_report)
        repr_row.addWidget(self.report_save_btn)
        repr_row.addStretch()
        hl.addLayout(repr_row)
        tools_grid.addWidget(hwcard, 2, 0)
        self._init_section_tab(self.sys_tabs, sys_kinds, "last_sys_tab")
        return page

    def start_awake(self, minutes=None, tray=False):
        if minutes is None:
            minutes = self.awake_minutes.value() if hasattr(self, "awake_minutes") else 120
        minutes = _safe_int(minutes, 1, 1440, 120)
        if hasattr(self, "awake_minutes"):
            self.awake_minutes.setValue(minutes)
        self.settings["awake_minutes"] = minutes
        save_settings(self.settings)
        try:
            res = subprocess.run([monsterctl_bin(), "awake", str(minutes)],
                                 capture_output=True, text=True, timeout=6)
        except (OSError, subprocess.SubprocessError) as exc:
            self.log(f"Ekran açık tutma başlatılamadı: {exc}")
            self.toast("Ekran açık tutma başlatılamadı", ok=False)
            self._update_awake_status()
            return
        out = (res.stdout or "").strip()
        err = (res.stderr or "").strip()
        if res.returncode != 0:
            self.log(f"Ekran açık tutma hatası: {err or out}")
            self.toast("Ekran açık tutma başlatılamadı", ok=False)
        else:
            self.log(out or f"Ekran {minutes} dk açık tutulacak")
            self.toast(f"Ekran {minutes} dk açık kalacak")
        self._update_awake_status()

    def stop_awake(self, tray=False):
        try:
            res = subprocess.run([monsterctl_bin(), "awake", "off"],
                                 capture_output=True, text=True, timeout=6)
            out = (res.stdout or "").strip()
            self.log(out or "Ekran açık tutma durduruldu")
        except (OSError, subprocess.SubprocessError) as exc:
            self.log(f"Ekran açık tutma durdurulamadı: {exc}")
        self.toast("Ekran açık tutma durduruldu")
        self._update_awake_status()

    def _update_awake_status(self):
        st = awake_status_py()
        if getattr(self, "awake_stop_btn", None) is not None:
            self.awake_stop_btn.setEnabled(bool(st.get("active")))
        if getattr(self, "awake_start_btn", None) is not None:
            self.awake_start_btn.setText("Süreyi güncelle" if st.get("active") else "Başlat")
        if not hasattr(self, "awake_status"):
            return
        if st.get("active"):
            rem = int(st.get("remaining", 0))
            h, rem2 = divmod(rem, 3600)
            m, s = divmod(rem2, 60)
            left = (f"{h} sa {m} dk" if h else (f"{m} dk {s} sn" if m else f"{s} sn"))
            self.awake_status.setText(
                f"Açık · {left} kaldı (toplam {st.get('minutes', 0)} dk)")
        else:
            self.awake_status.setText("Kapalı")

    def run_doctor(self):
        btn = getattr(self, "diag_btn", None)
        if btn is not None:
            btn.setDisabled(True)
            btn.setText("Tanılama çalışıyor…")
            QTimer.singleShot(12000, self._reset_diag_btn)
        self.toast("Tanılama çalıştırılıyor…")
        self.run_root(["doctor"], None, cb=self._doctor_done)

    def _reset_diag_btn(self):
        btn = getattr(self, "diag_btn", None)
        if btn is not None:
            btn.setEnabled(True)
            btn.setText("Tanılama çalıştır")

    def _doctor_done(self, lines):
        self._reset_diag_btn()
        self.log("[Tanılama]\n" + ("\n".join(lines[-80:]) if lines else "çıktı yok"))
        bad = [ln for ln in lines if "[UYARI]" in ln or "[HATA]" in ln]
        if bad:
            self.toast("Tanılama: uyarı/sorun var (Çıktı sayfasına bak)", ok=False)
        else:
            self.toast("Tanılama: sistem hazır")

    def disable_tcc(self):
        path = os.path.expanduser("~/.config/autostart/tuxedo-control-center-tray.desktop")
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(
                    "[Desktop Entry]\nType=Application\n"
                    "Name=TUXEDO Control Center (disabled)\n"
                    "Exec=/opt/tuxedo-control-center/tuxedo-control-center --tray\n"
                    "Hidden=true\nX-GNOME-Autostart-enabled=false\n")
        except OSError as exc:
            self.log(f"TCC autostart kapatılamadı: {exc}")
        try:
            subprocess.run(
                ["pkill", "-u", str(os.getuid()), "-f",
                 "^/opt/tuxedo-control-center/tuxedo-control-center"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except OSError:
            pass
        self.run_root(["tcc", "off"], None,
                      cb=lambda lines: self.log("[TCC]\n" + "\n".join(lines or [])))
        self.toast("TUXEDO Control Center kapatılıyor")

    # ---------- Temizlik ----------
    def _page_cleanup(self):
        page = QWidget()
        page.setObjectName("pageBody")
        l = QVBoxLayout(page)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(14)

        stats = QHBoxLayout()
        stats.setSpacing(14)
        stat_data = [
            ("TEMİZLENEBİLİR", "–", "Tara ile hesaplanır"),
            ("SON TARAMA", "Henüz taranmadı", "Yerel saat"),
            ("ROOT BAĞLANTISI", "Root pasif", "Paket/journal için gerekir"),
        ]
        stat_values = []
        for title, value, sub in stat_data:
            card = Card()
            cl2 = QVBoxLayout(card)
            cl2.setContentsMargins(18, 15, 18, 15)
            cl2.setSpacing(3)
            cl2.addWidget(make_title(title))
            val = QLabel(value)
            val.setStyleSheet("font-size: 22px; font-weight: 700;")
            cl2.addWidget(val)
            hint = QLabel(sub)
            hint.setObjectName("muted")
            cl2.addWidget(hint)
            stats.addWidget(card, 1)
            stat_values.append(val)
        self.clean_big_total, self.clean_last, self.clean_root_state = stat_values
        l.addLayout(stats)

        cc = Card()
        cl = QVBoxLayout(cc)
        cl.setContentsMargins(22, 20, 22, 20)
        cl.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(make_title("SİSTEM TEMİZLEYİCİ"))
        head.addStretch()
        ram = QPushButton("RAM önbelleğini boşalt")
        ram.setObjectName("ghost")
        ram.setCursor(Qt.CursorShape.PointingHandCursor)
        ram.clicked.connect(self.clean_ram)
        head.addWidget(ram)
        cl.addLayout(head)
        cl.addWidget(self._hint("Temizlenecek öğeleri seçin; boyutlar “Tara” ile hesaplanır. "
                                "Paket önbelleği, journal ve sistem önbellekleri için root "
                                "bağlantısı gerekir. Kullanıcı önbellekleri root gerektirmez."))

        self.clean_rows = {}
        for key, label, _kind in self.CLEAN_ITEMS:
            r = QHBoxLayout()
            r.setSpacing(10)
            cb = QCheckBox(label)
            cb.setChecked(True)
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            size = QLabel("–")
            size.setObjectName("muted")
            size.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            r.addWidget(cb, 1)
            r.addWidget(size)
            cl.addLayout(r)
            self.clean_rows[key] = (cb, size)

        cl.addSpacing(6)
        brow = QHBoxLayout()
        self.clean_total = QLabel("Toplam: –")
        self.clean_total.setObjectName("muted")
        scan = QPushButton("Tara")
        scan.setObjectName("ghost")
        scan.setCursor(Qt.CursorShape.PointingHandCursor)
        scan.clicked.connect(self.scan_cleanup)
        run = QPushButton("Seçilenleri temizle")
        run.setObjectName("primary")
        run.setCursor(Qt.CursorShape.PointingHandCursor)
        run.clicked.connect(lambda: self.run_cleanup())
        brow.addWidget(self.clean_total)
        brow.addStretch()
        brow.addWidget(scan)
        brow.addWidget(run)
        cl.addLayout(brow)

        l.addWidget(cc)

        quick = Card()
        ql = QVBoxLayout(quick)
        ql.setContentsMargins(22, 18, 22, 18)
        ql.setSpacing(10)
        ql.addWidget(make_title("HIZLI İŞLEMLER"))
        ql.addWidget(self._hint("Tüm listeyi işaretlemeden yalnızca belirli bir grubu "
                                "temizleyin."))
        qrow = QHBoxLayout()
        qrow.setSpacing(10)
        for label, keys in (
                ("Kullanıcı önbellekleri", ["cache", "thumb", "trash"]),
                ("Paket önbelleği + journal", ["pkg", "journal"]),
                ("Sistem önbellekleri", ["syscache"])):
            btn = QPushButton(label)
            btn.setObjectName("ghost")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda _=False, k=list(keys): self.run_cleanup(keys=k))
            qrow.addWidget(btn)
        qrow.addStretch()
        ql.addLayout(qrow)
        qrow2 = QHBoxLayout()
        qrow2.setSpacing(10)
        for label, args, confirm in (
                ("Yetim paketler (önizleme)", ["cleanup", "orphans"], None),
                ("Yetimleri kaldır", ["cleanup", "orphans", "--remove"],
                 "Tüm yetim paketler kaldırılacak. Devam edilsin mi?"),
                ("Flatpak unused", ["cleanup", "flatpak"], None),
                ("Docker prune", ["cleanup", "docker"],
                 "Kullanılmayan Docker imaj/önbellekleri temizlenecek. Devam edilsin mi?")):
            btn = QPushButton(label)
            btn.setObjectName("ghost")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda _=False, a=list(args), t=label, c=confirm:
                self.cleanup_confirm_or_run(a, t, c))
            qrow2.addWidget(btn)
        qrow2.addStretch()
        ql.addLayout(qrow2)
        l.addWidget(quick)

        l.addWidget(self._hint("İpucu: Temizlik sırasında oyun/uygulama kapanmaz; sadece "
                               "önbellek ve log dosyaları temizlenir. Sistem temizleyiciyi "
                               "tray menüsünden de çalıştırabilirsiniz."))
        l.addStretch()
        QTimer.singleShot(1500, self.scan_cleanup)
        return self._wrap_scroll(page)

    def scan_cleanup(self):
        sizes = {}
        for key, _label, _kind in self.CLEAN_ITEMS:
            if key == "pkg":
                sizes[key] = dir_bytes("/var/cache/pacman/pkg")
            elif key == "journal":
                sizes[key] = journal_bytes()
            elif key == "syscache":
                sizes[key] = sum(dir_bytes(p) for p in self.SYS_CACHES)
            else:
                sizes[key] = dir_bytes(self._clean_path(key))
            self.clean_rows[key][1].setText(human_bytes(sizes[key]))
        total = sum(sizes.values())
        shown = human_bytes(total)
        self.clean_total.setText(f"Toplam: {shown}")
        if hasattr(self, "clean_big_total"):
            self.clean_big_total.setText(shown)
        if hasattr(self, "clean_last"):
            self.clean_last.setText(time.strftime("%H:%M"))

    ROOT_CLEAN = {"pkg": "pkgcache", "journal": "journal", "syscache": "syscache"}

    def cleanup_confirm_or_run(self, args, title, confirm=None):
        if confirm:
            if not ask_confirm(self, "Onay", confirm, "Devam et", "Vazgeç"):
                return
        self.run_root(args, title)

    def run_cleanup(self, keys=None):
        if keys is None:
            sel = [k for k, (cb, _) in self.clean_rows.items() if cb.isChecked()]
        else:
            sel = list(keys)
        if not sel:
            self.toast("Temizlenecek öğe seçilmedi", ok=False)
            return
        freed = 0
        for key in sel:
            if key in ("trash", "thumb", "cache"):
                freed += rm_children(self._clean_path(key))
                if key == "trash":
                    rm_children(os.path.expanduser("~/.local/share/Trash/info"))
        if freed:
            self.log(f"Kullanıcı önbelleklerinden {human_bytes(freed)} temizlendi.")
            self.toast(f"{human_bytes(freed)} kullanıcı önbelleği temizlendi")

        self._pending_root = 0
        for key in sel:
            if key not in self.ROOT_CLEAN:
                continue
            args = ["cleanup", self.ROOT_CLEAN[key]]
            if key == "journal":
                args.append("20")
            self._pending_root += 1
            self.run_root(args, None,
                          cb=lambda lines, k=key: self._clean_done(k, lines))

        if self._pending_root:
            self.toast(f"Temizlik yapılıyor… ({self._pending_root} işlem)")
        else:
            QTimer.singleShot(700, self.scan_cleanup)
        QTimer.singleShot(900, self.refresh)

    def _clean_done(self, key, lines):
        name = {"pkg": "Paket önbelleği", "journal": "Journal", "syscache": "Sistem önbellekleri"}[key]
        shown = [ln for ln in lines if ln.strip()]
        self.log(f"[{name}]\n" + ("\n".join(shown[-8:]) if shown else "tamam"))
        self._pending_root = max(0, getattr(self, "_pending_root", 1) - 1)
        if self._pending_root == 0:
            self.toast(f"{name} temizlendi")
            self.scan_cleanup()
            QTimer.singleShot(800, self.refresh)

    def clean_ram(self):
        self.toast("RAM önbelleği temizleniyor…")
        self.run_root(["cleanup", "ram"], None, cb=self._ram_done)

    def _ram_done(self, lines):
        msg = "RAM temizlendi"
        for ln in lines:
            if ln.strip():
                self.log(ln)
            m = re.search(r"\(\+(-?\d+) MB\)", ln)
            if m:
                freed = int(m.group(1))
                msg = (f"RAM: +{freed} MB kullanılabilir" if freed >= 0
                       else f"RAM temizlendi ({freed} MB)")
        self.toast(msg)
        self.refresh()

    # ---------- Güncelleme ----------
    def _page_update(self):
        page = QWidget()
        page.setObjectName("pageBody")
        l = QVBoxLayout(page)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(14)

        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(22, 20, 22, 20)
        cl.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(make_title("GITHUB GÜNCELLEME"))
        head.addStretch()
        self.upd_badge = QLabel(f"v{APP_VERSION}")
        self.upd_badge.setObjectName("muted")
        head.addWidget(self.upd_badge)
        cl.addLayout(head)

        self.upd_current = QLabel(f"Kurulu sürüm: v{APP_VERSION}")
        self.upd_current.setStyleSheet("font-size: 18px; font-weight: 700;")
        cl.addWidget(self.upd_current)
        self.upd_status = QLabel("Henüz güncelleme kontrolü yapılmadı.")
        self.upd_status.setObjectName("muted")
        self.upd_status.setWordWrap(True)
        cl.addWidget(self.upd_status)

        row = QHBoxLayout()
        self.upd_auto = QCheckBox("Açılışta otomatik kontrol et")
        self.upd_auto.setChecked(bool(self.settings.get("auto_update_check", True)))
        self.upd_auto.toggled.connect(self._toggle_auto_update)
        row.addWidget(self.upd_auto)
        row.addStretch()
        self.upd_open_btn = QPushButton("GitHub sürümleri")
        self.upd_open_btn.setObjectName("ghost")
        self.upd_open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upd_open_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(RELEASES_PAGE)))
        row.addWidget(self.upd_open_btn)
        self.upd_check_btn = QPushButton("Güncelleme kontrol et")
        self.upd_check_btn.setObjectName("primary")
        self.upd_check_btn.setIcon(nav_icon("update", "#ffffff"))
        self.upd_check_btn.setIconSize(QSize(16, 16))
        self.upd_check_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upd_check_btn.clicked.connect(
            lambda: self._update_check(silent=False))
        row.addWidget(self.upd_check_btn)
        cl.addLayout(row)

        self.upd_info = QLabel("GitHub üzerindeki en son sürüm denetlenecek.")
        self.upd_info.setObjectName("muted")
        self.upd_info.setWordWrap(True)
        cl.addWidget(self.upd_info)

        self.upd_notes = QPlainTextEdit()
        self.upd_notes.setReadOnly(True)
        self.upd_notes.setPlaceholderText("Sürüm notları burada görünecek.")
        self.upd_notes.setMaximumHeight(150)
        cl.addWidget(self.upd_notes)

        self.upd_progress = QProgressBar()
        self.upd_progress.setRange(0, 100)
        self.upd_progress.setValue(0)
        self.upd_progress.setTextVisible(True)
        self.upd_progress.hide()
        cl.addWidget(self.upd_progress)
        self.upd_detail = QLabel("")
        self.upd_detail.setObjectName("muted")
        self.upd_detail.setWordWrap(True)
        self.upd_detail.hide()
        cl.addWidget(self.upd_detail)

        actions = QHBoxLayout()
        self.upd_install_btn = QPushButton("Güncellemeyi indir ve kur")
        self.upd_install_btn.setObjectName("primary")
        self.upd_install_btn.setIcon(nav_icon("update", "#ffffff"))
        self.upd_install_btn.setIconSize(QSize(16, 16))
        self.upd_install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upd_install_btn.setDisabled(True)
        self.upd_install_btn.clicked.connect(self._update_install)
        actions.addWidget(self.upd_install_btn)
        self.upd_restart_btn = QPushButton("Yeniden başlat")
        self.upd_restart_btn.setObjectName("ghost")
        self.upd_restart_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upd_restart_btn.hide()
        self.upd_restart_btn.clicked.connect(self._restart_app)
        actions.addWidget(self.upd_restart_btn)
        actions.addStretch()
        cl.addLayout(actions)

        cl.addWidget(self._hint("Kurulum, dağıtımınıza uygun paketle (deb/rpm/pacman) "
                                "veya portable arşivle yapılır. İndirilen dosya "
                                "SHA256SUMS-linux ile doğrulanır; yönetici parolası "
                                "yalnızca kurulum sırasında bir kez sorulur."))
        l.addWidget(card)
        l.addWidget(self._hint("Güncelleme kontrolü GitHub Releases API kullanır. "
                               "Otomatik kontrol yalnızca açılışta çalışır; kurulumu "
                               "her zaman siz başlatırsınız."))
        l.addStretch()
        return self._wrap_scroll(page)

    def _toggle_auto_update(self, checked):
        self.settings["auto_update_check"] = bool(checked)
        save_settings(self.settings)

    def _set_update_badge(self, text, kind="muted"):
        self.upd_badge.setText(text)
        self.upd_badge.setObjectName(
            "pillInfo" if kind == "info" else
            "pillOk" if kind == "ok" else "muted")
        self.upd_badge.style().unpolish(self.upd_badge)
        self.upd_badge.style().polish(self.upd_badge)

    def _mark_update(self, available, version=""):
        self._update_available = bool(available)
        if self.nav_update_btn:
            self.nav_update_btn.setText("Güncelleme •" if available else "Güncelleme")
            self.nav_update_btn.setToolTip(
                f"Yeni sürüm v{version} hazır" if available
                else "Güncelleme kontrol et")
        if self._tray_update_action:
            self._tray_update_action.setText(
                f"Güncelleme • v{version}" if available
                else "Güncelleme kontrol et")
        if available:
            self._set_update_badge("YENİ SÜRÜM", "info")
            self.upd_install_btn.show()
        else:
            self._set_update_badge("GÜNCEL" if version else "—", "ok")

    def _pick_update_asset(self, assets):
        family = distro_family()
        prefer = {"debian": "deb", "rpm": "rpm", "arch": "arch"}.get(
            family, "portable")
        candidates = []
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            kind = update_asset_kind(asset.get("name", ""))
            if kind and asset.get("browser_download_url"):
                candidates.append((kind, asset))
        for kind in (prefer, "portable"):
            for candidate_kind, asset in candidates:
                if candidate_kind == kind:
                    return asset
        return None

    def _net_request(self, url):
        req = QNetworkRequest(QUrl(url))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader,
                      f"OpenMonster/{APP_VERSION}")
        req.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        return req

    def _update_check(self, silent=False):
        if self._update_busy or self._update_reply is not None:
            return
        self._update_busy = True
        self._update_checked = True
        self.upd_check_btn.setDisabled(True)
        self.upd_install_btn.setDisabled(True)
        self.upd_install_btn.setText("Kontrol ediliyor…")
        self.upd_install_btn.setToolTip("Güncelleme kontrolü sürüyor")
        self.upd_status.setText("GitHub sürümleri kontrol ediliyor…")
        self.upd_detail.hide()
        self.upd_progress.hide()
        self._set_update_badge("KONTROL…", "muted")
        reply = self._net.get(self._net_request(RELEASES_API))
        self._update_reply = reply
        reply.finished.connect(
            lambda r=reply, s=silent: self._update_check_done(r, s))

    def _update_check_done(self, reply, silent):
        error = reply.error()
        error_text = reply.errorString()
        payload = bytes(reply.readAll()).decode("utf-8", "replace")
        reply.deleteLater()
        self._update_reply = None
        self._update_busy = False
        self.upd_check_btn.setEnabled(True)
        if error != QNetworkReply.NetworkError.NoError:
            self._update_checked = False
            self.upd_status.setText(f"Kontrol başarısız: {error_text}")
            self.upd_detail.setText("İnternet bağlantınızı ve GitHub erişimini "
                                    "kontrol edin.")
            self.upd_detail.show()
            self.upd_install_btn.setText("Güncellemeyi indir ve kur")
            self.upd_install_btn.setDisabled(True)
            self._set_update_badge("HATA", "muted")
            self.log(f"Güncelleme kontrolü başarısız: {error_text}")
            if not silent:
                self.toast("Güncelleme kontrolü başarısız", ok=False)
            return
        try:
            info = json.loads(payload)
            if not isinstance(info, dict):
                raise ValueError("geçersiz yanıt")
        except (ValueError, TypeError) as exc:
            self._update_checked = False
            self.upd_status.setText("GitHub yanıtı okunamadı.")
            self.upd_detail.setText(str(exc))
            self.upd_detail.show()
            self.upd_install_btn.setText("Güncellemeyi indir ve kur")
            self.upd_install_btn.setDisabled(True)
            self._set_update_badge("HATA", "muted")
            self.log(f"Güncelleme yanıtı okunamadı: {exc}")
            return

        self.settings["last_update_check"] = int(time.time())
        save_settings(self.settings)
        tag = str(info.get("tag_name") or info.get("name") or "")
        latest = parse_version(tag)
        if not latest:
            self._update_checked = False
            self.upd_status.setText("Sürüm bilgisi okunamadı.")
            self.upd_detail.setText(f"GitHub etiketi: {tag or '—'}")
            self.upd_detail.show()
            self.upd_install_btn.setText("Güncellemeyi indir ve kur")
            self.upd_install_btn.setDisabled(True)
            self._set_update_badge("HATA", "muted")
            return

        self._update_meta = info
        notes = str(info.get("body") or "").strip()
        self.upd_notes.setPlainText(notes or "Bu sürüm için not girilmemiş.")
        current = parse_version(APP_VERSION)
        assets = info.get("assets") if isinstance(info.get("assets"), list) else []
        checksums = next(
            (a for a in assets if isinstance(a, dict)
             and a.get("name") == "SHA256SUMS-linux"), None)
        self._update_checksums_url = (
            checksums.get("browser_download_url") if checksums else None)

        if latest <= current:
            self._update_asset = None
            self._update_available = False
            self.upd_status.setText(
                f"En güncel sürümü kullanıyorsunuz (v{APP_VERSION}).")
            self.upd_info.setText(
                f"Kurulu sürüm: v{APP_VERSION}  ·  GitHub: {tag}"
                "  ·  İndirilecek güncelleme yok.")
            self.upd_install_btn.setText("Güncel — indirilecek sürüm yok")
            self.upd_install_btn.setToolTip(
                "Kurulu sürüm GitHub'daki en son sürümle aynı.")
            self.upd_install_btn.setDisabled(True)
            self._mark_update(False, tag)
            if not silent:
                self.toast("Güncelleme yok; sürümünüz güncel")
            return

        self._update_asset = self._pick_update_asset(assets)
        if self._update_asset:
            size = human_bytes(self._update_asset.get("size") or 0)
            self.upd_info.setText(
                f"Yeni sürüm: {tag}  ·  paket: {self._update_asset.get('name')}"
                f"  ·  {size}")
            self.upd_install_btn.setText("Güncellemeyi indir ve kur")
            self.upd_install_btn.setToolTip(
                f"v{tag} paketini indir, SHA-256 ile doğrula ve kur.")
            self.upd_install_btn.setEnabled(True)
            self.upd_status.setText(
                f"Yeni sürüm {tag} hazır. İndirip kurabilirsiniz.")
        else:
            self._update_available = False
            self.upd_info.setText(
                f"Yeni sürüm: {tag}  ·  Bu dağıtım için uygun paket bulunamadı.")
            self.upd_status.setText(
                f"v{tag} yayınlandı ancak paket henüz yüklenmemiş olabilir. "
                "Birkaç dakika sonra tekrar kontrol edin.")
            self.upd_install_btn.setText("Paket henüz hazır değil")
            self.upd_install_btn.setToolTip(
                "Release paketleri yüklendikten sonra tekrar kontrol edin.")
            self.upd_install_btn.setDisabled(True)
            self._mark_update(False, "")
            self._set_update_badge("PAKET BEKLENİYOR", "muted")
            if not silent:
                self.toast("Güncelleme paketi henüz yayında değil", ok=False)
            return
        self._mark_update(True, tag)
        msg = f"Yeni sürüm {tag} mevcut"
        if silent:
            self.log(msg)
            self.toast(msg)
        else:
            self.toast(msg)

    def _update_download_progress(self, received, total):
        if total > 0:
            pct = int(received * 100 / total)
            self.upd_progress.setRange(0, 100)
            self.upd_progress.setValue(pct)
            self.upd_detail.setText(
                f"İndiriliyor… {human_bytes(received)} / {human_bytes(total)}")
        else:
            self.upd_progress.setRange(0, 0)
            self.upd_detail.setText(f"İndiriliyor… {human_bytes(received)}")
        self.upd_detail.show()

    def _update_install(self):
        if self._update_busy:
            return
        if not self._update_available or not self._update_asset:
            self.toast("Önce güncelleme kontrolü yapın", ok=False)
            return
        if not shutil.which("pkexec"):
            self.upd_status.setText("pkexec bulunamadı; otomatik kurulum yapılamıyor.")
            self.upd_detail.setText(
                "Paketi GitHub sürümlerinden indirip terminalde paket "
                "yöneticinizle kurabilirsiniz.")
            self.upd_detail.show()
            self.toast("Kurulum için pkexec gerekli", ok=False)
            return
        name = str(self._update_asset.get("name") or "")
        suffix = (".pkg.tar.zst" if name.endswith(".pkg.tar.zst") else
                  ".tar.gz" if name.endswith(".tar.gz") else
                  ".deb" if name.endswith(".deb") else
                  ".rpm" if name.endswith(".rpm") else ".bin")
        self._update_cleanup_tmp()
        try:
            fd, path = tempfile.mkstemp(prefix="openmonster-update-",
                                        suffix=suffix)
            os.close(fd)
        except OSError as exc:
            self._update_fail(f"Geçici dosya oluşturulamadı: {exc}")
            return
        self._update_tmp = path
        self._update_busy = True
        self.upd_check_btn.setDisabled(True)
        self.upd_install_btn.setDisabled(True)
        self.upd_restart_btn.hide()
        self.upd_status.setText(f"{name} indiriliyor…")
        self.upd_progress.setRange(0, 100)
        self.upd_progress.setValue(0)
        self.upd_progress.show()
        self.upd_detail.setText("İndirme başlatılıyor…")
        self.upd_detail.show()
        self.log(f"Güncelleme indiriliyor: {name}")
        reply = self._net.get(
            self._net_request(self._update_asset["browser_download_url"]))
        self._download_reply = reply
        reply.downloadProgress.connect(self._update_download_progress)
        reply.finished.connect(lambda r=reply: self._update_download_done(r))

    def _update_download_done(self, reply):
        error = reply.error()
        error_text = reply.errorString()
        data = bytes(reply.readAll())
        reply.deleteLater()
        self._download_reply = None
        if error != QNetworkReply.NetworkError.NoError or not data:
            self._update_fail(f"İndirme başarısız: {error_text}" if error
                              else "İndirilen dosya boş.")
            return
        try:
            with open(self._update_tmp, "wb") as fh:
                fh.write(data)
        except OSError as exc:
            self._update_fail(f"İndirilen dosya yazılamadı: {exc}")
            return
        if not self._update_checksums_url:
            self._update_fail("SHA256SUMS-linux bulunamadı; güvenlik için "
                              "kurulum durduruldu.")
            return
        self.upd_detail.setText("SHA-256 doğrulanıyor…")
        self.upd_progress.setRange(0, 0)
        reply = self._net.get(self._net_request(self._update_checksums_url))
        self._checksum_reply = reply
        reply.finished.connect(lambda r=reply: self._update_checksum_done(r))

    def _update_checksum_done(self, reply):
        error = reply.error()
        error_text = reply.errorString()
        text = bytes(reply.readAll()).decode("utf-8", "replace")
        reply.deleteLater()
        self._checksum_reply = None
        if error != QNetworkReply.NetworkError.NoError:
            self._update_fail(f"SHA256 dosyası indirilemedi: {error_text}")
            return
        asset_name = str((self._update_asset or {}).get("name") or "")
        expected = ""
        for line in text.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[-1].lstrip("*") == asset_name:
                expected = parts[0].lower()
                break
        if not expected:
            self._update_fail(f"SHA256 kaydı bulunamadı: {asset_name}")
            return
        try:
            digest = hashlib.sha256()
            with open(self._update_tmp, "rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    digest.update(chunk)
            actual = digest.hexdigest()
        except OSError as exc:
            self._update_fail(f"Dosya doğrulanamadı: {exc}")
            return
        if actual != expected:
            self._update_fail("SHA-256 uyuşmuyor; indirilen dosya kurulmadı.")
            return
        self.log("Güncelleme SHA-256 doğrulaması başarılı.")
        self.upd_detail.setText("Doğrulama başarılı; kurulum başlatılıyor…")
        self._update_install_file(self._update_tmp, self._update_asset)

    def _update_install_file(self, path, asset):
        name = str(asset.get("name") or "")
        kind = update_asset_kind(name)
        if kind == "portable":
            self._update_install_portable(path)
            return
        if kind == "deb":
            cmd = ["apt-get", "install", "-y", path]
        elif kind == "rpm":
            if shutil.which("dnf"):
                cmd = ["dnf", "install", "-y", path]
            elif shutil.which("zypper"):
                cmd = ["zypper", "--non-interactive", "install",
                       "--allow-unsigned-rpm", path]
            else:
                self._update_fail("dnf/zypper bulunamadı.")
                return
        elif kind == "arch":
            cmd = ["pacman", "-U", "--noconfirm", path]
        else:
            self._update_fail("Bu dosya türü otomatik kurulamıyor.")
            return
        backup = ("mkdir -p /var/backups/openmonster && "
                  "b=/var/backups/openmonster/$(date +%Y%m%d-%H%M%S) && "
                  "mkdir -p \"$b\" && cp -a /etc/openmonster/. \"$b\"/ 2>/dev/null || true")
        cmd_str = backup + "; " + " ".join(shlex.quote(str(x)) for x in cmd)
        self.log("Güncelleme öncesi ayarlar /var/backups/openmonster altına yedeklenecek.")
        self._run_update_proc(["pkexec", "/bin/bash", "-c", cmd_str])

    def _update_install_portable(self, path):
        try:
            tmpdir = tempfile.mkdtemp(prefix="openmonster-portable-")
            self._update_portable_dir = tmpdir
            with tarfile.open(path, "r:gz") as archive:
                root = os.path.realpath(tmpdir)
                for member in archive.getmembers():
                    target = os.path.realpath(os.path.join(tmpdir, member.name))
                    if target != root and not target.startswith(root + os.sep):
                        raise ValueError(f"güvensiz arşiv yolu: {member.name}")
                archive.extractall(tmpdir)
            matches = glob.glob(os.path.join(tmpdir, "*", "install.sh"))
            if not matches:
                matches = glob.glob(os.path.join(tmpdir, "install.sh"))
            if not matches:
                raise FileNotFoundError("install.sh bulunamadı")
            script = matches[0]
            self._run_update_proc(["pkexec", "/bin/bash", script],
                                  cwd=os.path.dirname(script))
        except (OSError, tarfile.TarError, ValueError) as exc:
            self._update_fail(f"Portable arşiv hazırlanamadı: {exc}")

    def _run_update_proc(self, args, cwd=None):
        self.upd_status.setText("Kurulum başlatılıyor…")
        self.upd_detail.setText("Yönetici parolası istenebilir. Çıktı günlüğe "
                                "yazılıyor…")
        self.upd_detail.show()
        self.upd_progress.setRange(0, 0)
        proc = QProcess(self)
        self._update_proc = proc
        self._update_proc_log = []
        env = QProcessEnvironment.systemEnvironment()
        env.insert("DEBIAN_FRONTEND", "noninteractive")
        env.insert("LC_ALL", "C")
        proc.setProcessEnvironment(env)
        if cwd:
            proc.setWorkingDirectory(cwd)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(
            lambda p=proc: self._update_proc_read(p))
        proc.finished.connect(
            lambda code, status, p=proc: self._update_proc_done(p, code, status))
        proc.errorOccurred.connect(
            lambda error, p=proc: self._update_proc_error(p, error))
        proc.start(args[0], args[1:])

    def _update_proc_read(self, proc):
        raw = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace")
        for line in raw.splitlines():
            line = line.strip()
            if line:
                self._update_proc_log.append(line)
                self.log(line)

    def _update_proc_error(self, proc, error):
        if self._update_proc is not proc:
            return
        if error == QProcess.ProcessError.FailedToStart:
            self._update_proc = None
            self._update_fail("Kurulum süreci başlatılamadı.")

    def _update_proc_done(self, proc, exit_code, exit_status):
        if self._update_proc is not proc:
            return
        self._update_proc_read(proc)
        self._update_proc = None
        if exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit:
            self._update_busy = False
            self.upd_check_btn.setEnabled(True)
            self.upd_progress.setRange(0, 100)
            self.upd_progress.setValue(100)
            self.upd_status.setText("Güncelleme kuruldu.")
            self.upd_detail.setText("Yeni sürümü kullanmak için OpenMonster'ı "
                                    "yeniden başlatın.")
            self.upd_detail.show()
            self.upd_install_btn.hide()
            self.upd_restart_btn.show()
            self._mark_update(False, "")
            self.toast("Güncelleme kuruldu; yeniden başlatın")
            self.log("Güncelleme başarıyla kuruldu.")
            self._update_cleanup_tmp()
        else:
            self._update_fail(
                f"Kurulum tamamlanmadı (çıkış kodu {exit_code}). "
                "Parola iptal edilmiş olabilir.")

    def _update_fail(self, message):
        self._update_busy = False
        self.upd_check_btn.setEnabled(True)
        can_retry = bool(self._update_available and self._update_asset)
        self.upd_install_btn.setText(
            "Güncellemeyi yeniden dene" if can_retry
            else "Güncellemeyi indir ve kur")
        self.upd_install_btn.setEnabled(can_retry)
        self.upd_install_btn.show()
        self.upd_restart_btn.hide()
        self.upd_progress.hide()
        self.upd_status.setText("Güncelleme kurulamadı.")
        self.upd_detail.setText(message)
        self.upd_detail.show()
        self.log(f"Güncelleme hatası: {message}")
        self.toast(message, ok=False)
        self._update_cleanup_tmp()

    def _update_cleanup_tmp(self):
        if self._update_tmp:
            try:
                os.unlink(self._update_tmp)
            except OSError:
                pass
            self._update_tmp = None
        if self._update_portable_dir:
            shutil.rmtree(self._update_portable_dir, ignore_errors=True)
            self._update_portable_dir = None

    def _restart_app(self):
        exe = shutil.which("openmonster")
        if exe:
            QProcess.startDetached(exe, [])
        else:
            QProcess.startDetached(
                sys.executable,
                [os.path.join(APP_DIR, "gui", "monstergui.py")])
        self.quit_app()

    # ---------- Cikti ----------
    def _page_log(self):
        page = QWidget()
        l = QVBoxLayout(page)
        l.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.setSpacing(8)
        diag = QPushButton("Tanılama")
        diag.setObjectName("ghost")
        diag.setCursor(Qt.CursorShape.PointingHandCursor)
        diag.setToolTip("Sistem tanılamasını çalıştır ve sonucu günlüğe yaz")
        diag.clicked.connect(self.run_doctor)
        row.addWidget(diag)
        fan_diag = QPushButton("Fan tanısı")
        fan_diag.setObjectName("ghost")
        fan_diag.setCursor(Qt.CursorShape.PointingHandCursor)
        fan_diag.clicked.connect(lambda: self._cmd(["fan", "diag"], "Fan tanı"))
        row.addWidget(fan_diag)
        copy = QPushButton("Kopyala")
        copy.setObjectName("ghost")
        copy.setCursor(Qt.CursorShape.PointingHandCursor)
        copy.setToolTip("Günlüğün tamamını panoya kopyala")
        copy.clicked.connect(self.copy_log)
        row.addWidget(copy)
        clear = QPushButton("Temizle")
        clear.setObjectName("ghost")
        clear.setCursor(Qt.CursorShape.PointingHandCursor)
        clear.clicked.connect(self.clear_log)
        row.addWidget(clear)
        rel = QPushButton("Root'u yenile")
        rel.setObjectName("ghost")
        rel.setCursor(Qt.CursorShape.PointingHandCursor)
        rel.setToolTip("Root yardımcı sürecini yeniden başlat")
        rel.clicked.connect(lambda: self.helper.send(["reload"]))
        row.addWidget(rel)
        row.addStretch()
        l.addLayout(row)
        self.logview = QPlainTextEdit()
        self.logview.setReadOnly(True)
        self.logview.setMaximumBlockCount(2000)
        l.addWidget(self.logview, 1)
        self.log("monster-gui hazır. Root yardımı arka planda başlatılacak.")
        return page

    def copy_log(self):
        QApplication.clipboard().setText(self.logview.toPlainText())
        self.toast("Çıktı panoya kopyalandı")

    def clear_log(self):
        self.logview.clear()
        self.log("Çıktı temizlendi.")

    # ---------- komut / durum ----------
    def _cmd(self, args, title=None):
        self.helper.send(args, title)

    def _got_pkg(self, lines):
        self._pkg_busy = False
        for ln in lines:
            m = re.match(r"\s*([\d.]+)\s*W", ln)
            if m:
                self._pkg_w = float(m.group(1))
                break

    def fan_apply(self):
        self._stop_curve()
        self._active_profile = None
        self.profile_lbl.setText("Profil: manuel fan")
        btn = self.fan_group.checkedButton()
        sel = btn.property("val") if btn else "both"
        fan = self.fan_slider.value()
        self._cmd(["fan", fan, "--fan", sel], "Fan")
        if sel == "both":
            self._save_last_settings({"name": "Manuel fan", "fan_mode": "manual",
                                      "fan": fan}, manual=True)

    def fan_ec_auto(self):
        self._stop_curve()
        self._active_profile = None
        self.profile_lbl.setText("Profil: EC otomatik")
        self.run_root(["fan", "auto"], "Fan otomatik")
        self._save_last_settings({"name": "EC otomatik", "fan_mode": "auto",
                                  "fan": 0}, manual=True)

    def _stop_curve(self):
        self._active_curve = None
        self._curve_last_pct = None
        timer = getattr(self, "_curve_timer", None)
        if timer is not None:
            timer.stop()

    def _curve_tick(self):
        if not self._active_curve or not self.helper.active:
            return
        temps = [t for t in (self._last_cpu_temp, self._last_gpu_temp)
                 if t is not None]
        if not temps:
            return
        hottest = max(temps)
        target = int(round(curve_pct(self._active_curve, hottest)))
        if hottest >= FAN_SAFETY_TEMP:
            target = max(target, FAN_SAFETY_MIN_PCT)
        target = max(0, min(100, target))
        if target == self._curve_last_pct:
            return
        if self.helper.current or self.helper.pending:
            return
        self._curve_last_pct = target
        self.helper.send(["fan", target, "--fan", "both"])

    def apply_profile(self, profile, manual=True):
        if not isinstance(profile, dict):
            return
        mid = profile.get("id")
        mode = self._mode_by_id(mid) if mid else None
        if mode is None:
            name = profile.get("name")
            mode = next((m for m in self.mode_store.get("modes", [])
                         if m.get("name") == name), None)
        if mode is None:
            self.log(f"Profil bulunamadı: {profile.get('name', '?')}")
            return
        self.select_mode(mode["id"])

    def _toggle_auto_profiles(self, checked):
        if checked:
            self.select_mode(modelib.AUTO_ID)
            return
        target = next((m for m in self.mode_store.get("modes", [])
                       if m.get("id") == "u:last-v1"), None)
        if target is None:
            target = next((m for m in self.mode_store.get("modes", [])
                           if m.get("id") == "builtin:balanced"), None)
        if target is None and self.mode_store.get("modes"):
            target = self.mode_store["modes"][0]
        if target is not None:
            self.select_mode(target["id"])

    def apply_power_limits(self):
        pl1 = self.pl1_spin.value()
        pl2 = self.pl2_spin.value()
        pl4 = self.pl4_spin.value()
        self._cmd(["power", pl1, pl2], "Güç limitleri")
        self._cmd(["power", "pl4", pl4], "PL4")
        self._save_last_settings({"name": "Manuel güç", "pl1_w": pl1,
                                  "pl2_w": pl2, "pl4_w": pl4}, manual=True)

    def apply_cpu_controls(self):
        gov = self.cpu_gov.currentData()
        epp = self.cpu_epp.currentData()
        max_freq = self.cpu_maxfreq.value()
        cores = self.cpu_cores.value()
        self.run_root(["cpu", "governor", gov], "CPU governor")
        self.run_root(["cpu", "epp", epp], "CPU EPP")
        self.run_root(["cpu", "max", max_freq], "CPU maksimum frekans")
        self.run_root(["cpu", "cores", cores], "CPU çekirdek sayısı")
        self._save_last_settings({"name": "Manuel CPU", "governor": gov,
                                  "epp": epp, "max_freq": max_freq,
                                  "cores": cores}, manual=True)

    def _battery_preset(self, pct):
        self.bat_spin.setValue(pct)
        if pct >= 100:
            self._cmd(["battery", "off"], "Batarya limiti kapalı")
        else:
            self._cmd(["battery", pct], f"Batarya limiti %{pct}")

    # ---- ozel fan profilleri ----
    def _save_profiles(self):
        caps = mode_caps_now()
        self.mode_caps = caps
        self.mode_store = modelib.sync_store_from_legacy(
            self.mode_store, self.profiles, caps)
        if not modelib.save_store(PROFILES_FILE, self.mode_store):
            self.toast("Profil dosyası yazılamadı", ok=False)
        self.profiles = modelib.legacy_profiles(self.mode_store, caps)
        active = self.mode_store.get("active", modelib.AUTO_ID)
        self.settings["manual_mode"] = (active != modelib.AUTO_ID)
        self.settings["auto_profiles"] = (active == modelib.AUTO_ID)
        save_settings(self.settings)
        self._rebuild_mode_cards()
        self._rebuild_profile_buttons()
        if hasattr(self, "tray_menu"):
            self._rebuild_tray_menu()
        self.sync_autoprofile()

    def _rebuild_profile_buttons(self):
        combo = getattr(self, "profile_combo", None)
        if combo is None:
            return
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for prof in self.profiles:
            combo.addItem(prof["name"], prof["name"])
        if current:
            idx = combo.findData(current)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        combo.blockSignals(False)

    def _selected_profile(self):
        combo = getattr(self, "profile_combo", None)
        if combo is None or not self.profiles:
            return None
        name = combo.currentData()
        for prof in self.profiles:
            if prof["name"] == name:
                return prof
        idx = combo.currentIndex()
        return self.profiles[idx] if 0 <= idx < len(self.profiles) else None

    def _apply_selected_profile(self):
        prof = self._selected_profile()
        if prof:
            self.apply_profile(prof)

    def _profile_menu(self, *_args):
        prof = self._selected_profile()
        if not prof or getattr(self, "profile_combo", None) is None:
            return
        mid = prof.get("id")
        menu = QMenu(self)
        edit = menu.addAction("Düzenle")
        delete = None if prof.get("builtin") else menu.addAction("Sil")
        menu.addSeparator()
        reset = menu.addAction("Tüm modları varsayılana döndür")
        anchor = self.profile_combo.mapToGlobal(self.profile_combo.rect().bottomLeft())
        act = menu.exec(anchor)
        if act is None:
            return
        if act is edit and mid:
            self._open_mode_editor(mid)
        elif delete is not None and act is delete and mid:
            self._delete_mode(mid)
        elif act is reset:
            self.reset_profiles()

    def _add_profile(self):
        self._open_mode_editor(None)

    # ---- fiziksel fan/profil tusu (KEY_F14 / KEY_F6 / EC biti) ----
    def _suppress_tcc_shortcut(self):
        """KDE'de TCC'nin Meta+Alt+F6 kısayolu fiziksel mod tuşuyla çakışır."""
        if os.environ.get("MONSTER_GUI_NO_ROOT") == "1":
            return
        if not self.settings.get("mode_key_enabled", True):
            return
        if "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
            return
        gdbus = shutil.which("gdbus")
        if not gdbus:
            return
        base = [gdbus, "call", "--session", "--dest", "org.kde.kglobalaccel"]
        try:
            info = subprocess.run(
                base + ["--object-path",
                        "/component/com_tuxedocomputers_tcc_desktop",
                        "--method",
                        "org.kde.kglobalaccel.Component.allShortcutInfos"],
                capture_output=True, text=True, timeout=2)
            if info.returncode != 0 or "_launch" not in info.stdout:
                return
            m = re.search(r"Default Context',\s*(?:@ai\s*)?\[([^\]]*)\]",
                          info.stdout)
            if not m or not m.group(1).strip():
                return
            acts = subprocess.run(
                base + ["--object-path", "/kglobalaccel",
                        "--method",
                        "org.kde.KGlobalAccel.allActionsForComponent",
                        "['com.tuxedocomputers.tcc.desktop']"],
                capture_output=True, text=True, timeout=2)
            if acts.returncode != 0:
                return
            data = ast.literal_eval(acts.stdout.strip())
            actions = data[0] if data else []
            ids = next((a for a in actions
                        if isinstance(a, list) and len(a) >= 2
                        and a[1] == "_launch"), None)
            if not ids:
                return
            res = subprocess.run(
                base + ["--object-path", "/kglobalaccel",
                        "--method",
                        "org.kde.KGlobalAccel.setForeignShortcut",
                        repr(ids), "@ai []"],
                capture_output=True, text=True, timeout=2)
            if res.returncode == 0:
                self.log("TCC Meta+Alt+F6 kısayolu devre dışı bırakıldı "
                         "(fiziksel mod tuşu).")
        except (OSError, subprocess.SubprocessError, ValueError, SyntaxError):
            return

    def _mode_key_toggled(self, checked):
        self.settings["mode_key_enabled"] = bool(checked)
        save_settings(self.settings)
        self.log("Fiziksel mod tuşu: " + ("açık" if checked else "kapalı"))
        if checked:
            self._suppress_tcc_shortcut()

    def on_helper_event(self, name):
        if name in ("fankey", "key:184"):
            if not self._cap_enabled("mode_key"):
                return
            if not self.settings.get("mode_key_enabled", True):
                self.log("Fiziksel mod tuşu kapalı; olay yok sayıldı.")
                return
            now = time.monotonic()
            if now - getattr(self, "_last_fankey_ts", 0.0) < 0.4:
                return
            self._last_fankey_ts = now
            self._cycle_profile()
        elif name:
            self.log(f"Fiziksel tuş olayı: {name}")

    def _cycle_profile(self):
        modes = [m for m in self.mode_store.get("modes", [])
                 if isinstance(m, dict) and m.get("id")]
        if not modes:
            return
        active = self.mode_store.get("active", modelib.AUTO_ID)
        ids = [m.get("id") for m in modes]
        if active in ids:
            idx = (ids.index(active) + 1) % len(modes)
        else:
            idx = 0
        self._profile_idx = idx
        mode = modes[idx]
        name = mode.get("name") or mode.get("id")
        self.log(f"Fiziksel tuş → mod: {name}")
        self.select_mode(mode["id"])

    # ---- klavye animasyonlari ----
    ANIM_MODES = ("rainbow", "breathe", "heartbeat", "fire", "fade", "strobe")

    def _kbd_timeout_changed(self, _idx=None):
        if not hasattr(self, "kbd_timeout_combo"):
            return
        mins = int(self.kbd_timeout_combo.currentData() or 0)
        self.settings["kbd_idle_timeout_min"] = mins
        save_settings(self.settings)
        self.sync_autoprofile()
        self.log(f"Klavye boşta kapanma: {self.kbd_timeout_combo.currentText()}")

    def _start_anim_combo(self):
        idx = max(0, min(self.anim_combo.currentIndex(), len(self.ANIM_MODES) - 1))
        self._start_anim(self.ANIM_MODES[idx])

    def _start_anim(self, mode, label=None, persist=True):
        if self._anim_timer:
            self._anim_timer.stop()
            self._anim_timer = None
        if mode not in ANIM_MODES:
            return
        if not kbd_led_dir():
            self.log("Klavye LED cihazı bulunamadı.")
            return
        self._anim_mode = mode
        self._anim_t0 = time.monotonic()
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._anim_tick)
        self._anim_timer.start(100)
        if persist:
            self._set_saved_animation(mode)
        shown = label or ANIM_LABELS[ANIM_MODES.index(mode)]
        self.log(f"Klavye animasyonu: {shown}")
        self._update_kb_status()

    def _stop_anim(self, clear_saved=True, quiet=False):
        if self._anim_timer:
            self._anim_timer.stop()
            self._anim_timer = None
            if not quiet:
                self.log("Klavye animasyonu durdu.")
        if clear_saved:
            self._set_saved_animation("")
        self._update_kb_status()

    def _anim_tick(self):
        m = self._anim_mode
        t = time.monotonic() - self._anim_t0
        color = None
        pct = None
        if m == "rainbow":
            self._anim_hue = (self._anim_hue + 9) % 360
            c = QColor.fromHsv(self._anim_hue, 255, 255)
            color = (c.red(), c.green(), c.blue())
        elif m == "breathe":
            v = int((math.sin(t * 2.2) + 1) * 50)
            pct = max(5, min(100, v))
        elif m == "heartbeat":
            ph = t % 1.1
            b1 = math.exp(-((ph - 0.10) * 14) ** 2)
            b2 = math.exp(-((ph - 0.32) * 14) ** 2) * 0.7
            pct = max(5, int(8 + 92 * max(b1, b2)))
        elif m == "fire":
            c = QColor.fromHsv(random.randint(5, 38), 255, random.randint(150, 255))
            color = (c.red(), c.green(), c.blue())
        elif m == "fade":
            k = (math.sin(t * 1.4) + 1) / 2
            c1, c2 = QColor("#00e5ff"), QColor("#c026d3")
            color = (int(c1.red() * (1 - k) + c2.red() * k),
                     int(c1.green() * (1 - k) + c2.green() * k),
                     int(c1.blue() * (1 - k) + c2.blue() * k))
        else:  # strobe
            pct = 100 if (t % 0.5) < 0.25 else 0
        if not kbd_apply_direct(color=color, pct=pct):
            self._stop_anim(clear_saved=False)
            if not self._kbd_warned:
                self._kbd_warned = True
                self.log("Klavye LED'e yazılamadı (izin yok).")

    def kb_apply(self):
        self.set_kbd_brightness(self.kb_slider.value(), "Klavye parlaklık")

    def pick_color(self):
        cur = self.kbd.get("color", [255, 255, 255])
        initial = QColor(*cur) if isinstance(cur, (list, tuple)) and len(cur) == 3 else QColor(C_ACCENT)
        c = QColorDialog.getColor(initial, self, "Klavye rengi seç")
        if c.isValid():
            self.set_kbd_color(c.red(), c.green(), c.blue(), "renk")

    def log(self, text):
        self.logview.appendPlainText(text)
        sb = self.logview.verticalScrollBar()
        sb.setValue(sb.maximum())

    def set_root_status(self, active, text=None):
        if active is None:
            self.pill.setText(f"● {text or 'bağlanıyor…'}")
            self.pill.setObjectName("pillBad")
        elif active:
            self.pill.setText("● Root aktif")
            self.pill.setObjectName("pillOk")
            self.connect_btn.setDisabled(True)
            self._flush_waiting()
            # Root baglantisi kurulunca acilis ayarlarini sistemde guncelle.
            QTimer.singleShot(400, self.sync_autoprofile)
            pending = getattr(self, "_pending_anim", None)
            if pending:
                self._pending_anim = None
                QTimer.singleShot(150, lambda: self._start_anim(*pending))
        else:
            self.pill.setText("● Root pasif")
            self.pill.setObjectName("pillBad")
            self.connect_btn.setDisabled(False)
            self._pkg_busy = False
            self._pkg_w = None
            self._waiting.clear()
        self.pill.style().unpolish(self.pill)
        self.pill.style().polish(self.pill)
        if hasattr(self, "clean_root_state"):
            if active is None:
                self.clean_root_state.setText("Bağlanıyor…")
                color = C_WARN
            elif active:
                self.clean_root_state.setText("Root aktif")
                color = C_OK
            else:
                self.clean_root_state.setText("Root pasif")
                color = C_MUTED
            self.clean_root_state.setStyleSheet(
                f"font-size:22px; font-weight:700; color:{color};")

    def closeEvent(self, ev):
        if (not self._quitting and getattr(self, "tray", None)
                and self.tray.isVisible()):
            ev.ignore()
            self._webcam_stop_preview()
            self.hide()
            if not self._tray_note_shown:
                self._tray_note_shown = True
                self.tray.showMessage(
                    APP_NAME, "Arka planda çalışıyor. Menü için sistem tepsisindeki "
                    "simgeye sağ tıklayın.", QSystemTrayIcon.MessageIcon.Information, 3500)
            return
        self._save_window_state()
        self._stop_anim()
        self._webcam_stop_preview()
        super().closeEvent(ev)

    # ---------- canli veri ----------
    def _read_thermal(self):
        """Sicaklik/fan okumasi; pencere gizliyken de fan egrisi icin calisir."""
        hw = uniwill_hwmon()
        if not hw:
            c = coretemp_max()
            if c is not None:
                self._last_cpu_temp = c
                self.g_cpu.set(c, f"{c:.0f}", temp_color(c))
            self.g_fan1.set(0, "–", C_MUTED, "uniwill modülü yok")
            self.g_fan2.set(0, "–", C_MUTED, "uniwill modülü yok")
            return
        t1 = rread(os.path.join(hw, "temp1_input"))
        t2 = rread(os.path.join(hw, "temp2_input"))
        f1 = rread(os.path.join(hw, "fan1_input"))
        f2 = rread(os.path.join(hw, "fan2_input"))
        d1 = int(rread(os.path.join(hw, "pwm1")) or 0)
        d2 = int(rread(os.path.join(hw, "pwm2")) or 0)
        if t1:
            c = float(t1) / 1000
            self._last_cpu_temp = c
            self.g_cpu.set(c, f"{c:.0f}", temp_color(c))
        if t2:
            g = float(t2) / 1000
            self._last_gpu_temp = g
            self.g_gpu.set(g, f"{g:.0f}", temp_color(g))
        if f1:
            duty = d1 * 100 / 200
            self.g_fan1.set(duty, f"{int(f1):,}", C_ACCENT, f"%{duty:.0f}")
        if f2:
            duty = d2 * 100 / 200
            self.g_fan2.set(duty, f"{int(f2):,}", C_ACCENT, f"%{duty:.0f}")

    def refresh(self):
        self._read_thermal()
        self._refresh_mode_ui()
        self._update_tray_summary()
        self._sync_kbd_from_conf(update_ui=True, persist=True)
        self._update_kb_status()
        self._update_awake_status()
        # Pencere tepsideyken agir okumalari (nvidia-smi, disk vb.) durdur.
        if (getattr(self, "_stats_ready", False) and not self.isVisible()
                and getattr(self, "tray", None) and self.tray.isVisible()):
            return
        self._tick += 1
        if self.helper.active and not self._pkg_busy and self._tick % 3 == 1:
            self._pkg_busy = True
            self.helper.send(["power", "stat"], cb=self._got_pkg)

        freq = cpu_freq_ghz()
        cpu_sub = f"{freq:.1f} GHz" if freq else ""
        if self._pkg_w is not None:
            cpu_sub = (cpu_sub + " · " if cpu_sub else "") + f"{self._pkg_w:.0f} W"
        if self._last_cpu_temp is not None:
            c = self._last_cpu_temp
            self.g_cpu.set(c, f"{c:.0f}", temp_color(c), cpu_sub)

        nv = nvidia_stats()
        if self._cpu_title is None:
            cn = cpu_name_short()
            if cn:
                self._cpu_title = f"CPU · {cn}"
                self.g_cpu.set_title(self._cpu_title)
        if nv and nv.get("name") and self._gpu_title is None:
            gn = gpu_name_short(nv["name"])
            if gn:
                self._gpu_title = f"GPU · {gn}"
                self.g_gpu.set_title(self._gpu_title)
        if nv:
            parts = []
            if nv.get("clock"):
                parts.append(f"{nv['clock'] / 1000:.1f} GHz")
            if nv.get("power"):
                parts.append(f"{nv['power']:.0f} W")
            if parts:
                self.g_gpu.set_sub(" · ".join(parts))
            if nv.get("temp") is not None and uniwill_hwmon() is None:
                g = float(nv["temp"])
                self._last_gpu_temp = g
                self.g_gpu.set(g, f"{g:.0f}", temp_color(g))
        if nv and nv["util"] is not None:
            util = nv["util"]
            mu = nv["mem_used"] or 0
            mt = nv["mem_total"] or 0
            sub = f"{mu / 1024:.1f}/{mt / 1024:.0f} GB"
            if nv["temp"] is not None:
                sub = f"{nv['temp']:.0f}°C · " + sub
            self.g_gpu_load.set(util, f"{util:.0f}",
                                C_HOT if util >= 90 else C_ACCENT, sub)
        else:
            self.g_gpu_load.set(0, "–", C_MUTED, "nvidia-smi yok")

        rs = ram_stats()
        if rs:
            pct, used, total = rs
            self.g_ram.set(pct, f"{pct:.0f}", C_WARN if pct >= 80 else C_ACCENT,
                           f"{used:.1f}/{total:.0f} GB")
        else:
            self.g_ram.set(0, "–", C_MUTED, "")

        di = disk_info()
        if di:
            if di["usage"] is not None:
                self.g_diskuse.set(di["usage"], f"{di['usage']:.0f}",
                                   C_WARN if di["usage"] >= 90 else C_ACCENT,
                                   f"{(di['free_gb'] or 0):.0f} GB boş")
            if di["temp"] is not None:
                self.g_disktemp.set(di["temp"], f"{di['temp']:.0f}",
                                    temp_color(di["temp"]), "")
            else:
                self.g_disktemp.set(0, "–", C_MUTED, "")
            self.disk_model.setText(di["model"].strip() or "Disk")
            if di["read_mbs"] is not None:
                self.disk_read.setText(human(di["read_mbs"] * 1e6) + "/s")
                self.disk_write.setText(human((di["write_mbs"] or 0) * 1e6) + "/s")
            self.disk_free.setText(f"Boş alan: {(di['free_gb'] or 0):.0f} GB / "
                                   f"{(di['total_gb'] or 0):.0f} GB")

        cap = rread(BAT + "/capacity")
        stat = rread(BAT + "/status")
        if cap:
            pct = int(cap)
            self.bat_val.setText(f"%{pct}")
            self.bat_state.setText(stat or "?")
            self.bat_bar.set_pct(pct, C_OK if pct > 40 else C_WARN)

        idxmap = {}
        for i in range(4):
            n = rread(f"{RAPL}/constraint_{i}_name")
            if n:
                idxmap[n] = i
        for kind, lbl, w in (("long_term", "PL1", self.pl1_val),
                             ("short_term", "PL2", self.pl2_val),
                             ("peak_power", "PL4", self.pl4_val)):
            if kind in idxmap:
                uw = rread(f"{RAPL}/constraint_{idxmap[kind]}_power_limit_uw")
                if uw:
                    w.setText(f"{lbl} {int(uw) / 1e6:.0f} W")
                maxuw = rread(f"{RAPL}/constraint_{idxmap[kind]}_max_power_limit_uw")
                base = int(maxuw) / 1e6 if maxuw else (int(uw) / 1e6 if uw else None)
                if base:
                    if kind == "peak_power":
                        self._max_pl4_w = max(self._max_pl4_w or 0, base)
                    else:
                        self._max_pl_w = max(self._max_pl_w or 0, base)
        self._stats_ready = True


def main():
    apply_mode_id = None
    if "--apply-mode" in sys.argv:
        idx = sys.argv.index("--apply-mode")
        if idx + 1 >= len(sys.argv) or sys.argv[idx + 1].startswith("--"):
            print("kullanim: openmonster --apply-mode <mod>", file=sys.stderr)
            sys.exit(2)
        apply_mode_id = sys.argv[idx + 1]
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    app.setApplicationVersion(APP_VERSION)
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(app_icon())
    apply_app_theme(app)
    app.setQuitOnLastWindowClosed(False)
    server_name = f"openmonster-{os.getuid()}"
    probe = QLocalSocket()
    probe.connectToServer(server_name)
    if probe.waitForConnected(200):
        if apply_mode_id:
            probe.write(f"mode {apply_mode_id}\n".encode("utf-8"))
        else:
            probe.write(b"show\n")
        probe.waitForBytesWritten(250)
        probe.disconnectFromServer()
        return
    lock = QLockFile(os.path.join(tempfile.gettempdir(), server_name + ".lock"))
    if not lock.tryLock(100):
        show_message(
            None, APP_NAME,
            "OpenMonster zaten çalışıyor. Sistem tepsisindeki simgeyi kullanın.")
        return
    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    server.listen(server_name)
    hidden = ("--tray" in sys.argv or "--minimized" in sys.argv
              or bool(apply_mode_id))
    win = Main(start_hidden=hidden)

    def _activate_existing():
        while server.hasPendingConnections():
            sock = server.nextPendingConnection()
            sock.waitForReadyRead(150)
            raw = bytes(sock.readAll()).decode("utf-8", "ignore")
            sock.disconnectFromServer()
            sock.deleteLater()
            if raw.startswith("mode "):
                mid = raw[5:].strip().splitlines()[0] if raw[5:].strip() else ""
                if mid:
                    win.select_mode(mid)
            else:
                win.show_window()

    server.newConnection.connect(_activate_existing)
    if apply_mode_id:
        QTimer.singleShot(0, lambda: win.select_mode(apply_mode_id))
    if not hidden or not win.tray.isVisible():
        win.show()
    rc = app.exec()
    server.close()
    lock.unlock()
    sys.exit(rc)


if __name__ == "__main__":
    main()
