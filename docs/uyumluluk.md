# OpenMonster Uyumluluk ve Donanım Desteği

> Bu belge, OpenMonster'ın hangi Monster dizüstülerde tam/kısmi çalıştığını,
> neden model bazlı farklılık olduğunu ve ilk kurulumda donanımın nasıl
> doğrulanacağını özetler. Kaynaklar en altta listelenmiştir.

## 1. Neden her Monster'da çalışmaz?

Monster aynı seri adı altında farklı ODM kasaları ve EC (Embedded Controller)
nesilleri kullanır. OpenMonster'ın EC'ye dayalı özellikleri şu yapıya bağlıdır:

| Gereksinim | Kullanım | Yoksa |
|---|---|---|
| `INOU0000:00` + `\_SB.INOU.ECRR/ECRW` | EC register okuma/yazma | Fan, batarya limiti, ekstralar çalışmaz |
| `uniwill-laptop` (`force=1`) | `uniwill` hwmon, `INOU0000:00/*` ekstraları | Fan RPM/EC sensör/ekstralar yok |
| Uniwill EC register haritası | `0x0751`, `0x07B9`, `0x1804/0x1809`, `0x0F00..` | Yanlış/etkisiz yazım riski |
| `rgb:kbd_backlight` veya `uniwill:multicolor:kbd_backlight` | Klavye RGB | RGB yok |
| `Uniwill WMI hotkeys` (`KEY_F14`) veya `TUXEDO Keyboard` (`KEY_F6`) | Fiziksel mod tuşu | Tuş mod döngüsü yapmaz |
| `/sys/class/powercap/intel-rapl:0` | PL1/PL2/PL4 | AMD / RAPL yoksa güç limitleri yok |

EC tabanlı olmayan genel özellikler (CPU governor/EPP, RAPL, ekran parlaklığı,
webcam ayarları, disk/batarya izleme, temizlik, güncelleme, TUI/CLI) desteklenen
kernel arayüzleri varsa birçok modelde çalışır.

## 2. Model / kasa tablosu

| Model / platform | Kasa / EC | Beklenti | Not |
|---|---|---|---|
| **Abra A5 V19.3** | GM5AGFO (Tongfang/Uniwill) | ✅ **Tam test edildi** | OpenMonster geliştirme makinesi |
| Aynı `GM5AGx` / `INOU0000` platformu | Tongfang/Uniwill | 🟢 Yüksek olasılık | Fan/batarya yazımlarını yine doğrulayın |
| Abra A5 V17.3 | GM5TG0O | 🟡 Kısmi | `tuxedo_keyboard` + `clevo_wmi`; RGB çalışır, Uniwill EC beklenmez |
| Abra A5 V15.5 | GK5MP5V | 🟡 Kısmi / riskli | `INOU0000` yok, şarj limiti yok, fan tuşu WMI olayı yok |
| Abra A5 V13.4 | Eski Tongfang | 🟡 Kısmi / riskli | Doğrudan fan yazımı fanı %100'e kilitleyebilir |
| Tulpar T5 V19.2 / V18.1 | GK5MR0V / GK5CN6Z | 🟡 Kısmi / riskli | Eski Tongfang nesli; EC yazımları güvenilmez |
| Tulpar T5 V21.4 / V21.5 | GM5MG0Y / GM5MG0O | 🟡 Kısmi / riskli | ECMG penceresi, ITE8291 bölgeli RGB, `tuxedo_keyboard` çakışması |
| Tulpar T7 V20.x / T6 | Yeni Tongfang | ❓ Doğrulanmadı | Yeni EC; güvenli mod önerilir |
| Abra A7 V13.2 | Clevo NH77DCQ | ❌ EC özellikleri yok | Genel CPU/RAPL/ekran/webcam olabilir |
| Huma H4 (eski) / Semruk | Clevo (çoğunlukla) | ❌ EC özellikleri yok | İş istasyonu/DTR kasaları; genel özellikler denenebilir |
| Huma H4/H5 yeni revizyonlar | Belirsiz | ❓ | Tarama sonucu belirleyicidir |
| AMD modeller (varsa) | — | ❌/🟡 | `intel-rapl` yok; PL1/PL2/PL4 çalışmaz |

> Not: Aynı model adı altında farklı kasa/EC revizyonu olabilir. Belirleyici olan
> DMI model adı değil; `INOU0000`, `ECRR/ECRW`, hwmon, LED ve giriş cihazıdır.

## 3. Hızlı ön kontrol

Başka bir Monster'da denemeden önce:

```bash
cat /sys/class/dmi/id/product_name
ls -d /sys/devices/platform/INOU0000:00 2>/dev/null && echo "INOU0000 var"
ls /sys/class/hwmon/*/name 2>/dev/null | xargs -I{} sh -c 'printf "%s: " "{}"; cat "{}"'
ls /sys/class/leds | grep -E 'kbd_backlight|rgb'
cat /proc/bus/input/devices | grep -E 'Uniwill|TUXEDO Keyboard'
```

EC erişimi salt-okunur test:

```bash
sudo modprobe acpi_call
sudo sh -c 'echo "\_SB.INOU.ECRR 0x0742" > /proc/acpi/call; cat /proc/acpi/call'
```

- `0x..` → Uniwill EC arayüzü var.
- `Error` → Clevo veya farklı EC ailesi; EC yazımları kullanılmamalı.

OpenMonster 1.6+ ilk açılışta bu kontrolleri `monsterctl probe --json` ile
otomatik yapar ve gerekirse kullanıcıdan kasa/EC bilgisi ister.

## 4. Riskler

- Açık `uniwill-laptop force=1` ve `tuxedo_keyboard` modülleri bazı yeni
  Tongfang modellerinde (ör. GM5MG0Y) firmware mod tuşu/EC `0x0751` ile
  çakışabilir.
- Eski Tongfang EC'lerinde doğrudan fan yazımı beklenmeyen davranış gösterebilir.
- Farklı EC haritasında yanlış register yazımı fan/batarya davranışını bozabilir.
- `hardware.conf` ile yetenek kapıları (fan/batarya/ekstra) desteklenmeyen
  modellerde yazımı engeller; kullanıcı açıkça risk onayı vermedikçe güvenli
  modda kalınır.

## 5. Kaynaklar

- Monster resmi destek – Abra A5 V19.3:
  https://support.monsternotebook.com/tr/product/abra-a5-v193-156-oyun-bilgisayari
- Linux kernel Uniwill laptop / `INOU0000`:
  https://docs.kernel.org/admin-guide/laptops/uniwill-laptop.html
- TUXEDO sürücüleri:
  https://github.com/tuxedocomputers/tuxedo-drivers
- Abra A5 V17.3 Linux notları:
  https://github.com/salihogz/tongfang-kbd-rgb
- Abra A5 V15.5 Linux notları:
  https://github.com/snowysenpai/ai-slop/blob/main/MONSTER.md
- Abra A5 V13.4 notları:
  https://github.com/ziyapasaa/monster-fan
- Tulpar T5 V21.4 (GM5MG0Y) Monster Center:
  https://github.com/justbasicfacts/monster-center
- Tulpar T5 V21.5 Linux rehberi:
  https://github.com/beng1z/monster-linux-toolkit/blob/main/docs/monster-linux-guide.md
- Tulpar T5 V19.2 (GK5MR0V):
  https://winraid.level1techs.com/t/guide-howto-unlock-a-tongfang-chassis-bios/33133?page=37
- Abra A7 V13.2 Clevo NH77DCQ topluluk notu:
  https://techolay.net/sosyal/konu/monster-abra-a7-v13-2-ile-yasanan-olumsuz-deneyimler.168543
- Huma H4 V1.1 Clevo P640 board kodu:
  https://badcaps.net/forum/document-software-archive/schematics-and-boardviews/3745573-monster-huma-h4-v1-1-6-71-p640-ho2a-i-need-a-boardvi%CC%87ew
