# OpenMonster Mod/Profil Sistemi Tasarımı (v2)

> Durum: Tasarım önerisi — kod değişikliği içermez. Tarih: 27 Aralık 2026.
> İnceleme: OpenMonster v1.3.1 (`gui/monstergui.py`, `src/monsterctl.c`, `etc/`, `packaging/`)
> ve bu makinedeki (CachyOS, Monster ABRA A5 V19.3, i7-12700H + RTX 3050 Ti, `uniwill-laptop` +
> `tuxedo_keyboard` + `acpi_call` + `intel-rapl`) sysfs arayüzlerinin salt-okunur kontrolü.
> Satır numaraları v1.3.1 deposuna aittir.

## 1. Yönetici özeti ve hedef deneyim

OpenMonster bugün üç ayrı kavramı aynı anda taşıyor: (a) `profiles.json` içindeki "Profil 2.0"
kayıtları, (b) GUI'nin her ayar sonrası yazdığı `last_settings` + `manual_mode`, (c) root
servisinin `mtime` ile izlediği `/etc/openmonster/autoprofile.conf`. Kullanıcı için bunlar tek bir
"mod" gibi görünmüyor; profil uygulamak `apply_profile` (satır 4781) ile her işlevi ayrı ayrı root
yardımcısına göndermekte, kartlar ise yalnızca Kontroller sayfasındaki kombobox'ta yer almakta.

Hedef deneyim: Resmi "Monster Kontrol Merkezi"ndeki gibi **ana sayfada mod kartları**; karta
tıklayınca modun içerdiği tüm işlevlerin (fan, PL1/PL2/PL4, governor/EPP/maks frekans, parlaklık,
klavye, batarya şarj profili, ekstralar) tek seferde uygulanması; **yeni mod ekleme penceresi**nde
hangi işlevlerin bu moda dahil olduğunun seçilmesi; seçilen modun uygulama yeniden açılışında,
uyku/uyanmada, AC/pil geçişinde ve yeniden başlatmada korunması; tray, kısayol ve fiziksel tuştan
hızlı geçiş.

Korunacaklar: EC otomatik fan davranışı (`fan auto` / `fan_restore_backup`, yedek
`/var/lib/monster-ctrl/fan_tables.bin`), `manual_mode` ile açılışta son ayarın ezilmemesi, mevcut
kullanıcı profilleri, `kbd.conf`'un `video` grubuyla doğrudan yazılabilmesi, tek seferlik `pkexec`
root yardımcısı ve systemd servis modeli.

Temel ilkeler:
1. **Tek yazıcı:** Donanımı (fan, RAPL, cpufreq, backlight, EC, LED) kalıcı olarak yalnızca
   `monster-ctrl-profile.service` içindeki `monsterctl autoprofile` süreci yazar. GUI yalnızca
   istek/kural dosyası yazar ve durumu okur; servis yoksa mevcut yardımcı komutlarla geri düşer.
2. **Açık "dokunma":** v1'de `0` hem "dokunma" hem de geçerli değer (fan %0, parlaklık 0) idi.
   v2'de devre dışı/dokunma = `null` (JSON) veya **anahtarın hiç yazılmaması** (runtime conf).
3. **Tek doğruluk kaynağı:** Mod tanımları + aktif seçim + otomatik kurallar
   `~/.config/openmonster/profiles.json` (v2); servis ise GUI'nin derlediği
   `/etc/openmonster/autoprofile.conf` (v2) dosyasını okur; ikisi arasında elle düzenleme yoktur.
4. **Güvenli sınır:** Fan uygulanamazsa güç limitleri yükseltilmez; PL değerleri sysfs teknoloji
   sınırına kırpılır; 70 °C üstünde fan en az %40 kuralı hem C hem GUI'de korunur.

## 2. Resmi uygulama karşılaştırması, kapsam ve bu makinedeki kanıtlar

Sınıflar: **A** = mevcut OpenMonster'da var, **B** = Linux/Uniwill üzerinde güvenle yapılabilir,
**C** = donanım/sürücü araştırması gerekir, **D** = kapsam dışı / Windows'a özgü.

| Resmi özellik | v1.3.1 durumu | Sınıf | Faz / karar |
|---|---|---|---|
| Mod seçimi (Ofis/Oyun/Turbo/Profile-1/Özel) | Profil kombobox + tray "Fan profili" (2082, 2798) | A→B | Faz 1-2: v2 mod kartları + editör |
| Ana panel güç modu ikonları, Min-Max fan, Performans | Izleme gauges + `profile_lbl` (1904) | A→B | Faz 1: mod kartı şeridi |
| "Turbo Fan" düğmesi | `fan 100 --fan both` yapılabilir; EC "full fan" biti `0x0751 bit6` yalnızca algılanıyor (2943) | B/C | Faz 3: fan %100 kısayolu; EC biti araştırma |
| Kolay Ayar: Windows tuşu kilidi, Fn kilidi, Touchpad, USB şarj, AC ile başlatma | Yok | B | Faz 3: `super_key_enable`, `fn_lock`, `touchpad_toggle_enable`, `usb_powershare_high`, `ac_auto_boot` (hepsi `INOU0000:00`, root) |
| Kolay Ayar: OSD kapat, Numerik tuş kilidi | Yok | D/C | Bu makinede sysfs yok; kapsam dışı |
| Windows Ayarları: Wi-Fi/BT | Yok | D | Ağ yöneticisine ait; kapsam dışı |
| Webcam aç/kapat | Webcam görüntü kontrolleri var (`apply_webcam` 1886); aç/kapat yok | C | Chicony `04f2:b711`, `/dev/video0`; EC kill-switch bulunamadı; USB authorize araştırma |
| dGPU / NVIDIA Optimus aç/kapat | Yok; README MUX yok diyor | D | `tuxedo_nvidia_power_ctrl/ctgp_offset` yalnızca araştırma |
| Oyun içi OSD (FPS/CPU/GPU/VRAM) | Yok; `mangohud` kurulu | D/C | Harici MangoHud entegrasyonu; yerleşik OSD kapsam dışı |
| Klavye haritalandırma | Yok; `keyd`/`kanata` kurulu değil | D | Kapsam dışı |
| Aydınlatma zamanlayıcısı | Yok; sysfs'te timeout özniteliği yok | C | Kullanıcı alanı zamanlayıcı (Faz 4) |
| Pil Modu (Hızlı/Dengeli/Sabit şarj) | EC şarj limiti var (`battery` 683, `0x07B9`) | B | Faz 3: `tuxedo_keyboard/charging_profile` = `high_capacity\|balanced\|stationary` |
| Ekran: parlaklık | Var (`display` 861, `intel_backlight`) | A | Mod alanı olarak Faz 1 |
| Ekran: renk sıcaklığı/doygunluk/gamma/ICC | Yok; `colormgr` var, oturum Wayland/KDE | C/D | Faz 4 araştırma; Wayland'da taşınabilir değil |
| Mod uygulandığında fan + güç + CPU + ekran + klavye | Fan/güç/CPU/parlaklık var; klavye/batarya yok | A→B | Faz 1-3 |

Bu makinede doğrulanan arayüzler (27 Ara 2026, salt-okunur):
- **LED:** `rgb:kbd_backlight` (max 4, multi_max 255) ve `uniwill:multicolor:kbd_backlight` (max 4, multi_max 50); `70-openmonster-kbd.rules` ikisine de `video` grubu yazma izni verir. Klavye timeout/timer sysfs'i **yok**.
- **Fan / RAPL:** `hwmon` "uniwill" (`fan1/2_input`, `pwm1/2`, `temp1/2`), `/proc/acpi/call` root'a açık, servis aktif. `intel-rapl:0`: long_term max 45 W, short_term/peak_power max 0 (raporlanmıyor), anlık 45/45/215 W; `max_power_limit_uw` yok, `max_power_uw` var.
- **CPU / ekran:** `intel_pstate`, 20 politika (20 mantıksal CPU), governor `performance|powersave`, EPP 5 değer, `no_turbo` yazılabilir; `cores` **mantıksal CPU** sayısıdır. `intel_backlight` max 96000.
- **Batarya:** `BAT0`'da `charge_control_end_threshold` yok; `extensions/uniwill` → `INOU0000:00`; şarj profili `tuxedo_keyboard/charging_profile`.
- **Ekstra (uniwill, hepsi root 0644):** `fn_lock`, `rainbow_animation`, `super_key_enable`, `touchpad_toggle_enable`, `usb_c_power_priority`, `usb_powershare_high`, `ac_auto_boot`, `breathing_in_suspend`, `ctgp_offset`.
- **Diğer:** `v4l2-ctl`, `notify-send`, `systemd-inhibit`, `colormgr`, `mangohud` var; `keyd`/`kanata`/`gammastep` yok; oturum Wayland/KDE; tek örnek GUI `QLocalServer` ile (5365-5413).

## 3. Kavramsal model

**Mod**, kullanıcının tek tıkla uyguladığı, adlandırılmış ve sürüm 2 şemasına uygun bir ayar
demetidir. "Otomatik" özel bir mod türüdür: kendi ayarları yoktur, kurallara göre başka bir modu
seçer.

- **Kimlik:** `builtin:<slug>` (dahili, ör. `builtin:balanced`) veya `u:<8 hex>` (kullanıcı).
  Kimlik görünen addan bağımsızdır; ad değişince kimlik değişmez. Görünen ad 1-32 karakter,
  Türkçe büyük/küçük harf duyarsız benzersiz, satır sonu/kontrol karakteri içermez.
- **Meta:** `name`, `description`, `icon` (beyaz liste: eco, office, balance, performance,
  game, turbo, code, media, auto, custom), `color` (`#RRGGBB`), `tags` (en fazla 4 serbest etiket),
  `builtin`, `customized` (dahili mod kullanıcı tarafından değiştirildi mi).
- **İşlev grupları ve "dahil" bayrağı:** `fan`, `power`, `cpu`, `display`, `keyboard`, `battery`,
  `extras`, `webcam`. Bir grup JSON'da yoksa veya `null` ise mod o işleve **dokunmaz**.

| Grup | Alanlar | "Dokunma" | Doğrulama sınırı |
|---|---|---|---|
| fan | `mode`: `ec_auto` \| `curve` \| `manual`; `curve` 2-16 nokta; `pct` | `fan: null` | sıcaklık 20-100 artan, yüzde 0-100; `curve`/`manual` için ≥70 °C'de taban %40; `manual` pct<20 uyarı |
| power | `pl1_w`, `pl2_w`, `pl4_w` | alan `null` | PL1 5..min(45, RAPL max); PL2 5..45 (sınır raporlanmıyor, PL1 tavanı); PL4 5..215 |
| cpu | `governor`, `epp`, `max_freq_pct`, `online_cpus` | alan `null` | `performance\|powersave`; EPP 5 değer; %20-100; 1..mantıksal CPU |
| display | `brightness_pct` | `null` | %1-100 (0 geçersiz) |
| keyboard | `color` [r,g,b], `brightness_pct`, `animation` | `null` | 0-255; %0-100 (0 = ışık kapalı); animasyon yalnız GUI açıkken |
| battery | `charge_profile`, `limit_pct` | `null` | `high_capacity\|balanced\|stationary`; %10-100 |
| extras | `fn_lock`, `super_key`, `touchpad_toggle`, `usb_powershare`, `ac_auto_boot` | `null` | 0/1 açıkça yazılır; anahtarın yokluğu dokunma |
| webcam | `device`, `controls` | `null` | Mevcut `settings.webcam` şeması |

**Fan modları ayrımı (kritik):**
- `fan.mode = "ec_auto"`: EC'nin kendi sıcaklık eğrisi; `monsterctl fan auto` /
  `fan_restore_backup()`. "EC otomatik fan" budur.
- `fan.mode = "curve"`: `auto_curve_tick` (1794) 3 saniyede bir `fan_apply_direct` yazar.
- `fan.mode = "manual"`: sabit PWM yüzdesi.
- **"Otomatik" mod**: `active = "auto"`; servis AC/pil/oyun durumuna göre kurallardan bir mod
  seçer. İçinde fan ayarı yoktur; seçilen modun fan ayarı (ör. `ec_auto`) uygulanır. Yani
  "Otomatik mod" bir *seçim politikasıdır*, "EC otomatik fan" bir *fan sürüş biçimidir*.

**v1 ile anlam eşlemesi:** v1 `auto_profiles=true, manual_mode=false` → `active="auto"`;
`manual_mode=true` → `active=<son uygulanan mod>`; `auto_profiles=false` → `active=<son mod>`.
v1'deki `manual` bayrağı v2'de türetilmiş durumdur (`active != "auto"`), ayrı saklanmaz.

**Öncelik/sıra:** Bir modun içinde çakışma yoktur (her alan tek değer). Kurallarda tetikleyici
başına tek mod: `game` > `ac` veya `bat`. Oyun kuralı `on_battery: false` ise yalnız AC'de geçerli
olur; `true` ise v1 davranışı gibi pilde de geçerlidir (uyarı gösterilir).

## 4. Önerilen veri şeması

`~/.config/openmonster/profiles.json` v2 (kök nesne):

```json
{
  "schema": 2,
  "active": "auto",
  "auto": {
    "rules": [
      {"when": "game", "mode": "builtin:gaming", "on_battery": false},
      {"when": "ac", "mode": "builtin:balanced"},
      {"when": "bat", "mode": "builtin:eco"}
    ],
    "dwell_seconds": 10
  },
  "modes": [
    {
      "id": "builtin:balanced", "name": "Dengeli", "icon": "balance", "color": "#4f8cff",
      "description": "Günlük iş için dengeli güç ve sessiz fan.", "tags": ["günlük"],
      "builtin": true, "customized": false,
      "fan": {"mode": "curve", "curve": [[40,30],[50,40],[60,55],[70,70],[80,85],[90,100]]},
      "power": {"pl1_w": 27, "pl2_w": 35, "pl4_w": null},
      "cpu": {"governor": "powersave", "epp": "balance_performance", "max_freq_pct": 100, "online_cpus": null},
      "display": {"brightness_pct": 100},
      "keyboard": null, "battery": {"charge_profile": "balanced", "limit_pct": null}, "extras": null
    }
  ]
}
```

- "Otomatik" `modes[]` içinde saklanmaz; `active="auto"` + `auto.rules` ile temsil edilir ve
  arayüzde sentetik kart olarak çizilir.
- Bilinmeyen alanlar okurken atılır; bilinmeyen `icon` → `custom`, geçersiz renk → `#4f8cff`,
  geçersiz sayı → `null` (dokunma) ve kullanıcıya tek seferlik uyarı. Bozuk JSON → yedek
  `profiles.json.bozuk-<ts>` alınır, son geçerli v2 kopyası veya dahili varsayılanlar kullanılır.
- `auto.rules` içindeki `mode` var olmayan bir kimliğe işaret ederse kural yok sayılır.

**Runtime derlemesi** (`/etc/openmonster/autoprofile.conf`, v2 key=value; servis okur):

```ini
version=2
active=auto
rule_ac=builtin:balanced
rule_bat=builtin:eco
rule_game=builtin:gaming
game_on_battery=0
mode_count=3
mode_0_id=builtin:balanced
mode_0_name=Dengeli
mode_0_fan_mode=curve
mode_0_curve=40:30,50:40,60:55,70:70,80:85,90:100
mode_0_pl1_w=27
mode_0_pl2_w=35
mode_0_governor=powersave
mode_0_epp=balance_performance
mode_0_brightness=100
mode_1_id=builtin:eco
mode_1_fan_mode=auto
mode_1_pl1_w=15
mode_2_id=builtin:gaming
...
webcam_enabled=0
```

Kurallar: anahtarın **yokluğu = dokunma**; `_fan_mode=auto` = EC otomatik; `0` açıkça yazılmış
geçerli değerdir (ör. `mode_1_super_key=0`, `mode_1_brightness` asla 0 olmaz). `mode_count`
en fazla 32; tüm modlar değil, yalnızca `active` + kurallarda geçen modlar derlenir. Kimlik ve ad
yazılırken satır sonları temizlenir, `id` `[a-z0-9:_-]` dışına çıkamaz (conf enjeksiyonu önlenir).

**Tek doğruluk kaynağı tablosu:**

| Veri | Dosya | Yazan | Okuyan |
|---|---|---|---|
| Mod tanımları, aktif mod, kurallar | `~/.config/openmonster/profiles.json` v2 | GUI | GUI; helper ile derlenir |
| Derlenmiş runtime | `/etc/openmonster/autoprofile.conf` (0644, atomik rename) | root helper `sysconfig` (2264, `write_auto_config`) | `monsterctl autoprofile` |
| Servis durumu | `/run/openmonster/state.json` (0644) | servis | GUI, `monsterctl mode status` |
| Anlık klavye | `/etc/openmonster/kbd.conf` (0664 root:video) | GUI doğrudan veya servis | servis, GUI |
| UI/webcam/awake tercihleri | `~/.config/openmonster/settings.json` | GUI | GUI (webcam servisi conf üzerinden) |

**Migration v1→v2** (`gui/modes.py` içinde saf fonksiyon, ilk açılışta bir kez):
1. `profiles.json` bir dizi ise v1 kabul edilir; önce `profiles.json.v1.bak` olarak kopyalanır.
2. Her v1 profili korunur (ad, fan, curve, fan_mode; `fan_mode="auto"` artık kabul edilir — v1 `load_profiles` 619 "auto"yu "manual"a düşürüyordu, bu düzeltilir).
3. `power` % → `pl1_w = pl2_w = max(5, round(45 * power / 100))` (45 W = bu makinenin `long_term max_power_uw` değeri; okunamazsa 45); `pl4` % → `pl4_w = round(215 * pl4 / 100)` (>0 ise); `brightness` 0 → `null`; `cores` 0 → `null`; boş `governor/epp` ve 0 `max_freq` → `null` (v1 `_profile_runtime` 2196 dönüşümüyle aynı).
4. `builtin` adı `Dengeli`/`Performans` olan kayıtlar ilgili v2 dahili moduna taşınır; kullanıcı değerleri korunur, `customized=true` işaretlenir. `Sessiz` kullanıcı modu kalır.
5. `bind: [ac|bat|game]` → `auto.rules`; "ilk eşleşen kazanır" sırası korunur, `game` kuralı öne alınır.
6. `last_settings` doluysa `u:last-v1` ("Son ayarlar") üretilir. `active`: `auto_profiles && !manual_mode` ise `"auto"`, değilse `u:last-v1` (yoksa `"auto"`).
7. `settings.json` içindeki `manual_mode`/`auto_profiles` bir sonraki kayıtta silinir; `last_settings` bir sürüm daha tutulur; `kbd`, `webcam`, `awake_minutes` değişmez.

## 5. Önerilen dahili modlar

Değerler bu makinenin sınırlarına (PL1 ≤ 45 W, PL4 ≤ 215 W, 70 °C'de fan ≥ %40) göre seçildi.
Klavye rengi kullanıcıya kişisel olduğundan çoğu modda `null` (dokunma); yalnızca Oyun'da öneri
vardır. `cores` tüm modlarda `null` (mantıksal CPU kapatma heterojen çekirdeklerde zararlı).

| Mod | Fan | PL1/PL2/PL4 (W) | Governor / EPP / maks frekans | Parlaklık | Klavye | Batarya profili | Otomatik bağ / uyarı |
|---|---|---|---|---|---|---|---|
| Güç Tasarrufu (Eco) | eğri 45:20, 55:25, 65:40, 72:45, 82:75, 90:100 | 15 / 20 / — | powersave / power / %55 | %35 | %25, renk — | balanced | taze kurulumda `bat`; ağır derlemede yavaş |
| Ofis | eğri 45:25, 55:30, 65:40, 72:50, 82:75, 90:100 | 20 / 25 / — | powersave / balance_power / %70 | %60 | %50, renk — | balanced | düşük fan sesi |
| Dengeli | eğri 40:30, 50:40, 60:55, 70:70, 80:85, 90:100 | 27 / 35 / — | powersave / balance_performance / %100 | %100 | %100, renk — | balanced | taze kurulumda `ac` |
| Otomatik | kendi ayarı yok | — | — | — | — | — | `active=auto`; kurallar: bat→Eco, ac→Dengeli, oyun→Oyun (yalnız AC) |
| Performans | manuel %85 | 45 / 45 / 215 | performance / performance / %100 | %100 | %100, renk — | high_capacity | sürekli 45 W; AC önerilir |
| Eğlence | eğri 40:25, 50:35, 60:50, 70:60, 80:80, 90:100 | 30 / 40 / — | powersave / balance_performance / %85 | %90 | %60, renk — | balanced | video/medya; Turbo değil |
| Oyun | eğri 40:45, 50:60, 60:75, 70:88, 80:95, 88:100 | 45 / 45 / 215 | performance / performance / %100 | %100 | %100, kırmızı (255,40,40) | high_capacity | `game` kuralı; pilde 45 W uyarısı |
| Yazılımcı | eğri 45:30, 55:40, 65:50, 75:65, 85:85, 92:100 | 35 / 45 / — | powersave / balance_performance / %90 | %70 | %70, renk — | stationary | derleme yükünde 85 °C üstü tam fan |
| En Yüksek Performans / Turbo | manuel %100 | 45 / 45 / 215 | performance / performance / %100 | %100 | %100, renk — | high_capacity | "Turbo Fan" = fan %100; gürültü uyarısı |

Notlar: Eğri noktaları `t:p` biçimindedir (`parse_curve` 1322: 20≤t≤100, 0≤p≤100, kesin artan).
Taze kurulumda yalnızca `Eco`, `Ofis`, `Dengeli`, `Otomatik`, `Performans`, `Oyun`, `Turbo`
kurulur; `Eğlence` ve `Yazılımcı` de dahili katalogda hazırdır (kullanıcı "Dahili mod ekle"
listesinden çıkarabilir veya kopyalayabilir). Mevcut kurulumda migration 4. bölümdeki gibi
kullanıcı profillerini korur; yeni dahili modlar ek katalog olarak sunulur.

## 6. Uygulama akışı ve kullanıcı deneyimi

**Dashboard (İzleme sayfası):** `_page_monitor` (2659) en üstüne yatay kaydırılabilir mod kartı
şeridi eklenir (mevcut `Card`/`QSS` diliyle). Her kart: ikon, ad, tek satır açıklama, renk şeridi,
"Otomatik" kartında kural özeti, etkin kartta halka; `active="auto"` iken "Otomatik" kartı vurgulu
ve çözümlenen mod için "Şu an: Oyun" rozeti gösterilir. Son karta "+ Yeni mod". Üst başlıktaki
`profile_lbl` (1904) aktif modu ve kaynağını (`Profil: Otomatik → Oyun`) gösterir. Kartın sağ tık
menüsü: Düzenle, Kopyala, Varsayılana sıfırla (dahili), Sil (kullanıcı), Otomatik kurallarını düzenle.

**Karta tıklama (`select_mode(id)`):** Kart tıklanınca iyimser görsel geri bildirim verilir, ardından:
1. `profiles.json` içinde `active = id` (veya `"auto"`) güncellenir; runtime conf derlenip root
   yardımcısıyla `sysconfig` üzerinden atomik yazılır (`_build_autoprofile` 2250 yerine
   `modes.py: compile_runtime`).
2. Servis en geç ~1 s içinde mtime değişimini görür, modu uygular ve `/run/openmonster/state.json`
   yazar; GUI 2 s'lik `refresh` (5251) döngüsünde durumu okuyup toast/log gösterir.
3. Root yardımcısı bağlı değilse `run_root` ile `pkexec` sorulur; kullanıcı iptal ederse `active`
   geri alınır ve hata toast'ı çıkar. Servis ölü/etkin değilse (`state.json` zaman damgası > 10 s)
   GUI eski `apply_profile` yolunu genişletilmiş `apply_mode(mode, direct=True)` olarak kullanır;
   modu anında uygular ama kalıcılık için yine conf yazılır.

**Uygulama sırası (C servisi):** (1) fan (`auto` → `fan_restore_backup`, `curve` → ilk tick,
`manual` → `fan_set_pct_direct`), (2) PL1 → PL2 → PL4 (`rapl_set_w`), (3) governor, EPP,
`scaling_max_freq` (`cpu_set_max_pct`), çevrimiçi CPU, (4) parlaklık (`cmd_display`),
(5) klavye (LED çift senkron), (6) batarya `charging_profile` / EC limit, (7) ekstralar ve webcam.
**Termal güvenlik:** Mod mevcut PL'den yüksek bir güç istiyor ve fan adımı başarısız olduysa güç
adımları atlanır, state'e `"errors": ["fan: ..."]` yazılır. Diğer adımlar birbirinden bağımsızdır;
biri başarısız olursa kalanlar uygulanır ve sonuç "kısmi" olarak raporlanır. `auto_apply_profile`
(1831) bugün dönüş değerlerini yok sayıp 0 döndürüyor; v2'de adım başına `rc` toplanır.

**Mod ekleme/düzenleme penceresi (`ModeEditorDialog`, `ProfileDialog` 1076 yerine):**
- Sekmeler: **Genel** (ad, açıklama, ikon, renk, etiketler), **Fan** (EC otomatik / eğri / manuel +
  "Bu moda dahil" anahtarı; mevcut `CurveEditor` 977), **Güç** (PL1/PL2/PL4 için "Dokunma" onay
  kutusu + W spin; ipucu "bu makinede en fazla 45 W / 215 W"), **CPU**, **Ekran**, **Klavye**,
  **Batarya**, **Ekstralar**, **Otomatik** (AC / Pil / Oyun; tetikleyici başına tek mod; oyun için
  "yalnızca AC'de" seçeneği). Sekme başındaki "Bu moda dahil" kapalıyken alanlar devre dışı ve
  `null` kaydedilir.
- Alt düğmeler: **Test et** (seçili ayarları 60 s geçici önizleme olarak uygular;
  `/run/openmonster/preview.conf` + `preview_until`; İptal/Kapat eski modu geri getirir),
  **Kaydet**, **İptal**, **Kopyala** ("X (kopya)" adıyla yeni `u:` kimlik), **Varsayılana
  sıfırla** (dahili), **Sil** (kullanıcı modu; etkin mod silinemez, önce başka mod seçilir).
  Doğrulama anında alan altında gösterilir; kaydetme aktif modu etkiliyorsa conf yeniden uygulanır.

**Hızlı geçiş:** Tray menüsünün en üstüne "Modlar" alt menüsü (işaretli aktif mod + "Otomatik");
tray tooltip'i aktif modu içerir. `_cycle_profile` (5070) / fiziksel fan tuşu (`on_helper_event`
"fankey") görüntüleme sırasıyla, "Otomatik" hariç modlar arasında döner. Global kısayol için
Faz 3'te iki yol: (a) uygulama içi `QShortcut` (Ctrl+Alt+1..9), (b) `openmonster --apply-mode <id>`
komutu; mevcut tek örnek `QLocalServer` protokolü "show\n" yanına "mode <id>\n" eklenerek tray'deki
çalışan kopyaya iletilir (çalışan kopya yoksa `--tray` ile başlar ve uygular). KDE global kısayolu
bu komuta bağlanabilir; root yardımcısı yoksa pkexec istemi çıkabilir.

**Geri bildirim:** Kartta "uygulanıyor" durumu, sonra toast ("✓ Oyun modu uygulandı" / "⚠ Kısmen
uygulandı: batarya profili yazılamadı"), Çıktı sayfasına geçiş kaydı, tray bildirimi, `monsterctl
mode status --json`. Kartlar `QPushButton` tabanlıdır (klavye odağı, tooltip, ikon + metin; renk
tek başına anlam taşımaz); dar ekranda şerit yatay kaydırılır.

## 7. Mimari ve dosya bazlı değişiklik planı

**Yeni `gui/modes.py` (saf Python, Qt'siz, test edilebilir):** `SCHEMA=2`, `BUILTIN_MODES`, `load_store(path)`, `save_store_atomic`, `migrate_v1(profiles, last, settings)`, `validate_mode(mode, caps)`, `compile_runtime(store, caps) -> str`, `select_rule(store, ac, game)`, `capabilities()` (RAPL/CPU/backlight/charging_profile/uniwill özniteliklerinin varlığı ve sınırları). `Makefile` install listesine `gui/modes.py` eklenir (`/usr/share/openmonster/modes.py`; `packaging/openmonster` aynı dizinden içe aktarır); deb/rpm/portable scriptlerinin `gui/` kopyaladığı kontrol edilmeli (PKGBUILD `make install` kullanır).

**`gui/monstergui.py` değişiklikleri:**
- `load_profiles` (619), `load_settings` (671), `_build_autoprofile` (2250), `_profile_runtime`
  (2196) → `modes.py` çağrıları; `_restore_ui_from_last_settings` (2433) yalnızca UI senkronu.
- Yeni `ModeCard`, `_mode_strip` (`_page_monitor` içinde), `ModeEditorDialog` (`ProfileDialog`
  yerine; `_add_profile` 5047, `_profile_menu` 5007, `_save_profiles` 4963 güncellenir).
- `_auto_profile_check` (4897) ve `manual_mode` yazımı kaldırılır; `_toggle_auto_profiles` (4886)
  "Otomatik" modu seçer; `_curve_tick` (4762) yalnız servis yoksa çalışır; `apply_profile` (4781)
  → yalnız geri dönüş yolunda `apply_mode(mode)`.
- `refresh` (5251) `/run/openmonster/state.json` okur (yoksa/eskise servis yok sayılır);
  `_rebuild_tray_menu` (2082) "Modlar" alt menüsü; `main` (5365) IPC komutu "mode";
  `_save_last_settings` (2301) yalnız manuel kartlar/geri dönüş için sadeleşir.

**C tarafı (`src/monsterctl.c`, tek dosya; gerekirse `src/modes.c` + `Makefile`):**
- `auto_profile_t` (1460) → `has_*` bit maskeli `mode_profile_t`; yeni `mode_config_t`
  (`version`, `active`, `modes[32]`, `rule_ac/bat/game`, `game_on_battery`, webcam, kbd).
  `parse_auto_config` (1608) v2 anahtarlarını, yoksa eski v1 anahtarlarını okur (geriye uyumluluk).
- `auto_pick_profile` (1767) → `mode_resolve(cfg, ac, game)`: `active=="auto"` ise kural,
  değilse kimlikle doğrudan mod; sonuç yoksa `active` modu, o da yoksa NULL.
- `auto_apply_profile` (1831) → `apply_mode(cfg, mode, fan_state, &result)`: yukarıdaki sıra,
  adım başına `rc`, etiketli hata listesi; `fan_mode=="auto"` için `fan_restore_backup` (484).
- `cmd_autoprofile` (1997): döngü her saniye `stat` yerine aynı mtime kontrolü + `flock
  /run/openmonster/apply.lock` (servis, `--once` ve `mode apply` aynı kilidi kullanır);
  her uygulamadan sonra `state.json` atomik yazılır (`resolved`, `source`, `game`, `errors`, `ts`).
  Oyun algılama `dwell_seconds` (varsayılan 10 s) ile debounce edilir; AC geçişi mevcut 2 s
  kontrolünde kalır. `--check --config <dosya>` v2 dosyayı çözümleyip **donanıma yazmadan**
  `ACTIVE=... RESOLVED=...` basar (test edilebilirlik).
- Yeni komutlar: `monsterctl mode list|status [--json]|validate <conf>|apply <id>|auto|next`.
  `mode apply` doğrudan uygulamaz; runtime conf'taki `active` değerini güncelleyip `kill -HUP`
  ile servisi uyandırır (servis yoksa `--once` mantığıyla uygular). Bu CLI yolu yalnız servis/CLI
  içindir; GUI derleyicisi `profiles.json`'dan aktif değeri yeniden yazar (tek doğruluk kaynağı).
  `helper_handle` (2970) `mode` komutunu whitelist'e ekler.
- Yeni işlev yazıcıları: `charging_profile`, `fn_lock`, `super_key_enable`,
  `touchpad_toggle_enable`, `usb_powershare_high`, `ac_auto_boot` için `write_sys` sarmalayıcıları;
  klavye için mevcut `apply_kbd_config` (1689).
- `etc/monster-ctrl-profile.service` değişmez. `etc/50-openmonster-sleep` `autoprofile --once`
  çağrısını korur; kilit sayesinde servisle yarışmaz. İleride `--once` yerine "resume marker + HUP"
  tercih edilebilir (servis fan eğrisi durumunu sıfırlar).
- `manual_mode` / EC otomatik fan: `active` somut mod ise servis AC/pil/oyun geçişinde modu
  değiştirmez (v1 `manual=1` ile aynı); EC otomatik fan `fan_mode=auto` olarak saklanır ve
  `fan auto` çalıştırılır; `ExecStopPost` ve `--once` davranışı korunur.

**Eşzamanlılık / yarış koşulları:** Bugün GUI `apply_profile` (helper komutları) ile servis
`autoprofile` aynı anda fan/RAPL yazabiliyor; GUI `_auto_profile_check` ile servis ayrı ayrı kural
uygulayabiliyor; `--once` ile servis çakışabiliyor. v2 tek yazıcı + `flock` + atomik conf rename
(mevcut `write_auto_config` 2264) + `state.json` atomik rename ile bunu giderir; GUI yalnız
`sysconfig` kullanır (base64, ≤ 256 KB). **Yetki:** Helper `pkexec monsterctl helper` ile oturum
başına bir kez yetki alır (1720-1805); klavye LED'leri `video` grubuyla şifresiz (`kbd.conf` 0664
root:video, udev kuralları). Polkit kuralı (yerel etkin kullanıcıya `monsterctl mode apply` izni)
Faz 3'te opsiyonel hızlandırmadır. Günlükler: mevcut `log()` + servis stdout (journald).

## 8. Fazlara bölünmüş uygulama planı (dikey dilimler)

**Faz 0 — Veri modeli, servis sözleşmesi, testler (her şey buna bağlı).**
`gui/modes.py` (v2 şema, doğrulama, migration, derleyici, kural seçimi); C v2 ayrıştırıcı, `mode_resolve`, `apply_mode` iskeleti (henüz yeni donanım yok), `flock`, `state.json`, `autoprofile --check --config`, `mode status`; birim testleri + fixture'lar.
*Kabul:* v1 `profiles.json` kayıpsız v2'ye döner; v1 conf eski davranışla aynı sonucu verir; v2 conf ile `--check` doğru `RESOLVED` basar; bozuk/eksik alanlar güvenli varsayılana düşer; `make`, `tests/smoke.sh`, yeni `tests/test_modes.sh` yeşil.

**Faz 1 — Dashboard mod kartları + uygula + migrasyon (kullanıcı değeri).**
İzleme sayfası kart şeridi (Otomatik + taşınan profiller + dahili modlar), `select_mode`, servis üzerinden uygulama, `state.json` ile aktif/çözümlenen mod göstergesi, tray tooltip, servis yoksa doğrudan uygulama geri dönüşü, `_auto_profile_check`'in kaldırılması.
*Kabul:* karta tıkla → ≤ 2 s içinde fan/PL/CPU/parlaklık uygulanır; uygulama kapat/aç, uyku/uyanma, AC/pil geçişi ve yeniden başlatmada seçim korunur; EC otomatik fan ve manuel mod v1 gibi çalışır; çift yazıcı yok.

**Faz 2 — Mod editörü (yeni mod oluşturma/düzenleme/silme).**
`ModeEditorDialog` mevcut alanlarla (fan, güç, CPU, parlaklık) + Otomatik kuralları + "dokunma" onay kutuları, kopyala, sil, sıfırla, TTL'li "Test et".
*Kabul:* yalnız fan içeren mod uygulanınca governor/PL değişmez; aynı ad reddedilir; etkin mod silinemez; kopya yeni `u:` kimlik alır; önizleme iptalinde önceki mod geri gelir.

**Faz 3 — Ek işlevler: klavye, batarya profili, ekstralar, otomatik/oyun, tray/hotkey.**
JSON'da tanımlı `keyboard`, `battery`, `extras` gruplarının C'de uygulanması; `fn_lock`, `super_key_enable`, `touchpad_toggle_enable`, `usb_powershare_high`, `ac_auto_boot`; `charging_profile`; tray "Modlar"; fiziksel tuş döngüsü; `openmonster --apply-mode` IPC; oyun kuralı `on_battery` + dwell; kısmi hata bildirimleri.
*Kabul:* klavye rengi/parlaklığı modla değişir ve uyku sonrası çift LED senkronu korunur; `charging_profile` yazılır; AC'de oyun açılınca Oyun modu, pilde `on_battery=false` ise AC/pil modu kalır; tray ve hotkey aynı yolu kullanır.

**Faz 4 — Araştırma/uygulanabilirlik (vaat edilmez).**
Aydınlatma zamanlayıcısı (kullanıcı alanı), ekran renk/ICC (colord + KWin), webcam aç/kapat (USB authorize), Turbo Fan için EC `0x0751 bit6`, `rainbow_animation`, dGPU `ctgp_offset` — her biri ayrı spike + go/no-go notu.

Neden bu sıra: tek yazıcı sözleşmesi olmadan dashboard v1'in çift yazıcı ve `0` belirsizliği sorunlarını taşır; dashboard editörden önce gelir çünkü mevcut profillerle anında değer üretir ve sözleşmeyi gerçek kullanımla doğrular; yeni donanım işlevleri ancak hat güvenilir olduktan sonra eklenir.

## 9. Test ve doğrulama planı

**Otomatik (donanımsız):** `tests/test_modes.py` migration (v1 dizi, eksik alan, `fan_mode=auto`, `bind` sırası, `last_settings`), `compile_runtime` (anahtar yokluğu = dokunma), doğrulama sınırları (45/215 kırpma, eğri artanlık, ad benzersizliği), kural seçimi (oyun/AC/pil, `on_battery`), bozuk JSON kurtarma. `tests/test_modes.sh` fixture v1/v2 conf'larla `monsterctl autoprofile --check --config` (donanıma yazmaz), beklenen `ACTIVE`/`RESOLVED`, bozuk dosyada hata kodu. PyQt6 `offscreen` + `MONSTER_GUI_NO_ROOT=1` + geçici `HOME` ile kart sayısı/aktif halka/editör doğrulaması; `tests/smoke.sh` AST listesi yeni fonksiyonlarla genişletilir.

**Elle/gerçek makine (kabul matrisi):**

| # | Senaryo | Beklenen |
|---|---|---|
| 1 | EC otomatik fan modu, uygulamayı kapat/aç | `fan_mode=auto` korunur; EC tabloları otomatikte kalır; servis durunca `fan auto` (`ExecStopPost`) |
| 2 | Manuel mod + AC takılı | `active≠auto` olduğundan mod değişmez; eski `manual_mode` davranışıyla eşdeğer |
| 3 | Otomatik modda AC kes/tak, Wine/Proton başlat/kapat | Pil/AC/oyun kuralı doğru modu seçer; hızlı aç-kapada zıplama yok (dwell) |
| 4 | Uyku/uyanma | `/run/openmonster-sleep.log` kaydı; iki LED'de de doğru renk/parlaklık; fan eğrisi ve PL geri gelir |
| 5 | Yeniden başlatma | Servis açılışta `active` modu uygular; GUI açılışı hiçbir şeyi ezmez |
| 6 | `acpi_call` yokken güç isteyen mod | Fan başarısız → PL yükseltilmez, diğer adımlar uygulanır, `errors` dolu, "kısmen" toast'ı |
| 7 | Bozuk `profiles.json` / bozuk conf | JSON yedeklenir, varsayılan yüklenir; bozuk conf'ta profil uygulanmaz, fan yedekten döner |
| 8 | v1 fixture ile migrasyon | Profiller/adlar/bağlar korunur, `profiles.json.v1.bak` oluşur |
| 9 | 10+ mod, aynı ad, silme/sıfırlama/kopyalama | Kurallar 4. bölümdeki gibi; etkin mod silinmez |
| 10 | Tray "Modlar", `--apply-mode`, fan tuşu, `Ctrl+Alt+N` | Aynı `select_mode` yolunu kullanır; Otomatik döngüde atlanır |

## 10. Riskler, güvenlik/termal sınırlar, kapsam dışı ve açık kararlar

**Riskler ve önlemler:**
- *Termal:* fan adımı başarısızken güç artırma yasak; 70 °C/%40 kuralı C ve GUI'de zorunlu; PL2/PL4 donanım teknoloji sınırı raporlanmadığından yazılım tavanı (45 W / 215 W) uygulanır, kullanıcı daha yükseğini giremez.
- *Çekirdek kapatma:* `online_cpus` mantıksal CPU'dur; dahili modlarda kullanılmaz, UI'da "mantıksal CPU" etiketi ve heterojen çekirdek uyarısı gösterilir.
- *Çifte şarj mekanizması:* EC `battery` limiti (0x07B9) ile `charging_profile` bağımsızdır; modlarda yalnız `charge_profile` kullanılır, `limit_pct` global Batarya kartında kalır; dosya yoksa adım "desteklenmiyor" olarak raporlanır.
- *TCC çakışması ve yarış:* `doctor`/`tcc_conflict` uyarısı korunur; tek yazıcı + `flock` + atomik rename; GUI kural motoru devre dışı; kimlik/ad beyaz listesi ve satır sonu temizliği ile conf enjeksiyonu engellenir.
- *Gizlilik/sır:* `/etc/openmonster/autoprofile.conf` ve `state.json` 0644'tür, sır içermez; `sysconfig` verisi 256 KB ile sınırlıdır.

**Kapsam dışı (bu sürümde vaat edilmez):** NVIDIA Optimus/MUX anahtarı, Wi-Fi/BT aç-kapat,
oyun içi yerleşik OSD (harici MangoHud önerilir), tuş haritalandırma, OSD kapat / NumLock,
donanımsal klavye zamanlayıcısı (sysfs yok), Wayland'da genel renk/ICC/gamma, webcam güç kesme
(araştırma), AUR/paketleme dağıtımı.

**Kullanıcıya sorulacak kararlar:**
1. Dahili mod adları/ikon/renkleri bu tablodaki gibi mi; "Eğlence" ve "Yazılımcı" taze kurulumda kartlarda mı, katalogda mı görünsün?
2. Oyun modu pilde de uygulanmalı mı (`on_battery` varsayılanı), yoksa yalnız AC'de mi?
3. Mod uygulaması klavye rengini değiştirsin mi (Oyun'da kırmızı öneri), yoksa renk kullanıcıya ait kalıp yalnız parlaklık mı değişsin?
4. Batarya şarj limiti (`limit_pct`) modlarda mı olsun, global ayar olarak mı kalsın?
5. PL üst sınırları (PL1 45 W, PL2 45 W, PL4 215 W) yeterli mi; "gelişmiş" modda daha yüksek değerlere izin verilsin mi?
6. "Test et" önizlemesi 60 s TTL ile yeterli mi; mod değişiminde onay istensin mi?
7. Global hotkey için uygulama içi kısayol + `openmonster --apply-mode` yeterli mi, yoksa polkit kuralıyla `monsterctl mode apply` şifresiz mi olsun?
8. Arayüz dili yalnızca Türkçe mi kalacak (mevcut durum), yoksa İngilizce seçeneği de olacak mı?

**Önerilen ilk uygulama dilimi:** Faz 0 + Faz 1'in çekirdeği. Önce `gui/modes.py` (v2 şema,
migrasyon, `compile_runtime`) ve C tarafında v2 ayrıştırıcı + `mode_resolve` + `apply_mode`
sırası + `flock`/`state.json` + `autoprofile --check`; fixture testleriyle sözleşmeyi sabitle.
Ardından İzleme sayfasına mod kartı şeridi ve `select_mode` bağlantısı: taşınan v1 profilleri +
dahili modlar, servis üzerinden uygulama, `state.json` ile aktif mod göstergesi. Bu dilim tek
başına kullanıcıya "resmi uygulamadaki gibi mod kartına tıkla, her şey uygulansın" deneyimini verir
ve editör ile yeni donanım özellikleri (Faz 2-4) güvenle üzerine eklenir.
