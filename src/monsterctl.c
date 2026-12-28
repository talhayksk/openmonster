// monster-ctl: Monster/Uniwill notebook kontrol araci (Linux)
// EC erisimi: acpi_call modulu -> /proc/acpi/call -> \_SB.INOU.ECRR / \_SB.INOU.ECRW
// Kaynak adresler: linux/drivers/platform/x86/uniwill/uniwill-laptop.c
// SPDX-License-Identifier: GPL-3.0-or-later

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <unistd.h>
#include <ctype.h>
#include <signal.h>
#include <errno.h>
#include <fcntl.h>
#include <dirent.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <stdarg.h>
#include <sys/file.h>
#include <sys/utsname.h>
#include <pwd.h>
#include <linux/input.h>

#define TUXEDO_IO_DEV          "/dev/tuxedo_io"
#define TIO_MAGIC              0xEC
#define TIO_R_HWCHECK_CL       _IOR(TIO_MAGIC, 0x05, int32_t*)
#define TIO_W_CL_FANSPEED      _IOW(TIO_MAGIC + 2, 0x10, int32_t*)
#define TIO_W_CL_FANAUTO       _IOW(TIO_MAGIC + 2, 0x11, int32_t*)

#define CHARGE_LIMIT_SYSFS     BAT_PATH "/charge_control_end_threshold"

#define ACPI_CALL_PATH   "/proc/acpi/call"
#define EC_METHOD_READ   "\\_SB.INOU.ECRR"
#define EC_METHOD_WRITE  "\\_SB.INOU.ECRW"

// ---- Uniwill EC Register Adresleri (linux kernel kaynakli) ----
#define EC_AP_OEM            0x0741u // bit0: ENABLE_MANUAL_CTRL
#define EC_SUPPORT5          0x0742u // bit4: FAN_TURBO, bit5: FAN_SUPPORT
#define EC_MANUAL_FAN_CTRL   0x0751u // bit7: FAN_MODE_USER
#define EC_PWM_1             0x075Bu // Main/1. fan duty (0..200) (saltokunur yansitma)
#define EC_PWM_2             0x075Cu // Secondary/2. fan duty

// ---- Uniwill "universel fan ctrl" tablo (EC kendisini surer) ----
#define EC_CPU_TEMP_END_TABLE   0x0F00u
#define EC_CPU_TEMP_START_TABLE 0x0F10u
#define EC_CPU_FAN_SPEED_TABLE  0x0F20u
#define EC_GPU_TEMP_END_TABLE   0x0F30u
#define EC_GPU_TEMP_START_TABLE 0x0F40u
#define EC_GPU_FAN_SPEED_TABLE  0x0F50u
#define FAN_TABLE_LEN 16
#define TABLE_BACKUP_PATH "/var/lib/monster-ctrl/fan_tables.bin"
#define EC_CHARGE_CTRL       0x07B9u // bit0..6: charge limit (%), bit7: reached
#define EC_CPU_TEMP          0x043Eu
#define EC_GPU_TEMP          0x044Fu
#define EC_CPU_PL1           0x0783u // CPU surekli guc limiti (PL1), ham bayt
#define EC_CPU_PL2           0x0784u // CPU kisa sureli guc limiti (PL2), ham bayt
#define EC_FAN0_DIRECT       0x1804u // dogrudan fan0 hiz registeri (0..200)
#define EC_FAN1_DIRECT       0x1809u // dogrudan fan1 hiz registeri (0..200)

#define PWM_MAX              200u

// ---- Sistem dosyalari ----
#define HWMON_DIR            "/sys/class/hwmon"
#define BAT_PATH             "/sys/class/power_supply/BAT0"
/* Tercih sirasi: tuxedo_keyboard (rgb:kbd_backlight) -> uniwill-laptop fallback.
 * Monster/Tongfang kasalarda kernel uniwill-laptop LED'i (force=1) parlaklik
 * yazimini uygulamiyor; tuxedo-drivers LED'i (rgb:kbd_backlight) calisiyor. */
#define KBD_LED_RGB          "/sys/class/leds/rgb:kbd_backlight"
#define KBD_LED_UNIWILL      "/sys/class/leds/uniwill:multicolor:kbd_backlight"
#define RAPL_DIR             "/sys/class/powercap/intel-rapl:0"
#define BACKLIGHT_DIR        "/sys/class/backlight"
#define CPUFREQ_DIR          "/sys/devices/system/cpu/cpufreq"
#define CPU_SYS_DIR          "/sys/devices/system/cpu"
#define AUTO_CONFIG_DIR      "/etc/openmonster"
#define AUTO_CONFIG_PATH     AUTO_CONFIG_DIR "/autoprofile.conf"
#define AUTO_PREVIEW_PATH    AUTO_CONFIG_DIR "/preview.conf"
#define AUTO_PREVIEW_UNTIL   "/run/openmonster/preview.until"
#define WEBCAM_USB_STORE     "/run/openmonster/webcam.usb"
#define TUXEDO_KBD_DIR       "/sys/devices/platform/tuxedo_keyboard"
#define TUXEDO_CHARGE_PROFILE TUXEDO_KBD_DIR "/charging_profile/charging_profile"
#define UNIWILL_PLATFORM_DIR "/sys/devices/platform/INOU0000:00"
#define KBD_CONFIG_PATH      AUTO_CONFIG_DIR "/kbd.conf"

#define FAN_SAFETY_TEMP      70
#define FAN_SAFETY_MIN_PCT   40

static int ac_online_c(void);

// ---------- yardimcilar ----------
static void trim(char *s)
{
	char *p = s;
	while (isspace((unsigned char)*p)) p++;
	if (p != s) memmove(s, p, strlen(p) + 1);
	char *e = s + strlen(s);
	while (e > s && isspace((unsigned char)e[-1])) *--e = '\0';
}

static int read_sys(const char *path, char *buf, size_t len)
{
	FILE *f = fopen(path, "r");
	if (!f) return -1;
	if (!fgets(buf, (int)len, f)) { fclose(f); return -1; }
	fclose(f);
	trim(buf);
	return 0;
}

static int write_sys(const char *path, const char *content)
{
	FILE *f = fopen(path, "w");
	if (!f) return -1;
	fputs(content, f);
	fclose(f);
	return 0;
}

#define KBD_MAX_LEDS 12
static int kbd_led_bases(char bases[][160], int max)
{
	static const char *known[] = {
		KBD_LED_RGB, KBD_LED_UNIWILL,
		"/sys/class/leds/uniwill:rgb:kbd_backlight",
	};
	int n = 0;
	for (size_t i = 0; i < sizeof(known) / sizeof(known[0]) && n < max; i++) {
		char p[256];
		snprintf(p, sizeof(p), "%s/max_brightness", known[i]);
		if (access(p, R_OK) == 0) snprintf(bases[n++], 160, "%s", known[i]);
	}
	DIR *d = opendir("/sys/class/leds");
	if (d) {
		struct dirent *de;
		while ((de = readdir(d)) && n < max) {
			if (strncmp(de->d_name, "rgb:kbd_backlight", 17) != 0) continue;
			char base[160];
			snprintf(base, sizeof(base), "/sys/class/leds/%s", de->d_name);
			int dup = 0;
			for (int i = 0; i < n; i++)
				if (strcmp(bases[i], base) == 0) dup = 1;
			if (dup) continue;
			char p[256];
			snprintf(p, sizeof(p), "%s/max_brightness", base);
			if (access(p, R_OK) == 0) snprintf(bases[n++], 160, "%s", base);
		}
		closedir(d);
	}
	return n;
}

static const char *kbd_led_base(void)
{
	static char first[160];
	char bases[KBD_MAX_LEDS][160];
	int n = kbd_led_bases(bases, KBD_MAX_LEDS);
	if (n > 0) {
		snprintf(first, sizeof(first), "%s", bases[0]);
		return first;
	}
	return KBD_LED_RGB;
}

static int led_write(const char *file, const char *val)
{
	char path[256];
	snprintf(path, sizeof(path), "%s/%s", kbd_led_base(), file);
	return write_sys(path, val);
}

static int led_read(const char *file, char *buf, size_t len)
{
	char path[256];
	snprintf(path, sizeof(path), "%s/%s", kbd_led_base(), file);
	return read_sys(path, buf, len);
}

static int led_dev_exists(const char *base)
{
	char p[256];
	snprintf(p, sizeof(p), "%s/max_brightness", base);
	return access(p, R_OK) == 0;
}

static int led_dev_read(const char *base, const char *file, char *buf, size_t len)
{
	char p[256];
	snprintf(p, sizeof(p), "%s/%s", base, file);
	return read_sys(p, buf, len);
}

static int led_dev_write(const char *base, const char *file, const char *val)
{
	char p[256];
	snprintf(p, sizeof(p), "%s/%s", base, file);
	return write_sys(p, val);
}

static int kbd_color_to_led(const char *base, int r, int g, int b)
{
	char buf[96], v[32];
	int mr = 255, mg = 255, mb = 255;
	if (led_dev_read(base, "multi_max_intensity", buf, sizeof(buf)) == 0)
		(void)sscanf(buf, "%d %d %d", &mr, &mg, &mb);
	if (mr <= 0) mr = 255;
	if (mg <= 0) mg = 255;
	if (mb <= 0) mb = 255;
	int sr = r * mr / 255, sg = g * mg / 255, sb = b * mb / 255;
	if (r > 0 && sr == 0) sr = 1;
	if (g > 0 && sg == 0) sg = 1;
	if (b > 0 && sb == 0) sb = 1;
	snprintf(v, sizeof(v), "%d %d %d", sr, sg, sb);
	return led_dev_write(base, "multi_intensity", v);
}

/* Rengi tercih edilen LED'e yaz; ikinci LED arayuzunun onbellegini de
 * ayni renge getir. Monster/Tongfang kasalarda kernel uniwill-laptop
 * surucusu uyku/uyanmada kendi LED rengini (varsayilan turkuaz) EC'ye
 * geri yazabildigi icin iki arayuz senkron tutulur. */
static int kbd_write_color(int r, int g, int b)
{
	char bases[KBD_MAX_LEDS][160];
	int n = kbd_led_bases(bases, KBD_MAX_LEDS);
	if (n <= 0) return -1;
	int rc = 0, ok = 0;
	for (int i = 0; i < n; i++) {
		if (kbd_color_to_led(bases[i], r, g, b) == 0) ok = 1;
		else if (i == 0) rc = -1;
	}
	return ok ? rc : -1;
}

static int kbd_brightness_to_led(const char *base, int pct, int *out_bri, int *out_max)
{
	char buf[32], v[16];
	if (led_dev_read(base, "max_brightness", buf, sizeof(buf)) != 0) return -1;
	int maxb = atoi(buf);
	if (maxb <= 0) maxb = 255;
	int bri = maxb * pct / 100;
	if (pct > 0 && bri < 1) bri = 1;
	snprintf(v, sizeof(v), "%d", bri);
	if (led_dev_write(base, "brightness", v) != 0) return -1;
	if (out_bri) *out_bri = bri;
	if (out_max) *out_max = maxb;
	return 0;
}

/* Parlakligi yuzde olarak yaz; yazilan degeri ve max'i dondur.
 * Ikinci LED arayuzune de ayni parlakligi best-effort yazar. */
static int kbd_write_brightness_pct(int pct, int *out_bri, int *out_max)
{
	char bases[KBD_MAX_LEDS][160];
	int n = kbd_led_bases(bases, KBD_MAX_LEDS);
	if (n <= 0) return -1;
	int rc = 0, ok = 0;
	for (int i = 0; i < n; i++) {
		int bri = 0, mx = 0;
		if (kbd_brightness_to_led(bases[i], pct, &bri, &mx) == 0) {
			if (!ok) {
				if (out_bri) *out_bri = bri;
				if (out_max) *out_max = mx;
			}
			ok = 1;
		} else if (i == 0) {
			rc = -1;
		}
	}
	return ok ? rc : -1;
}

static int kbd_conf_write(int brightness, int r, int g, int b)
{
	FILE *f = fopen(KBD_CONFIG_PATH, "w");
	if (!f) return -1;
	fprintf(f,
		"# OpenMonster klavye ayarlari (video grubu yazabilir)\n"
		"kbd_brightness=%d\nkbd_color_r=%d\nkbd_color_g=%d\nkbd_color_b=%d\n",
		brightness, r, g, b);
	fclose(f);
	return 0;
}

/* kbd.conf icindeki degerleri koruyarak yalnizca verilen alanlari guncelle. */
static int kbd_conf_update(int has_bri, int bri, int has_color, int r, int g, int b)
{
	int cur_bri = 100, cr = 255, cg = 255, cb = 255;
	FILE *f = fopen(KBD_CONFIG_PATH, "r");
	if (f) {
		char line[256];
		while (fgets(line, sizeof(line), f)) {
			char *eq = strchr(line, '=');
			if (!eq) continue;
			*eq = '\0';
			int v = atoi(eq + 1);
			if (strcmp(line, "kbd_brightness") == 0) cur_bri = v;
			else if (strcmp(line, "kbd_color_r") == 0) cr = v;
			else if (strcmp(line, "kbd_color_g") == 0) cg = v;
			else if (strcmp(line, "kbd_color_b") == 0) cb = v;
		}
		fclose(f);
	}
	if (has_bri) cur_bri = bri < 0 ? 0 : (bri > 100 ? 100 : bri);
	if (has_color) {
		cr = r < 0 ? 0 : (r > 255 ? 255 : r);
		cg = g < 0 ? 0 : (g > 255 ? 255 : g);
		cb = b < 0 ? 0 : (b > 255 ? 255 : b);
	}
	return kbd_conf_write(cur_bri, cr, cg, cb);
}

// hwmon numarasi boot'lar arasi degisebilir; "uniwill" adli hwmon'u bul
static const char *uniwill_hwmon(void)
{
	static char dir[96];
	static int looked = 0;
	if (looked) return dir;
	looked = 1;
	dir[0] = '\0';
	for (int i = 0; i < 64; i++) {
		char p[128], name[64];
		snprintf(p, sizeof(p), HWMON_DIR "/hwmon%d/name", i);
		if (read_sys(p, name, sizeof(name)) == 0 && strcmp(name, "uniwill") == 0) {
			snprintf(dir, sizeof(dir), HWMON_DIR "/hwmon%d", i);
			break;
		}
	}
	return dir;
}

static float hwmon_temp_max_for(const char *name)
{
	for (int i = 0; i < 64; i++) {
		char p[128], nm[64];
		snprintf(p, sizeof(p), HWMON_DIR "/hwmon%d/name", i);
		if (read_sys(p, nm, sizeof(nm)) != 0 || strcmp(nm, name) != 0) continue;
		float best = -1;
		for (int t = 1; t <= 16; t++) {
			char tp[160], vb[32];
			snprintf(tp, sizeof(tp), HWMON_DIR "/hwmon%d/temp%d_input", i, t);
			if (read_sys(tp, vb, sizeof(vb)) != 0) continue;
			float v = (float)atof(vb) / 1000.0f;
			if (v > best) best = v;
		}
		if (best > 0) return best;
	}
	return -1;
}

static float cpu_temp_generic(void)
{
	static const char *names[] = { "coretemp", "k10temp", "zenpower", "cpu_thermal" };
	for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++) {
		float v = hwmon_temp_max_for(names[i]);
		if (v > 0) return v;
	}
	return -1;
}

static float gpu_temp_generic(void)
{
	static const char *names[] = { "amdgpu", "nouveau" };
	for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++) {
		float v = hwmon_temp_max_for(names[i]);
		if (v > 0) return v;
	}
	FILE *p = popen("nvidia-smi --query-gpu=temperature.gpu "
	                "--format=csv,noheader,nounits 2>/dev/null", "r");
	if (!p) return -1;
	char buf[64] = "";
	float v = -1;
	if (fgets(buf, sizeof(buf), p) && atof(buf) > 0) v = (float)atof(buf);
	pclose(p);
	return v;
}

// acpi_call ile EC oku; basari: 0, val = EC degeri (0..255)
static int ec_read_raw(uint16_t addr, uint8_t *val)
{
	char req[64], res[64];
	FILE *f = fopen(ACPI_CALL_PATH, "w");
	if (!f) return -1;
	snprintf(req, sizeof(req), "%s %u", EC_METHOD_READ, addr);
	fputs(req, f);
	fclose(f);

	f = fopen(ACPI_CALL_PATH, "r");
	if (!f) return -1;
	if (!fgets(res, sizeof(res), f)) { fclose(f); return -1; }
	fclose(f);
	trim(res);

	if (strncmp(res, "0x", 2) != 0) return -1;      // hata / uyumsuz
	unsigned long v = strtoul(res + 2, NULL, 16);
	if (v > 255) return -1;
	*val = (uint8_t)v;
	return 0;
}

// acpi_call ile EC yaz; basari: 0
static int ec_write_raw(uint16_t addr, uint8_t data)
{
	char req[80];
	FILE *f = fopen(ACPI_CALL_PATH, "w");
	if (!f) return -1;
	snprintf(req, sizeof(req), "%s %u %u", EC_METHOD_WRITE, addr, data);
	fputs(req, f);
	fclose(f);

	// yazma geri bildirimi (baz BIOS'larda bos doner): cikti oku-yok say
	f = fopen(ACPI_CALL_PATH, "r");
	if (!f) return -1;
	char res[32];
	if (fgets(res, sizeof(res), f)) { /* no-op */ }
	fclose(f);
	return 0;
}


// ---------- donanim tarama / yetenek profili ----------
#define HARDWARE_CONF_PATH   "/etc/openmonster/hardware.conf"
#define PROBE_MAX_PATH       512

static const char *PROBE_EXTRA_NAMES[] = {
	"fn_lock", "super_key", "touchpad_toggle", "usb_powershare", "ac_auto_boot"
};
static const char *PROBE_EXTRA_PATHS[] = {
	UNIWILL_PLATFORM_DIR "/fn_lock",
	UNIWILL_PLATFORM_DIR "/super_key_enable",
	UNIWILL_PLATFORM_DIR "/touchpad_toggle_enable",
	UNIWILL_PLATFORM_DIR "/usb_powershare_high",
	UNIWILL_PLATFORM_DIR "/ac_auto_boot",
};

typedef struct {
	char sys_vendor[128], product_name[128], board_name[128], bios_version[128];
	char distro[128], kernel[128], arch[64];
	int acpi_path, mod_acpi, mod_uniwill, mod_uniwill_wmi, mod_tuxkb;
	int mod_clevo_wmi, mod_ite8291, mod_nvidia, mod_tuxedo_io;
	int dev_tuxedo_io, clevo_available;
	int inou, ecrr_ok, ecrr_needs_root, uniwill_available;
	unsigned int support5;
	int hwmon_uniwill;
	int led_rgb_zones, led_rgb_multi, led_uniwill_multi, led_brightness_only;
	int rapl, cpu_governor, cpu_epp, cpu_cores, backlight, battery;
	int charge_limit_ok, charge_limit_sysfs, charge_limit_val, charge_profile;
	int extras[5];
	int mode_key, input_tux_kbd, input_unwill_hotkeys;
	int v4l2, webcam_power;
} hw_probe_t;

typedef struct {
	int present, legacy, safe_mode, manual_override;
	char backend[32];
	int kmod_uniwill, kmod_tuxkb, kmod_tuxedo_io;
	int fan_curve, fan_manual, fan_auto;
	int charge_limit, charge_profile, rgb, mode_key;
	unsigned int extras_mask;
} hw_caps_t;

static const char *probe_root(void)
{
	const char *r = getenv("MONSTER_PROBE_ROOT");
	return (r && *r) ? r : "";
}

static void probe_path(const char *path, char *out, size_t n)
{
	snprintf(out, n, "%s%s", probe_root(), path);
}

static int p_exists(const char *path)
{
	char b[PROBE_MAX_PATH];
	probe_path(path, b, sizeof(b));
	return access(b, F_OK) == 0;
}

static int p_read(const char *path, char *buf, size_t len)
{
	char b[PROBE_MAX_PATH];
	probe_path(path, b, sizeof(b));
	return read_sys(b, buf, len);
}

static int tuxedo_clevo_detect(void)
{
	if (probe_root()[0]) {
		char p[PROBE_MAX_PATH];
		probe_path(TUXEDO_IO_DEV, p, sizeof(p));
		return access(p, F_OK) == 0;
	}
	int fd = open(TUXEDO_IO_DEV, O_RDONLY | O_CLOEXEC);
	if (fd < 0) return 0;
	int32_t v = 0;
	int rc = ioctl(fd, TIO_R_HWCHECK_CL, &v);
	close(fd);
	return rc == 0 && v != 0;
}

static int tuxedo_clevo_fan_set_pct(int pct)
{
	if (pct < 0) pct = 0;
	if (pct > 100) pct = 100;
	unsigned int sp = (unsigned int)(pct * 255 / 100);
	if (pct > 0 && sp < 25 * 255 / 100) sp = 25 * 255 / 100;
	int32_t arg = (int32_t)(sp | (sp << 8) | (sp << 16));
	int fd = open(TUXEDO_IO_DEV, O_RDONLY | O_CLOEXEC);
	if (fd < 0) return -1;
	int rc = ioctl(fd, TIO_W_CL_FANSPEED, &arg);
	close(fd);
	return rc == 0 ? 0 : -1;
}

static int tuxedo_clevo_fan_auto(void)
{
	int32_t arg = 0;
	int fd = open(TUXEDO_IO_DEV, O_RDONLY | O_CLOEXEC);
	if (fd < 0) return -1;
	int rc = ioctl(fd, TIO_W_CL_FANAUTO, &arg);
	close(fd);
	return rc == 0 ? 0 : -1;
}

static int probe_ecrr(uint16_t addr, uint8_t *val)
{
	const char *root = probe_root();
	if (root[0]) {
		// Test fixture: regular dosya, yazma yok; icerik "0xNN" ise basarili.
		char path[PROBE_MAX_PATH], buf[128];
		probe_path(ACPI_CALL_PATH, path, sizeof(path));
		FILE *f = fopen(path, "r");
		if (!f) return -1;
		char *ok = fgets(buf, sizeof(buf), f);
		fclose(f);
		if (!ok) return -1;
		trim(buf);
		if (strncmp(buf, "0x", 2) != 0) return -1;
		unsigned long v = strtoul(buf + 2, NULL, 16);
		if (v > 255) return -1;
		*val = (uint8_t)v;
		return 0;
	}
	return ec_read_raw(addr, val);
}

static int probe_dir_count(const char *path, const char *required)
{
	char dir[PROBE_MAX_PATH];
	probe_path(path, dir, sizeof(dir));
	DIR *d = opendir(dir);
	if (!d) return 0;
	int n = 0;
	struct dirent *de;
	while ((de = readdir(d))) {
		if (strcmp(de->d_name, ".") == 0 || strcmp(de->d_name, "..") == 0) continue;
		if (required && *required) {
			char f[PROBE_MAX_PATH];
			snprintf(f, sizeof(f), "%s/%s/%s", dir, de->d_name, required);
			if (access(f, F_OK) != 0) continue;
		}
		n++;
	}
	closedir(d);
	return n;
}

static void probe_scan_hwmon(hw_probe_t *p)
{
	char dir[PROBE_MAX_PATH];
	probe_path("/sys/class/hwmon", dir, sizeof(dir));
	DIR *d = opendir(dir);
	if (!d) return;
	struct dirent *de;
	while ((de = readdir(d))) {
		if (strcmp(de->d_name, ".") == 0 || strcmp(de->d_name, "..") == 0) continue;
		char f[PROBE_MAX_PATH], name[64] = "";
		snprintf(f, sizeof(f), "%s/%s/name", dir, de->d_name);
		if (read_sys(f, name, sizeof(name)) == 0 && strcmp(name, "uniwill") == 0)
			p->hwmon_uniwill = 1;
	}
	closedir(d);
}

static void probe_scan_leds(hw_probe_t *p)
{
	char dir[PROBE_MAX_PATH];
	probe_path("/sys/class/leds", dir, sizeof(dir));
	DIR *d = opendir(dir);
	if (!d) return;
	struct dirent *de;
	while ((de = readdir(d))) {
		if (strcmp(de->d_name, ".") == 0 || strcmp(de->d_name, "..") == 0) continue;
		char base[PROBE_MAX_PATH];
		snprintf(base, sizeof(base), "%s/%s", dir, de->d_name);
		char f[PROBE_MAX_PATH];
		snprintf(f, sizeof(f), "%s/multi_intensity", base);
		int has_multi = access(f, F_OK) == 0;
		snprintf(f, sizeof(f), "%s/brightness", base);
		int has_bri = access(f, F_OK) == 0;
		if (strncmp(de->d_name, "rgb:kbd_backlight", 17) == 0) {
			p->led_rgb_zones++;
			if (has_multi) p->led_rgb_multi++;
			else if (has_bri) p->led_brightness_only = 1;
		} else if (strcmp(de->d_name, "uniwill:multicolor:kbd_backlight") == 0 ||
		           strcmp(de->d_name, "uniwill:rgb:kbd_backlight") == 0) {
			if (has_multi) p->led_uniwill_multi = 1;
			else if (has_bri) p->led_brightness_only = 1;
		}
	}
	closedir(d);
}

static int probe_caps_has_key(const char *caps, int code)
{
	char tmp[1024];
	snprintf(tmp, sizeof(tmp), "%s", caps);
	char *tok[32];
	int n = 0;
	for (char *t = strtok(tmp, " \t\r\n"); t && n < 32; t = strtok(NULL, " \t\r\n"))
		tok[n++] = t;
	int wi = code / 64;
	int bit = code % 64;
	if (wi < 0 || wi >= n) return 0;
	unsigned long long v = strtoull(tok[n - 1 - wi], NULL, 16);
	return (int)((v >> bit) & 1ULL);
}

static void probe_scan_input(hw_probe_t *p)
{
	char dir[PROBE_MAX_PATH];
	probe_path("/sys/class/input", dir, sizeof(dir));
	DIR *d = opendir(dir);
	if (!d) return;
	struct dirent *de;
	while ((de = readdir(d))) {
		if (strncmp(de->d_name, "event", 5) != 0) continue;
		char f[1200], name[128] = "", caps[1024] = "";
		snprintf(f, sizeof(f), "%s/%s/device/name", dir, de->d_name);
		if (read_sys(f, name, sizeof(name)) != 0) continue;
		snprintf(f, sizeof(f), "%s/%s/device/capabilities/key", dir, de->d_name);
		(void)read_sys(f, caps, sizeof(caps));
		if (strstr(name, "TUXEDO Keyboard")) {
			p->input_tux_kbd = 1;
			if (probe_caps_has_key(caps, KEY_F6)) p->mode_key = 1;
		}
		if (strstr(name, "Uniwill")) {
			p->input_unwill_hotkeys = 1;
			if (probe_caps_has_key(caps, KEY_F14)) p->mode_key = 1;
		}
	}
	closedir(d);
}

static int probe_path_has_exec(const char *name)
{
	const char *path = getenv("PATH");
	if (!path || !*path) path = "/usr/bin:/bin:/usr/sbin:/sbin";
	char tmp[2048];
	snprintf(tmp, sizeof(tmp), "%s", path);
	for (char *dir = strtok(tmp, ":"); dir; dir = strtok(NULL, ":")) {
		char f[PROBE_MAX_PATH];
		snprintf(f, sizeof(f), "%s/%s", dir, name);
		if (access(f, X_OK) == 0) return 1;
	}
	return 0;
}

static void probe_collect(hw_probe_t *p)
{
	memset(p, 0, sizeof(*p));
	(void)p_read("/sys/class/dmi/id/sys_vendor", p->sys_vendor, sizeof(p->sys_vendor));
	(void)p_read("/sys/class/dmi/id/product_name", p->product_name, sizeof(p->product_name));
	(void)p_read("/sys/class/dmi/id/board_name", p->board_name, sizeof(p->board_name));
	(void)p_read("/sys/class/dmi/id/bios_version", p->bios_version, sizeof(p->bios_version));
	struct utsname uts;
	if (uname(&uts) == 0) {
		snprintf(p->kernel, sizeof(p->kernel), "%s", uts.release);
		snprintf(p->arch, sizeof(p->arch), "%s", uts.machine);
	}
	char osr[PROBE_MAX_PATH];
	probe_path("/etc/os-release", osr, sizeof(osr));
	FILE *f = fopen(osr, "r");
	if (f) {
		char line[256];
		while (fgets(line, sizeof(line), f)) {
			if (strncmp(line, "PRETTY_NAME=", 12) == 0) {
				char *v = line + 12;
				trim(v);
				size_t len = strlen(v);
				if (len >= 2 && v[0] == '"' && v[len - 1] == '"') {
					v[len - 1] = '\0';
					v++;
				}
				snprintf(p->distro, sizeof(p->distro), "%s", v);
				break;
			}
		}
		fclose(f);
	}
	p->acpi_path = p_exists(ACPI_CALL_PATH);
	p->mod_acpi = p_exists("/sys/module/acpi_call");
	p->mod_uniwill = p_exists("/sys/module/uniwill_laptop");
	p->mod_uniwill_wmi = p_exists("/sys/module/uniwill_wmi");
	p->mod_tuxkb = p_exists("/sys/module/tuxedo_keyboard");
	p->mod_clevo_wmi = p_exists("/sys/module/clevo_wmi");
	p->mod_ite8291 = p_exists("/sys/module/ite_8291");
	p->mod_nvidia = p_exists("/sys/module/nvidia");
	p->mod_tuxedo_io = p_exists("/sys/module/tuxedo_io");
	p->dev_tuxedo_io = p_exists(TUXEDO_IO_DEV);
	p->inou = p_exists("/sys/devices/platform/INOU0000:00") ||
	           p_exists("/sys/bus/platform/devices/INOU0000:00");
	if (p->acpi_path && p->inou) {
		if (geteuid() != 0 && !probe_root()[0]) {
			p->ecrr_needs_root = 1;
		} else {
			uint8_t v = 0;
			if (probe_ecrr(EC_SUPPORT5, &v) == 0) {
				p->ecrr_ok = 1;
				p->support5 = v;
			}
		}
	}
	p->uniwill_available = p->inou && p->acpi_path && p->ecrr_ok && !p->ecrr_needs_root;
	p->clevo_available = !p->uniwill_available && p->dev_tuxedo_io &&
	                     tuxedo_clevo_detect();
	probe_scan_hwmon(p);
	probe_scan_leds(p);
	p->rapl = p_exists("/sys/class/powercap/intel-rapl:0");
	p->cpu_governor = p_exists(CPUFREQ_DIR "/policy0/scaling_governor");
	p->cpu_epp = p_exists(CPUFREQ_DIR "/policy0/energy_performance_preference");
	p->cpu_cores = p_exists(CPU_SYS_DIR "/cpu1/online");
	p->backlight = probe_dir_count("/sys/class/backlight", "brightness") > 0;
	p->battery = p_exists(BAT_PATH);
	char clbuf[32] = "";
	if (p_read(BAT_PATH "/charge_control_end_threshold", clbuf, sizeof(clbuf)) == 0) {
		int v = atoi(clbuf);
		if (v >= 0 && v <= 100) {
			p->charge_limit_ok = 1;
			p->charge_limit_sysfs = 1;
			p->charge_limit_val = v;
		}
	}
	if (!p->charge_limit_ok && p->uniwill_available) {
		uint8_t v = 0;
		if (probe_ecrr(EC_CHARGE_CTRL, &v) == 0 && ((v & 0x7F) <= 100)) {
			p->charge_limit_ok = 1;
			p->charge_limit_val = v & 0x7F;
		}
	}
	p->charge_profile = p_exists(TUXEDO_CHARGE_PROFILE);
	for (int i = 0; i < 5; i++) p->extras[i] = p_exists(PROBE_EXTRA_PATHS[i]);
	probe_scan_input(p);
	p->v4l2 = probe_path_has_exec("v4l2-ctl");
	p->webcam_power = probe_dir_count("/sys/bus/usb/devices", "authorized") > 0;
}

static int probe_bool_value(const char *v)
{
	return strcmp(v, "1") == 0 || strcmp(v, "true") == 0 || strcmp(v, "on") == 0 ||
	       strcmp(v, "yes") == 0;
}

static const char *hardware_conf_path(void)
{
	const char *p = getenv("MONSTER_HARDWARE_CONF");
	return (p && *p) ? p : HARDWARE_CONF_PATH;
}

static void load_hardware_caps(hw_caps_t *c)
{
	memset(c, 0, sizeof(*c));
	snprintf(c->backend, sizeof(c->backend), "generic");
	c->safe_mode = 1;
	FILE *f = fopen(hardware_conf_path(), "r");
	if (f) {
		c->present = 1;
		char line[512];
		while (fgets(line, sizeof(line), f)) {
			trim(line);
			if (!line[0] || line[0] == '#') continue;
			char *eq = strchr(line, '=');
			if (!eq) continue;
			*eq++ = '\0';
			trim(line); trim(eq);
			if (strcmp(line, "backend") == 0) snprintf(c->backend, sizeof(c->backend), "%s", eq);
			else if (strcmp(line, "safe_mode") == 0) c->safe_mode = probe_bool_value(eq);
			else if (strcmp(line, "manual_override") == 0) c->manual_override = probe_bool_value(eq);
			else if (strcmp(line, "kmod_uniwill") == 0) c->kmod_uniwill = probe_bool_value(eq);
			else if (strcmp(line, "kmod_tuxedo_keyboard") == 0) c->kmod_tuxkb = probe_bool_value(eq);
			else if (strcmp(line, "kmod_tuxedo_io") == 0) c->kmod_tuxedo_io = probe_bool_value(eq);
			else if (strcmp(line, "cap_fan_curve") == 0) c->fan_curve = probe_bool_value(eq);
			else if (strcmp(line, "cap_fan_manual") == 0) c->fan_manual = probe_bool_value(eq);
			else if (strcmp(line, "cap_fan_auto") == 0) c->fan_auto = probe_bool_value(eq);
			else if (strcmp(line, "cap_charge_limit") == 0) c->charge_limit = probe_bool_value(eq);
			else if (strcmp(line, "cap_charge_profile") == 0) c->charge_profile = probe_bool_value(eq);
			else if (strcmp(line, "cap_rgb") == 0) c->rgb = probe_bool_value(eq);
			else if (strcmp(line, "cap_mode_key") == 0) c->mode_key = probe_bool_value(eq);
			else if (strcmp(line, "cap_extras") == 0) {
				char list[256];
				snprintf(list, sizeof(list), "%s", eq);
				for (char *tok = strtok(list, ","); tok; tok = strtok(NULL, ",")) {
					trim(tok);
					for (int i = 0; i < 5; i++)
						if (strcmp(tok, PROBE_EXTRA_NAMES[i]) == 0)
							c->extras_mask |= (1u << i);
				}
			}
		}
		fclose(f);
		return;
	}
	// Eski kurulumdan yukseltme: hardware.conf yokken mevcut davranisi koru,
	// ancak yetenekleri canli taramayla dogrula. Test/override yolunda legacy'ye dusme.
	if (getenv("MONSTER_HARDWARE_CONF")) return;
	if (access(AUTO_CONFIG_PATH, R_OK) != 0) return;
	hw_probe_t p;
	probe_collect(&p);
	c->present = 1;
	c->legacy = 1;
	if (p.uniwill_available) {
		snprintf(c->backend, sizeof(c->backend), "uniwill");
		c->safe_mode = 0;
		c->fan_curve = c->fan_manual = c->fan_auto = 1;
		c->charge_limit = p.charge_limit_ok ? 1 : 0;
		c->kmod_uniwill = 1;
		c->kmod_tuxkb = 1;
		c->kmod_tuxedo_io = 1;
	} else if (p.clevo_available) {
		snprintf(c->backend, sizeof(c->backend), "clevo");
		c->safe_mode = 0;
		c->fan_curve = c->fan_manual = c->fan_auto = 1;
		c->charge_limit = p.charge_limit_ok ? 1 : 0;
		c->kmod_tuxkb = 1;
		c->kmod_tuxedo_io = 1;
	}
	c->charge_profile = p.charge_profile ? 1 : 0;
	c->rgb = (p.led_rgb_multi || p.led_uniwill_multi || p.led_rgb_zones) ? 1 : 0;
	c->mode_key = p.mode_key ? 1 : 0;
	if (p.uniwill_available)
		for (int i = 0; i < 5; i++)
			if (p.extras[i]) c->extras_mask |= (1u << i);
}

static int caps_extra_allowed(const hw_caps_t *c, const char *name)
{
	for (int i = 0; i < 5; i++)
		if (strcmp(PROBE_EXTRA_NAMES[i], name) == 0)
			return (c->extras_mask & (1u << i)) != 0;
	return 0;
}


// throttle korumasi: yazma sonrasi oku-dogrula (istege bagli kullanilir)

static float fan_rpm_sys(int fan)
{
	char path[128], buf[32];
	snprintf(path, sizeof(path), "%s/fan%d_input", uniwill_hwmon(), fan);
	if (read_sys(path, buf, sizeof(buf)) == 0) return (float)atoi(buf);
	return -1.0f;
}

static unsigned int pwm_sys(int fan)
{
	char path[128], buf[32];
	snprintf(path, sizeof(path), "%s/pwm%d", uniwill_hwmon(), fan);
	if (read_sys(path, buf, sizeof(buf)) == 0) return (unsigned int)atoi(buf);
	return 0;
}

static float temp_sys(const char *name)
{
	const char *hw = uniwill_hwmon();
	if (hw[0]) {
		char path[160], buf[32];
		snprintf(path, sizeof(path), "%s/%s", hw, name);
		if (read_sys(path, buf, sizeof(buf)) == 0)
			return atof(buf) / 1000.0f;
	}
	if (strcmp(name, "temp1_input") == 0) return cpu_temp_generic();
	if (strcmp(name, "temp2_input") == 0) return gpu_temp_generic();
	return -1.0f;
}

// ---------- komutlar ----------
static int cmd_status(void)
{
	// hwmon sysfs (uniwill-laptop dongu)
	float cpu_t = temp_sys("temp1_input");
	float gpu_t = temp_sys("temp2_input");

	// EC tarafindan teyit
	uint8_t cpu_ec = 0, gpu_ec = 0;
	unsigned char ec_ok = ec_read_raw(EC_CPU_TEMP, &cpu_ec) == 0 &&
			      ec_read_raw(EC_GPU_TEMP, &gpu_ec) == 0;

	uint8_t ap_oem = 0, man = 0, charge = 0;
	int has_charge = ec_read_raw(EC_CHARGE_CTRL, &charge) == 0;

	printf("==================== monster-ctl ====================\n");
	printf("Sicakliklar:\n");
	printf("  CPU : hwmon %5.1f C | EC %u C\n",
	       cpu_t, ec_ok ? (unsigned)cpu_ec : 0);
	printf("  GPU : hwmon %5.1f C | EC %u C\n",
	       gpu_t, ec_ok ? (unsigned)gpu_ec : 0);
	printf("Fanlar:\n");
	for (int i = 1; i <= 2; i++) {
		float rpm = fan_rpm_sys(i);
		unsigned int duty = pwm_sys(i);
		printf("  Fan%d : rpm=%6.0f  duty(hwmon)=%3u/200  (%d%%)\n",
		       i, rpm, duty, duty * 100 / 200);
	}
	if (ec_read_raw(EC_MANUAL_FAN_CTRL, &man) == 0) {
		printf("  Mod : %s (0x%02x)\n",
		       (man & 0x80) ? "MANUEL (FAN_MODE_USER)" : "EC otomatik", man);
	}
	if (ec_read_raw(EC_AP_OEM, &ap_oem) == 0) {
		printf("  OEM : 0x%02x (manual bit: %s)\n",
		       ap_oem, ap_oem & 1 ? "ACIK" : "kapali");
	}

	printf("Batarya:\n");
	if (has_charge) {
		if (charge & 0x80)
			printf("  Sarj limiti: %u%% (ULASILDI)\n", charge & 0x7F);
		else if ((charge & 0x7F) == 0)
			printf("  Sarj limiti: YOK (full dolduruyor)\n");
		else
			printf("  Sarj limiti: %u%%\n", charge & 0x7F);
	} else {
		printf("  Sarj limiti: EC okunamadi\n");
	}
	char bat[64], val[32];
	read_sys(BAT_PATH "/status", bat, sizeof(bat));
	read_sys(BAT_PATH "/capacity", val, sizeof(val));
	printf("  Durum: %s %%%s\n", bat, val);

	printf("EC bilgi:\n");
	uint8_t supp = 0;
	if (ec_read_raw(EC_SUPPORT5, &supp) == 0)
		printf("  SUPPORT5 : 0x%02x (FAN_SUPPORT=%d FAN_TURBO=%d)\n",
		       supp, !!((supp >> 5) & 1), !!((supp >> 4) & 1));

	printf("=====================================================\n");
	return 0;
}

static int cmd_status_json(void)
{
	float cpu_t = temp_sys("temp1_input");
	float gpu_t = temp_sys("temp2_input");
	uint8_t cpu_ec = 0, gpu_ec = 0;
	int ec_ok = ec_read_raw(EC_CPU_TEMP, &cpu_ec) == 0 &&
		    ec_read_raw(EC_GPU_TEMP, &gpu_ec) == 0;
	char bstat[64] = "", bcap[32] = "";
	read_sys(BAT_PATH "/status", bstat, sizeof(bstat));
	read_sys(BAT_PATH "/capacity", bcap, sizeof(bcap));
	int limited = 0; unsigned charge = 0;
	uint8_t cv = 0;
	int has_charge = ec_read_raw(EC_CHARGE_CTRL, &cv) == 0;
	if (has_charge) {
		limited = (cv & 0x7F) ? 1 : 0;
		charge = cv & 0x7F;
	}
	char kmax[32] = "", kbri[32] = "", kcol[96] = "";
	int kbd_max = 0, kbd_bri = 0;
	if (led_read("max_brightness", kmax, sizeof(kmax)) == 0) {
		kbd_max = atoi(kmax);
		if (led_read("brightness", kbri, sizeof(kbri)) == 0) kbd_bri = atoi(kbri);
	}
	if (led_read("multi_intensity", kcol, sizeof(kcol)) != 0) kcol[0] = '\0';
	printf("{\"cpu_temp\":%.1f,\"gpu_temp\":%.1f,"
	       "\"cpu_ec\":%u,\"gpu_ec\":%u,\"ec_ok\":%s,"
	       "\"fan1_rpm\":%.0f,\"fan2_rpm\":%.0f,"
	       "\"fan1_duty\":%u,\"fan2_duty\":%u,"
	       "\"battery_status\":\"%s\",\"battery_capacity\":%d,"
	       "\"charge_limit\":%d,\"charge_limit_reached\":%s,"
	       "\"ac_online\":%d,"
	       "\"kbd_brightness\":%d,\"kbd_max\":%d,\"kbd_color\":\"%s\","
	       "\"kbd_led\":\"%s\"}\n",
	       cpu_t, gpu_t, ec_ok ? cpu_ec : 0, ec_ok ? gpu_ec : 0,
	       ec_ok ? "true" : "false",
	       fan_rpm_sys(1), fan_rpm_sys(2), pwm_sys(1), pwm_sys(2),
	       bstat, bcap[0] ? atoi(bcap) : -1,
	       limited ? (int)charge : 0,
	       (has_charge && (cv & 0x80)) ? "true" : "false",
	       ac_online_c(),
	       kbd_bri, kbd_max, kcol, kbd_led_base());
	return 0;
}

// ---------- fan tablo yedekleme ----------
typedef struct {
	uint8_t t[96];   // 0:cpu_end 16, 16:cpu_start 16, 32:cpu_speed 16,
			 // 48:gpu_end, 64:gpu_start, 80:gpu_speed (her biri 16)
	uint8_t c5;      // 0x07C5 orijinal
	uint8_t c6;      // 0x07C6 orijinal
} fan_backup_t;

#define EC_UFC 0x07C5u  // SPLIT_TABLES bit7
#define EC_AP_OEM6 0x07C6u // ENABLE_UNIVERSAL_FAN_CTRL bit2

static int ec_read_block_base(uint16_t base, uint8_t out[96])
{
	for (int i = 0; i < 96; i++)
		if (ec_read_raw((uint16_t)(base + (uint16_t)i), &out[i]) != 0)
			return -1;
	return 0;
}

static int ec_write_block_base(uint16_t base, const uint8_t in[96])
{
	for (int i = 0; i < 96; i++)
		if (ec_write_raw((uint16_t)(base + (uint16_t)i), in[i]) != 0)
			return -1;
	return 0;
}

static int fan_backup_if_needed(void)
{
	if (access(TABLE_BACKUP_PATH, F_OK) == 0)
		return 0;
	(void)system("mkdir -p /var/lib/monster-ctrl 2>/dev/null");
	fan_backup_t b;
	if (ec_read_block_base(0x0F00u, b.t) != 0) return -1;
	if (ec_read_raw(EC_UFC, &b.c5) != 0) return -1;
	if (ec_read_raw(EC_AP_OEM6, &b.c6) != 0) return -1;
	FILE *f = fopen(TABLE_BACKUP_PATH, "wb");
	if (!f) return -1;
	fwrite(&b, sizeof(b), 1, f);
	fclose(f);
	printf("Orijinal EC fan durumu yedeklendi: %s\n", TABLE_BACKUP_PATH);
	return 0;
}

static int fan_restore_backup(void)
{
	FILE *f = fopen(TABLE_BACKUP_PATH, "rb");
	if (!f) {
		fprintf(stderr, "Yedek yok (%s)\n", TABLE_BACKUP_PATH);
		return -1;
	}
	fan_backup_t b;
	if (fread(&b, sizeof(b), 1, f) != 1) { fclose(f); return -1; }
	fclose(f);

	if (ec_write_block_base(0x0F00u, b.t) != 0) return -1;
	if (ec_write_raw(EC_UFC, b.c5) != 0) return -1;
	if (ec_write_raw(EC_AP_OEM6, b.c6) != 0) return -1;
	return 0;
}

// yuzde -> EC fan hizi (0..200). Tuxedo surucusuyle ayni esikler:
// %12 alti = dur(1), %12..%24 = min calisma %25, uzeri dogrudan
static uint8_t fan_speed_from_pct(int pct)
{
	int speed = pct * (int)PWM_MAX / 100;
	if (speed < 25 * (int)PWM_MAX / 2 / 100) speed = 0;
	else if (speed < 25 * (int)PWM_MAX / 100) speed = 25 * (int)PWM_MAX / 100;
	if (speed == 0) speed = 1; // EC'de 0 => 3 dk. %30 calisma; 1 => durma
	return (uint8_t)speed;
}

// universal tabloyu tuxedo ile ayni sekilde kur (tek gecerli bolge + dummy)
static int fan_universal_init(uint8_t cpu_speed, uint8_t gpu_speed)
{
	uint8_t v;

	// "full fan mode" kapali olmali (0x0751 bit6)
	if (ec_read_raw(EC_MANUAL_FAN_CTRL, &v) == 0 && (v & 0x40))
		if (ec_write_raw(EC_MANUAL_FAN_CTRL, (uint8_t)(v & ~0x40)) != 0) return -1;

	if (ec_read_raw(EC_UFC, &v) == 0 && !(v & 0x80))
		if (ec_write_raw(EC_UFC, (uint8_t)(v | 0x80)) != 0) return -1;

	for (int i = 0; i < 16; i++) {
		uint8_t start = (i == 0) ? 0 : (uint8_t)(115 + i);
		uint8_t end   = (i == 0) ? 115 : (uint8_t)(116 + i);
		uint8_t spd   = (i == 0) ? cpu_speed : 0xC8;
		uint8_t gspd  = (i == 0) ? gpu_speed : 0xC8;
		uint8_t gend  = (i == 0) ? 120 : (uint8_t)(116 + i);
		if (ec_write_raw((uint16_t)(0x0F00u + i), end) != 0 ||
		    ec_write_raw((uint16_t)(0x0F10u + i), start) != 0 ||
		    ec_write_raw((uint16_t)(0x0F20u + i), spd) != 0 ||
		    ec_write_raw((uint16_t)(0x0F30u + i), gend) != 0 ||
		    ec_write_raw((uint16_t)(0x0F40u + i), start) != 0 ||
		    ec_write_raw((uint16_t)(0x0F50u + i), gspd) != 0)
			return -1;
	}

	if (ec_read_raw(EC_AP_OEM6, &v) == 0 && !(v & 0x04))
		if (ec_write_raw(EC_AP_OEM6, (uint8_t)(v | 0x04)) != 0) return -1;
	return 0;
}

// asil kontrol: dogrudan hiz registeri + tablo giris 0
static int fan_apply_direct(int fan_idx, uint8_t speed)
{
	uint16_t table  = fan_idx == 0 ? EC_CPU_FAN_SPEED_TABLE : EC_GPU_FAN_SPEED_TABLE;
	uint16_t direct = fan_idx == 0 ? EC_FAN0_DIRECT : EC_FAN1_DIRECT;
	if (ec_write_raw(direct, speed) != 0) return -1;
	if (ec_write_raw(table, speed) != 0) return -1;
	return 0;
}

// daemon icin: iki fani da dogrudan sur, bekleme yapmadan
static int fan_set_pct_direct(int pct)
{
	if (pct < 0) pct = 0;
	if (pct > 100) pct = 100;
	uint8_t speed = fan_speed_from_pct(pct);
	if (fan_backup_if_needed() != 0) return -1;
	if (fan_universal_init(speed, speed) != 0) return -1;
	if (fan_apply_direct(0, speed) != 0) return -1;
	if (fan_apply_direct(1, speed) != 0) return -1;
	return 0;
}

static void fan_dump(void)
{
	uint8_t t[96];
	if (ec_read_block_base(0x0F00u, t) != 0) {
		fprintf(stderr, "EC tablo okunamadi\n");
		return;
	}
	printf("idx | CPU: end->start->speed | GPU: end->start->speed | duty\n");
	for (int i = 0; i < 16; i++) {
		printf("%2d  | CPU %3d %3d %3d | GPU %3d %3d %3d\n",
		       i, t[i], t[16 + i], t[32 + i],
		       t[48 + i], t[64 + i], t[80 + i]);
	}
}

static int cmd_fan(int argc, char **argv)
{
	if (argc < 2 || strlen(argv[1]) == 0) {
		fprintf(stderr,
			"kullanim: monsterctl fan <0-100> [--fan main|secondary|both]\n"
			"           monsterctl fan auto     (orijinal tabloya geri don)\n"
			"           monsterctl fan dump     (mevcut EC fan tablosunu goster)\n"
			"           monsterctl fan diag     (EC tesisi: mod/flag/register durumu)\n");
		return 2;
	}

	hw_caps_t hc;
	load_hardware_caps(&hc);
	int clevo = strcmp(hc.backend, "clevo") == 0;

	if (strcmp(argv[1], "dump") == 0) {
		if (clevo) {
			printf("Clevo backend (/dev/tuxedo_io): EC universal fan tablosu yok.\n");
			return 0;
		}
		fan_dump();
		return 0;
	}

	if (strcmp(argv[1], "diag") == 0) {
		if (clevo) {
			printf("Clevo backend: /dev/tuxedo_io | fan hizi/otomatik ioctl destekli\n");
			printf("  hwmon pwm1=%u pwm2=%u | Fan1=%.0f rpm Fan2=%.0f rpm\n",
			       pwm_sys(1), pwm_sys(2), fan_rpm_sys(1), fan_rpm_sys(2));
			return 0;
		}
		uint8_t v = 0, a = 0, b = 0;
		printf("EC teshis:\n");
		if (ec_read_raw(EC_MANUAL_FAN_CTRL, &v) == 0)
			printf("  0x0751 fan modu     : 0x%02x%s\n", v,
			       (v & 0x40) ? "  [FULL FAN MODU]" : "");
		if (ec_read_raw(EC_UFC, &v) == 0)
			printf("  0x07C5 split tables : 0x%02x%s\n", v,
			       (v & 0x80) ? "  [ACIK]" : "");
		if (ec_read_raw(EC_AP_OEM6, &v) == 0)
			printf("  0x07C6 universal    : 0x%02x%s\n", v,
			       (v & 0x04) ? "  [ACIK]" : "");
		if (ec_read_raw(EC_FAN0_DIRECT, &a) == 0 && ec_read_raw(EC_FAN1_DIRECT, &b) == 0)
			printf("  0x1804 / 0x1809     : %u / %u\n", a, b);
		if (ec_read_raw(EC_CPU_FAN_SPEED_TABLE, &a) == 0 &&
		    ec_read_raw(EC_GPU_FAN_SPEED_TABLE, &b) == 0)
			printf("  0x0F20 / 0x0F50     : %u / %u\n", a, b);
		printf("  hwmon pwm1=%u pwm2=%u | Fan1=%.0f rpm Fan2=%.0f rpm\n",
		       pwm_sys(1), pwm_sys(2), fan_rpm_sys(1), fan_rpm_sys(2));
		return 0;
	}

	if (strcmp(argv[1], "factory") == 0) {
		if (!hc.fan_curve && !hc.fan_manual && !hc.fan_auto) {
			fprintf(stderr, "Fan kontrolu bu donanim profili icin kapali (guvenli mod).\n");
			return 1;
		}
		if (clevo) {
			if (tuxedo_clevo_fan_auto() != 0) {
				fprintf(stderr, "Clevo fan otomatik modu yazilamadi\n");
				return 1;
			}
			printf("Clevo fanlari OEM otomatik moda alindi.\n");
			return 0;
		}
		// EC tablosu sifir + universal kapali = EC kendi iceriksel (BIOS) egrisi
		uint8_t z96[96]; memset(z96, 0, sizeof(z96));
		if (ec_write_block_base(0x0F00u, z96) != 0) { fprintf(stderr, "tablo sifirlanamadi\n"); return 1; }
		ec_write_raw(EC_UFC, 0x00);       // SPLIT_TABLES kapali
		ec_write_raw(EC_AP_OEM6, 0x00);   // UNIVERSAL_FAN_CTRL kapali
		remove(TABLE_BACKUP_PATH);        // yedek artik gecersiz, sil
		sleep(2);
		printf("Fan sanayi ayarlarina dondu (EC BIOS egrisi).\n");
		printf("  duty1=%u duty2=%u | Fan1 rpm=%.0f  Fan2 rpm=%.0f\n",
		       pwm_sys(1), pwm_sys(2), fan_rpm_sys(1), fan_rpm_sys(2));
		return 0;
	}

	if (strcmp(argv[1], "auto") == 0) {
		if (!hc.fan_auto) {
			fprintf(stderr, "Fan otomatik modu bu donanim profili icin kapali (guvenli mod).\n");
			return 1;
		}
		if (clevo) {
			if (tuxedo_clevo_fan_auto() != 0) {
				fprintf(stderr, "Clevo fan otomatik modu yazilamadi\n");
				return 1;
			}
			printf("Clevo fanlari OEM otomatik moda alindi.\n");
			return 0;
		}
		if (fan_restore_backup() == 0) {
			sleep(2);
			printf("Fan tablolari OEM otomatik davranisina geri yuklendi.\n");
			printf("  duty1=%u duty2=%u | Fan1 rpm=%.0f  Fan2 rpm=%.0f\n",
			       pwm_sys(1), pwm_sys(2), fan_rpm_sys(1), fan_rpm_sys(2));
		}
		return 0;
	}

	if (!hc.fan_manual) {
		fprintf(stderr, "Fan hizi bu donanim profili icin kapali (guvenli mod).\n");
		return 1;
	}
	int pct = atoi(argv[1]);
	if (pct < 0) pct = 0;
	if (pct > 100) pct = 100;

	const char *which = "both";
	for (int i = 2; i < argc; i++) {
		if (strcmp(argv[i], "--fan") == 0 && i + 1 < argc)
			which = argv[++i];
	}
	int write_cpu = !strcmp(which, "main") || !strcmp(which, "both");
	int write_gpu = !strcmp(which, "secondary") || !strcmp(which, "both");

	if (clevo) {
		if (tuxedo_clevo_fan_set_pct(pct) != 0) {
			fprintf(stderr, "Clevo fan hizi yazilamadi (/dev/tuxedo_io?)\n");
			return 1;
		}
		printf("Fan -> %d%% (Clevo /dev/tuxedo_io)\n", pct);
		return 0;
	}

	uint8_t speed = fan_speed_from_pct(pct);

	if (fan_backup_if_needed() != 0) {
		fprintf(stderr, "yedekleme yapilamadi\n");
		return 1;
	}
	if (fan_universal_init(speed, speed) != 0) {
		fprintf(stderr, "universal fan tablosu kurulamadi\n");
		return 1;
	}

	int ok = 1;
	if (write_cpu && fan_apply_direct(0, speed) != 0) ok = 0;
	if (write_gpu && fan_apply_direct(1, speed) != 0) ok = 0;
	if (!ok) {
		fprintf(stderr, "EC hiz yazimi basarisiz (acpi_call/izin?)\n");
		return 1;
	}

	sleep(2);
	printf("Fan -> %d%% (EC hizi=%u/%u)\n", pct, speed, PWM_MAX);
	printf("  EC duty1=%u  duty2=%u | Fan1 rpm=%.0f  Fan2 rpm=%.0f\n",
	       pwm_sys(1), pwm_sys(2), fan_rpm_sys(1), fan_rpm_sys(2));
	printf("Orijinal tabloya donmek: sudo monsterctl fan auto\n");
	return 0;
}

static int cmd_battery(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "kullanim: monsterctl battery <10-100|off|status>\n");
		return 2;
	}
	char clbuf[32] = "";
	int has_sysfs = read_sys(CHARGE_LIMIT_SYSFS, clbuf, sizeof(clbuf)) == 0;
	if (strcmp(argv[1], "status") == 0) {
		if (has_sysfs) {
			printf("Sarj limiti: %s%% (sysfs)\n", clbuf);
			return 0;
		}
		uint8_t v = 0;
		if (ec_read_raw(EC_CHARGE_CTRL, &v) == 0) {
			if (v & 0x80) printf("Sarj limiti: %u%%, ULASILDI\n", v & 0x7F);
			else if ((v & 0x7F) == 0) printf("Sarj limiti: yok (100%%)\n");
			else printf("Sarj limiti: %u%%\n", v & 0x7F);
		} else fprintf(stderr, "EC okunamadi\n");
		return 0;
	}
	hw_caps_t hc;
	load_hardware_caps(&hc);
	if (!hc.charge_limit) {
		fprintf(stderr, "Batarya sarj limiti bu donanim profili icin kapali (guvenli mod).\n");
		return 1;
	}
	if (strcmp(argv[1], "off") == 0) {
		if (has_sysfs) {
			if (write_sys(CHARGE_LIMIT_SYSFS, "100") != 0) { fprintf(stderr, "Sarj limiti yazilamadi\n"); return 1; }
			printf("Sarj limiti kapatildi (100%% dolacak).\n");
			return 0;
		}
		ec_write_raw(EC_CHARGE_CTRL, 0x00);
		printf("Sarj limiti kapatildi (100%% dolacak).\n");
		return 0;
	}
	int pct = atoi(argv[1]);
	if (pct < 10 || pct > 100) {
		fprintf(stderr, "Limit 10-100 araliginda olmali.\n");
		return 2;
	}
	if (has_sysfs) {
		char v[16];
		snprintf(v, sizeof(v), "%d", pct);
		if (write_sys(CHARGE_LIMIT_SYSFS, v) != 0) { fprintf(stderr, "Sarj limiti yazilamadi\n"); return 1; }
		printf("Sarj limiti: %d%% yapildi.\n", pct);
		return 0;
	}
	if (pct == 100) { ec_write_raw(EC_CHARGE_CTRL, 0x00); printf("Limit kapatildi (100%%).\n"); return 0; }
	ec_write_raw(EC_CHARGE_CTRL, (uint8_t)pct);
	printf("Sarj limiti: %d%% yapildi.\n", pct);
	return 0;
}

// ---------- klavye RGB (multicolor LED sysfs) ----------
static int cmd_kbd(int argc, char **argv)
{
	char buf[96];
	const char *led = kbd_led_base();
	if (led_read("max_brightness", buf, sizeof(buf)) != 0) {
		fprintf(stderr, "Klavye LED bulunamadi: %s\n", led);
		return 1;
	}
	int maxb = atoi(buf);
	if (maxb <= 0) maxb = 255;

	if (argc < 2 || strcmp(argv[1], "status") == 0) {
		int bri = 0;
		char col[96] = "-";
		if (led_read("brightness", buf, sizeof(buf)) == 0) bri = atoi(buf);
		if (led_read("multi_intensity", buf, sizeof(buf)) == 0)
			snprintf(col, sizeof(col), "%s", buf);
		if (argc >= 3 && strcmp(argv[2], "--json") == 0) {
			printf("{\"brightness\":%d,\"max_brightness\":%d,"
			       "\"percent\":%d,\"color\":\"%s\",\"led\":\"%s\"}\n",
			       bri, maxb, bri * 100 / maxb, col, led);
			return 0;
		}
		printf("Klavye RGB: parlaklik %d/%d (%d%%) | Renk (R G B): %s [%s]\n",
		       bri, maxb, bri * 100 / maxb, col, led);
		return 0;
	}

	if (strcmp(argv[1], "on") == 0) {
		int bri = 0, mx = 0;
		if (kbd_write_brightness_pct(100, &bri, &mx) != 0) {
			fprintf(stderr, "LED yazilamadi (root?)\n");
			return 1;
		}
		if (led_read("brightness", buf, sizeof(buf)) == 0 && atoi(buf) != bri) {
			fprintf(stderr, "LED parlakligi uygulanmadi (%s)\n", led);
			return 1;
		}
		if (kbd_conf_update(1, 100, 0, 0, 0, 0) != 0)
			fprintf(stderr, "Uyari: %s yazilamadi (izin?)\n", KBD_CONFIG_PATH);
		printf("Klavye isigi: TAM (%d/%d)\n", bri, mx);
		return 0;
	}
	if (strcmp(argv[1], "off") == 0) {
		int bri = 0, mx = 0;
		if (kbd_write_brightness_pct(0, &bri, &mx) != 0) {
			fprintf(stderr, "LED yazilamadi (root?)\n");
			return 1;
		}
		if (led_read("brightness", buf, sizeof(buf)) == 0 && atoi(buf) != 0) {
			fprintf(stderr, "LED parlakligi uygulanmadi (%s)\n", led);
			return 1;
		}
		if (kbd_conf_update(1, 0, 0, 0, 0, 0) != 0)
			fprintf(stderr, "Uyari: %s yazilamadi (izin?)\n", KBD_CONFIG_PATH);
		printf("Klavye isigi: KAPALI\n");
		return 0;
	}
	if (strcmp(argv[1], "color") == 0) {
		if (argc < 5) {
			fprintf(stderr, "kullanim: monsterctl kbd color <R> <G> <B>  (0-255)\n");
			return 2;
		}
		int r = atoi(argv[2]), g = atoi(argv[3]), b = atoi(argv[4]);
		if (r < 0 || r > 255 || g < 0 || g > 255 || b < 0 || b > 255) {
			fprintf(stderr, "R/G/B degerleri 0-255 araliginda olmali.\n");
			return 2;
		}
		if (kbd_write_color(r, g, b) != 0) {
			fprintf(stderr, "LED yazilamadi (root?)\n");
			return 1;
		}
		int turned_on = 0;
		// isik kapaliysa renk gorunmez; parlakligi ac ve dogrula
		if (led_read("brightness", buf, sizeof(buf)) == 0 && atoi(buf) == 0) {
			int bri = 0, mx = 0;
			if (kbd_write_brightness_pct(100, &bri, &mx) != 0 ||
			    (led_read("brightness", buf, sizeof(buf)) == 0 && atoi(buf) != bri)) {
				fprintf(stderr, "LED parlakligi acilamadi (%s)\n", led);
				return 1;
			}
			turned_on = 1;
			printf("Parlaklik 0 idi, acildi (%d/%d).\n", bri, mx);
		}
		if (kbd_conf_update(turned_on, 100, 1, r, g, b) != 0)
			fprintf(stderr, "Uyari: %s yazilamadi (izin?)\n", KBD_CONFIG_PATH);
		printf("Klavye rengi: R=%d G=%d B=%d (kalici)\n", r, g, b);
		return 0;
	}

	// parlaklik yuzdesi
	int pct = atoi(argv[1]);
	if (pct < 0 || pct > 100) {
		fprintf(stderr,
			"kullanim: monsterctl kbd <0-100|on|off|status>\n"
			"          monsterctl kbd color <R> <G> <B>\n");
		return 2;
	}
	int bri = 0, mx = 0;
	if (kbd_write_brightness_pct(pct, &bri, &mx) != 0) {
		fprintf(stderr, "LED yazilamadi (root?)\n");
		return 1;
	}
	if (led_read("brightness", buf, sizeof(buf)) == 0 && atoi(buf) != bri) {
		fprintf(stderr, "LED parlakligi uygulanmadi (%s)\n", led);
		return 1;
	}
	if (kbd_conf_update(1, pct, 0, 0, 0, 0) != 0)
		fprintf(stderr, "Uyari: %s yazilamadi (izin?)\n", KBD_CONFIG_PATH);
	printf("Klavye parlaklik: %d%% (%d/%d) (kalici)\n", pct, bri, mx);
	return 0;
}

// ---------- ekran parlakligi ----------
static int backlight_find(char *out, size_t len)
{
	DIR *d = opendir(BACKLIGHT_DIR);
	if (!d) return -1;
	struct dirent *e;
	int found = -1;
	while ((e = readdir(d)) != NULL) {
		if (e->d_name[0] == '.') continue;
		char p[256];
		snprintf(p, sizeof(p), BACKLIGHT_DIR "/%.200s/max_brightness", e->d_name);
		if (access(p, R_OK) == 0) {
			snprintf(out, len, BACKLIGHT_DIR "/%.200s", e->d_name);
			found = 0;
			if (strstr(e->d_name, "intel_backlight")) break;
		}
	}
	closedir(d);
	return found;
}

static int backlight_get(const char *path, long *cur, long *max)
{
	char p[320], buf[64];
	snprintf(p, sizeof(p), "%s/max_brightness", path);
	if (read_sys(p, buf, sizeof(buf)) != 0) return -1;
	*max = atol(buf);
	snprintf(p, sizeof(p), "%s/brightness", path);
	if (read_sys(p, buf, sizeof(buf)) != 0) return -1;
	*cur = atol(buf);
	return *max > 0 ? 0 : -1;
}

static int cmd_display(int argc, char **argv)
{
	char bl[256];
	if (backlight_find(bl, sizeof(bl)) != 0) {
		fprintf(stderr, "Ekran parlakligi aygiti bulunamadi (%s).\n", BACKLIGHT_DIR);
		return 1;
	}
	long cur = 0, max = 0;
	if (backlight_get(bl, &cur, &max) != 0) {
		fprintf(stderr, "Parlaklik okunamadi: %s\n", bl);
		return 1;
	}
	int pct_now = (int)(cur * 100 / max);

	if (argc < 2 || strcmp(argv[1], "status") == 0) {
		printf("Ekran parlakligi: %d%% (%ld/%ld) — %s\n", pct_now, cur, max, bl);
		return 0;
	}
	if (strcmp(argv[1], "brightness") != 0 || argc < 3) {
		fprintf(stderr, "kullanim: monsterctl display [status|brightness <1-100>]\n");
		return 2;
	}

	int pct = atoi(argv[2]);
	if (pct < 1 || pct > 100) {
		fprintf(stderr, "Parlaklik 1-100 araliginda olmali.\n");
		return 2;
	}
	long val = max * pct / 100;
	if (val < 1) val = 1;
	char p[320], v[32];
	snprintf(p, sizeof(p), "%s/brightness", bl);
	snprintf(v, sizeof(v), "%ld", val);
	if (write_sys(p, v) != 0) {
		fprintf(stderr, "Parlaklik yazilamadi (root gerekli?).\n");
		return 1;
	}
	printf("Ekran parlakligi: %d%% -> %ld/%ld\n", pct, val, max);
	return 0;
}

// ---------- CPU frekans / cekirdek kontrolu ----------
static int policy_dirs(char dirs[][256], int max)
{
	DIR *d = opendir(CPUFREQ_DIR);
	if (!d) return 0;
	struct dirent *e;
	int n = 0;
	while ((e = readdir(d)) != NULL && n < max) {
		if (strncmp(e->d_name, "policy", 6) != 0) continue;
		snprintf(dirs[n], 256, CPUFREQ_DIR "/%.200s", e->d_name);
		n++;
	}
	closedir(d);
	// policy10, policy2 ... seklinde gelebilir; siralama onemsiz.
	return n;
}

static int list_has_token(const char *list, const char *tok)
{
	size_t tl = strlen(tok);
	const char *p = list;
	while (*p) {
		while (*p == ' ' || *p == '\t' || *p == '\n') p++;
		const char *s = p;
		while (*p && *p != ' ' && *p != '\t' && *p != '\n') p++;
		if ((size_t)(p - s) == tl && strncmp(s, tok, tl) == 0) return 1;
	}
	return 0;
}

static int cpu_apply_choice(const char *attr, const char *avail_attr,
			    const char *value, const char *label)
{
	char dirs[64][256];
	int n = policy_dirs(dirs, 64);
	if (n == 0) {
		fprintf(stderr, "cpufreq politikalari bulunamadi.\n");
		return 1;
	}
	int ok = 0, skipped = 0;
	for (int i = 0; i < n; i++) {
		char p[512], avail[256];
		snprintf(p, sizeof(p), "%.255s/%.48s", dirs[i], avail_attr);
		if (read_sys(p, avail, sizeof(avail)) == 0 && !list_has_token(avail, value)) {
			skipped++;
			continue;
		}
		snprintf(p, sizeof(p), "%.255s/%.48s", dirs[i], attr);
		if (write_sys(p, value) == 0) ok++;
		else skipped++;
	}
	if (ok == 0) {
		fprintf(stderr, "%s yazilamadi (root? desteklenmiyor?).\n", label);
		return 1;
	}
	printf("CPU %s: %s (%d politika%s)\n", label, value, ok,
	       skipped ? ", bazi politikalarda desteklenmiyor" : "");
	return 0;
}

static int cpu_set_max_pct(int pct)
{
	if (pct < 20 || pct > 100) {
		fprintf(stderr, "Maksimum frekans yuzdesi 20-100 araliginda olmali.\n");
		return 2;
	}
	char dirs[64][256];
	int n = policy_dirs(dirs, 64);
	if (n == 0) {
		fprintf(stderr, "cpufreq politikalari bulunamadi.\n");
		return 1;
	}
	int ok = 0;
	long long last = 0;
	for (int i = 0; i < n; i++) {
		char p[512], buf[64];
		long long maxf = 0, minf = 0;
		snprintf(p, sizeof(p), "%.255s/cpuinfo_max_freq", dirs[i]);
		if (read_sys(p, buf, sizeof(buf)) != 0) continue;
		maxf = atoll(buf);
		snprintf(p, sizeof(p), "%.255s/cpuinfo_min_freq", dirs[i]);
		if (read_sys(p, buf, sizeof(buf)) == 0) minf = atoll(buf);
		long long target = maxf * pct / 100;
		if (minf > 0 && target < minf) target = minf;
		snprintf(p, sizeof(p), "%.255s/scaling_max_freq", dirs[i]);
		char v[32];
		snprintf(v, sizeof(v), "%lld", target);
		if (write_sys(p, v) == 0) { ok++; last = target; }
	}
	if (ok == 0) {
		fprintf(stderr, "Maksimum frekans yazilamadi (root? intel_pstate kisiti?).\n");
		return 1;
	}
	printf("CPU maksimum frekansi: %d%% -> %.2f GHz (%d politika)\n",
	       pct, (double)last / 1e6, ok);
	return 0;
}

static int cpu_total_count(void)
{
	long n = sysconf(_SC_NPROCESSORS_CONF);
	return n > 0 ? (int)n : 1;
}

static int cpu_online_count(void)
{
	int total = cpu_total_count(), on = 0;
	for (int i = 0; i < total; i++) {
		char p[256], b[16];
		snprintf(p, sizeof(p), CPU_SYS_DIR "/cpu%d/online", i);
		if (read_sys(p, b, sizeof(b)) != 0) { on++; continue; } // cpu0 online dosyasi yok
		if (atoi(b) == 1) on++;
	}
	return on;
}

static int cpu_set_cores(int n)
{
	int total = cpu_total_count();
	if (n < 1 || n > total) {
		fprintf(stderr, "Cekirdek sayisi 1-%d araliginda olmali.\n", total);
		return 2;
	}
	int ok = 0;
	for (int i = 1; i < total; i++) {
		char p[256], v[8];
		snprintf(p, sizeof(p), CPU_SYS_DIR "/cpu%d/online", i);
		if (access(p, W_OK) != 0 && access(p, F_OK) != 0) continue;
		snprintf(v, sizeof(v), "%d", i < n ? 1 : 0);
		if (write_sys(p, v) == 0) ok++;
	}
	printf("CPU cekirdek sayisi: %d/%d (online: %d)\n", n, total, cpu_online_count());
	return ok > 0 ? 0 : 1;
}

static int cmd_cpu(int argc, char **argv)
{
	if (argc < 2 || strcmp(argv[1], "status") == 0) {
		char dirs[64][256], gov[64] = "-", epp[64] = "-", buf[64];
		int n = policy_dirs(dirs, 64);
		if (n > 0) {
			char p[512];
			snprintf(p, sizeof(p), "%.255s/scaling_governor", dirs[0]);
			(void)read_sys(p, gov, sizeof(gov));
			snprintf(p, sizeof(p), "%.255s/energy_performance_preference", dirs[0]);
			(void)read_sys(p, epp, sizeof(epp));
			long long maxf = 0, curf = 0;
			snprintf(p, sizeof(p), "%.255s/cpuinfo_max_freq", dirs[0]);
			if (read_sys(p, buf, sizeof(buf)) == 0) maxf = atoll(buf);
			snprintf(p, sizeof(p), "%.255s/scaling_cur_freq", dirs[0]);
			if (read_sys(p, buf, sizeof(buf)) == 0) curf = atoll(buf);
			printf("CPU durumu:\n");
			printf("  governor : %s\n", gov);
			printf("  EPP      : %s\n", epp);
			printf("  frekans  : %.2f / %.2f GHz\n",
			       (double)curf / 1e6, (double)maxf / 1e6);
			printf("  cekirdek : %d/%d online\n", cpu_online_count(), cpu_total_count());
			printf("  politika : %d\n", n);
			return 0;
		}
		fprintf(stderr, "cpufreq bilgisi bulunamadi.\n");
		return 1;
	}

	if (strcmp(argv[1], "governor") == 0) {
		if (argc < 3) { fprintf(stderr, "kullanim: monsterctl cpu governor <performance|powersave>\n"); return 2; }
		return cpu_apply_choice("scaling_governor", "scaling_available_governors",
					argv[2], "governor");
	}
	if (strcmp(argv[1], "epp") == 0) {
		if (argc < 3) {
			fprintf(stderr, "kullanim: monsterctl cpu epp <default|performance|balance_performance|balance_power|power>\n");
			return 2;
		}
		return cpu_apply_choice("energy_performance_preference",
					"energy_performance_available_preferences",
					argv[2], "EPP");
	}
	if (strcmp(argv[1], "max") == 0) {
		if (argc < 3) { fprintf(stderr, "kullanim: monsterctl cpu max <20-100>\n"); return 2; }
		return cpu_set_max_pct(atoi(argv[2]));
	}
	if (strcmp(argv[1], "cores") == 0) {
		if (argc < 3) { fprintf(stderr, "kullanim: monsterctl cpu cores <1-%d>\n", cpu_total_count()); return 2; }
		return cpu_set_cores(atoi(argv[2]));
	}

	fprintf(stderr,
		"kullanim: monsterctl cpu status\n"
		"          monsterctl cpu governor <performance|powersave>\n"
		"          monsterctl cpu epp <default|performance|balance_performance|balance_power|power>\n"
		"          monsterctl cpu max <20-100>\n"
		"          monsterctl cpu cores <1-%d>\n", cpu_total_count());
	return 2;
}

// ---------- CPU guc limitleri (PL1/PL2) ----------
// Birincil arayuz intel-rapl (powercap); EC 0x0783/0x0784 yalnizca bilgi amacli okunur.
static int rapl_find_constraint(const char *kind)
{
	for (int i = 0; i < 4; i++) {
		char p[128], name[64];
		snprintf(p, sizeof(p), RAPL_DIR "/constraint_%d_name", i);
		if (read_sys(p, name, sizeof(name)) == 0 && strcmp(name, kind) == 0)
			return i;
	}
	return -1;
}

static long long rapl_read_uw(int idx)
{
	char p[128], buf[64];
	snprintf(p, sizeof(p), RAPL_DIR "/constraint_%d_power_limit_uw", idx);
	if (read_sys(p, buf, sizeof(buf)) != 0) return -1;
	return atoll(buf);
}

static int rapl_set_w(const char *kind, int watts)
{
	int idx = rapl_find_constraint(kind);
	if (idx < 0) {
		fprintf(stderr, "RAPL %s kosulu bulunamadi.\n", kind);
		return 1;
	}

	// teknoloji limitleri (varsa)
	char p[128], buf[64];
	long long max_uw = -1, min_uw = -1;
	snprintf(p, sizeof(p), RAPL_DIR "/constraint_%d_max_power_limit_uw", idx);
	if (read_sys(p, buf, sizeof(buf)) == 0) max_uw = atoll(buf);
	if (max_uw <= 0) {
		snprintf(p, sizeof(p), RAPL_DIR "/constraint_%d_max_power_uw", idx);
		if (read_sys(p, buf, sizeof(buf)) == 0) max_uw = atoll(buf);
	}
	snprintf(p, sizeof(p), RAPL_DIR "/constraint_%d_min_power_limit_uw", idx);
	if (read_sys(p, buf, sizeof(buf)) == 0) min_uw = atoll(buf);

	if (watts < 5) {
		fprintf(stderr, "Guc limiti en az 5 W olmali.\n");
		return 2;
	}
	if (max_uw > 0 && (long long)watts * 1000000 > max_uw) {
		fprintf(stderr, "Limit cok yuksek (maks %.0f W).\n", (double)max_uw / 1e6);
		return 2;
	}
	if (min_uw > 0 && (long long)watts * 1000000 < min_uw) {
		fprintf(stderr, "Limit cok dusuk (min %.0f W).\n", (double)min_uw / 1e6);
		return 2;
	}

	long long cur = rapl_read_uw(idx);
	if (cur >= 0 && (long long)watts * 1000000 == cur) {
		printf("PL (%s) zaten %.0f W.\n", kind, (double)cur / 1e6);
		return 0;
	}

	snprintf(p, sizeof(p), RAPL_DIR "/constraint_%d_power_limit_uw", idx);
	char val[32];
	snprintf(val, sizeof(val), "%lld", (long long)watts * 1000000);
	if (write_sys(p, val) != 0) {
		fprintf(stderr, "RAPL yazma basarisiz (root gerekli ya da kilitli?).\n");
		return 1;
	}

	long long now = rapl_read_uw(idx);
	printf("CPU %s: %.0f W -> %s (%.0f W)\n",
	       kind, (double)cur / 1e6, val, now >= 0 ? (double)now / 1e6 : -1);
	if (now >= 0 && now != (long long)watts * 1000000)
		fprintf(stderr, "UYARI: yazilan deger teyit edilemedi.\n");
	return 0;
}

static int read_ll(const char *path, long long *out)
{
	FILE *f = fopen(path, "r");
	if (!f) return -1;
	int ok = fscanf(f, "%lld", out) == 1;
	fclose(f);
	return ok ? 0 : -1;
}

// RAPL enerji sayacindan anlik paket gucu (W)
static double pkg_power_w(void)
{
	long long e1 = 0, e2 = 0, emax = 0;
	if (read_ll(RAPL_DIR "/energy_uj", &e1) != 0) return -1.0;
	(void)read_ll(RAPL_DIR "/max_energy_range_uj", &emax);
	usleep(200000);
	if (read_ll(RAPL_DIR "/energy_uj", &e2) != 0) return -1.0;
	double d = (double)(e2 - e1);
	if (d < 0 && emax > 0) d += (double)emax; // sayac tasmasi
	return d / 0.2 / 1e6;
}

static int cmd_power(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr,
			"kullanim: monsterctl power status\n"
			"          monsterctl power stat        (anlik paket gucu, W)\n"
			"          monsterctl power pl1 <W>        (surekli limit)\n"
			"          monsterctl power pl2 <W>        (kisa sureli/boost limit)\n"
			"          monsterctl power pl4 <W>        (peak power)\n"
			"          monsterctl power <pl1> <pl2>    (ikisi birden)\n");
		return 2;
	}

	if (strcmp(argv[1], "status") == 0) {
		struct { const char *kind, *label; } cons[3] = {
			{ "long_term", "PL1 (long_term)" },
			{ "short_term", "PL2 (short_term)" },
			{ "peak_power", "PL4 (peak_power)" },
		};
		printf("CPU guc limitleri (intel-rapl, package-0):\n");
		for (int i = 0; i < 3; i++) {
			int idx = rapl_find_constraint(cons[i].kind);
			if (idx < 0) { printf("  %s: bulunamadi\n", cons[i].label); continue; }
			long long uw = rapl_read_uw(idx);
			if (uw < 0) { printf("  %s: okunamadi\n", cons[i].label); continue; }
			printf("  %s: %.0f W\n", cons[i].label, (double)uw / 1e6);
		}
		// EC tarafi (bilgi)
		uint8_t pl1 = 0, pl2 = 0;
		if (ec_read_raw(EC_CPU_PL1, &pl1) == 0 && ec_read_raw(EC_CPU_PL2, &pl2) == 0)
			printf("  EC (0x0783/0x0784): PL1=%u PL2=%u (ham)\n", pl1, pl2);
		return 0;
	}

	if (strcmp(argv[1], "stat") == 0) {
		double w = pkg_power_w();
		if (w < 0) { fprintf(stderr, "paket gucu okunamadi (root?)\n"); return 1; }
		printf("%.1f W\n", w);
		return 0;
	}

	if (strcmp(argv[1], "pl1") == 0) {
		if (argc < 3) { fprintf(stderr, "kullanim: monsterctl power pl1 <W>\n"); return 2; }
		return rapl_set_w("long_term", atoi(argv[2]));
	}
	if (strcmp(argv[1], "pl2") == 0) {
		if (argc < 3) { fprintf(stderr, "kullanim: monsterctl power pl2 <W>\n"); return 2; }
		return rapl_set_w("short_term", atoi(argv[2]));
	}
	if (strcmp(argv[1], "pl4") == 0) {
		if (argc < 3) { fprintf(stderr, "kullanim: monsterctl power pl4 <W>\n"); return 2; }
		return rapl_set_w("peak_power", atoi(argv[2]));
	}

	// power <pl1> <pl2>
	int p1 = atoi(argv[1]);
	if (argc < 3) { fprintf(stderr, "kullanim: monsterctl power <pl1> <pl2>\n"); return 2; }
	int p2 = atoi(argv[2]);
	int rc = rapl_set_w("long_term", p1);
	rc |= rapl_set_w("short_term", p2);
	return rc;
}


static int cmd_monitor(int argc, char **argv)
{
	int interval = 2, json = 0, once = 0;
	for (int i = 1; i < argc; i++) {
		if (strcmp(argv[i], "--json") == 0) json = 1;
		else if (strcmp(argv[i], "--once") == 0) once = 1;
		else if (atoi(argv[i]) > 0) interval = atoi(argv[i]);
	}
	if (interval < 1) interval = 1;
	if (!json)
		printf("monsterctl monitor: Ctrl+C ile cik (interval=%ds)\n", interval);
	while (1) {
		float c = temp_sys("temp1_input");
		float g = temp_sys("temp2_input");
		unsigned int d1 = pwm_sys(1), d2 = pwm_sys(2);
		float f1 = fan_rpm_sys(1), f2 = fan_rpm_sys(2);
		if (json) {
			char bcap[32] = "";
			read_sys(BAT_PATH "/capacity", bcap, sizeof(bcap));
			int cap = bcap[0] ? atoi(bcap) : -1;
			char kb[32] = "", kc[96] = "";
			int kbi = 0, kmax = 0;
			if (led_read("max_brightness", kb, sizeof(kb)) == 0) {
				kmax = atoi(kb);
				if (led_read("brightness", kb, sizeof(kb)) == 0) kbi = atoi(kb);
			}
			if (led_read("multi_intensity", kc, sizeof(kc)) != 0) kc[0] = '\0';
			printf("{\"cpu_temp\":%.1f,\"gpu_temp\":%.1f,"
			       "\"fan1_rpm\":%.0f,\"fan2_rpm\":%.0f,"
			       "\"fan1_duty\":%u,\"fan2_duty\":%u,"
			       "\"battery\":%d,\"ac_online\":%d,"
			       "\"kbd_brightness\":%d,\"kbd_max\":%d,"
			       "\"kbd_color\":\"%s\"}\n",
			       c, g, f1, f2, d1, d2, cap, ac_online_c(),
			       kbi, kmax, kc);
			fflush(stdout);
			if (once) break;
		} else {
			printf("CPU %5.1fC | GPU %5.1fC | Fan1 %5.0frpm (duty %3u) | Fan2 %5.0frpm (duty %3u)\r",
			       c, g, f1, d1, f2, d2);
			fflush(stdout);
			if (once) { printf("\n"); break; }
		}
		sleep((unsigned int)interval);
	}
	return 0;
}

// ---------- otomatik fan profili (M4) ----------
typedef struct {
	int temp; int pct;
} curve_pt_t;

#define DEFAULT_CURVE_LEN 6
static const curve_pt_t DEFAULT_CURVE[DEFAULT_CURVE_LEN] = {
	{ 40, 30 }, { 50, 40 }, { 60, 55 }, { 70, 70 }, { 80, 85 }, { 90, 100 },
};

static volatile sig_atomic_t fp_stop = 0;
static void fp_on_signal(int sig) { (void)sig; fp_stop = 1; }

// "40:30,50:40,..." bicimini cozer; basari: 0, dizi cagiranin odugu
static int parse_curve(const char *spec, curve_pt_t *out, int max_pts, int *out_len)
{
	int n = 0;
	const char *p = spec;
	while (*p && n < max_pts) {
		int t, d;
		char rest[8];
		int got = sscanf(p, "%d:%d%2s", &t, &d, rest);
		if (got < 2 || (got == 3 && rest[0] != ',')) return -1;
		if (t < 20 || t > 100 || d < 0 || d > 100) return -1;
		if (n > 0 && t <= out[n - 1].temp) return -1;
		out[n].temp = t;
		out[n].pct = d;
		n++;
		if (got == 3) {
			const char *q = strchr(p, ',');
			if (!q) break;
			p = q + 1;
			if (!*p) return -1; // sondaki virgul
		} else break;
	}
	if (n == 0) return -1;
	*out_len = n;
	return 0;
}

// egriye gore yuzde bul (caprazlama/lineer.enterpolasyon)
static int curve_pct(const curve_pt_t *c, int len, int temp)
{
	if (temp <= c[0].temp) return c[0].pct;
	for (int i = 1; i < len; i++) {
		if (temp <= c[i].temp) {
			int t0 = c[i - 1].temp, t1 = c[i].temp;
			int d0 = c[i - 1].pct, d1 = c[i].pct;
			return d0 + (d1 - d0) * (temp - t0) / (t1 - t0);
		}
	}
	return c[len - 1].pct;
}

static int cmd_fanprofile(int argc, char **argv)
{
	int interval = 3;
	const char *spec = NULL;

	for (int i = 1; i < argc; i++) {
		if (strcmp(argv[i], "--interval") == 0 && i + 1 < argc) {
			interval = atoi(argv[++i]);
		} else if (strcmp(argv[i], "--curve") == 0 && i + 1 < argc) {
			spec = argv[++i];
		} else {
			fprintf(stderr,
				"kullanim: monsterctl fanprofile [--interval <sn>] [--curve <T:P,...>]\n"
				"  ornek --curve: 40:30,50:40,60:55,70:70,80:85,90:100\n"
				"  Eger uygulama SIGINT ile kesilirse OEM tablolari geri yuklenir.\n");
			return 2;
		}
	}
	if (interval < 1) interval = 1;

	curve_pt_t curve[32];
	int clen;
	if (spec) {
		if (parse_curve(spec, curve, 32, &clen) != 0) {
			fprintf(stderr, "Egri bicimi gecersiz: %s\n", spec);
			return 2;
		}
	} else {
		memcpy(curve, DEFAULT_CURVE, sizeof(DEFAULT_CURVE));
		clen = DEFAULT_CURVE_LEN;
	}

	// sinyal yakalayicilari: temiz kapanista EC tablolarini geri yukle
	struct sigaction sa = { 0 };
	sa.sa_handler = fp_on_signal;
	sigaction(SIGINT, &sa, NULL);
	sigaction(SIGTERM, &sa, NULL);

	printf("Fan profili aktif: interval=%ds, egri: ", interval);
	for (int i = 0; i < clen; i++) printf("%dC:%d%% ", curve[i].temp, curve[i].pct);
	printf("\n");

	fan_backup_if_needed();
	uint8_t v0751 = 0;
	(void)ec_read_raw(EC_MANUAL_FAN_CTRL, &v0751);

	int last_target = -1;
	int inited = 0;
	for (;;) {
		float cpu = temp_sys("temp1_input");
		float gpu = temp_sys("temp2_input");
		if (cpu < 0 && gpu < 0) {
			// hwmon yoksa EC sicakliklariyla devam et
			uint8_t c_e = 0, g_e = 0;
			if (ec_read_raw(EC_CPU_TEMP, &c_e) == 0) cpu = (float)c_e;
			if (ec_read_raw(EC_GPU_TEMP, &g_e) == 0) gpu = (float)g_e;
		}
		if (cpu < 0 && gpu < 0) {
			fprintf(stderr, "fanprofile: sicaklik okunamadi, %d sn sonra tekrar denenecek\n", interval);
			sleep((unsigned int)interval);
			if (fp_stop) break;
		}
		float hottest = (cpu > gpu) ? cpu : gpu;
		int target = curve_pct(curve, clen, (int)hottest);

		// TCC ile ayni guvenlik tabani: 70 C uzerinde fan en az %40.
		if (hottest >= FAN_SAFETY_TEMP && target < FAN_SAFETY_MIN_PCT)
			target = FAN_SAFETY_MIN_PCT;

		if (target != last_target) {
			uint8_t speed = fan_speed_from_pct(target);
			int ok = 1;
			if (!inited) {
				ok = fan_universal_init(speed, speed) == 0;
				inited = ok;
			}
			if (ok)
				ok = fan_apply_direct(0, speed) == 0 &&
				     fan_apply_direct(1, speed) == 0;
			if (ok) last_target = target;
			else fprintf(stderr, "fanprofile: EC yazma basarisiz (acpi_call yok?)\n");
		}

		printf("CPU %.1fC | GPU %.1fC | hedef %d%%\n", cpu, gpu, target);
		fflush(stdout);
		sleep((unsigned int)interval);
		if (fp_stop) {
			printf("\nfanprofile: cikiliyor; EC tablolari OEM otomatik moduna geri yukleniyor...\n");
			fan_restore_backup();
			return 0;
		}
	}
	return 0;
}

// ---------- kalici otomatik profil / webcam servisi ----------
#define AUTO_CURVE_MAX 16
#define AUTO_MAX_MODES 32

typedef struct {
	char id[64];            // v2 mod kimligi (builtin:... / u:...) veya bos
	char name[64];
	char fan_mode[16];      // manual | curve | auto
	int fan;
	curve_pt_t curve[AUTO_CURVE_MAX];
	int curve_len;
	int pl1_w, pl2_w, pl4_w;
	int brightness;
	char governor[32];
	char epp[32];
	int max_freq;
	int cores;
	int has_kbd_color, kbd_r, kbd_g, kbd_b;
	int has_kbd_brightness, kbd_brightness;
	char charge_profile[24];
	int has_fn_lock, fn_lock;
	int has_super_key, super_key;
	int has_touchpad_toggle, touchpad_toggle;
	int has_usb_powershare, usb_powershare;
	int has_ac_auto_boot, ac_auto_boot;
} auto_profile_t;

typedef struct {
	int enabled;            // AC/pil otomasyonu acik mi
	int manual;             // v1: son elle yapilan ayar, kaynak profilini gecersiz kilar
	auto_profile_t last, ac, bat, game;
	int version;            // 1 = eski last/ac/bat/game, 2 = active + modes[] + rules
	char active[64];
	char rule_ac[64], rule_bat[64], rule_game[64];
	int game_on_battery;
	int dwell_seconds;
	int kbd_idle_timeout;
	auto_profile_t modes[AUTO_MAX_MODES];
	int mode_count;
	char game_process[256];
	int web_enabled;
	char web_device[64];
	int web_has_brightness, web_brightness;
	int web_has_contrast, web_contrast;
	int web_has_saturation, web_saturation;
	int web_has_gamma, web_gamma;
	int web_has_sharpness, web_sharpness;
	int web_has_wb_auto, web_wb_auto;
	int web_has_wb_temp, web_wb_temp;
	int web_has_exposure_auto, web_exposure_auto;
	int web_has_exposure_time, web_exposure_time;
} auto_config_t;

static void auto_copy_str(char *dst, size_t len, const char *src)
{
	if (len == 0) return;
	snprintf(dst, len, "%s", src ? src : "");
}

static int parse_int_range(const char *value, int lo, int hi, int *out)
{
	if (!value || !*value) return -1;
	char *end = NULL;
	long v = strtol(value, &end, 10);
	if (end == value) return -1;
	while (end && *end && isspace((unsigned char)*end)) end++;
	if (end && *end) return -1;
	if (v < lo || v > hi) return -1;
	*out = (int)v;
	return 0;
}

static void auto_profile_defaults(auto_profile_t *p)
{
	memset(p, 0, sizeof(*p));
}

static void auto_config_defaults(auto_config_t *c)
{
	memset(c, 0, sizeof(*c));
	c->version = 1;
	c->dwell_seconds = 10;
	auto_profile_defaults(&c->last);
	auto_profile_defaults(&c->ac);
	auto_profile_defaults(&c->bat);
}

static void auto_profile_key(auto_profile_t *p, const char *key, const char *val)
{
	int v;
	if (strcmp(key, "name") == 0) {
		auto_copy_str(p->name, sizeof(p->name), val);
	} else if (strcmp(key, "fan_mode") == 0) {
		if (strcmp(val, "manual") == 0 || strcmp(val, "curve") == 0 ||
		    strcmp(val, "auto") == 0)
			auto_copy_str(p->fan_mode, sizeof(p->fan_mode), val);
		else if (strcmp(val, "ec_auto") == 0)
			auto_copy_str(p->fan_mode, sizeof(p->fan_mode), "auto");
	} else if (strcmp(key, "fan") == 0) {
		if (parse_int_range(val, 0, 100, &v) == 0) p->fan = v;
	} else if (strcmp(key, "curve") == 0) {
		curve_pt_t tmp[AUTO_CURVE_MAX];
		int n = 0;
		if (parse_curve(val, tmp, AUTO_CURVE_MAX, &n) == 0) {
			memcpy(p->curve, tmp, sizeof(tmp[0]) * (size_t)n);
			p->curve_len = n;
		}
	} else if (strcmp(key, "pl1_w") == 0) {
		if (parse_int_range(val, 0, 500, &v) == 0) p->pl1_w = v;
	} else if (strcmp(key, "pl2_w") == 0) {
		if (parse_int_range(val, 0, 500, &v) == 0) p->pl2_w = v;
	} else if (strcmp(key, "pl4_w") == 0) {
		if (parse_int_range(val, 0, 500, &v) == 0) p->pl4_w = v;
	} else if (strcmp(key, "brightness") == 0) {
		if (parse_int_range(val, 0, 100, &v) == 0) p->brightness = v;
	} else if (strcmp(key, "governor") == 0) {
		auto_copy_str(p->governor, sizeof(p->governor), val);
	} else if (strcmp(key, "epp") == 0) {
		auto_copy_str(p->epp, sizeof(p->epp), val);
	} else if (strcmp(key, "max_freq") == 0) {
		if (parse_int_range(val, 0, 100, &v) == 0) p->max_freq = v;
	} else if (strcmp(key, "cores") == 0) {
		if (parse_int_range(val, 0, 1024, &v) == 0) p->cores = v;
	} else if (strcmp(key, "kbd_color") == 0) {
		int r, g, b;
		char tail;
		if (sscanf(val, "%d,%d,%d%c", &r, &g, &b, &tail) == 3 &&
		    r >= 0 && r <= 255 && g >= 0 && g <= 255 && b >= 0 && b <= 255) {
			p->kbd_r = r; p->kbd_g = g; p->kbd_b = b;
			p->has_kbd_color = 1;
		}
	} else if (strcmp(key, "kbd_brightness") == 0) {
		if (parse_int_range(val, 0, 100, &v) == 0) {
			p->kbd_brightness = v;
			p->has_kbd_brightness = 1;
		}
	} else if (strcmp(key, "charge_profile") == 0) {
		if (strcmp(val, "high_capacity") == 0 ||
		    strcmp(val, "balanced") == 0 ||
		    strcmp(val, "stationary") == 0)
			auto_copy_str(p->charge_profile, sizeof(p->charge_profile), val);
	} else if (strcmp(key, "fn_lock") == 0) {
		if (parse_int_range(val, 0, 1, &v) == 0) { p->fn_lock = v; p->has_fn_lock = 1; }
	} else if (strcmp(key, "super_key") == 0) {
		if (parse_int_range(val, 0, 1, &v) == 0) { p->super_key = v; p->has_super_key = 1; }
	} else if (strcmp(key, "touchpad_toggle") == 0) {
		if (parse_int_range(val, 0, 1, &v) == 0) {
			p->touchpad_toggle = v; p->has_touchpad_toggle = 1;
		}
	} else if (strcmp(key, "usb_powershare") == 0) {
		if (parse_int_range(val, 0, 1, &v) == 0) {
			p->usb_powershare = v; p->has_usb_powershare = 1;
		}
	} else if (strcmp(key, "ac_auto_boot") == 0) {
		if (parse_int_range(val, 0, 1, &v) == 0) {
			p->ac_auto_boot = v; p->has_ac_auto_boot = 1;
		}
	}
}

static int auto_valid_id(const char *id)
{
	if (!id || !*id || strlen(id) >= 64) return 0;
	if (strncmp(id, "builtin:", 8) == 0 || strncmp(id, "u:", 2) == 0) {
		for (const char *p = id; *p; p++) {
			if (!(isalnum((unsigned char)*p) || *p == ':' || *p == '_' ||
			      *p == '-'))
				return 0;
		}
		return 1;
	}
	return 0;
}

static void auto_mode_key(auto_config_t *c, const char *key, const char *val)
{
	if (strncmp(key, "mode_", 5) != 0) return;
	const char *p = key + 5;
	char *end = NULL;
	long idx = strtol(p, &end, 10);
	if (end == p || *end != '_' || idx < 0 || idx >= AUTO_MAX_MODES) return;
	const char *rest = end + 1;
	if (strcmp(rest, "id") == 0) {
		if (auto_valid_id(val))
			auto_copy_str(c->modes[idx].id, sizeof(c->modes[idx].id), val);
	} else {
		auto_profile_key(&c->modes[idx], rest, val);
	}
}

static void auto_webcam_key(auto_config_t *c, const char *key, const char *val)
{
	int v;
	if (strcmp(key, "webcam_enabled") == 0) {
		if (parse_int_range(val, 0, 1, &v) == 0) c->web_enabled = v;
	} else if (strcmp(key, "webcam_device") == 0) {
		if (strncmp(val, "/dev/", 5) == 0)
			auto_copy_str(c->web_device, sizeof(c->web_device), val);
	} else if (strcmp(key, "webcam_brightness") == 0) {
		if (parse_int_range(val, -10000, 10000, &v) == 0) {
			c->web_brightness = v; c->web_has_brightness = 1;
		}
	} else if (strcmp(key, "webcam_contrast") == 0) {
		if (parse_int_range(val, -10000, 10000, &v) == 0) {
			c->web_contrast = v; c->web_has_contrast = 1;
		}
	} else if (strcmp(key, "webcam_saturation") == 0) {
		if (parse_int_range(val, -10000, 10000, &v) == 0) {
			c->web_saturation = v; c->web_has_saturation = 1;
		}
	} else if (strcmp(key, "webcam_gamma") == 0) {
		if (parse_int_range(val, -10000, 10000, &v) == 0) {
			c->web_gamma = v; c->web_has_gamma = 1;
		}
	} else if (strcmp(key, "webcam_sharpness") == 0) {
		if (parse_int_range(val, -10000, 10000, &v) == 0) {
			c->web_sharpness = v; c->web_has_sharpness = 1;
		}
	} else if (strcmp(key, "webcam_wb_auto") == 0) {
		if (parse_int_range(val, 0, 1, &v) == 0) {
			c->web_wb_auto = v; c->web_has_wb_auto = 1;
		}
	} else if (strcmp(key, "webcam_wb_temp") == 0) {
		if (parse_int_range(val, 0, 20000, &v) == 0) {
			c->web_wb_temp = v; c->web_has_wb_temp = 1;
		}
	} else if (strcmp(key, "webcam_exposure_auto") == 0) {
		if (parse_int_range(val, 0, 3, &v) == 0) {
			c->web_exposure_auto = v; c->web_has_exposure_auto = 1;
		}
	} else if (strcmp(key, "webcam_exposure_time") == 0) {
		if (parse_int_range(val, 0, 1000000, &v) == 0) {
			c->web_exposure_time = v; c->web_has_exposure_time = 1;
		}
	}
}

static int parse_auto_config(const char *path, auto_config_t *c)
{
	auto_config_defaults(c);
	FILE *f = fopen(path, "r");
	if (!f) return -1;

	int saw_enabled = 0;
	int max_mode_idx = -1;
	int bad_version = 0;
	char line[8192];
	while (fgets(line, sizeof(line), f)) {
		trim(line);
		if (!line[0] || line[0] == '#') continue;
		char *eq = strchr(line, '=');
		if (!eq) continue;
		*eq = '\0';
		char *key = line, *val = eq + 1;
		trim(key);
		trim(val);

		if (strcmp(key, "version") == 0) {
			int v;
			if (parse_int_range(val, 1, 2, &v) != 0) bad_version = 1;
			else c->version = v;
		} else if (strcmp(key, "enabled") == 0) {
			int v;
			if (parse_int_range(val, 0, 1, &v) == 0) {
				c->enabled = v;
				saw_enabled = 1;
			}
		} else if (strcmp(key, "manual") == 0) {
			int v;
			if (parse_int_range(val, 0, 1, &v) == 0) c->manual = v;
		} else if (strcmp(key, "active") == 0) {
			if (strcmp(val, "auto") == 0 || auto_valid_id(val))
				auto_copy_str(c->active, sizeof(c->active), val);
		} else if (strcmp(key, "rule_ac") == 0) {
			if (auto_valid_id(val))
				auto_copy_str(c->rule_ac, sizeof(c->rule_ac), val);
		} else if (strcmp(key, "rule_bat") == 0) {
			if (auto_valid_id(val))
				auto_copy_str(c->rule_bat, sizeof(c->rule_bat), val);
		} else if (strcmp(key, "rule_game") == 0) {
			if (auto_valid_id(val))
				auto_copy_str(c->rule_game, sizeof(c->rule_game), val);
		} else if (strcmp(key, "game_on_battery") == 0) {
			int v;
			if (parse_int_range(val, 0, 1, &v) == 0) c->game_on_battery = v;
		} else if (strcmp(key, "dwell_seconds") == 0) {
			int v;
			if (parse_int_range(val, 0, 120, &v) == 0) c->dwell_seconds = v;
		} else if (strcmp(key, "kbd_idle_timeout") == 0) {
			int v;
			if (parse_int_range(val, 0, 86400, &v) == 0) c->kbd_idle_timeout = v;
		} else if (strcmp(key, "mode_count") == 0) {
			int v;
			if (parse_int_range(val, 0, AUTO_MAX_MODES, &v) == 0) c->mode_count = v;
		} else if (strncmp(key, "mode_", 5) == 0) {
			const char *p = key + 5;
			char *end = NULL;
			long idx = strtol(p, &end, 10);
			if (end != p && *end == '_' && idx >= 0 && idx < AUTO_MAX_MODES) {
				if (idx > max_mode_idx) max_mode_idx = (int)idx;
				auto_mode_key(c, key, val);
			}
		} else if (strncmp(key, "last_", 5) == 0) {
			auto_profile_key(&c->last, key + 5, val);
		} else if (strncmp(key, "ac_", 3) == 0) {
			auto_profile_key(&c->ac, key + 3, val);
		} else if (strncmp(key, "bat_", 4) == 0) {
			auto_profile_key(&c->bat, key + 4, val);
		} else if (strcmp(key, "game_process") == 0) {
			auto_copy_str(c->game_process, sizeof(c->game_process), val);
		} else if (strncmp(key, "game_", 5) == 0) {
			auto_profile_key(&c->game, key + 5, val);
		} else if (strncmp(key, "webcam_", 7) == 0) {
			auto_webcam_key(c, key, val);
		}
	}
	fclose(f);
	if (bad_version) return -1;
	if (c->version >= 2) {
		if (!saw_enabled) c->enabled = 1;
		if (c->mode_count == 0 && max_mode_idx >= 0)
			c->mode_count = max_mode_idx + 1;
		if (c->active[0] == '\0') auto_copy_str(c->active, sizeof(c->active), "auto");
	}
	return 0;
}

// ---- kalici klavye ayarlari (/etc/openmonster/kbd.conf) ----
typedef struct {
	int has_brightness, brightness;
	int has_color;
	int r, g, b;
} kbd_config_t;

static void parse_kbd_config(const char *path, kbd_config_t *k)
{
	memset(k, 0, sizeof(*k));
	k->r = 255; k->g = 255; k->b = 255;
	FILE *f = fopen(path, "r");
	if (!f) return;
	char line[512];
	while (fgets(line, sizeof(line), f)) {
		trim(line);
		if (!line[0] || line[0] == '#') continue;
		char *eq = strchr(line, '=');
		if (!eq) continue;
		*eq = '\0';
		char *key = line, *val = eq + 1;
		trim(key);
		trim(val);
		int v;
		if (strcmp(key, "kbd_brightness") == 0) {
			if (parse_int_range(val, 0, 100, &v) == 0) {
				k->brightness = v;
				k->has_brightness = 1;
			}
		} else if (strcmp(key, "kbd_color_r") == 0) {
			if (parse_int_range(val, 0, 255, &v) == 0) { k->r = v; k->has_color = 1; }
		} else if (strcmp(key, "kbd_color_g") == 0) {
			if (parse_int_range(val, 0, 255, &v) == 0) { k->g = v; k->has_color = 1; }
		} else if (strcmp(key, "kbd_color_b") == 0) {
			if (parse_int_range(val, 0, 255, &v) == 0) { k->b = v; k->has_color = 1; }
		}
	}
	fclose(f);
}

static void apply_kbd_config(const kbd_config_t *k)
{
	if (!k->has_brightness && !k->has_color) return;
	char buf[32];
	if (led_read("max_brightness", buf, sizeof(buf)) != 0) {
		fprintf(stderr, "autoprofile: klavye LED bulunamadi (%s)\n", kbd_led_base());
		fflush(stdout);
		return;
	}
	int maxb = atoi(buf);
	if (maxb <= 0) maxb = 255;
	int ok = 1;
	if (k->has_color && kbd_write_color(k->r, k->g, k->b) != 0)
		ok = 0;
	if (k->has_brightness) {
		int bri = maxb * k->brightness / 100, mx = maxb;
		if (k->brightness > 0 && bri < 1) bri = 1;
		if (kbd_write_brightness_pct(k->brightness, &bri, &mx) != 0)
			ok = 0;
		else if (led_read("brightness", buf, sizeof(buf)) == 0 && atoi(buf) != bri)
			ok = 0;
	}
	if (ok)
		printf("autoprofile: klavye ayarlari uygulandi (parlaklik=%d%%, R=%d G=%d B=%d)\n",
		       k->has_brightness ? k->brightness : -1,
		       k->has_color ? k->r : -1,
		       k->has_color ? k->g : -1,
		       k->has_color ? k->b : -1);
	else
		fprintf(stderr, "autoprofile: klavye ayarlari yazilamadi (%s)\n",
			kbd_led_base());
	fflush(stdout);
}

static int auto_profile_present(const auto_profile_t *p)
{
	return p->name[0] || p->fan_mode[0] || p->pl1_w || p->pl2_w || p->pl4_w ||
	       p->brightness || p->governor[0] || p->epp[0] ||
	       p->max_freq || p->cores;
}

static int game_running(const char *extra_csv)
{
	char list[512];
	snprintf(list, sizeof(list), "%s%s%s",
	         extra_csv && *extra_csv ? extra_csv : "",
	         extra_csv && *extra_csv ? "," : "",
	         "gamescope,wine64,wine,wine-preloader,wine64-preloader,proton");
	char *names[32];
	int n = 0;
	for (char *t = strtok(list, ","); t && n < 32; t = strtok(NULL, ",")) {
		trim(t);
		if (*t) names[n++] = t;
	}
	if (n == 0) return 0;
	DIR *d = opendir("/proc");
	if (!d) return 0;
	struct dirent *de;
	int found = 0;
	while ((de = readdir(d)) && !found) {
		if (de->d_name[0] < '0' || de->d_name[0] > '9') continue;
		char p[512], comm[64] = "";
		snprintf(p, sizeof(p), "/proc/%.64s/comm", de->d_name);
		if (read_sys(p, comm, sizeof(comm)) != 0) continue;
		for (int i = 0; i < n; i++) {
			if (strcmp(comm, names[i]) == 0 ||
			    (strlen(names[i]) > 15 && strncmp(comm, names[i], 15) == 0)) {
				found = 1;
				break;
			}
		}
	}
	closedir(d);
	return found;
}

static auto_profile_t *auto_find_mode(auto_config_t *c, const char *id)
{
	if (!c || !id || !*id) return NULL;
	int n = c->mode_count;
	if (n < 0) n = 0;
	if (n > AUTO_MAX_MODES) n = AUTO_MAX_MODES;
	for (int i = 0; i < n; i++) {
		if (strcmp(c->modes[i].id, id) == 0)
			return &c->modes[i];
	}
	return NULL;
}

static auto_profile_t *auto_pick_profile(auto_config_t *c, int ac, int manual, int game)
{
	if (!c->enabled) return NULL;
	if (c->version >= 2) {
		if (strcmp(c->active, "auto") == 0) {
			auto_profile_t *p = NULL;
			if (game && (ac || c->game_on_battery)) {
				p = auto_find_mode(c, c->rule_game);
				if (p && !auto_profile_present(p)) p = NULL;
			}
			if (!p) {
				p = auto_find_mode(c, ac ? c->rule_ac : c->rule_bat);
				if (p && !auto_profile_present(p)) p = NULL;
			}
			return p;
		}
		auto_profile_t *p = auto_find_mode(c, c->active);
		if (!p || !auto_profile_present(p)) return NULL;
		return p;
	}
	if (manual && auto_profile_present(&c->last)) return &c->last;
	if (game && auto_profile_present(&c->game)) return &c->game;
	auto_profile_t *src = ac ? &c->ac : &c->bat;
	if (auto_profile_present(src)) return src;
	if (auto_profile_present(&c->last)) return &c->last;
	return NULL;
}

static int ac_online_c(void)
{
	static const char *paths[] = {
		"/sys/class/power_supply/AC0/online",
		"/sys/class/power_supply/AC/online",
		"/sys/class/power_supply/ACAD/online",
		"/sys/class/power_supply/ADP1/online",
	};
	char buf[32];
	for (size_t i = 0; i < sizeof(paths) / sizeof(paths[0]); i++) {
		if (read_sys(paths[i], buf, sizeof(buf)) == 0)
			return atoi(buf) == 1 ? 1 : 0;
	}
	return -1;
}

static int auto_curve_tick(const auto_profile_t *p, int *inited, int *last_target)
{
	float cpu = temp_sys("temp1_input");
	float gpu = temp_sys("temp2_input");
	if (cpu < 0 && gpu < 0) {
		uint8_t ce = 0, ge = 0;
		if (ec_read_raw(EC_CPU_TEMP, &ce) == 0) cpu = (float)ce;
		if (ec_read_raw(EC_GPU_TEMP, &ge) == 0) gpu = (float)ge;
	}
	if (cpu < 0 && gpu < 0) return -1;

	float hottest = cpu > gpu ? cpu : gpu;
	int target = curve_pct(p->curve, p->curve_len, (int)hottest);
	if (hottest >= FAN_SAFETY_TEMP && target < FAN_SAFETY_MIN_PCT)
		target = FAN_SAFETY_MIN_PCT;
	if (target == *last_target) return 0;

	hw_caps_t hc;
	load_hardware_caps(&hc);
	if (strcmp(hc.backend, "clevo") == 0) {
		if (tuxedo_clevo_fan_set_pct(target) != 0) {
			fprintf(stderr, "autoprofile: Clevo fan egrisi yazilamadi (tuxedo_io?)\n");
			return -1;
		}
		*inited = 1;
		*last_target = target;
		printf("autoprofile: CPU %.1fC GPU %.1fC -> fan %d%% (Clevo)\n",
		       cpu, gpu, target);
		fflush(stdout);
		return 0;
	}

	uint8_t speed = fan_speed_from_pct(target);
	int ok = 1;
	if (!*inited) {
		if (fan_backup_if_needed() != 0) return -1;
		ok = fan_universal_init(speed, speed) == 0;
		*inited = ok;
	}
	if (ok)
		ok = fan_apply_direct(0, speed) == 0 &&
		     fan_apply_direct(1, speed) == 0;
	if (!ok) {
		fprintf(stderr, "autoprofile: fan egrisi yazilamadi (acpi_call/izin?)\n");
		return -1;
	}
	*last_target = target;
	printf("autoprofile: CPU %.1fC GPU %.1fC -> fan %d%%\n", cpu, gpu, target);
	fflush(stdout);
	return 0;
}

typedef struct {
	int count;
	char errors[8][192];
} apply_result_t;

static void apply_result_init(apply_result_t *r)
{
	if (!r) return;
	memset(r, 0, sizeof(*r));
}

static void apply_result_add(apply_result_t *r, const char *fmt, ...)
{
	if (!r || r->count >= 8) return;
	va_list ap;
	va_start(ap, fmt);
	vsnprintf(r->errors[r->count], sizeof(r->errors[0]), fmt, ap);
	va_end(ap);
	fprintf(stderr, "autoprofile: %s\n", r->errors[r->count]);
	r->count++;
}

#define AUTO_RUN_DIR "/run/openmonster"
#define AUTO_LOCK_PATH AUTO_RUN_DIR "/apply.lock"
#define AUTO_STATE_PATH AUTO_RUN_DIR "/state.json"

static int auto_lock_acquire(void)
{
	(void)mkdir(AUTO_RUN_DIR, 0755);
	int fd = open(AUTO_LOCK_PATH, O_CREAT | O_RDWR | O_CLOEXEC, 0644);
	if (fd < 0) return -1;
	while (flock(fd, LOCK_EX) != 0) {
		if (errno != EINTR) { close(fd); return -1; }
	}
	return fd;
}

static void auto_lock_release(int fd)
{
	if (fd < 0) return;
	(void)flock(fd, LOCK_UN);
	close(fd);
}

static int preview_status(time_t *until_out)
{
	FILE *f = fopen(AUTO_PREVIEW_UNTIL, "r");
	if (!f) return 0;
	long long until = 0;
	int got = fscanf(f, "%lld", &until) == 1;
	fclose(f);
	if (!got || until <= (long long)time(NULL) ||
	    access(AUTO_PREVIEW_PATH, R_OK) != 0) {
		unlink(AUTO_PREVIEW_UNTIL);
		unlink(AUTO_PREVIEW_PATH);
		return 0;
	}
	if (until_out) *until_out = (time_t)until;
	return 1;
}

#define INPUT_MON_MAX 32
static int input_fds[INPUT_MON_MAX];
static int input_fds_n = 0;
static time_t input_fds_scan = 0;

static void input_monitor_scan(time_t now)
{
	if (input_fds_scan != 0 && now - input_fds_scan < 30) return;
	input_fds_scan = now;
	for (int i = 0; i < input_fds_n; i++) close(input_fds[i]);
	input_fds_n = 0;
	DIR *d = opendir("/dev/input");
	if (!d) return;
	struct dirent *de;
	while ((de = readdir(d)) && input_fds_n < INPUT_MON_MAX) {
		if (strncmp(de->d_name, "event", 5) != 0) continue;
		char p[320];
		snprintf(p, sizeof(p), "/dev/input/%.128s", de->d_name);
		int fd = open(p, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
		if (fd >= 0) input_fds[input_fds_n++] = fd;
	}
	closedir(d);
}

static int input_activity_drain(time_t now)
{
	input_monitor_scan(now);
	int active = 0;
	for (int i = 0; i < input_fds_n; i++) {
		struct input_event buf[32];
		ssize_t r;
		while ((r = read(input_fds[i], buf, sizeof(buf))) > 0)
			active = 1;
	}
	return active;
}

static void apply_rapl_mode(const char *kind, int watts, int fan_failed,
			    apply_result_t *res)
{
	if (watts <= 0) return;
	if (fan_failed) {
		int idx = rapl_find_constraint(kind);
		long long cur = idx >= 0 ? rapl_read_uw(idx) : -1;
		if (cur < 0 || (long long)watts * 1000000 > cur) {
			apply_result_add(res, "fan basarisiz: %s %dW yukseltilmedi",
					 kind, watts);
			return;
		}
	}
	if (rapl_set_w(kind, watts) != 0)
		apply_result_add(res, "%s %dW yazilamadi", kind, watts);
}

static void apply_bool_extra(const char *label, const char *path, int has,
			    int val, int allowed, apply_result_t *res)
{
	if (!has) return;
	if (!allowed) {
		apply_result_add(res, "%s bu donanim profili icin kapali", label);
		return;
	}
	if (access(path, F_OK) != 0) {
		apply_result_add(res, "%s bu donanimda desteklenmiyor", label);
		return;
	}
	char v[4];
	snprintf(v, sizeof(v), "%d", val ? 1 : 0);
	if (write_sys(path, v) != 0)
		apply_result_add(res, "%s yazilamadi", label);
}

static void restore_kbd_after_idle(const auto_profile_t *cur,
				   const kbd_config_t *kcfg)
{
	if (cur && (cur->has_kbd_color || cur->has_kbd_brightness)) {
		if (cur->has_kbd_color)
			(void)kbd_write_color(cur->kbd_r, cur->kbd_g, cur->kbd_b);
		if (cur->has_kbd_brightness) {
			int bri = 0, mx = 0;
			(void)kbd_write_brightness_pct(cur->kbd_brightness, &bri, &mx);
		}
	} else {
		apply_kbd_config(kcfg);
	}
}

static int auto_apply_profile(const auto_profile_t *p, int *curve_inited,
			      int *curve_last, int *fan_touched,
			      apply_result_t *res)
{
	if (!p) return 0;
	if (!res) {
		static apply_result_t dummy;
		res = &dummy;
		apply_result_init(res);
	}
	printf("autoprofile: profil '%s' uygulaniyor\n",
	       p->name[0] ? p->name : "son ayarlar");
	fflush(stdout);
	hw_caps_t hc;
	load_hardware_caps(&hc);

	int clevo_backend = strcmp(hc.backend, "clevo") == 0;
	int fan_failed = 0;
	if (strcmp(p->fan_mode, "curve") == 0 && p->curve_len > 0) {
		*curve_inited = 0;
		*curve_last = -1;
		if (!hc.fan_curve) {
			fan_failed = 1;
			apply_result_add(res, "fan egrisi bu donanim profili icin kapali");
		} else if (auto_curve_tick(p, curve_inited, curve_last) == 0) {
			*fan_touched = 1;
		} else {
			fan_failed = 1;
			apply_result_add(res, "fan egrisi uygulanamadi");
		}
	} else if (strcmp(p->fan_mode, "auto") == 0) {
		if (!hc.fan_auto) {
			fan_failed = 1;
			apply_result_add(res, "fan otomatik modu bu donanim profili icin kapali");
		} else if (clevo_backend) {
			if (tuxedo_clevo_fan_auto() == 0) {
				*fan_touched = 0;
			} else {
				fan_failed = 1;
				apply_result_add(res, "Clevo fan otomatik modu yazilamadi");
			}
		} else if (access(TABLE_BACKUP_PATH, F_OK) == 0) {
			if (fan_restore_backup() == 0) {
				*fan_touched = 0;
			} else {
				fan_failed = 1;
				apply_result_add(res, "EC fan tablolari geri yuklenemedi");
			}
		} else {
			*fan_touched = 0;
		}
	} else if (strcmp(p->fan_mode, "manual") == 0) {
		if (!hc.fan_manual) {
			fan_failed = 1;
			apply_result_add(res, "fan hizi bu donanim profili icin kapali");
		} else if (clevo_backend) {
			if (tuxedo_clevo_fan_set_pct(p->fan) == 0) {
				*fan_touched = 1;
			} else {
				fan_failed = 1;
				apply_result_add(res, "Clevo fan %d%% yazilamadi", p->fan);
			}
		} else if (fan_set_pct_direct(p->fan) == 0) {
			*fan_touched = 1;
		} else {
			fan_failed = 1;
			apply_result_add(res, "fan %d%% yazilamadi", p->fan);
		}
	}

	apply_rapl_mode("long_term", p->pl1_w, fan_failed, res);
	apply_rapl_mode("short_term", p->pl2_w, fan_failed, res);
	apply_rapl_mode("peak_power", p->pl4_w, fan_failed, res);

	if (p->brightness > 0) {
		char b[16];
		char *av[] = { (char *)"display", (char *)"brightness", b, NULL };
		snprintf(b, sizeof(b), "%d", p->brightness);
		if (cmd_display(3, av) != 0)
			apply_result_add(res, "ekran parlakligi %d%% yazilamadi", p->brightness);
	}
	if (p->governor[0] &&
	    cpu_apply_choice("scaling_governor", "scaling_available_governors",
			     p->governor, "governor") != 0)
		apply_result_add(res, "CPU governor '%s' yazilamadi", p->governor);
	if (p->epp[0] &&
	    cpu_apply_choice("energy_performance_preference",
			     "energy_performance_available_preferences",
			     p->epp, "EPP") != 0)
		apply_result_add(res, "CPU EPP '%s' yazilamadi", p->epp);
	if (p->max_freq >= 20 && cpu_set_max_pct(p->max_freq) != 0)
		apply_result_add(res, "CPU maksimum frekansi %%%d yazilamadi", p->max_freq);
	if (p->cores >= 1 && cpu_set_cores(p->cores) != 0)
		apply_result_add(res, "CPU cekirdek sayisi %d yazilamadi", p->cores);

	if (p->has_kbd_color) {
		if (!hc.rgb)
			apply_result_add(res, "klavye RGB bu donanim profili icin kapali");
		else if (kbd_write_color(p->kbd_r, p->kbd_g, p->kbd_b) != 0)
			apply_result_add(res, "klavye rengi yazilamadi");
	}
	if (p->has_kbd_brightness) {
		int bri = 0, mx = 0;
		if (!hc.rgb)
			apply_result_add(res, "klavye RGB bu donanim profili icin kapali");
		else if (kbd_write_brightness_pct(p->kbd_brightness, &bri, &mx) != 0)
			apply_result_add(res, "klavye parlakligi %%%d yazilamadi",
					 p->kbd_brightness);
	}
	if (p->charge_profile[0]) {
		char cur[32] = "";
		const char *label = "batarya sarj profili";
		if (!hc.charge_profile) {
			apply_result_add(res, "%s bu donanim profili icin kapali", label);
		} else if (access(TUXEDO_CHARGE_PROFILE, F_OK) != 0) {
			apply_result_add(res, "%s bu donanimda desteklenmiyor", label);
		} else if (write_sys(TUXEDO_CHARGE_PROFILE, p->charge_profile) != 0) {
			apply_result_add(res, "%s '%s' yazilamadi", label,
					 p->charge_profile);
		} else if (read_sys(TUXEDO_CHARGE_PROFILE, cur, sizeof(cur)) == 0 &&
			   strcmp(cur, p->charge_profile) != 0) {
			apply_result_add(res, "%s teyit edilemedi (%s)", label, cur);
		}
	}
	apply_bool_extra("Fn tus kilidi", UNIWILL_PLATFORM_DIR "/fn_lock",
			 p->has_fn_lock, p->fn_lock,
			 caps_extra_allowed(&hc, "fn_lock"), res);
	apply_bool_extra("Super tusu", UNIWILL_PLATFORM_DIR "/super_key_enable",
			 p->has_super_key, p->super_key,
			 caps_extra_allowed(&hc, "super_key"), res);
	apply_bool_extra("Touchpad kisayolu",
			 UNIWILL_PLATFORM_DIR "/touchpad_toggle_enable",
			 p->has_touchpad_toggle, p->touchpad_toggle,
			 caps_extra_allowed(&hc, "touchpad_toggle"), res);
	apply_bool_extra("USB guc paylasimi",
			 UNIWILL_PLATFORM_DIR "/usb_powershare_high",
			 p->has_usb_powershare, p->usb_powershare,
			 caps_extra_allowed(&hc, "usb_powershare"), res);
	apply_bool_extra("AC otomatik acilis",
			 UNIWILL_PLATFORM_DIR "/ac_auto_boot",
			 p->has_ac_auto_boot, p->ac_auto_boot,
			 caps_extra_allowed(&hc, "ac_auto_boot"), res);
	return res->count ? 1 : 0;
}

static int v4l2_run(const char *dev, const char *setarg)
{
	pid_t pid = fork();
	if (pid < 0) return -1;
	if (pid == 0) {
		execlp("v4l2-ctl", "v4l2-ctl", "-d", dev, setarg, (char *)NULL);
		_exit(127);
	}
	int status = 0;
	while (waitpid(pid, &status, 0) < 0 && errno == EINTR) { }
	return (WIFEXITED(status) && WEXITSTATUS(status) == 0) ? 0 : -1;
}

static int apply_webcam(const auto_config_t *c)
{
	if (!c->web_enabled || strncmp(c->web_device, "/dev/", 5) != 0) return 0;
	if (access(c->web_device, R_OK) != 0) {
		fprintf(stderr, "autoprofile: webcam yok (%s)\n", c->web_device);
		return -1;
	}

	char arg[128];
	int tried = 0, ok = 0;
#define CAM_SET(has, field, key) do { \
	if (c->has) { \
		snprintf(arg, sizeof(arg), "--set-ctrl=%s=%d", key, c->field); \
		tried++; \
		if (v4l2_run(c->web_device, arg) == 0) ok++; \
		else fprintf(stderr, "autoprofile: webcam %s yazilamadi\n", key); \
	} \
} while (0)

	CAM_SET(web_has_brightness, web_brightness, "brightness");
	CAM_SET(web_has_contrast, web_contrast, "contrast");
	CAM_SET(web_has_saturation, web_saturation, "saturation");
	CAM_SET(web_has_gamma, web_gamma, "gamma");
	CAM_SET(web_has_sharpness, web_sharpness, "sharpness");
	CAM_SET(web_has_wb_auto, web_wb_auto, "white_balance_automatic");
	if (c->web_has_wb_temp && (!c->web_has_wb_auto || !c->web_wb_auto))
		CAM_SET(web_has_wb_temp, web_wb_temp, "white_balance_temperature");
	CAM_SET(web_has_exposure_auto, web_exposure_auto, "auto_exposure");
	if (c->web_has_exposure_time &&
	    (!c->web_has_exposure_auto || c->web_exposure_auto == 1))
		CAM_SET(web_has_exposure_time, web_exposure_time, "exposure_time_absolute");
#undef CAM_SET

	if (tried)
		printf("autoprofile: webcam %s -> %d/%d kontrol uygulandi\n",
		       c->web_device, ok, tried);
	if (tried && ok == 0)
		fprintf(stderr, "autoprofile: v4l2-ctl bulunamadi veya kamera izni yok\n");
	fflush(stdout);
	return ok == tried ? 0 : -1;
}

static void auto_print_profile(const char *label, const auto_profile_t *p)
{
	printf("  %s: name='%s' mode=%s fan=%d curve=%d pl1=%d pl2=%d pl4=%d "
	       "brightness=%d governor='%s' epp='%s' max_freq=%d cores=%d\n",
	       label, p->name, p->fan_mode[0] ? p->fan_mode : "-", p->fan,
	       p->curve_len, p->pl1_w, p->pl2_w, p->pl4_w, p->brightness,
	       p->governor, p->epp, p->max_freq, p->cores);
	if (p->has_kbd_color || p->has_kbd_brightness || p->charge_profile[0] ||
	    p->has_fn_lock || p->has_super_key || p->has_touchpad_toggle ||
	    p->has_usb_powershare || p->has_ac_auto_boot) {
		printf("      ek: kbd_color=%s%d,%d,%d kbd_brightness=%s%d "
		       "charge_profile=%s fn_lock=%s%d super_key=%s%d "
		       "touchpad_toggle=%s%d usb_powershare=%s%d ac_auto_boot=%s%d\n",
		       p->has_kbd_color ? "" : "-", p->kbd_r, p->kbd_g, p->kbd_b,
		       p->has_kbd_brightness ? "" : "-", p->kbd_brightness,
		       p->charge_profile[0] ? p->charge_profile : "-",
		       p->has_fn_lock ? "" : "-", p->fn_lock,
		       p->has_super_key ? "" : "-", p->super_key,
		       p->has_touchpad_toggle ? "" : "-", p->touchpad_toggle,
		       p->has_usb_powershare ? "" : "-", p->usb_powershare,
		       p->has_ac_auto_boot ? "" : "-", p->ac_auto_boot);
	}
}

static void json_escape_str(FILE *f, const char *s)
{
	fputc('"', f);
	if (s) {
		for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
			switch (*p) {
			case '"':  fputs("\\\"", f); break;
			case '\\': fputs("\\\\", f); break;
			case '\n': fputs("\n", f); break;
			case '\r': fputs("\\r", f); break;
			case '\t': fputs("\\t", f); break;
			default:
				if (*p < 0x20) fprintf(f, "\\u%04x", *p);
				else fputc(*p, f);
			}
		}
	}
	fputc('"', f);
}

static void write_state_json(const auto_config_t *cfg, const auto_profile_t *cur,
			     int ac, int game, const apply_result_t *res,
			     int parse_ok)
{
	if (mkdir(AUTO_RUN_DIR, 0755) != 0 && errno != EEXIST) return;
	char tmp[256];
	snprintf(tmp, sizeof(tmp), AUTO_STATE_PATH ".tmp.%ld", (long)getpid());
	FILE *f = fopen(tmp, "w");
	if (!f) return;
	const char *active = cfg->version >= 2 ? cfg->active
					       : (cfg->manual ? "manual" : "auto");
	fprintf(f, "{\"ts\":%ld,\"version\":%d,\"parse_ok\":%s,\"active\":",
	        (long)time(NULL), cfg->version, parse_ok ? "true" : "false");
	json_escape_str(f, active);
	fputs(",\"resolved\":", f);
	if (cur) json_escape_str(f, cur->id[0] ? cur->id : cur->name);
	else fputs("null", f);
	fputs(",\"resolved_name\":", f);
	if (cur) json_escape_str(f, cur->name[0] ? cur->name : "-");
	else fputs("null", f);
	fprintf(f, ",\"source\":\"%s\",\"game\":%s,\"errors\":[",
	        ac ? "ac" : "bat", game ? "true" : "false");
	if (res) {
		for (int i = 0; i < res->count; i++) {
			if (i) fputc(',', f);
			json_escape_str(f, res->errors[i]);
		}
	}
	fputs("]}\n", f);
	fclose(f);
	chmod(tmp, 0644);
	if (rename(tmp, AUTO_STATE_PATH) != 0) unlink(tmp);
}

static void auto_print_config(const auto_config_t *c)
{
	if (c->version >= 2) {
		printf("autoprofile: version=2 enabled=%d active=%s rules(ac=%s bat=%s "
		       "game=%s game_on_battery=%d) dwell=%d modes=%d\n",
		       c->enabled, c->active, c->rule_ac, c->rule_bat, c->rule_game,
		       c->game_on_battery, c->dwell_seconds, c->mode_count);
		for (int i = 0; i < c->mode_count && i < AUTO_MAX_MODES; i++) {
			char label[96];
			snprintf(label, sizeof(label), "[%d]", i);
			auto_print_profile(label, &c->modes[i]);
		}
	} else {
		printf("autoprofile: version=1 enabled=%d manual=%d\n", c->enabled, c->manual);
		auto_print_profile("last", &c->last);
		auto_print_profile("ac", &c->ac);
		auto_print_profile("bat", &c->bat);
		auto_print_profile("game", &c->game);
	}
	if (c->game_process[0]) printf("  game_process='%s'\n", c->game_process);
	printf("  webcam: enabled=%d device='%s' brightness=%s%d contrast=%s%d "
	       "saturation=%s%d gamma=%s%d sharpness=%s%d wb_auto=%s%d wb_temp=%s%d "
	       "exposure_auto=%s%d exposure_time=%s%d\n",
	       c->web_enabled, c->web_device,
	       c->web_has_brightness ? "" : "-", c->web_brightness,
	       c->web_has_contrast ? "" : "-", c->web_contrast,
	       c->web_has_saturation ? "" : "-", c->web_saturation,
	       c->web_has_gamma ? "" : "-", c->web_gamma,
	       c->web_has_sharpness ? "" : "-", c->web_sharpness,
	       c->web_has_wb_auto ? "" : "-", c->web_wb_auto,
	       c->web_has_wb_temp ? "" : "-", c->web_wb_temp,
	       c->web_has_exposure_auto ? "" : "-", c->web_exposure_auto,
	       c->web_has_exposure_time ? "" : "-", c->web_exposure_time);
}

static volatile sig_atomic_t auto_stop = 0;
static volatile sig_atomic_t auto_reload = 0;

static void auto_signal(int sig)
{
	if (sig == SIGHUP) auto_reload = 1;
	else auto_stop = 1;
}

static void metrics_log(void)
{
	const char *path = "/var/log/openmonster-metrics.csv";
	struct stat st;
	int fresh = stat(path, &st) != 0 || st.st_size == 0;
	FILE *f = fopen(path, "a");
	if (!f) return;
	if (fresh)
		fprintf(f, "timestamp,cpu_temp,gpu_temp,fan1_rpm,fan2_rpm,"
		           "fan1_duty,fan2_duty,battery_pct,ac_online,"
		           "kbd_brightness,kbd_max\n");
	time_t t = time(NULL);
	struct tm tmv;
	localtime_r(&t, &tmv);
	char ts[32];
	strftime(ts, sizeof(ts), "%Y-%m-%d %H:%M:%S", &tmv);
	char bcap[32] = "", kb[32] = "", km[32] = "";
	read_sys(BAT_PATH "/capacity", bcap, sizeof(bcap));
	int kbi = 0, kma = 0;
	if (led_read("max_brightness", km, sizeof(km)) == 0) kma = atoi(km);
	if (led_read("brightness", kb, sizeof(kb)) == 0) kbi = atoi(kb);
	fprintf(f, "%s,%.1f,%.1f,%.0f,%.0f,%u,%u,%d,%d,%d,%d\n",
	        ts, temp_sys("temp1_input"), temp_sys("temp2_input"),
	        fan_rpm_sys(1), fan_rpm_sys(2), pwm_sys(1), pwm_sys(2),
	        bcap[0] ? atoi(bcap) : -1, ac_online_c(), kbi, kma);
	fclose(f);
}

static const char *auto_profile_label(const auto_config_t *cfg,
				      const auto_profile_t *cur)
{
	if (!cur) return "-";
	if (cfg->version >= 2) return cur->id[0] ? cur->id : "-";
	if (cur == &cfg->last) return "legacy:last";
	if (cur == &cfg->ac) return "legacy:ac";
	if (cur == &cfg->bat) return "legacy:bat";
	if (cur == &cfg->game) return "legacy:game";
	return "legacy:mode";
}

static int auto_apply_and_record(auto_config_t *cfg, auto_profile_t *cur,
				 int source, int game_on,
				 int *curve_inited, int *curve_last,
				 int *fan_touched, int do_webcam,
				 int do_kbd, const kbd_config_t *kcfg,
				 int require_profile)
{
	int lockfd = auto_lock_acquire();
	apply_result_t res;
	apply_result_init(&res);
	if (do_kbd && kcfg) apply_kbd_config(kcfg);
	if (do_webcam && apply_webcam(cfg) != 0)
		apply_result_add(&res, "webcam ayarlari uygulanamadi");
	if (!cur && require_profile) {
		apply_result_add(&res, "uygulanacak mod/profil yok");
	} else if (cur) {
		auto_apply_profile(cur, curve_inited, curve_last, fan_touched, &res);
	}
	write_state_json(cfg, cur, source, game_on, &res, 1);
	auto_lock_release(lockfd);
	return res.count ? 1 : 0;
}

static int cmd_autoprofile(int argc, char **argv)
{
	int interval = 3;
	int check = 0;
	int once = 0;
	int check_source = -1;
	int check_game = -1;
	const char *path = AUTO_CONFIG_PATH;

	for (int i = 1; i < argc; i++) {
		if (strcmp(argv[i], "--interval") == 0 && i + 1 < argc) {
			interval = atoi(argv[++i]);
		} else if (strcmp(argv[i], "--config") == 0 && i + 1 < argc) {
			path = argv[++i];
		} else if (strcmp(argv[i], "--check") == 0) {
			check = 1;
		} else if (strcmp(argv[i], "--once") == 0) {
			once = 1;
		} else if (strcmp(argv[i], "--source") == 0 && i + 1 < argc) {
			const char *v = argv[++i];
			if (strcmp(v, "ac") == 0) check_source = 1;
			else if (strcmp(v, "bat") == 0) check_source = 0;
			else { fprintf(stderr, "gecersiz --source: %s\n", v); return 2; }
		} else if (strcmp(argv[i], "--game") == 0 && i + 1 < argc) {
			int v;
			if (parse_int_range(argv[++i], 0, 1, &v) != 0) {
				fprintf(stderr, "--game 0 veya 1 olmali\n");
				return 2;
			}
			check_game = v;
		} else if (strcmp(argv[i], "--help") == 0 || strcmp(argv[i], "-h") == 0) {
			printf("kullanim: monsterctl autoprofile [--interval <sn>] "
			       "[--config <dosya>] [--check [--source ac|bat] "
			       "[--game 0|1]] [--once]\n");
			return 0;
		} else {
			fprintf(stderr, "bilinmeyen autoprofile secenegi: %s\n", argv[i]);
			return 2;
		}
	}
	if (interval < 1) interval = 1;

	auto_config_t cfg;
	int loaded = parse_auto_config(path, &cfg) == 0;
	kbd_config_t kcfg;
	parse_kbd_config(KBD_CONFIG_PATH, &kcfg);
	if (check) {
		if (!loaded) {
			fprintf(stderr, "autoprofile: ayar dosyasi okunamadi: %s\n", path);
			return 1;
		}
		int ac = check_source >= 0 ? check_source : (ac_online_c() == 1);
		int gm = check_game >= 0 ? check_game : game_running(cfg.game_process);
		auto_profile_t *cur = auto_pick_profile(&cfg, ac, cfg.manual, gm);
		auto_print_config(&cfg);
		if (kcfg.has_brightness || kcfg.has_color)
			printf("  klavye: parlaklik=%s%d R=%d G=%d B=%d (dosya=%s)\n",
			       kcfg.has_brightness ? "" : "-", kcfg.brightness,
			       kcfg.r, kcfg.g, kcfg.b, KBD_CONFIG_PATH);
		printf("VERSION=%d\n", cfg.version);
		if (cfg.version >= 2)
			printf("ACTIVE=%s\n", cfg.active[0] ? cfg.active : "auto");
		else
			printf("ACTIVE=legacy-%s\n", cfg.manual ? "manual" : "auto");
		printf("RESOLVED=%s\n", auto_profile_label(&cfg, cur));
		printf("RESOLVED_NAME=%s\n", cur ? (cur->name[0] ? cur->name : "-") : "-");
		printf("SOURCE=%s\n", ac ? "ac" : "bat");
		printf("GAME=%d\n", gm);
		return cur ? 0 : 1;
	}

	struct stat st, kst;
	time_t cfg_mtime = 0, kbd_mtime = 0;
	off_t cfg_size = 0, kbd_size = 0;
	int have_stat = stat(path, &st) == 0;
	if (have_stat) {
		cfg_mtime = st.st_mtime;
		cfg_size = st.st_size;
	}
	if (stat(KBD_CONFIG_PATH, &kst) == 0) {
		kbd_mtime = kst.st_mtime;
		kbd_size = kst.st_size;
	}

	int source_raw = ac_online_c();
	int source = source_raw == 1 ? 1 : 0;
	int game_on = game_running(cfg.game_process);
	int game_candidate = game_on;
	time_t game_candidate_since = time(NULL);
	int curve_inited = 0, curve_last = -1, fan_touched = 0;
	auto_profile_t *current = auto_pick_profile(&cfg, source, cfg.manual, game_on);

	if (once) {
		if (!loaded) {
			fprintf(stderr, "autoprofile: ayar dosyasi okunamadi: %s\n", path);
			return 1;
		}
		int rc = auto_apply_and_record(&cfg, current, source, game_on,
					       &curve_inited, &curve_last,
					       &fan_touched, 1, 1, &kcfg, 1);
		if (!current)
			fprintf(stderr, "autoprofile: uygulanacak profil yok (%s)\n", path);
		return rc;
	}

	int preview_on = 0;
	time_t preview_until = 0;
	time_t preview_mtime = 0;
	off_t preview_size = 0;
	struct stat pst;
	if (preview_status(&preview_until) &&
	    parse_auto_config(AUTO_PREVIEW_PATH, &cfg) == 0) {
		preview_on = 1;
		loaded = 1;
		if (stat(AUTO_PREVIEW_PATH, &pst) == 0) {
			preview_mtime = pst.st_mtime;
			preview_size = pst.st_size;
		}
		source_raw = ac_online_c();
		source = source_raw == 1 ? 1 : 0;
		game_on = game_running(cfg.game_process);
		game_candidate = game_on;
		game_candidate_since = time(NULL);
		current = auto_pick_profile(&cfg, source, cfg.manual, game_on);
		printf("autoprofile: mod onizlemesi aktif (bitis=%ld)\n",
		       (long)preview_until);
		fflush(stdout);
	}

	struct sigaction sa = { 0 };
	sa.sa_handler = auto_signal;
	sigaction(SIGINT, &sa, NULL);
	sigaction(SIGTERM, &sa, NULL);
	sigaction(SIGHUP, &sa, NULL);

	printf("autoprofile: servis aktif (interval=%ds, kaynak=%s, dosya=%s)\n",
	       interval, source == 1 ? "AC" : "pil", path);
	fflush(stdout);
	apply_kbd_config(&kcfg);
	if (loaded) {
		auto_apply_and_record(&cfg, current, source, game_on,
				      &curve_inited, &curve_last, &fan_touched,
				      1, 0, NULL, 0);
	} else {
		int lockfd = auto_lock_acquire();
		apply_result_t res;
		apply_result_init(&res);
		apply_result_add(&res, "ayar dosyasi okunamadi");
		write_state_json(&cfg, NULL, source, game_on, &res, 0);
		auto_lock_release(lockfd);
	}

	unsigned int ac_tick = 0, curve_tick = 0;
	time_t metrics_last = 0;
	int kbd_idle_off = 0;
	time_t last_activity = time(NULL);
	while (!auto_stop) {
		sleep(1);
		if (auto_stop) break;

		time_t nowt = time(NULL);
		if (nowt - metrics_last >= 30) {
			metrics_last = nowt;
			metrics_log();
		}
		int activity = input_activity_drain(nowt);
		if (activity) last_activity = nowt;
		if (cfg.kbd_idle_timeout > 0 && input_fds_n > 0) {
			if (!kbd_idle_off &&
			    nowt - last_activity >= cfg.kbd_idle_timeout) {
				int bri = 0, mx = 0;
				if (kbd_write_brightness_pct(0, &bri, &mx) == 0) {
					kbd_idle_off = 1;
					printf("autoprofile: klavye isigi boslukta kapatildi\n");
					fflush(stdout);
				}
			} else if (kbd_idle_off && activity) {
				restore_kbd_after_idle(current, &kcfg);
				kbd_idle_off = 0;
				printf("autoprofile: klavye isigi etkinlikle geri acildi\n");
				fflush(stdout);
			}
		} else if (kbd_idle_off && cfg.kbd_idle_timeout == 0) {
			restore_kbd_after_idle(current, &kcfg);
			kbd_idle_off = 0;
		}

		// klavye ayar dosyasi degisti mi? (GUI dogrudan yazar)
		if (stat(KBD_CONFIG_PATH, &kst) == 0) {
			if (kst.st_mtime != kbd_mtime || kst.st_size != kbd_size) {
				kbd_mtime = kst.st_mtime;
				kbd_size = kst.st_size;
				parse_kbd_config(KBD_CONFIG_PATH, &kcfg);
				apply_kbd_config(&kcfg);
				kbd_idle_off = 0;
				last_activity = nowt;
			}
		} else if (kbd_mtime || kbd_size) {
			kbd_mtime = 0;
			kbd_size = 0;
		}

		// mod onizlemesi (60 sn TTL) basladi/bitti/yenilendi mi?
		time_t pv_until = 0;
		int pv_now = preview_status(&pv_until);
		int pv_switch = 0;
		if (pv_now && !preview_on) {
			auto_config_t pv_cfg;
			if (parse_auto_config(AUTO_PREVIEW_PATH, &pv_cfg) == 0) {
				cfg = pv_cfg;
				preview_on = 1;
				preview_until = pv_until;
				if (stat(AUTO_PREVIEW_PATH, &pst) == 0) {
					preview_mtime = pst.st_mtime;
					preview_size = pst.st_size;
				}
				pv_switch = 1;
				printf("autoprofile: mod onizlemesi basladi (bitis=%ld)\n",
				       (long)preview_until);
				fflush(stdout);
			} else {
				unlink(AUTO_PREVIEW_PATH);
				unlink(AUTO_PREVIEW_UNTIL);
			}
		} else if (!pv_now && preview_on) {
			preview_on = 0;
			pv_switch = 1;
			printf("autoprofile: mod onizlemesi bitti; kayitli ayarlara donuluyor\n");
			fflush(stdout);
		} else if (pv_now && preview_on) {
			struct stat ps;
			if (stat(AUTO_PREVIEW_PATH, &ps) == 0 &&
			    (ps.st_mtime != preview_mtime || ps.st_size != preview_size)) {
				auto_config_t pv_cfg;
				if (parse_auto_config(AUTO_PREVIEW_PATH, &pv_cfg) == 0) {
					cfg = pv_cfg;
					preview_until = pv_until;
					preview_mtime = ps.st_mtime;
					preview_size = ps.st_size;
					pv_switch = 1;
					printf("autoprofile: mod onizlemesi guncellendi\n");
					fflush(stdout);
				} else {
					unlink(AUTO_PREVIEW_PATH);
					unlink(AUTO_PREVIEW_UNTIL);
					preview_on = 0;
					pv_switch = 1;
				}
			}
		}
		if (pv_switch) {
			if (!preview_on) {
				have_stat = stat(path, &st) == 0;
				if (have_stat) {
					cfg_mtime = st.st_mtime;
					cfg_size = st.st_size;
				} else {
					cfg_mtime = 0;
					cfg_size = 0;
				}
				auto_config_t next;
				if (parse_auto_config(path, &next) == 0) {
					cfg = next;
					loaded = 1;
				} else {
					auto_config_defaults(&cfg);
					loaded = 0;
				}
			}
			source_raw = ac_online_c();
			source = source_raw == 1 ? 1 : 0;
			game_on = game_running(cfg.game_process);
			game_candidate = game_on;
			game_candidate_since = time(NULL);
			current = auto_pick_profile(&cfg, source, cfg.manual, game_on);
			curve_inited = 0;
			curve_last = -1;
			if (!current && fan_touched) {
				fan_restore_backup();
				fan_touched = 0;
			}
			auto_apply_and_record(&cfg, current, source, game_on,
					      &curve_inited, &curve_last,
					      &fan_touched, 1, 0, NULL, !current);
		}

		// ayar dosyasi degisti mi? (GUI root yardimcisi atomik yazar)
		have_stat = stat(path, &st) == 0;
		int changed = auto_reload;
		if (!preview_on && have_stat &&
		    (st.st_mtime != cfg_mtime || st.st_size != cfg_size))
			changed = 1;
		auto_reload = 0;
		if (changed) {
			auto_config_t next;
			int ok = parse_auto_config(path, &next) == 0;
			if (have_stat) {
				cfg_mtime = st.st_mtime;
				cfg_size = st.st_size;
			} else {
				cfg_mtime = 0;
				cfg_size = 0;
			}
			if (ok) {
				cfg = next;
				printf("autoprofile: ayarlar yeniden yuklendi "
				       "(version=%d%s)\n", cfg.version,
				       cfg.version >= 2 ? "" : " v1");
				fflush(stdout);
				game_on = game_running(cfg.game_process);
				game_candidate = game_on;
				game_candidate_since = time(NULL);
				current = auto_pick_profile(&cfg, source, cfg.manual, game_on);
				curve_inited = 0;
				curve_last = -1;
				if (!current && fan_touched) {
					fan_restore_backup();
					fan_touched = 0;
				}
				auto_apply_and_record(&cfg, current, source, game_on,
						      &curve_inited, &curve_last,
						      &fan_touched, 1, 0, NULL,
						      !current);
			} else {
				auto_config_defaults(&cfg);
				current = NULL;
				if (fan_touched) {
					fan_restore_backup();
					fan_touched = 0;
				}
				printf("autoprofile: ayar dosyasi yok/gecersiz; "
				       "profil uygulanmiyor\n");
				fflush(stdout);
				int lockfd = auto_lock_acquire();
				apply_result_t res;
				apply_result_init(&res);
				apply_result_add(&res, "ayar dosyasi okunamadi");
				write_state_json(&cfg, NULL, source, game_on, &res, 0);
				auto_lock_release(lockfd);
			}
		}

		ac_tick++;
		if (ac_tick % 2 == 0) {
			int now = ac_online_c();
			int now_game = game_running(cfg.game_process);
			int ac_changed = (now >= 0 && now != source_raw);
			time_t nowt = time(NULL);
			if (now_game != game_candidate) {
				game_candidate = now_game;
				game_candidate_since = nowt;
			}
			int game_changed = 0;
			int dwell = cfg.version >= 2 ? cfg.dwell_seconds : 0;
			if (game_candidate != game_on &&
			    (dwell <= 0 || nowt - game_candidate_since >= dwell)) {
				game_on = game_candidate;
				game_changed = 1;
			}
			if (ac_changed || game_changed) {
				if (ac_changed) {
					source_raw = now;
					source = now == 1 ? 1 : 0;
				}
				printf("autoprofile: kaynak %s%s%s -> profil seciliyor\n",
				       source == 1 ? "AC" : "pil",
				       game_changed ? (game_on ? " +oyun" : " (oyun bitti)") : "",
				       "");
				fflush(stdout);
				auto_profile_t *prev = current;
				current = auto_pick_profile(&cfg, source, cfg.manual, game_on);
				int need_apply = (current != prev) || cfg.version < 2 ||
					(cfg.version >= 2 && strcmp(cfg.active, "auto") == 0);
				int lockfd = auto_lock_acquire();
				apply_result_t res;
				apply_result_init(&res);
				if (need_apply) {
					curve_inited = 0;
					curve_last = -1;
					if (current) {
						auto_apply_profile(current, &curve_inited,
								   &curve_last, &fan_touched,
								   &res);
					} else if (fan_touched) {
						fan_restore_backup();
						fan_touched = 0;
					}
				}
				write_state_json(&cfg, current, source, game_on, &res, 1);
				auto_lock_release(lockfd);
			}
		}

		curve_tick++;
		if (current && strcmp(current->fan_mode, "curve") == 0 &&
		    current->curve_len > 0 && curve_tick >= (unsigned int)interval) {
			curve_tick = 0;
			int lockfd = auto_lock_acquire();
			if (auto_curve_tick(current, &curve_inited, &curve_last) == 0)
				fan_touched = 1;
			auto_lock_release(lockfd);
		}
	}

	if (kbd_idle_off) restore_kbd_after_idle(current, &kcfg);
	if (fan_touched) {
		printf("autoprofile: cikiliyor; EC fan tablolari geri yukleniyor...\n");
		fflush(stdout);
		int lockfd = auto_lock_acquire();
		fan_restore_backup();
		auto_lock_release(lockfd);
	}
	return 0;
}

// ---- GUI'nin root yardimci uzerinden ayar yazmasi ----
static int b64_value(char c)
{
	if (c >= 'A' && c <= 'Z') return c - 'A';
	if (c >= 'a' && c <= 'z') return c - 'a' + 26;
	if (c >= '0' && c <= '9') return c - '0' + 52;
	if (c == '+') return 62;
	if (c == '/') return 63;
	return -1;
}

static unsigned char *b64_decode(const char *s, size_t *out_len)
{
	size_t cap = strlen(s) * 3 / 4 + 8;
	unsigned char *out = malloc(cap ? cap : 1);
	if (!out) return NULL;
	size_t o = 0;
	int quad[4], q = 0;
	for (; *s; s++) {
		unsigned char c = (unsigned char)*s;
		if (isspace(c)) continue;
		if (c == '=') break;
		int v = b64_value((char)c);
		if (v < 0) { free(out); return NULL; }
		quad[q++] = v;
		if (q == 4) {
			out[o++] = (unsigned char)((quad[0] << 2) | (quad[1] >> 4));
			out[o++] = (unsigned char)(((quad[1] & 15) << 4) | (quad[2] >> 2));
			out[o++] = (unsigned char)(((quad[2] & 3) << 6) | quad[3]);
			q = 0;
		}
	}
	if (q == 2) {
		out[o++] = (unsigned char)((quad[0] << 2) | (quad[1] >> 4));
	} else if (q == 3) {
		out[o++] = (unsigned char)((quad[0] << 2) | (quad[1] >> 4));
		out[o++] = (unsigned char)(((quad[1] & 15) << 4) | (quad[2] >> 2));
	} else if (q == 1) {
		free(out);
		return NULL;
	}
	*out_len = o;
	return out;
}

static unsigned char *read_all_file(const char *path, size_t *out_len, size_t max)
{
	FILE *f = fopen(path, "rb");
	if (!f) return NULL;
	if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return NULL; }
	long n = ftell(f);
	if (n < 0 || (size_t)n > max || fseek(f, 0, SEEK_SET) != 0) {
		fclose(f);
		return NULL;
	}
	unsigned char *buf = malloc((size_t)n + 1);
	if (!buf) { fclose(f); return NULL; }
	size_t got = fread(buf, 1, (size_t)n, f);
	fclose(f);
	buf[got] = '\0';
	*out_len = got;
	return buf;
}

static int write_config_file(const char *path, const unsigned char *data, size_t len)
{
	if (len == 0 || len > 262144) return -1;
	if (mkdir(AUTO_CONFIG_DIR, 0755) != 0 && errno != EEXIST) {
		perror("autoprofile: " AUTO_CONFIG_DIR);
		return -1;
	}
	char tmp[256];
	snprintf(tmp, sizeof(tmp), "%s.tmp.%ld", path, (long)getpid());
	FILE *f = fopen(tmp, "wb");
	if (!f) {
		perror("autoprofile: gecici dosya");
		return -1;
	}
	if (fwrite(data, 1, len, f) != len || fflush(f) != 0) {
		fclose(f);
		unlink(tmp);
		return -1;
	}
	fclose(f);
	chmod(tmp, 0644);
	if (rename(tmp, path) != 0) {
		perror("autoprofile: rename");
		unlink(tmp);
		return -1;
	}
	chmod(path, 0644);
	return 0;
}

static int write_auto_config(const unsigned char *data, size_t len)
{
	return write_config_file(AUTO_CONFIG_PATH, data, len);
}

static int cmd_sysconfig(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "kullanim: monsterctl sysconfig <base64|dosya>\n");
		return 2;
	}
	unsigned char *data = NULL;
	size_t len = 0;
	if (argv[1][0] == '/') {
		data = read_all_file(argv[1], &len, 262144);
	} else {
		data = b64_decode(argv[1], &len);
	}
	if (!data) {
		fprintf(stderr, "autoprofile: ayar verisi cozulemedi.\n");
		return 2;
	}
	int rc = write_auto_config(data, len);
	free(data);
	if (rc != 0) return 1;
	printf("Acilis ayarlari guncellendi: %s\n", AUTO_CONFIG_PATH);
	return 0;
}

static int hardware_conf_line_valid(const char *line)
{
	if (!line[0] || line[0] == '#') return 1;
	const char *eq = strchr(line, '=');
	if (!eq) return 0;
	char key[64];
	size_t klen = (size_t)(eq - line);
	if (klen == 0 || klen >= sizeof(key)) return 0;
	memcpy(key, line, klen);
	key[klen] = '\0';
	static const char *keys[] = {
		"backend", "safe_mode", "manual_override", "kmod_uniwill",
		"kmod_tuxedo_keyboard", "kmod_tuxedo_io", "cap_fan_curve", "cap_fan_manual",
		"cap_fan_auto", "cap_charge_limit", "cap_charge_profile",
		"cap_rgb", "cap_mode_key", "cap_extras"
	};
	int ok_key = 0;
	for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++)
		if (strcmp(key, keys[i]) == 0) ok_key = 1;
	if (!ok_key) return 0;
	const char *v = eq + 1;
	for (const char *p = v; *p; p++) {
		if (isalnum((unsigned char)*p) || *p == '_' || *p == ',' || *p == '-')
			continue;
		return 0;
	}
	return 1;
}

static int run_prog_wait(char *const argv[])
{
	pid_t pid = fork();
	if (pid < 0) return -1;
	if (pid == 0) {
		int dn = open("/dev/null", O_WRONLY);
		if (dn >= 0) {
			dup2(dn, STDOUT_FILENO);
			dup2(dn, STDERR_FILENO);
			if (dn > 2) close(dn);
		}
		execvp(argv[0], argv);
		_exit(127);
	}
	int st = 0;
	while (waitpid(pid, &st, 0) < 0 && errno == EINTR) { }
	return (WIFEXITED(st) && WEXITSTATUS(st) == 0) ? 0 : -1;
}

static int hardware_pkg_install(const char *pkg)
{
	if (strcmp(pkg, "v4l-utils") != 0 && strcmp(pkg, "acpi_call") != 0) {
		fprintf(stderr, "izin verilmeyen paket: %s\n", pkg);
		return 2;
	}
	int rc = -1;
	if (access("/usr/bin/pacman", X_OK) == 0) {
		const char *p = strcmp(pkg, "acpi_call") == 0 ? "acpi_call" : "v4l-utils";
		char *av[] = { "pacman", "-S", "--noconfirm", "--needed", (char *)p, NULL };
		rc = run_prog_wait(av);
	} else if (access("/usr/bin/apt-get", X_OK) == 0) {
		const char *p = strcmp(pkg, "acpi_call") == 0 ? "acpi-call-dkms" : "v4l-utils";
		char *av[] = { "apt-get", "install", "-y", (char *)p, NULL };
		rc = run_prog_wait(av);
	} else if (access("/usr/bin/dnf", X_OK) == 0) {
		const char *p = strcmp(pkg, "acpi_call") == 0 ? "akmod-acpi_call" : "v4l-utils";
		char *av[] = { "dnf", "install", "-y", (char *)p, NULL };
		rc = run_prog_wait(av);
	} else if (access("/usr/bin/zypper", X_OK) == 0) {
		const char *p = strcmp(pkg, "acpi_call") == 0 ? "acpi_call" : "v4l-utils";
		char *av[] = { "zypper", "--non-interactive", "install", (char *)p, NULL };
		rc = run_prog_wait(av);
	} else {
		fprintf(stderr, "Desteklenen paket yoneticisi bulunamadi (pacman/apt/dnf/zypper).\n");
		return 1;
	}
	if (rc != 0) {
		fprintf(stderr, "Paket kurulamadi: %s (depo/paket adini kontrol edin)\n", pkg);
		return 1;
	}
	if (strcmp(pkg, "acpi_call") == 0) {
		char *mv[] = { "modprobe", "acpi_call", NULL };
		(void)run_prog_wait(mv);
	}
	printf("Paket kuruldu: %s\n", pkg);
	return 0;
}

static int cmd_hardware(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "kullanim: monsterctl hardware apply <b64|dosya> | modprobe <modul> | status\n");
		return 2;
	}
	if (strcmp(argv[1], "status") == 0) {
		hw_caps_t c;
		load_hardware_caps(&c);
		printf("backend=%s present=%d legacy=%d safe_mode=%d manual_override=%d\n",
		       c.backend, c.present, c.legacy, c.safe_mode, c.manual_override);
		printf("fan_curve=%d fan_manual=%d fan_auto=%d charge_limit=%d "
		       "charge_profile=%d rgb=%d mode_key=%d extras=0x%x "
		       "kmod_uniwill=%d kmod_tuxedo_keyboard=%d kmod_tuxedo_io=%d\n",
		       c.fan_curve, c.fan_manual, c.fan_auto, c.charge_limit,
		       c.charge_profile, c.rgb, c.mode_key, c.extras_mask,
		       c.kmod_uniwill, c.kmod_tuxkb, c.kmod_tuxedo_io);
		return 0;
	}
	if (strcmp(argv[1], "apply") == 0) {
		if (argc < 3) {
			fprintf(stderr, "kullanim: monsterctl hardware apply <b64|dosya>\n");
			return 2;
		}
		unsigned char *data = NULL;
		size_t len = 0;
		if (argv[2][0] == '/') data = read_all_file(argv[2], &len, 8192);
		else data = b64_decode(argv[2], &len);
		if (!data || len == 0 || len > 4096) {
			free(data);
			fprintf(stderr, "hardware.conf verisi gecersiz.\n");
			return 2;
		}
		data[len] = '\0';
		char *copy = strdup((char *)data);
		free(data);
		if (!copy) return 1;
		int valid = 1;
		for (char *line = strtok(copy, "\n"); line; line = strtok(NULL, "\n")) {
			trim(line);
			if (!hardware_conf_line_valid(line)) { valid = 0; break; }
		}
		free(copy);
		if (!valid) {
			fprintf(stderr, "hardware.conf satiri gecersiz.\n");
			return 2;
		}
		data = NULL;
		if (argv[2][0] == '/') data = read_all_file(argv[2], &len, 8192);
		else data = b64_decode(argv[2], &len);
		if (!data) return 2;
		(void)mkdir(AUTO_CONFIG_DIR, 0755);
		const char *conf_path = hardware_conf_path();
		char tmp[512];
		snprintf(tmp, sizeof(tmp), "%s.tmp.%ld", conf_path, (long)getpid());
		FILE *f = fopen(tmp, "w");
		if (!f) { free(data); perror("hardware.conf"); return 1; }
		fwrite(data, 1, len, f);
		fputc('\n', f);
		fclose(f);
		free(data);
		chmod(tmp, 0644);
		if (rename(tmp, conf_path) != 0) { unlink(tmp); return 1; }
		hw_caps_t c;
		load_hardware_caps(&c);
		if (c.kmod_uniwill) {
			pid_t pid = fork();
			if (pid == 0) { execlp("modprobe", "modprobe", "uniwill-laptop", (char *)NULL); _exit(127); }
			if (pid > 0) { int st = 0; while (waitpid(pid, &st, 0) < 0 && errno == EINTR) {} }
		}
		if (c.kmod_tuxkb) {
			pid_t pid = fork();
			if (pid == 0) { execlp("modprobe", "modprobe", "tuxedo_keyboard", (char *)NULL); _exit(127); }
			if (pid > 0) { int st = 0; while (waitpid(pid, &st, 0) < 0 && errno == EINTR) {} }
		}
		if (c.kmod_tuxedo_io) {
			pid_t pid = fork();
			if (pid == 0) { execlp("modprobe", "modprobe", "tuxedo_io", (char *)NULL); _exit(127); }
			if (pid > 0) { int st = 0; while (waitpid(pid, &st, 0) < 0 && errno == EINTR) {} }
		}
		printf("Donanim profili kaydedildi: %s (backend=%s, safe_mode=%d)\n",
		       conf_path, c.backend, c.safe_mode);
		return 0;
	}
	if (strcmp(argv[1], "pkg-install") == 0) {
		if (argc < 3) {
			fprintf(stderr, "kullanim: monsterctl hardware pkg-install <v4l-utils|acpi_call>\n");
			return 2;
		}
		return hardware_pkg_install(argv[2]);
	}
	if (strcmp(argv[1], "modprobe") == 0) {
		if (argc < 3) {
			fprintf(stderr, "kullanim: monsterctl hardware modprobe <modul>\n");
			return 2;
		}
		const char *mod = argv[2];
		if (strcmp(mod, "acpi_call") != 0 && strcmp(mod, "uniwill-laptop") != 0 &&
		    strcmp(mod, "tuxedo_keyboard") != 0 && strcmp(mod, "tuxedo_io") != 0 &&
		    strcmp(mod, "clevo_wmi") != 0 && strcmp(mod, "uniwill_wmi") != 0 &&
		    strcmp(mod, "ite_8291") != 0) {
			fprintf(stderr, "izin verilmeyen modul: %s\n", mod);
			return 2;
		}
		pid_t pid = fork();
		if (pid < 0) return 1;
		if (pid == 0) {
			execlp("modprobe", "modprobe", mod, (char *)NULL);
			_exit(127);
		}
		int st = 0;
		while (waitpid(pid, &st, 0) < 0 && errno == EINTR) { }
		if (WIFEXITED(st) && WEXITSTATUS(st) == 0) {
			printf("Modul yuklendi: %s\n", mod);
			return 0;
		}
		fprintf(stderr, "Modul yuklenemedi: %s\n", mod);
		return 1;
	}
	fprintf(stderr, "bilinmeyen hardware alt komutu: %s\n", argv[1]);
	return 2;
}

static int webcam_usb_find(char *out, size_t len)
{
	char target[512];
	DIR *d = opendir("/sys/class/video4linux");
	if (d) {
		struct dirent *de;
		while ((de = readdir(d))) {
			if (strncmp(de->d_name, "video", 5) != 0) continue;
			char linkp[512], resolved[512];
			snprintf(linkp, sizeof(linkp),
				 "/sys/class/video4linux/%s/device", de->d_name);
			if (!realpath(linkp, resolved)) continue;
			auto_copy_str(target, sizeof(target), resolved);
			char probe[600];
			for (int i = 0; i < 12; i++) {
				char vprobe[600];
				snprintf(probe, sizeof(probe), "%s/authorized", target);
				snprintf(vprobe, sizeof(vprobe), "%s/idVendor", target);
				if (access(probe, F_OK) == 0 && access(vprobe, F_OK) == 0) {
					auto_copy_str(out, len, target);
					closedir(d);
					return 0;
				}
				char *slash = strrchr(target, '/');
				if (!slash || slash == target) break;
				*slash = '\0';
			}
		}
		closedir(d);
	}
	FILE *f = fopen(WEBCAM_USB_STORE, "r");
	if (f) {
		char stored[512] = "";
		if (fgets(stored, sizeof(stored), f)) {
			trim(stored);
			char probe[600];
			snprintf(probe, sizeof(probe), "%s/authorized", stored);
			if (access(probe, F_OK) == 0) {
				auto_copy_str(out, len, stored);
				fclose(f);
				return 0;
			}
		}
		fclose(f);
	}
	return -1;
}

static int cmd_webcam(int argc, char **argv)
{
	const char *sub = argc >= 2 ? argv[1] : "status";
	if (strcmp(sub, "status") == 0) {
		char usb[512], val[32] = "";
		if (webcam_usb_find(usb, sizeof(usb)) != 0) {
			printf("webcam=bulunamadi\n");
			return 1;
		}
		char p[600];
		snprintf(p, sizeof(p), "%s/authorized", usb);
		if (read_sys(p, val, sizeof(val)) != 0) return 1;
		printf("webcam=%s authorized=%s usb=%s\n",
		       strcmp(val, "1") == 0 ? "acik" : "kapali", val, usb);
		return 0;
	}
	if (strcmp(sub, "power") == 0 && argc >= 3 &&
	    (strcmp(argv[2], "on") == 0 || strcmp(argv[2], "off") == 0)) {
		int on = strcmp(argv[2], "on") == 0;
		char usb[512];
		if (webcam_usb_find(usb, sizeof(usb)) != 0) {
			fprintf(stderr, "webcam USB aygiti bulunamadi\n");
			return 1;
		}
		char p[600];
		snprintf(p, sizeof(p), "%s/authorized", usb);
		if (write_sys(p, on ? "1" : "0") != 0) {
			fprintf(stderr, "webcam guc durumu yazilamadi (root?)\n");
			return 1;
		}
		char val[32] = "";
		(void)read_sys(p, val, sizeof(val));
		if (strcmp(val, on ? "1" : "0") != 0) {
			fprintf(stderr, "webcam guc durumu teyit edilemedi (%s)\n", val);
			return 1;
		}
		(void)mkdir(AUTO_RUN_DIR, 0755);
		if (!on) {
			FILE *f = fopen(WEBCAM_USB_STORE, "w");
			if (f) {
				fprintf(f, "%s\n", usb);
				fclose(f);
				chmod(WEBCAM_USB_STORE, 0644);
			}
		}
		printf("Kamera %s (%s)\n", on ? "acildi" : "kapatildi", usb);
		return 0;
	}
	fprintf(stderr, "kullanim: monsterctl webcam status | power on|off\n");
	return 2;
}

static int cmd_preview(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "kullanim: monsterctl preview <base64|dosya> [sn] | clear\n");
		return 2;
	}
	if (strcmp(argv[1], "clear") == 0) {
		unlink(AUTO_PREVIEW_PATH);
		unlink(AUTO_PREVIEW_UNTIL);
		printf("Mod onizlemesi temizlendi.\n");
		return 0;
	}
	int secs = 60;
	if (argc >= 3 && parse_int_range(argv[2], 5, 600, &secs) != 0) {
		fprintf(stderr, "onizleme suresi 5-600 saniye olmali\n");
		return 2;
	}
	unsigned char *data = NULL;
	size_t len = 0;
	if (argv[1][0] == '/')
		data = read_all_file(argv[1], &len, 262144);
	else
		data = b64_decode(argv[1], &len);
	if (!data) {
		fprintf(stderr, "onizleme ayar verisi cozulemedi.\n");
		return 2;
	}
	int rc = write_config_file(AUTO_PREVIEW_PATH, data, len);
	free(data);
	if (rc != 0) return 1;
	(void)mkdir(AUTO_RUN_DIR, 0755);
	char tmp[256];
	snprintf(tmp, sizeof(tmp), "%s.tmp.%ld", AUTO_PREVIEW_UNTIL, (long)getpid());
	FILE *f = fopen(tmp, "w");
	if (!f) {
		unlink(AUTO_PREVIEW_PATH);
		fprintf(stderr, "onizleme suresi yazilamadi.\n");
		return 1;
	}
	fprintf(f, "%lld\n", (long long)time(NULL) + secs);
	fclose(f);
	chmod(tmp, 0644);
	if (rename(tmp, AUTO_PREVIEW_UNTIL) != 0) {
		unlink(tmp);
		unlink(AUTO_PREVIEW_PATH);
		return 1;
	}
	printf("Mod onizlemesi %d saniye icin kaydedildi.\n", secs);
	return 0;
}

static long long mem_available_mb(void)
{
	FILE *f = fopen("/proc/meminfo", "r");
	if (!f) return -1;
	char key[64], unit[16];
	long long val, avail = -1, freeb = -1;
	while (fscanf(f, "%63s %lld %15s", key, &val, unit) == 3) {
		if (strcmp(key, "MemAvailable:") == 0) avail = val;
		else if (strcmp(key, "MemFree:") == 0) freeb = val;
	}
	fclose(f);
	if (avail < 0) avail = freeb;
	return avail < 0 ? -1 : avail / 1024;
}

static int cmd_cleanup(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "kullanim: monsterctl cleanup ram|journal [MB]|pkgcache|syscache\n");
		return 2;
	}
	if (strcmp(argv[1], "ram") == 0) {
		long long before = mem_available_mb();
		sync();
		FILE *f = fopen("/proc/sys/vm/drop_caches", "w");
		if (!f) { fprintf(stderr, "drop_caches yazilamadi (root gerekli)\n"); return 1; }
		fputs("3\n", f);
		fclose(f);
		usleep(300000);
		long long after = mem_available_mb();
		if (before >= 0 && after >= 0)
			printf("RAM onbellegi temizlendi: kullanilabilir %lld MB -> %lld MB (+%lld MB)\n",
			       before, after, after - before);
		else
			printf("RAM onbellegi temizlendi.\n");
		return 0;
	}
	if (strcmp(argv[1], "journal") == 0) {
		int mb = argc > 2 ? atoi(argv[2]) : 20;
		if (mb < 10) mb = 10;
		printf("Journal donduruluyor ve %d MB'a dusuruluyor...\n", mb);
		int rc1 = system("journalctl --rotate 2>&1");
		char cmd[160];
		snprintf(cmd, sizeof(cmd), "journalctl --vacuum-size=%dM 2>&1", mb);
		int rc2 = system(cmd);
		(void)rc1;
		return (rc2 == 0 || rc2 == -1) ? 0 : 1;
	}
	if (strcmp(argv[1], "pkgcache") == 0) {
		// -rk0: son surum dahil TUM onbellek paketlerini sil (yeniden indirilebilir)
		printf("Paket onbellegi tamamen temizleniyor (paccache -rk0)...\n");
		int rc = system("paccache -rk0 -v 2>&1");
		return (rc == 0 || rc == -1) ? 0 : 1;
	}
	if (strcmp(argv[1], "syscache") == 0) {
		// debtap / pkgfile / fwupd on bellekleri; hepsi gerektiginde yeniden olusur
		printf("Sistem on bellekleri temizleniyor (debtap, pkgfile, fwupd)...\n");
		int rc = system("find /var/cache/debtap /var/cache/pkgfile /var/cache/fwupd "
		                "-mindepth 1 -maxdepth 1 -exec rm -rf {} + 2>&1");
		return (rc == 0 || rc == -1) ? 0 : 1;
	}
	if (strcmp(argv[1], "orphans") == 0) {
		if (argc > 2 && strcmp(argv[2], "--remove") == 0) {
			printf("Yetim paketler kaldiriliyor (pacman -Rns)...\n");
			int rc = system("pkgs=$(pacman -Qdtq 2>/dev/null); "
			                "if [ -n \"$pkgs\" ]; then pacman -Rns --noconfirm $pkgs; "
			                "else echo 'Yetim paket yok.'; fi");
			return (rc == 0 || rc == -1) ? 0 : 1;
		}
		printf("Yetim paketler (kaldirmak icin: monsterctl cleanup orphans --remove):\n");
		int rc = system("pacman -Qdtq 2>/dev/null || true");
		return (rc == 0 || rc == -1) ? 0 : 1;
	}
	if (strcmp(argv[1], "flatpak") == 0) {
		printf("Kullanilmayan Flatpak calisma alanlari temizleniyor...\n");
		int rc = system("if command -v flatpak >/dev/null 2>&1; then "
		                "flatpak uninstall --unused -y 2>&1; "
		                "else echo 'Flatpak bulunamadi.'; fi");
		return (rc == 0 || rc == -1) ? 0 : 1;
	}
	if (strcmp(argv[1], "docker") == 0) {
		printf("Kullanilmayan Docker imaj/onbellekleri temizleniyor "
		       "(volume'lara dokunulmaz)...\n");
		int rc = system("if command -v docker >/dev/null 2>&1; then "
		                "docker system prune -af 2>&1; "
		                "else echo 'Docker bulunamadi.'; fi");
		return (rc == 0 || rc == -1) ? 0 : 1;
	}
	fprintf(stderr, "bilinmeyen cleanup alt komutu: %s\n", argv[1]);
	return 2;
}

// ---------- tani / TCC / kisayol / TUI ----------
static void probe_print_json(const hw_probe_t *p)
{
	const char *fan_support = "no";
	const char *fan_reason = NULL;
	if (p->uniwill_available) {
		if (p->hwmon_uniwill) fan_support = "yes";
		else { fan_support = "partial"; fan_reason = "uniwill hwmon bulunamadi"; }
	} else if (p->clevo_available) {
		fan_support = "yes";
		fan_reason = "Clevo /dev/tuxedo_io";
	} else if (!p->inou) {
		fan_reason = "INOU0000 bulunamadi (Uniwill EC degil)";
	} else if (!p->acpi_path) {
		fan_reason = "acpi_call modulu yuklu degil";
	} else if (p->ecrr_needs_root) {
		fan_reason = "ECRR testi icin root gerekli (sudo monsterctl probe --json)";
	} else {
		fan_reason = "ECRR okuma testi basarisiz";
	}
	const char *rgb_support = "no", *rgb_mode = "none", *rgb_reason = NULL;
	if (p->led_rgb_zones > 1) {
		rgb_support = "yes"; rgb_mode = "multi_zone";
	} else if (p->led_rgb_multi || p->led_uniwill_multi) {
		rgb_support = "yes"; rgb_mode = "single_zone";
	} else if (p->led_brightness_only) {
		rgb_support = "partial"; rgb_mode = "brightness_only";
		rgb_reason = "parlaklik var, renk kanali yok";
	} else {
		rgb_reason = "kbd_backlight LED cihazi bulunamadi";
	}
	fputs("{\"schema\":1,\"system\":{\"distro\":", stdout);
	json_escape_str(stdout, p->distro);
	fputs(",\"kernel\":", stdout); json_escape_str(stdout, p->kernel);
	fputs(",\"arch\":", stdout); json_escape_str(stdout, p->arch);
	fputs("},\"dmi\":{\"sys_vendor\":", stdout); json_escape_str(stdout, p->sys_vendor);
	fputs(",\"product_name\":", stdout); json_escape_str(stdout, p->product_name);
	fputs(",\"board_name\":", stdout); json_escape_str(stdout, p->board_name);
	fputs(",\"bios_version\":", stdout); json_escape_str(stdout, p->bios_version);
	fputs("},\"modules\":{", stdout);
	fprintf(stdout, "\"acpi_call\":%s,\"uniwill_laptop\":%s,\"uniwill_wmi\":%s,"
	        "\"tuxedo_keyboard\":%s,\"clevo_wmi\":%s,\"ite_8291\":%s,\"nvidia\":%s",
	        p->mod_acpi ? "true" : "false", p->mod_uniwill ? "true" : "false",
	        p->mod_uniwill_wmi ? "true" : "false", p->mod_tuxkb ? "true" : "false",
	        p->mod_clevo_wmi ? "true" : "false", p->mod_ite8291 ? "true" : "false",
	        p->mod_nvidia ? "true" : "false");
	fputs("},\"backends\":{", stdout);
	fprintf(stdout, "\"uniwill\":{\"available\":%s,\"inou\":%s,\"acpi_call_path\":%s,"
	        "\"ecrr_test\":\"%s\",\"support5\":%u,\"reason\":",
	        p->uniwill_available ? "true" : "false", p->inou ? "true" : "false",
	        p->acpi_path ? "true" : "false",
	        !p->inou ? "skipped" : (p->ecrr_needs_root ? "needs_root" :
	        (p->ecrr_ok ? "ok" : "failed")), p->support5);
	if (p->uniwill_available) fputs("null", stdout);
	else if (!p->inou) json_escape_str(stdout, "INOU0000 bulunamadi");
	else if (!p->acpi_path) json_escape_str(stdout, "acpi_call yok");
	else if (p->ecrr_needs_root) json_escape_str(stdout, "ECRR testi icin root gerekli");
	else json_escape_str(stdout, "ECRR okuma testi basarisiz");
	fprintf(stdout, "},\"clevo\":{\"driver_detected\":%s,\"available\":%s,"
	        "\"reason\":", p->mod_clevo_wmi ? "true" : "false",
	        p->clevo_available ? "true" : "false");
	if (p->clevo_available) fputs("null", stdout);
	else if (p->uniwill_available) json_escape_str(stdout, "Uniwill backend tercih edildi");
	else if (!p->dev_tuxedo_io) json_escape_str(stdout, "tuxedo_io aygiti yok (/dev/tuxedo_io)");
	else json_escape_str(stdout, "Clevo donanimi algilanmadi");
	fputs("},\"ecmg_tongfang\":{\"available\":false,\"reason\":", stdout);
	json_escape_str(stdout, "ECMG/Tongfang backend bu surumde desteklenmiyor");
	fputs("}},\"features\":{\"fan\":{\"support\":", stdout);
	json_escape_str(stdout, fan_support);
	fprintf(stdout, ",\"write_safe\":%s,\"hwmon\":%s,\"reason\":",
	        (p->uniwill_available || p->clevo_available) ? "true" : "false",
	        p->hwmon_uniwill ? "true" : "false");
	if (fan_reason) json_escape_str(stdout, fan_reason); else fputs("null", stdout);
	fputs("},\"charge_limit\":{\"support\":", stdout);
	json_escape_str(stdout, p->charge_limit_ok ? "yes" : "no");
	fprintf(stdout, ",\"write_safe\":%s,\"value\":%d,\"source\":\"%s\",\"reason\":",
	        p->charge_limit_ok ? "true" : "false", p->charge_limit_val,
	        p->charge_limit_sysfs ? "sysfs" : "ec");
	if (p->charge_limit_ok) fputs("null", stdout);
	else json_escape_str(stdout, p->uniwill_available ? "EC 0x07B9 okunamadi" : "standart sarj limiti yok");
	fputs("},\"charge_profile\":{\"support\":", stdout);
	json_escape_str(stdout, p->charge_profile ? "yes" : "no");
	fprintf(stdout, ",\"write_safe\":%s},\"keyboard_rgb\":{\"support\":",
	        p->charge_profile ? "true" : "false");
	json_escape_str(stdout, rgb_support);
	fputs(",\"mode\":", stdout); json_escape_str(stdout, rgb_mode);
	fprintf(stdout, ",\"zones\":%d,\"write_safe\":%s,\"reason\":",
	        p->led_rgb_zones,
	        (p->led_rgb_multi || p->led_uniwill_multi) ? "true" : "false");
	if (rgb_reason) json_escape_str(stdout, rgb_reason); else fputs("null", stdout);
	fputs("},\"mode_key\":{\"support\":", stdout);
	json_escape_str(stdout, p->mode_key ? "yes" : "no");
	fputs(",\"devices\":[", stdout);
	int first_dev = 1;
	if (p->input_unwill_hotkeys) {
		json_escape_str(stdout, "Uniwill WMI hotkeys");
		first_dev = 0;
	}
	if (p->input_tux_kbd) {
		if (!first_dev) fputc(',', stdout);
		json_escape_str(stdout, "TUXEDO Keyboard");
	}
	fputs("]},\"extras\":{", stdout);
	for (int i = 0; i < 5; i++) {
		if (i) fputc(',', stdout);
		json_escape_str(stdout, PROBE_EXTRA_NAMES[i]);
		fputc(':', stdout);
		fputs(p->extras[i] ? "true" : "false", stdout);
	}
	fprintf(stdout, "},\"rapl\":{\"support\":\"%s\"},\"cpu\":{\"governor\":%s,"
	        "\"epp\":%s,\"cores\":%s},\"display_brightness\":{\"support\":\"%s\"},"
	        "\"webcam_controls\":{\"support\":\"%s\"},\"webcam_power\":{\"support\":\"%s\"},"
	        "\"battery\":{\"support\":\"%s\"}},\"dependencies\":[",
	        p->rapl ? "yes" : "no",
	        p->cpu_governor ? "true" : "false", p->cpu_epp ? "true" : "false",
	        p->cpu_cores ? "true" : "false",
	        p->backlight ? "yes" : "no", p->v4l2 ? "yes" : "no",
	        p->webcam_power ? "yes" : "no", p->battery ? "yes" : "no");
	struct { const char *name; int present; const char *kind; const char *hint; } deps[] = {
		{ "acpi_call", p->acpi_path || p->mod_acpi, "module", "Fan/batarya EC erisimi icin gerekli" },
		{ "uniwill-laptop", p->mod_uniwill, "module", "Uniwill sensör/ekstra sysfs icin gerekli" },
		{ "tuxedo_keyboard", p->mod_tuxkb, "module", "Klavye RGB ve bazi modellerde mod tusu icin gerekli" },
		{ "tuxedo_io", p->mod_tuxedo_io, "module", "Clevo fan kontrolu icin gerekli" },
		{ "v4l2-ctl", p->v4l2, "binary", "Webcam goruntu ayarlari icin (v4l-utils)" },
		{ "nvidia", p->mod_nvidia, "module", "NVIDIA sicaklik/yuk izleme icin istege bagli" },
	};
	for (size_t i = 0; i < sizeof(deps) / sizeof(deps[0]); i++) {
		if (i) fputc(',', stdout);
		fputs("{\"name\":", stdout); json_escape_str(stdout, deps[i].name);
		fprintf(stdout, ",\"present\":%s,\"kind\":", deps[i].present ? "true" : "false");
		json_escape_str(stdout, deps[i].kind);
		fputs(",\"hint\":", stdout); json_escape_str(stdout, deps[i].hint);
		fputc('}', stdout);
	}
	fputs("],\"questions\":[", stdout);
	int q = 0;
	if (!p->inou) {
		fputs("{\"id\":\"backend\",\"type\":\"choice\",\"text\":"
		      "\"Bu sistemde Uniwill INOU0000 bulunamadi. Kasa/EC ailesi nedir?\","
		      "\"options\":[\"Bilmiyorum (guvenli mod)\",\"Uniwill/Tongfang (INOU)\","
		      "\"Tongfang ECMG\",\"Clevo\"],\"default\":0}", stdout);
		q++;
	}
	fputc(']', stdout);
	(void)q;
	fputs("}\n", stdout);
}

static int cmd_probe(int argc, char **argv)
{
	(void)argc; (void)argv;
	hw_probe_t p;
	probe_collect(&p);
	probe_print_json(&p);
	return 0;
}

static int cmd_doctor(int argc, char **argv)
{
	int json = (argc >= 2 && strcmp(argv[1], "--json") == 0);
	hw_probe_t hp;
	probe_collect(&hp);
	const char *led = kbd_led_base();
	char mbuf[32] = "", bbuf[32] = "", cbuf[96] = "";
	int led_ok = led_read("max_brightness", mbuf, sizeof(mbuf)) == 0;
	int maxb = led_ok ? atoi(mbuf) : 0;
	int bri = 0;
	if (led_read("brightness", bbuf, sizeof(bbuf)) == 0) bri = atoi(bbuf);
	if (led_read("multi_intensity", cbuf, sizeof(cbuf)) != 0) cbuf[0] = '\0';
	char wpath[256];
	snprintf(wpath, sizeof(wpath), "%s/brightness", led);
	int led_write_ok = access(wpath, W_OK) == 0;
	int acpi_path = access(ACPI_CALL_PATH, F_OK) == 0;
	int mod_acpi = access("/sys/module/acpi_call", F_OK) == 0;
	int mod_uniwill = access("/sys/module/uniwill_laptop", F_OK) == 0;
	int mod_tuxkb = access("/sys/module/tuxedo_keyboard", F_OK) == 0;
	int mod_nvidia = access("/sys/module/nvidia", F_OK) == 0;
	int svc_active = system("systemctl is-active --quiet monster-ctrl-profile.service") == 0;
	int svc_enabled = system("systemctl is-enabled --quiet monster-ctrl-profile.service") == 0;
	int kbd_r = access(KBD_CONFIG_PATH, R_OK) == 0;
	int kbd_w = access(KBD_CONFIG_PATH, W_OK) == 0;
	int tcc_active = system("systemctl is-active --quiet tccd.service") == 0;
	int tcc_enabled = system("systemctl is-enabled --quiet tccd.service") == 0;
	const char *home = getenv("HOME");
	const char *pk_uid = getenv("PKEXEC_UID");
	const char *sudo_user = getenv("SUDO_USER");
	if (pk_uid && atoi(pk_uid) > 0) {
		struct passwd *pw = getpwuid((uid_t)atoi(pk_uid));
		if (pw && pw->pw_dir) home = pw->pw_dir;
	} else if (sudo_user && *sudo_user) {
		struct passwd *pw = getpwnam(sudo_user);
		if (pw && pw->pw_dir) home = pw->pw_dir;
	}
	char user_tray[512] = "";
	int user_tray_hidden = 0;
	if (home) {
		snprintf(user_tray, sizeof(user_tray),
		         "%s/.config/autostart/tuxedo-control-center-tray.desktop", home);
		FILE *f = fopen(user_tray, "r");
		if (f) {
			char line[256];
			while (fgets(line, sizeof(line), f)) {
				if (strstr(line, "Hidden=true") || strstr(line, "X-GNOME-Autostart-enabled=false")) {
					user_tray_hidden = 1;
					break;
				}
			}
			fclose(f);
		}
	}
	int sys_tray = access("/etc/xdg/autostart/tuxedo-control-center-tray.desktop", F_OK) == 0;
	int tcc_conflict = (tcc_active || tcc_enabled) ||
	                   (sys_tray && !user_tray_hidden);
	hw_caps_t hcaps;
	load_hardware_caps(&hcaps);
	const char *hc_backend = (hcaps.present && hcaps.backend[0])
	                       ? hcaps.backend
	                       : (hp.uniwill_available ? "uniwill" : "generic");
	int hc_ok = hcaps.present
	          ? (strcmp(hcaps.backend, "uniwill") == 0 && !hcaps.safe_mode)
	          : hp.uniwill_available;
	int fails = 0;
	if (!led_ok) fails++;
	if (!acpi_path) fails++;
	if (!svc_active) fails++;
	if (!json) {
		printf("OpenMonster tanilama (v1.7.1)\n");
		printf("[%s] Klavye LED: %s | parlaklik=%d/%d | renk=%s\n",
		       led_ok ? "OK" : "HATA", led, bri, maxb, cbuf[0] ? cbuf : "-");
		printf("[%s] LED yazma izni: %s\n",
		       led_write_ok ? "OK" : "UYARI",
		       led_write_ok ? "acik (video grubu / udev kurali)" : "yok (root veya udev kurali gerekli)");
		printf("[%s] acpi_call: yol=%s modul=%s\n",
		       (acpi_path && mod_acpi) ? "OK" : "HATA",
		       acpi_path ? "var" : "yok", mod_acpi ? "yuklu" : "yok");
		printf("[%s] uniwill-laptop modulu: %s\n",
		       mod_uniwill ? "OK" : "UYARI", mod_uniwill ? "yuklu" : "yok");
		printf("[%s] tuxedo_keyboard modulu: %s\n",
		       mod_tuxkb ? "OK" : "UYARI", mod_tuxkb ? "yuklu" : "yok");
		printf("[%s] NVIDIA modulu: %s\n",
		       mod_nvidia ? "OK" : "BILGI", mod_nvidia ? "yuklu" : "yok");
		printf("[%s] monster-ctrl-profile servisi: aktif=%s enabled=%s\n",
		       svc_active ? "OK" : "HATA",
		       svc_active ? "evet" : "hayir", svc_enabled ? "evet" : "hayir");
		printf("[%s] kbd.conf: okunabilir=%s yazilabilir=%s (%s)\n",
		       kbd_r ? (kbd_w ? "OK" : "UYARI") : "UYARI",
		       kbd_r ? "evet" : "hayir", kbd_w ? "evet" : "hayir", KBD_CONFIG_PATH);
		if (tcc_conflict)
			printf("[UYARI] TUXEDO Control Center ile cakisma: tccd aktif=%s enabled=%s "
			       "(kapatmak icin: sudo monsterctl tcc off)\n",
			       tcc_active ? "evet" : "hayir", tcc_enabled ? "evet" : "hayir");
		else
			printf("[OK] TCC cakismasi yok\n");
		printf("[%s] Uyumluluk: model=%s %s | backend=%s%s | INOU0000=%s ECRR=%s | hwmon=%s\n",
		       hc_ok ? "OK" : "UYARI",
		       hp.sys_vendor[0] ? hp.sys_vendor : "?",
		       hp.product_name[0] ? hp.product_name : "?",
		       hc_backend, hcaps.present ? (hcaps.safe_mode ? " (guvenli mod)" : "") : "",
		       hp.inou ? "var" : "yok",
		       hp.ecrr_ok ? "ok" : (hp.ecrr_needs_root ? "root gerekli" :
		                            (hp.inou ? "hata" : "atlandi")),
		       hp.hwmon_uniwill ? "uniwill" : "yok");
		if (hp.ecrr_needs_root && !hcaps.present)
			printf("[BILGI] ECRR testi root gerektirir: sudo monsterctl probe --json\n");
		else if (!hc_ok)
			printf("[UYARI] Uniwill EC algilanmadi veya guvenli mod etkin; "
			       "fan/batarya/ekstralar kapali olabilir (ayrinti: monsterctl probe --json)\n");
		printf("Sonuc: %s\n", fails ? "sorunlar var" : "sistem hazir");
	} else {
		printf("{\"ok\":%s,\"led\":\"%s\",\"led_ok\":%s,\"brightness\":%d,"
		       "\"max_brightness\":%d,\"color\":\"%s\",\"led_writable\":%s,"
		       "\"acpi_call_path\":%s,\"mod_acpi_call\":%s,"
		       "\"mod_uniwill_laptop\":%s,\"mod_tuxedo_keyboard\":%s,"
		       "\"mod_nvidia\":%s,\"service_active\":%s,\"service_enabled\":%s,"
		       "\"kbd_conf_readable\":%s,\"kbd_conf_writable\":%s,"
		       "\"tcc_active\":%s,\"tcc_enabled\":%s,\"tcc_conflict\":%s",
		       fails ? "false" : "true", led, led_ok ? "true" : "false",
		       bri, maxb, cbuf, led_write_ok ? "true" : "false",
		       acpi_path ? "true" : "false", mod_acpi ? "true" : "false",
		       mod_uniwill ? "true" : "false", mod_tuxkb ? "true" : "false",
		       mod_nvidia ? "true" : "false",
		       svc_active ? "true" : "false", svc_enabled ? "true" : "false",
		       kbd_r ? "true" : "false", kbd_w ? "true" : "false",
		       tcc_active ? "true" : "false", tcc_enabled ? "true" : "false",
		       tcc_conflict ? "true" : "false");
		fputs(",\"compat\":{", stdout);
		fputs("\"sys_vendor\":", stdout); json_escape_str(stdout, hp.sys_vendor);
		fputs(",\"product_name\":", stdout); json_escape_str(stdout, hp.product_name);
		fputs(",\"board_name\":", stdout); json_escape_str(stdout, hp.board_name);
		fprintf(stdout, ",\"backend\":\"%s\",\"profile_backend\":\"%s\","
		        "\"profile_safe_mode\":%s,\"profile_present\":%s,"
		        "\"inou0000\":%s,\"ecrr_ok\":%s,"
		        "\"uniwill_available\":%s,\"hwmon_uniwill\":%s,\"mode_key\":%s}}\n",
		        hp.uniwill_available ? "uniwill" : "generic", hc_backend,
		        hcaps.present && hcaps.safe_mode ? "true" : "false",
		        hcaps.present ? "true" : "false",
		        hp.inou ? "true" : "false", hp.ecrr_ok ? "true" : "false",
		        hp.uniwill_available ? "true" : "false",
		        hp.hwmon_uniwill ? "true" : "false", hp.mode_key ? "true" : "false");
	}
	return fails ? 1 : 0;
}

static int cmd_report(int argc, char **argv)
{
	(void)argc; (void)argv;
	hw_probe_t p;
	probe_collect(&p);
	time_t now = time(NULL);
	char ts[64] = "";
	struct tm tmv;
	localtime_r(&now, &tmv);
	strftime(ts, sizeof(ts), "%Y-%m-%d %H:%M:%S", &tmv);
	printf("OpenMonster Tanilama Raporu (v1.7.1)\n");
	printf("Tarih: %s\n", ts);
	printf("Gizlilik: seri numarasi, MAC adresi ve kullanici adi icermez.\n");
	if (geteuid() != 0)
		printf("UYARI: Root izni yok; ECRR/ACPI testleri sinirli olabilir. "
		       "'sudo monsterctl report' kullanin.\n");
	printf("\n== PROBE ==\n");
	probe_print_json(&p);
	printf("== DOCTOR ==\n");
	char *dav[] = { (char *)"doctor", (char *)"--json", NULL };
	(void)cmd_doctor(2, dav);
	hw_caps_t c;
	load_hardware_caps(&c);
	printf("== HARDWARE PROFILI ==\n");
	printf("backend=%s present=%d legacy=%d safe_mode=%d manual_override=%d "
	       "kmod_uniwill=%d kmod_tuxedo_keyboard=%d kmod_tuxedo_io=%d\n",
	       c.backend, c.present, c.legacy, c.safe_mode, c.manual_override,
	       c.kmod_uniwill, c.kmod_tuxkb, c.kmod_tuxedo_io);
	printf("fan_curve=%d fan_manual=%d fan_auto=%d charge_limit=%d "
	       "charge_profile=%d rgb=%d mode_key=%d extras=0x%x\n",
	       c.fan_curve, c.fan_manual, c.fan_auto, c.charge_limit,
	       c.charge_profile, c.rgb, c.mode_key, c.extras_mask);
	return 0;
}

static const struct {
	const char *name;
	const char *label;
	const char *path;
} EXTRA_ITEMS[] = {
	{ "fn_lock", "Fn tus kilidi", UNIWILL_PLATFORM_DIR "/fn_lock" },
	{ "super_key", "Super/Windows tusu", UNIWILL_PLATFORM_DIR "/super_key_enable" },
	{ "touchpad_toggle", "Touchpad kisayolu (Fn)",
	  UNIWILL_PLATFORM_DIR "/touchpad_toggle_enable" },
	{ "usb_powershare", "USB guc paylasimi",
	  UNIWILL_PLATFORM_DIR "/usb_powershare_high" },
	{ "ac_auto_boot", "AC ile otomatik acilis",
	  UNIWILL_PLATFORM_DIR "/ac_auto_boot" },
};

static int cmd_extras(int argc, char **argv)
{
	const char *sub = argc >= 2 ? argv[1] : "status";
	if (strcmp(sub, "status") == 0) {
		char val[32];
		for (size_t i = 0; i < sizeof(EXTRA_ITEMS) / sizeof(EXTRA_ITEMS[0]); i++) {
			if (read_sys(EXTRA_ITEMS[i].path, val, sizeof(val)) == 0)
				printf("%s=%s\n", EXTRA_ITEMS[i].name, val);
			else
				printf("%s=-\n", EXTRA_ITEMS[i].name);
		}
		if (read_sys(TUXEDO_CHARGE_PROFILE, val, sizeof(val)) == 0)
			printf("charge_profile=%s\n", val);
		else
			printf("charge_profile=-\n");
		return 0;
	}
	if (strcmp(sub, "set") == 0) {
		if (argc < 4) {
			fprintf(stderr, "kullanim: monsterctl extras set <fn_lock|super_key|touchpad_toggle|usb_powershare|ac_auto_boot> <0|1>\n");
			return 2;
		}
		int v;
		if (parse_int_range(argv[3], 0, 1, &v) != 0) {
			fprintf(stderr, "deger 0 veya 1 olmali\n");
			return 2;
		}
		hw_caps_t hc;
		load_hardware_caps(&hc);
		for (size_t i = 0; i < sizeof(EXTRA_ITEMS) / sizeof(EXTRA_ITEMS[0]); i++) {
			if (strcmp(argv[2], EXTRA_ITEMS[i].name) != 0) continue;
			if (!caps_extra_allowed(&hc, EXTRA_ITEMS[i].name)) {
				fprintf(stderr, "%s bu donanim profili icin kapali (guvenli mod)\n",
					EXTRA_ITEMS[i].label);
				return 1;
			}
			if (access(EXTRA_ITEMS[i].path, F_OK) != 0) {
				fprintf(stderr, "%s bu donanimda desteklenmiyor\n",
					EXTRA_ITEMS[i].label);
				return 1;
			}
			char val[8];
			snprintf(val, sizeof(val), "%d", v);
			if (write_sys(EXTRA_ITEMS[i].path, val) != 0) {
				fprintf(stderr, "%s yazilamadi (root?)\n",
					EXTRA_ITEMS[i].label);
				return 1;
			}
			printf("%s: %s\n", EXTRA_ITEMS[i].label, v ? "ACIK" : "KAPALI");
			return 0;
		}
		fprintf(stderr, "bilinmeyen ekstra: %s\n", argv[2]);
		return 2;
	}
	if (strcmp(sub, "apply") == 0) {
		if (argc < 8) {
			fprintf(stderr, "kullanim: monsterctl extras apply <fn_lock> <super_key> <touchpad_toggle> <usb_powershare> <ac_auto_boot> <charge_profile>\n");
			return 2;
		}
		hw_caps_t hc;
		load_hardware_caps(&hc);
		int ok = 0, skipped = 0, failed = 0;
		for (size_t i = 0; i < sizeof(EXTRA_ITEMS) / sizeof(EXTRA_ITEMS[0]); i++) {
			int v;
			if (parse_int_range(argv[2 + i], 0, 1, &v) != 0) {
				fprintf(stderr, "gecersiz deger: %s\n", argv[2 + i]);
				return 2;
			}
			if (!caps_extra_allowed(&hc, EXTRA_ITEMS[i].name)) {
				failed++;
				fprintf(stderr, "%s bu donanim profili icin kapali\n", EXTRA_ITEMS[i].label);
				continue;
			}
			if (access(EXTRA_ITEMS[i].path, F_OK) != 0) { skipped++; continue; }
			char val[8];
			snprintf(val, sizeof(val), "%d", v);
			if (write_sys(EXTRA_ITEMS[i].path, val) == 0) ok++;
			else { failed++; fprintf(stderr, "%s yazilamadi\n", EXTRA_ITEMS[i].label); }
		}
		const char *prof = argv[7];
		if (strcmp(prof, "high_capacity") == 0 ||
		    strcmp(prof, "balanced") == 0 ||
		    strcmp(prof, "stationary") == 0) {
			if (!hc.charge_profile) {
				failed++;
				fprintf(stderr, "pil sarj profili bu donanim profili icin kapali\n");
			} else if (access(TUXEDO_CHARGE_PROFILE, F_OK) != 0) skipped++;
			else if (write_sys(TUXEDO_CHARGE_PROFILE, prof) == 0) ok++;
			else { failed++; fprintf(stderr, "pil sarj profili yazilamadi\n"); }
		} else {
			fprintf(stderr, "gecersiz sarj profili: %s\n", prof);
			return 2;
		}
		printf("Sistem ekstralari: %d uygulandi, %d atlandi, %d hata\n",
		       ok, skipped, failed);
		printf("EXTRAS_%s\n", failed ? "FAIL" : "OK");
		return failed ? 1 : 0;
	}
	if (strcmp(sub, "charge-profile") == 0) {
		if (argc < 3) {
			fprintf(stderr, "kullanim: monsterctl extras charge-profile <high_capacity|balanced|stationary>\n");
			return 2;
		}
		const char *p = argv[2];
		if (strcmp(p, "high_capacity") != 0 && strcmp(p, "balanced") != 0 &&
		    strcmp(p, "stationary") != 0) {
			fprintf(stderr, "gecersiz sarj profili: %s\n", p);
			return 2;
		}
		if (access(TUXEDO_CHARGE_PROFILE, F_OK) != 0) {
			fprintf(stderr, "pil sarj profili bu donanimda desteklenmiyor\n");
			return 1;
		}
		if (write_sys(TUXEDO_CHARGE_PROFILE, p) != 0) {
			fprintf(stderr, "pil sarj profili yazilamadi (root?)\n");
			return 1;
		}
		printf("Pil sarj profili: %s\n", p);
		return 0;
	}
	fprintf(stderr, "kullanim: monsterctl extras status | set <ad> <0|1> | charge-profile <profil>\n");
	return 2;
}

static int cmd_tcc(int argc, char **argv)
{
	const char *sub = argc >= 2 ? argv[1] : "status";
	if (strcmp(sub, "status") == 0) {
		int active = system("systemctl is-active --quiet tccd.service") == 0;
		int enabled = system("systemctl is-enabled --quiet tccd.service") == 0;
		int sleep_en = system("systemctl is-enabled --quiet tccd-sleep.service") == 0;
		int tray = access("/etc/xdg/autostart/tuxedo-control-center-tray.desktop", F_OK) == 0;
		printf("TUXEDO Control Center: tccd aktif=%s enabled=%s | tccd-sleep enabled=%s | tray autostart=%s\n",
		       active ? "evet" : "hayir", enabled ? "evet" : "hayir",
		       sleep_en ? "evet" : "hayir", tray ? "var" : "yok");
		return 0;
	}
	if (strcmp(sub, "off") == 0) {
		int rc = system("systemctl disable --now tccd.service tccd-sleep.service >/dev/null 2>&1");
		system("pkill -f '^/opt/tuxedo-control-center/tuxedo-control-center' >/dev/null 2>&1 || true");
		printf("TUXEDO Control Center servisleri kapatildi (tccd, tccd-sleep).\n");
		return (rc == 0 || rc == -1) ? 0 : 1;
	}
	if (strcmp(sub, "on") == 0) {
		int rc = system("systemctl enable --now tccd.service >/dev/null 2>&1");
		printf("tccd.service etkinlestirildi.\n");
		return (rc == 0 || rc == -1) ? 0 : 1;
	}
	fprintf(stderr, "kullanim: monsterctl tcc status|off|on\n");
	return 2;
}

static void kbd_conf_load(kbd_config_t *kc)
{
	parse_kbd_config(KBD_CONFIG_PATH, kc);
	if (!kc->has_color) {
		kc->r = 255; kc->g = 255; kc->b = 255; kc->has_color = 1;
	}
	if (!kc->has_brightness) {
		kc->brightness = 100; kc->has_brightness = 1;
	}
}

static int hotkey_kbd_apply(int pct, int apply_color, int r, int g, int b, const char *what)
{
	char buf[32];
	if (apply_color && kbd_write_color(r, g, b) != 0) {
		fprintf(stderr, "Klavye rengi yazilamadi (%s)\n", kbd_led_base());
		return 1;
	}
	int bri = 0, mx = 0;
	if (kbd_write_brightness_pct(pct, &bri, &mx) != 0 ||
	    (led_read("brightness", buf, sizeof(buf)) == 0 && atoi(buf) != bri)) {
		fprintf(stderr, "Klavye parlakligi yazilamadi (%s)\n", kbd_led_base());
		return 1;
	}
	if (kbd_conf_write(pct, r, g, b) != 0)
		fprintf(stderr, "Uyari: %s yazilamadi (izin?)\n", KBD_CONFIG_PATH);
	printf("%s: parlaklik=%d%% (%d/%d), R=%d G=%d B=%d\n", what, pct, bri, mx, r, g, b);
	return 0;
}

static int hotkey_kbd_toggle(void)
{
	kbd_config_t kc;
	kbd_conf_load(&kc);
	char buf[32];
	int cur = 0;
	if (led_read("brightness", buf, sizeof(buf)) == 0) cur = atoi(buf);
	int newpct = cur > 0 ? 0 : (kc.brightness > 0 ? kc.brightness : 100);
	if (cur > 0)
		return hotkey_kbd_apply(0, 0, kc.r, kc.g, kc.b, "Klavye kapali");
	return hotkey_kbd_apply(newpct, 1, kc.r, kc.g, kc.b, "Klavye acik");
}

static int cmd_hotkey(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "kullanim: monsterctl hotkey kbd-toggle|kbd-on|kbd-off|"
		                "kbd-color <R> <G> <B>|kbd-brightness <0-100>|"
		                "fan-silent|fan-balanced|fan-performance\n");
		return 2;
	}
	const char *sub = argv[1];
	kbd_config_t kc;
	kbd_conf_load(&kc);
	if (strcmp(sub, "kbd-toggle") == 0) return hotkey_kbd_toggle();
	if (strcmp(sub, "kbd-on") == 0)
		return hotkey_kbd_apply(kc.brightness > 0 ? kc.brightness : 100,
		                        kc.has_color, kc.r, kc.g, kc.b, "Klavye acik");
	if (strcmp(sub, "kbd-off") == 0)
		return hotkey_kbd_apply(0, 0, kc.r, kc.g, kc.b, "Klavye kapali");
	if (strcmp(sub, "kbd-color") == 0) {
		if (argc < 5) { fprintf(stderr, "kullanim: monsterctl hotkey kbd-color <R> <G> <B>\n"); return 2; }
		int r = atoi(argv[2]), g = atoi(argv[3]), b = atoi(argv[4]);
		if (r < 0 || r > 255 || g < 0 || g > 255 || b < 0 || b > 255) return 2;
		int pct = kc.brightness > 0 ? kc.brightness : 100;
		return hotkey_kbd_apply(pct, 1, r, g, b, "Klavye rengi");
	}
	if (strcmp(sub, "kbd-brightness") == 0) {
		if (argc < 3) { fprintf(stderr, "kullanim: monsterctl hotkey kbd-brightness <0-100>\n"); return 2; }
		int pct = atoi(argv[2]);
		if (pct < 0) pct = 0;
		if (pct > 100) pct = 100;
		return hotkey_kbd_apply(pct, kc.has_color, kc.r, kc.g, kc.b, "Klavye parlakligi");
	}
	if (strcmp(sub, "fan-silent") == 0 || strcmp(sub, "fan-balanced") == 0 ||
	    strcmp(sub, "fan-performance") == 0) {
		const char *pct = strcmp(sub, "fan-silent") == 0 ? "35" :
		                  strcmp(sub, "fan-balanced") == 0 ? "55" : "85";
		char *av[3] = { (char *)"fan", (char *)pct, NULL };
		return cmd_fan(2, av);
	}
	fprintf(stderr, "bilinmeyen hotkey komutu: %s\n", sub);
	return 2;
}

static int tui_key(int timeout_ms)
{
	struct pollfd p = { .fd = STDIN_FILENO, .events = POLLIN, .revents = 0 };
	if (poll(&p, 1, timeout_ms) <= 0) return -1;
	unsigned char c = 0;
	if (read(STDIN_FILENO, &c, 1) == 1) return c;
	return -1;
}

static void tui_draw(const char *msg)
{
	float c = temp_sys("temp1_input");
	float g = temp_sys("temp2_input");
	unsigned int d1 = pwm_sys(1), d2 = pwm_sys(2);
	char bcap[32] = "", bstat[64] = "";
	read_sys(BAT_PATH "/capacity", bcap, sizeof(bcap));
	read_sys(BAT_PATH "/status", bstat, sizeof(bstat));
	char kb[32] = "", km[32] = "", kc[96] = "";
	int bi = 0, bm = 0;
	if (led_read("max_brightness", km, sizeof(km)) == 0) bm = atoi(km);
	if (led_read("brightness", kb, sizeof(kb)) == 0) bi = atoi(kb);
	if (led_read("multi_intensity", kc, sizeof(kc)) != 0) kc[0] = '\0';
	int ac = ac_online_c();
	printf("\033[2J\033[H");
	printf("  OpenMonster TUI                                          (q: cikis)\n");
	printf("  ------------------------------------------------------------------\n");
	printf("  CPU  %5.1f C     GPU  %5.1f C     Guc: %s\n",
	       c, g, ac == 1 ? "AC" : (ac == 0 ? "Pil" : "?"));
	printf("  Fan1 %5.0f rpm (%3u%%)   Fan2 %5.0f rpm (%3u%%)\n",
	       fan_rpm_sys(1), d1 * 100 / 200, fan_rpm_sys(2), d2 * 100 / 200);
	printf("  Batarya: %s%% %s\n", bcap[0] ? bcap : "-", bstat);
	printf("  Klavye:  %d/%d (%d%%)  renk: %s\n",
	       bi, bm, bm > 0 ? bi * 100 / bm : 0, kc[0] ? kc : "-");
	printf("  ------------------------------------------------------------------\n");
	printf("  [1] Sessiz %%35   [2] Dengeli %%55   [3] Performans %%85\n");
	printf("  [k] Klavye ac/kapat\n");
	printf("  %s\n", msg ? msg : "");
	fflush(stdout);
}

static int cmd_tui(void)
{
	if (!isatty(STDIN_FILENO)) {
		fprintf(stderr, "tui: etkilesimli terminal gerekli.\n");
		return 1;
	}
	struct termios oldt, newt;
	if (tcgetattr(STDIN_FILENO, &oldt) != 0) return 1;
	newt = oldt;
	newt.c_lflag &= (tcflag_t)~(ICANON | ECHO | ISIG);
	newt.c_cc[VMIN] = 0;
	newt.c_cc[VTIME] = 0;
	tcsetattr(STDIN_FILENO, TCSANOW, &newt);
	char msg[128] = "Fan tuslari root yetkisi gerektirebilir.";
	int rc = 0;
	for (;;) {
		tui_draw(msg);
		int key = tui_key(700);
		if (key < 0) continue;
		if (key == 'q' || key == 'Q' || key == 3) break;
		if (key == '1' || key == '2' || key == '3') {
			const char *pct = key == '1' ? "35" : (key == '2' ? "55" : "85");
			char *av[3] = { (char *)"fan", (char *)pct, NULL };
			int r = cmd_fan(2, av);
			snprintf(msg, sizeof(msg), r == 0 ? "Fan -> %s%%" : "Fan yazilamadi (root?)", pct);
		} else if (key == 'k' || key == 'K') {
			int r = hotkey_kbd_toggle();
			snprintf(msg, sizeof(msg), r == 0 ? "Klavye durumu degistirildi" : "Klavye yazilamadi");
		}
	}
	tcsetattr(STDIN_FILENO, TCSANOW, &oldt);
	printf("\n");
	return rc;
}

// ---------- ekrani acik tut (systemd-inhibit) ----------
static void awake_state_path(char *out, size_t len)
{
	const char *rt = getenv("XDG_RUNTIME_DIR");
	if (rt && *rt)
		snprintf(out, len, "%s/openmonster-awake.state", rt);
	else
		snprintf(out, len, "/tmp/openmonster-awake-%u.state", (unsigned)getuid());
}

static int parse_duration_seconds(const char *s, int *out)
{
	if (!s || !*s) return -1;
	long total = 0;
	int any = 0;
	while (*s) {
		while (*s == ' ' || *s == '\t') s++;
		if (!*s) break;
		char *end = NULL;
		long v = strtol(s, &end, 10);
		if (end == s || v < 0) return -1;
		int mult = 60; // varsayilan: dakika
		if (*end == 'h' || *end == 'H') { mult = 3600; end++; }
		else if (*end == 'm' || *end == 'M') { mult = 60; end++; }
		else if (*end == 's' || *end == 'S') { mult = 1; end++; }
		else if (*end && *end != ' ') return -1;
		total += v * mult;
		any = 1;
		s = end;
	}
	if (!any || total < 1 || total > 86400) return -1;
	*out = (int)total;
	return 0;
}

static int awake_pid_alive(pid_t pid)
{
	if (pid <= 0 || kill(pid, 0) != 0) return 0;
	char p[64], buf[512];
	snprintf(p, sizeof(p), "/proc/%d/cmdline", (int)pid);
	int fd = open(p, O_RDONLY);
	if (fd < 0) return 0;
	ssize_t n = read(fd, buf, sizeof(buf) - 1);
	close(fd);
	if (n <= 0) return 0;
	buf[n] = '\0';
	for (ssize_t i = 0; i < n; i++)
		if (buf[i] == '\0') buf[i] = ' ';
	return strstr(buf, "systemd-inhibit") != NULL &&
	       strstr(buf, "OpenMonster") != NULL;
}

static int awake_read_state(pid_t *pid, time_t *end, int *minutes)
{
	char path[256], line[256];
	awake_state_path(path, sizeof(path));
	FILE *f = fopen(path, "r");
	if (!f) return -1;
	pid_t p = 0; long e = 0; int m = 0;
	while (fgets(line, sizeof(line), f)) {
		if (strncmp(line, "pid=", 4) == 0) p = (pid_t)atoi(line + 4);
		else if (strncmp(line, "end=", 4) == 0) e = atol(line + 4);
		else if (strncmp(line, "minutes=", 8) == 0) m = atoi(line + 8);
	}
	fclose(f);
	if (p <= 0 || e <= 0 || !awake_pid_alive(p) || time(NULL) >= (time_t)e) {
		unlink(path);
		return -1;
	}
	if (pid) *pid = p;
	if (end) *end = (time_t)e;
	if (minutes) *minutes = m;
	return 0;
}

static int awake_stop(void)
{
	char path[256];
	awake_state_path(path, sizeof(path));
	pid_t pid = 0;
	time_t end = 0;
	int minutes = 0;
	int active = awake_read_state(&pid, &end, &minutes) == 0;
	if (active) {
		kill(-pid, SIGTERM);
		kill(pid, SIGTERM);
		usleep(150000);
		if (kill(pid, 0) == 0) kill(pid, SIGKILL);
	}
	unlink(path);
	return active;
}

static int cmd_awake(int argc, char **argv)
{
	const char *sub = argc >= 2 ? argv[1] : "status";
	int json = (argc >= 3 && strcmp(argv[2], "--json") == 0);
	char path[256];
	awake_state_path(path, sizeof(path));

	if (strcmp(sub, "status") == 0 || strcmp(sub, "--json") == 0) {
		if (strcmp(sub, "--json") == 0) json = 1;
		pid_t pid = 0;
		time_t end = 0;
		int minutes = 0;
		int active = awake_read_state(&pid, &end, &minutes) == 0;
		if (json) {
			if (active) {
				long rem = (long)(end - time(NULL));
				if (rem < 0) rem = 0;
				printf("{\"active\":true,\"pid\":%d,\"remaining_seconds\":%ld,"
				       "\"end\":%ld,\"minutes\":%d}\n",
				       (int)pid, rem, (long)end, minutes);
			} else {
				printf("{\"active\":false}\n");
			}
			return 0;
		}
		if (!active) {
			printf("Ekran acik tutma: kapali\n");
			return 0;
		}
		long rem = (long)(end - time(NULL));
		if (rem < 0) rem = 0;
		struct tm tmv;
		localtime_r(&end, &tmv);
		char hhmm[16];
		strftime(hhmm, sizeof(hhmm), "%H:%M", &tmv);
		printf("Ekran acik tutma: aktif, kalan %ld dk %ld sn "
		       "(bitis %s, toplam %d dk, pid %d)\n",
		       rem / 60, rem % 60, hhmm, minutes, (int)pid);
		return 0;
	}
	if (strcmp(sub, "off") == 0 || strcmp(sub, "stop") == 0) {
		if (awake_stop()) printf("Ekran acik tutma durduruldu.\n");
		else printf("Ekran acik tutma zaten kapali.\n");
		return 0;
	}
	if (strcmp(sub, "on") == 0 && argc >= 3) sub = argv[2];
	if (strcmp(sub, "help") == 0 || strcmp(sub, "-h") == 0 ||
	    strcmp(sub, "--help") == 0) {
		printf("kullanim: monsterctl awake <sure>|off|status [--json]\n"
		       "  sure: 90 (dakika), 90m, 2h, 1h30m (1..86400 sn)\n");
		return 0;
	}
	int sec = 0;
	if (parse_duration_seconds(sub, &sec) != 0) {
		fprintf(stderr, "kullanim: monsterctl awake <sure>|off|status [--json]\n"
		                "  ornek: monsterctl awake 90m | 2h | 1h30m | 120\n");
		return 2;
	}
	awake_stop();
	char logp[300];
	snprintf(logp, sizeof(logp), "%s.log", path);
	pid_t pid = fork();
	if (pid < 0) { perror("fork"); return 1; }
	if (pid == 0) {
		setsid();
		int dn = open("/dev/null", O_RDWR);
		if (dn >= 0) {
			dup2(dn, STDIN_FILENO);
			dup2(dn, STDOUT_FILENO);
			if (dn > 2) close(dn);
		}
		int lg = open(logp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
		if (lg >= 0) {
			dup2(lg, STDERR_FILENO);
			if (lg > 2) close(lg);
		}
		char secs[32];
		snprintf(secs, sizeof(secs), "%d", sec);
		execlp("systemd-inhibit", "systemd-inhibit",
		       "--what=idle:sleep", "--who=OpenMonster",
		       "--why=Ekran acik tutuluyor", "sleep", secs, (char *)NULL);
		_exit(127);
	}
	usleep(200000);
	int st = 0;
	if (waitpid(pid, &st, WNOHANG) == pid) {
		char msg[256] = "systemd-inhibit baslatilamadi";
		FILE *lf = fopen(logp, "r");
		if (lf) {
			if (fgets(msg, sizeof(msg), lf)) {
				char *nl = strchr(msg, '\n');
				if (nl) *nl = '\0';
			}
			fclose(lf);
		}
		fprintf(stderr, "HATA: %s\n", msg);
		unlink(path);
		return 1;
	}
	time_t now = time(NULL);
	time_t end = now + sec;
	FILE *f = fopen(path, "w");
	if (!f) {
		perror("durum dosyasi yazilamadi");
		kill(-pid, SIGTERM);
		kill(pid, SIGTERM);
		return 1;
	}
	int mins = (sec + 59) / 60;
	fprintf(f, "pid=%d\nstart=%ld\nend=%ld\nminutes=%d\n",
	        (int)pid, (long)now, (long)end, mins);
	fclose(f);
	chmod(path, 0644);
	struct tm tmv;
	localtime_r(&end, &tmv);
	char hhmm[16];
	strftime(hhmm, sizeof(hhmm), "%H:%M", &tmv);
	printf("Ekran %d dakika boyunca acik tutulacak (bitis %s).\n", mins, hhmm);
	return 0;
}

// ---------- root yardimci (GUI icin, M5) ----------
// pkexec ile BIR KEZ acilir; sonraki komutlar sifresiz calisir.
// Protokol: her satir bir subkomut (orn "fan 60 --fan both", "kbd color 0 80 255").
// Cikti: cmd_* cikti metinleri + her komut islemi sonunda "RC <kod>" satiri.
// Ayrica "Uniwill WMI hotkeys" cihazindan gelen ozel tuslar (gosterge/fan
// tusu -> KEY_F14, Tuxedo'da Meta+Alt+F6 -> KEY_F6) "EVENT fankey" satiri
// olarak bildirilir.

static long long monotonic_ms(void);

static int open_hotkeys(const char *needle)
{
	DIR *d = opendir("/dev/input");
	if (!d) return -1;
	struct dirent *de;
	char path[512];
	int fd = -1;
	while ((de = readdir(d))) {
		if (strncmp(de->d_name, "event", 5) != 0) continue;
		snprintf(path, sizeof(path), "/dev/input/%s", de->d_name);
		int f = open(path, O_RDONLY | O_NONBLOCK);
		if (f < 0) continue;
		char name[256] = "";
		if (ioctl(f, EVIOCGNAME(sizeof(name)), name) >= 0 &&
		    strstr(name, needle)) {
			fd = f;
			break;
		}
		close(f);
	}
	closedir(d);
	return fd;
}

static void handle_hotkey_fd(int fd, long long *last_key_ms)
{
	struct input_event ev[16];
	ssize_t r = read(fd, ev, sizeof(ev));
	if (r <= 0) return;
	for (ssize_t i = 0; i < r / (ssize_t)sizeof(ev[0]); i++) {
		if (ev[i].type != EV_KEY || ev[i].value != 1) continue;
		int code = ev[i].code;
		if (code == KEY_LEFTMETA || code == KEY_LEFTALT ||
		    code == KEY_LEFTSHIFT || code == KEY_LEFTCTRL ||
		    code == KEY_RIGHTMETA || code == KEY_RIGHTALT)
			continue;
		if (code == KEY_F14 || code == KEY_F6) {
			*last_key_ms = monotonic_ms();
			printf("EVENT fankey\n");
		} else {
			printf("EVENT key:%d\n", code);
		}
		fflush(stdout);
	}
}

static long long monotonic_ms(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

// Fiziksel fan tusu EC'de "full fan mode" bitini (0x0751 bit6) cevirebilir;
// OS'a tus olayi gelmese bile bunu yakala. Ayni basista KEY_F14 olayi da
// geldiyse cift tetiklemeyi onlemek icin EC yolunu sustur.
static void check_ec_fankey(uint8_t *last, long long last_key_ms)
{
	uint8_t v = 0;
	if (ec_read_raw(EC_MANUAL_FAN_CTRL, &v) != 0) return;
	if ((v & 0x40) && !(*last & 0x40)) {
		if (monotonic_ms() - last_key_ms > 2500) {
			printf("EVENT fankey\n");
			fflush(stdout);
		}
		ec_write_raw(EC_MANUAL_FAN_CTRL, (uint8_t)(v & ~0x40));
		v &= (uint8_t)~0x40;
	}
	*last = v;
}

static void self_reexec(void)
{
	char path[512] = {0};
	ssize_t n = readlink("/proc/self/exe", path, sizeof(path) - 1);
	if (n <= 0) return;
	path[n] = '\0';
	char *suffix = strstr(path, " (deleted)");
	if (suffix) *suffix = '\0';
	char *const args[] = { path, "helper", NULL };
	execv(path, args);
}

static int helper_handle(char *line){
	char *tok[16];
	int n = 0;
	for (char *t = strtok(line, " \t\r\n"); t && n < 16; t = strtok(NULL, " \t\r\n"))
		tok[n++] = t;
	if (n == 0) return 0;
	if (strcmp(tok[0], "quit") == 0) { puts("RC 0"); fflush(stdout); return -1; }
	if (strcmp(tok[0], "reload") == 0) {
		// binary guncellendiginde sifre sormadan kendini yeniden baslat
		puts("RC 0"); fflush(stdout);
		self_reexec();
		_exit(0);
	}

	int rc = -1;
	if      (strcmp(tok[0], "fan") == 0)     rc = cmd_fan(n, tok);
	else if (strcmp(tok[0], "battery") == 0) rc = cmd_battery(n, tok);
	else if (strcmp(tok[0], "kbd") == 0)     rc = cmd_kbd(n, tok);
	else if (strcmp(tok[0], "power") == 0)   rc = cmd_power(n, tok);
	else if (strcmp(tok[0], "display") == 0) rc = cmd_display(n, tok);
	else if (strcmp(tok[0], "cpu") == 0)     rc = cmd_cpu(n, tok);
	else if (strcmp(tok[0], "autoprofile") == 0) {
		if (n == 2 && strcmp(tok[1], "--once") == 0)
			rc = cmd_autoprofile(n, tok);
		else
			rc = 2;
	}
	else if (strcmp(tok[0], "sysconfig") == 0) rc = cmd_sysconfig(n, tok);
	else if (strcmp(tok[0], "preview") == 0) rc = cmd_preview(n, tok);
	else if (strcmp(tok[0], "webcam") == 0) rc = cmd_webcam(n, tok);
	else if (strcmp(tok[0], "cleanup") == 0) rc = cmd_cleanup(n, tok);
	else if (strcmp(tok[0], "doctor") == 0) rc = cmd_doctor(n, tok);
	else if (strcmp(tok[0], "probe") == 0) rc = cmd_probe(n, tok);
	else if (strcmp(tok[0], "report") == 0) rc = cmd_report(n, tok);
	else if (strcmp(tok[0], "hardware") == 0) rc = cmd_hardware(n, tok);
	else if (strcmp(tok[0], "tcc") == 0) rc = cmd_tcc(n, tok);
	else fprintf(stderr, "bilinmeyen komut: %s\n", tok[0]);
	printf("RC %d\n", rc);
	fflush(stdout);
	return 0;
}

static int cmd_helper(void)
{
	puts("helper ready");
	fflush(stdout);

	int hk = open_hotkeys("Uniwill");
	int hk_tux = open_hotkeys("TUXEDO Keyboard");
	if (hk_tux == hk) hk_tux = -1;
	if (hk >= 0) {
		printf("hotkeys: Uniwill WMI tuslari dinleniyor\n");
		fflush(stdout);
	} else {
		fprintf(stderr, "hotkeys: Uniwill WMI cihazi bulunamadi\n");
	}
	if (hk_tux >= 0) {
		printf("hotkeys: TUXEDO Keyboard tuslari dinleniyor\n");
		fflush(stdout);
	}
	struct pollfd fds[3];
	int nfds = 1;
	fds[0].fd = STDIN_FILENO; fds[0].events = POLLIN; fds[0].revents = 0;
	if (hk >= 0) {
		fds[nfds].fd = hk; fds[nfds].events = POLLIN; fds[nfds].revents = 0;
		nfds++;
	}
	if (hk_tux >= 0) {
		fds[nfds].fd = hk_tux; fds[nfds].events = POLLIN; fds[nfds].revents = 0;
		nfds++;
	}

	char buf[65536];
	size_t blen = 0;
	uint8_t ec_last = 0;
	long long last_key_ms = 0;
	(void)ec_read_raw(EC_MANUAL_FAN_CTRL, &ec_last);
	while (1) {
		int pr = poll(fds, nfds, 1000);
		if (pr < 0) {
			if (errno == EINTR) continue;
			break;
		}
		if (pr == 0) { // zaman asimi: EC tuş durumunu kontrol et
			check_ec_fankey(&ec_last, last_key_ms);
			continue;
		}
		for (int fi = 1; fi < nfds; fi++) {
			if (fds[fi].revents & POLLIN)
				handle_hotkey_fd(fds[fi].fd, &last_key_ms);
		}
		if (fds[0].revents & (POLLIN | POLLHUP)) {
			if (blen >= sizeof(buf) - 1) blen = 0;
			ssize_t r = read(STDIN_FILENO, buf + blen, sizeof(buf) - blen - 1);
			if (r <= 0) break;
			blen += (size_t)r;
			buf[blen] = '\0';
			char *start = buf, *nl;
			while ((nl = strchr(start, '\n')) != NULL) {
				*nl = '\0';
				if (helper_handle(start) != 0) return 0;
				start = nl + 1;
			}
			blen = strlen(start);
			memmove(buf, start, blen + 1);
		}
	}
	if (hk >= 0) close(hk);
	if (hk_tux >= 0) close(hk_tux);
	return 0;
}

static void usage_to(FILE *out)
{
	fprintf(out,
		"monster-ctl %s\n"
		"  monsterctl status [--json]\n"
		"  monsterctl probe [--json]         (salt-okunur donanim taramasi)\n"
		"  monsterctl report                 (kopyalanabilir tanilama raporu)\n"
		"  monsterctl hardware status        (yetenek profili)\n"
		"  monsterctl doctor [--json]        (tanilama)\n"
		"  monsterctl tui                    (terminal paneli)\n"
		"  monsterctl monitor [sn] [--json] [--once]\n"
		"  monsterctl kbd <0-100|on|off|status [--json]>\n"
		"  monsterctl kbd color <R> <G> <B>\n"
		"  monsterctl hotkey kbd-toggle|kbd-on|kbd-off|kbd-color <R G B>|\n"
		"                    kbd-brightness <0-100>|fan-silent|fan-balanced|fan-performance\n"
		"  monsterctl tcc status|off|on       (TUXEDO Control Center cakismasi)\n"
		"  monsterctl extras status | set <ad> <0|1> | charge-profile <profil>\n"
		"  monsterctl awake <sure>|off|status [--json]  (ekrani acik tut)\n"
		"  sudo monsterctl fan <0-100> [--fan main|secondary|both]\n"
		"  sudo monsterctl fan auto | dump\n"
		"  sudo monsterctl fanprofile [--interval <sn>] [--curve <T:P,...>]\n"
		"  sudo monsterctl battery <10-100|off|status>\n"
		"  sudo monsterctl power status | stat | pl1 <W> | pl2 <W> | pl4 <W>\n"
		"  sudo monsterctl display [status|brightness <1-100>]\n"
		"  sudo monsterctl cpu status | governor <..> | epp <..> | max <20-100> | cores <1-N>\n"
		"  sudo monsterctl autoprofile [--interval <sn>] [--check] [--once]\n"
		"  sudo monsterctl sysconfig <base64|dosya>   (GUI tarafindan kullanilir)\n"
		"  sudo monsterctl preview <base64|dosya> [sn] | clear  (mod onizleme)\n"
		"  sudo monsterctl webcam status | power on|off\n"
		"  sudo monsterctl cleanup ram | journal [MB] | pkgcache | syscache |\n"
		"                         orphans [--remove] | flatpak | docker\n",
		"v1.7.1");
}

static void usage(void)
{
	usage_to(stderr);
}

int main(int argc, char **argv)
{
	if (argc < 2) { usage(); return 2; }
	if (strcmp(argv[1], "--version") == 0 || strcmp(argv[1], "-V") == 0) {
		printf("monster-ctl v1.7.1\n");
		return 0;
	}
	if (strcmp(argv[1], "--help") == 0 || strcmp(argv[1], "-h") == 0) {
		usage_to(stdout);
		return 0;
	}

	// acpi_call yolunu kontrol et
	if (strcmp(argv[1], "fan") == 0 || strcmp(argv[1], "battery") == 0 ||
	    strcmp(argv[1], "fanprofile") == 0) {
		FILE *f = fopen(ACPI_CALL_PATH, "r");
		if (!f) {
			fprintf(stderr, "HATA: %s bulunamadi.\n"
					"  Cozum: sudo modprobe acpi_call\n", ACPI_CALL_PATH);
			return 1;
		}
		fclose(f);
	}

	if (strcmp(argv[1], "status") == 0) {
		if (argc >= 3 && strcmp(argv[2], "--json") == 0)
			return cmd_status_json();
		return cmd_status();
	}
	if (strcmp(argv[1], "doctor") == 0)  return cmd_doctor(argc - 1, argv + 1);
	if (strcmp(argv[1], "probe") == 0)   return cmd_probe(argc - 1, argv + 1);
	if (strcmp(argv[1], "report") == 0)  return cmd_report(argc - 1, argv + 1);
	if (strcmp(argv[1], "hardware") == 0) return cmd_hardware(argc - 1, argv + 1);
	if (strcmp(argv[1], "tcc") == 0)     return cmd_tcc(argc - 1, argv + 1);
	if (strcmp(argv[1], "extras") == 0)  return cmd_extras(argc - 1, argv + 1);
	if (strcmp(argv[1], "awake") == 0)   return cmd_awake(argc - 1, argv + 1);
	if (strcmp(argv[1], "hotkey") == 0)  return cmd_hotkey(argc - 1, argv + 1);
	if (strcmp(argv[1], "tui") == 0)     return cmd_tui();
	if (strcmp(argv[1], "fan") == 0)     return cmd_fan(argc - 1, argv + 1);
	if (strcmp(argv[1], "fanprofile") == 0) return cmd_fanprofile(argc - 1, argv + 1);
	if (strcmp(argv[1], "battery") == 0) return cmd_battery(argc - 1, argv + 1);
	if (strcmp(argv[1], "monitor") == 0) return cmd_monitor(argc - 1, argv + 1);
	if (strcmp(argv[1], "kbd") == 0)     return cmd_kbd(argc - 1, argv + 1);
	if (strcmp(argv[1], "power") == 0)   return cmd_power(argc - 1, argv + 1);
	if (strcmp(argv[1], "display") == 0) return cmd_display(argc - 1, argv + 1);
	if (strcmp(argv[1], "cpu") == 0)     return cmd_cpu(argc - 1, argv + 1);
	if (strcmp(argv[1], "autoprofile") == 0) return cmd_autoprofile(argc - 1, argv + 1);
	if (strcmp(argv[1], "sysconfig") == 0) return cmd_sysconfig(argc - 1, argv + 1);
	if (strcmp(argv[1], "preview") == 0) return cmd_preview(argc - 1, argv + 1);
	if (strcmp(argv[1], "webcam") == 0) return cmd_webcam(argc - 1, argv + 1);
	if (strcmp(argv[1], "cleanup") == 0) return cmd_cleanup(argc - 1, argv + 1);
	if (strcmp(argv[1], "helper") == 0)  return cmd_helper();
	usage();
	return 2;
}
