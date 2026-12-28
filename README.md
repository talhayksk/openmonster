<p align="center">
  <img src="assets/openmonster.svg" width="112" alt="OpenMonster logo">
</p>

<h1 align="center">OpenMonster</h1>
<p align="center"><b>Monster / Uniwill laptoplar için Linux kontrol merkezi</b><br>
Fan eğrisi · klavye RGB · webcam · batarya limiti · CPU güç limitleri · GitHub güncellemeleri</p>

<p align="center">
  <img alt="sürüm" src="https://img.shields.io/badge/sürüm-1.7.1-4f8cff">
  <img alt="lisans" src="https://img.shields.io/badge/lisans-GPL--3.0--or--later-34d399">
  <img alt="platform" src="https://img.shields.io/badge/platform-Linux-4f8cff">
</p>

OpenMonster, Monster/Abra (Uniwill/Tongfang ODM) laptopları Linux'ta yönetmek için
yazılmış açık kaynak bir kontrol merkezidir. Gerçek donanım (EC/BIOS) üzerinden
çalışır; sanal veya "kaplivada" bir katman değildir. Modern PyQt6 arayüzü ve
`monsterctl` CLI aracı aynı çekirdeği kullanır.

![İzleme ekranı](docs/screenshot-monitor.png)

## Özellikler

- **Canlı izleme:** CPU/GPU sıcaklığı, frekans ve güç; NVIDIA GPU yükü/belleği;
  fan devri ve duty; RAM; disk sağlığı/sıcaklığı/okuma-yazma; batarya; PL1/PL2/PL4.
- **Fan kontrolü:** EC universal fan tablosu (`0x0F00..0x0F5F`) + doğrudan
  `0x1804` / `0x1809` yazımı. CPU/GPU fanını ayrı ayrı veya birlikte sürme.
- **Modlar ekranı (v1.5):** Kenar çubuğunun ilk öğesi **Modlar** (`Ctrl+1`);
  uygulama yalnızca ilk açılışta bu ekranla başlar, sonraki açılışlarda son
  kullanılan sayfa açılır. Otomatik mod kuralları üstte geniş banner kartında,
  modlar ise ekran genişliğine göre **3 / 2 / 1 sütunlu duyarlı ızgarada**
  gösterilir (1280 px’te 3, 1080 px’te 2 sütun). Kartlarda simge, ad, özet,
  `⋯` menüsü, “Uygula” düğmesi, “● Aktif” ve “Otomatik seçimi” rozetleri
  bulunur. İzleme sayfasında yalnızca kompakt etkin mod çipi ve hızlı geçiş
  menüsü kalır; batarya ve güç kartları ilk görünüme girer. Sayfa kısayolları
  `Ctrl+1..7`, mod kısayolları `Ctrl+Alt+1..9`’dur (masaüstü ortamı bu
  kombinasyonu kullanabilir; çakışırsa Modlar ekranından tıklayarak seçin).
  Klavyedeki gösterge (fan) tuşu da Modlar ekranındaki modları sırayla
  döndürür; Modlar sayfasındaki **Fiziksel mod tuşu** onay kutusuyla
  kapatılabilir (varsayılan açık).
- **İlk kurulum donanım taraması (v1.6):** Uygulama ilk açılışta salt-okunur
  bir donanım taraması yapar (`monsterctl probe --json`): DMI modeli, `INOU0000`
  + `ECRR/ECRW` testi, `uniwill` hwmon, LED’ler, RAPL, giriş cihazları ve
  bağımlılıklar. Algılanan özelliklere göre bir yetenek profili oluşturur;
  model doğrulanamazsa kasa/EC ailesi kullanıcıya sorulur, “bilmiyorum” veya
  onay verilmezse **güvenli mod** (yalnızca genel özellikler, EC yazımları kapalı)
  uygulanır. Profil `~/.config/openmonster/hardware.json` ve
  `/etc/openmonster/hardware.conf` içinde saklanır; sistem yeniden taranabilir.
  Desteklenen/çalışmayan modeller için `docs/uyumluluk.md` ve
  `/usr/share/openmonster/compat.json` kullanılır.
  Eksik `v4l-utils` / `acpi_call` paketleri sihirbazdan **onay verilerek**
  mevcut dağıtım depolarından kurulabilir (AUR/üçüncü taraf depo eklenmez).

### Monster model uyumluluğu

| Kategori | Modeller / kasa | Destek |
|---|---|---|
| ✅ **Tam destek (test edildi)** | Abra A5 V19.3 (`GM5AGFO`, Uniwill `INOU0000`) | Modlar, fan, batarya, ekstralar, RGB, fiziksel mod tuşu, izleme |
| 🟡 **Deneysel / kısmi** | Clevo tabanlı modeller (`Abra A7 V13.2` NH77DCQ, `Huma H4 V1.1` P640, `/dev/tuxedo_io` algılanan diğer Clevo’lar) | Genel özellikler + `/dev/tuxedo_io` fan (manuel/otomatik/eğri) + standart `charge_control_end_threshold` + RGB; onay gerekir |
| 🟡 **Deneysel / kısmi** | Abra A5 V17.3 (`GM5TG0O`), yeni Tongfang `GM5MG0Y/GM5MG0O` (Tulpar T5 V21.4/V21.5) | Genel özellikler + çok bölgeli ITE RGB (sysfs) + uygun modellerde mod tuşu; fan/batarya/ekstralar kapalı |
| ❌ **EC özellikleri desteklenmiyor** | `INOU0000`/Clevo `tuxedo_io` algılanmayan eski Tongfang’lar (Abra A5 V15.5/V13.4, Tulpar T5 V19.2 vb.) | Yalnızca genel özellikler; fan/batarya/ekstralar güvenli modda kapalı (model notları `compat.json` içinde) |
| ℹ️ **Tüm modellerde genel** | Monster dizüstüler (Intel) | CPU governor/EPP, Intel RAPL PL1/PL2/PL4, ekran parlaklığı, webcam, disk/batarya izleme, temizlik, güncelleme, Modlar arayüzü, TUI/CLI |

Ayrıntılı model/kasa tablosu, riskler ve doğrulama komutları:
[`docs/uyumluluk.md`](docs/uyumluluk.md).

### Model desteği geri bildirimi

Clevo / yeni Tongfang vb. bir modelde denemek isterseniz tanılama raporunu
paylaşmanız yeterli:

- GUI: **Sistem > Araçlar > Tanılama raporunu kopyala** (veya **Raporu kaydet…**)
- CLI: `sudo monsterctl report`

Rapor; model/kasa DMI bilgisi, backend ve yetenek taraması (`probe`), `doctor`
JSON’u ve kayıtlı donanım profilini içerir; **seri numarası, MAC adresi ve
kullanıcı adı içermez**. GitHub’daki model/uyumluluk issue şablonuna
yapıştırabilirsiniz:
`.github/ISSUE_TEMPLATE/model-destegi.md`.
- **Modlar / profiller (v2):** Modlar ekranındaki tek tıkla uygulanan kartlar:
  Güç Tasarrufu, Ofis, Dengeli, Performans, Eğlence, Yazılımcı, Oyun, En Yüksek
  Performans (Turbo) ve Otomatik. Her mod fan (EC otomatik / eğri / sabit),
  güç limitleri (PL1/PL2/PL4 ayrı ayrı), CPU governor/EPP/frekans/çekirdek,
  ekran parlaklığı, klavye rengi/parlaklığı, pil şarj profili ve sistem
  ekstralarını (Fn kilidi, süper tuş, touchpad kısayolu, USB güç paylaşımı, AC
  ile açılış) taşıyabilir; bir grubu boş bırakmak o ayara dokunmamak demektir.
  Kartlara sağ tıklayıp düzenleyin, kopyalayın, silin veya yerleşik modu
  sıfırlayın; “+ Yeni mod” kartı sekmeli mod editörünü açar. Editörde **Test et
  (60 sn)** önizlemesi kaydetmeden dener; süre dolunca veya iptalde kayıtlı moda
  dönülür. “Otomatik” modu AC/pil/oyun kurallarına göre mod seçer (oyun varsayılan
  olarak yalnız AC’de). Modlar arasında `Ctrl+Alt+1..9` veya
  `openmonster --apply-mode <mod-kimliği>` ile de geçilebilir.
  Eski `profiles.json` v1 profilleri ilk açılışta `profiles.json.v1.bak`
  yedeğiyle kayıpsız v2’ye taşınır. Mod tanımları
  `~/.config/openmonster/profiles.json` içinde saklanır, root servisi derlenmiş
  v2 yapılandırmasını `flock` ve `/run/openmonster/state.json` durumuyla
  uygular.
- **Sistem ekstraları ve touchpad:** Sistem sayfasındaki “Sistem Ekstraları”
  kartından Fn tuş kilidi, süper/Windows tuşu, **touchpad kısayolu (Fn)**,
  USB güç paylaşımı, AC ile otomatik açılış ve pil şarj profili (Hızlı Şarj /
  Dengeli / Sabit Yavaş Şarj) anlık değiştirilebilir. CLI:
  `monsterctl extras status | set <ad> <0|1> | charge-profile <profil>`.
  Touchpad kısayolu ayarı dokunmatik yüzeyin kendisini değil, Uniwill
  sürücüsünün Fn ile touchpad değiştirme işlevini etkiler; aynı ayarlar mod
  editörünün Ekstralar/Batarya/Klavye sekmelerinden kalıcı modlara da eklenir.
- **Fan eğrisi editörü:** Sürüklenebilir noktalarla sıcaklık→fan eğrisi.
  Eğri, en sıcak CPU/GPU sensörüne göre 3 saniyede bir uygulanır; 70 °C
  üstünde güvenlik için en az %40 fan zorunludur.
- **AC/pil otomasyonu ve kalıcı ayarlar:** “Otomatik” moddayken AC, pil ve oyun
  durumuna göre mod seçilir; belirli bir mod kartı seçiliyken AC/pil geçişi bu
  seçimi ezmez. Son yaptığınız manuel fan, güç, parlaklık, CPU ve webcam
  ayarları “Son ayarlar” modunda saklanır; `monster-ctrl-profile` root servisi
  bunları **bilgisayar her açıldığında** siz değiştirene kadar otomatik uygular. Servis `acpi_call` ve `uniwill-laptop` modüllerini de yükler;
  fan RPM/görev telemetrisi paket kurulumundan sonra yeniden başlatma beklemeden
  çalışır. Bu, TCC’nin kalıcı profil davranışına karşılık gelir.
- **Sistem tepsisi:** Pencereyi kapatmak uygulamayı kapatmaz; arka planda
  çalışır. Tepsi menüsünden uygulamayı açmadan RAM/sistem temizleyebilir,
  klavye rengi ve animasyonu seçebilir, mod kartlarını veya EC otomatik fanı
  uygulayabilirsiniz.
- **GitHub güncellemeleri:** Kenar çubuğundaki **Güncelleme** sayfası GitHub
  Releases API’sinden son sürümü denetler. Açılışta sessiz denetim varsayılan
  olarak açıktır; yeni sürüm varsa menüde işaretlenir. Dağıtımınıza uygun
  `.deb`, `.rpm`, Arch paketi veya portable arşiv seçilir, indirilen dosya
  `SHA256SUMS-linux` ile doğrulanır ve `pkexec` ile kurulur. Kurulumdan sonra
  tek tıkla yeniden başlatabilirsiniz.
- **Klavye RGB:** Renk seçici + 6 animasyon (gökkuşağı, nefes, kalp atışı,
  ateş, renk geçişi, çakar). Seçilen animasyon/renk/parlaklık kalıcıdır;
  uyku/uyanma sonrası yeniden uygulanır. **Boşta kapanma** zamanlayıcısı
  (Asla / 1–60 dk) klavye-fare etkinliği izlenerek ışığı kapatır ve harekette
  geri açar.
- **Tanılama (`monsterctl doctor`):** LED arayüzü/izni, modüller, `acpi_call`,
  servis ve TUXEDO Control Center çakışmasını raporlar; GUI’de “Tanılama
  çalıştır” ve “TCC çakışmasını kapat” düğmeleri vardır.
- **JSON CLI & TUI:** `monsterctl status --json`, `monitor --json`,
  `kbd status --json`; etkileşimli terminal paneli `monsterctl tui`.
- **Kısayol komutları:** `monsterctl hotkey kbd-toggle|kbd-color …|fan-silent|
  fan-balanced|fan-performance` (KDE global kısayollarına atanabilir).
- **Akıllı oyun profili:** “Otomatik” modda Oyun kuralı `gamescope`/`wine`/
  `proton` süreçleri algılanınca uygulanır; kısa süreli açılışlarda zıplamayı
  önlemek için 10 saniyelik bekleme vardır ve varsayılan olarak yalnız AC’de
  çalışır.
- **Metrik günlüğü:** Servis 30 saniyede bir `/var/log/openmonster-metrics.csv`
  dosyasına sıcaklık/fan/batarya kaydı yazar (logrotate ile döndürülür).
- **Ekranı açık tut:** Sistem sayfasından veya tray menüsünden 30 dk–3 sa hazır
  süreler ya da manuel 1–1440 dk seçilerek `systemd-inhibit --what=idle:sleep`
  ile ekran kapanması/uyku engellenir; geri sayım gösterilir. CLI:
  `monsterctl awake <süre>|off|status [--json]` (`90m`, `2h`, `1h30m`, `120`).
- **UI/UX erişilebilirlik:** Koyu palet diyaloglar, WCAG uyumlu düğme
  kontrastı, klavye odak halkaları, devre dışı durum stilleri, `⋯` kart menüsü,
  erişilebilir adlar, kartlarda otomatik kısaltma, 5 sekmeli mod editörü ve
  satır içi doğrulama. Kontroller sayfası **Soğutma / Performans / Işık & Ekran
  / Batarya**, Sistem sayfası **Depolama / Webcam / Ekstralar / Araçlar**
  sekmeleriyle düzenlendi; son sekme hatırlanır. İnceleme raporu:
  `docs/ui-ux-review-v1.4.0.md`.
- **Ayar sıfırlama:** Her ayar kartında ilgili ayarı güvenli varsayılanına
  döndüren “Sıfırla” düğmesi bulunur: fan → EC otomatik, klavye → beyaz %100,
  batarya → şarj limiti kapalı, güç limitleri → Dengeli değerleri ve stok PL4
  (215 W), CPU → `powersave` / `balance_performance` / %100 / tüm çekirdekler,
  ekran → %100, webcam → sürücü varsayılanları, modlar → varsayılan mod
  kataloğu.
- **Batarya:** Şarj limiti (%10–100 veya kapalı), hazır limit profilleri
  (Tam / Dengeli %90 / Sabit %80) ve tuxedo_keyboard pil şarj profili
  (Hızlı Şarj / Dengeli / Sabit Yavaş Şarj).
- **CPU güç limitleri:** intel-rapl üzerinden PL1/PL2/PL4.
- **CPU performans:** governor (performance/powersave), EPP, maksimum frekans
  yüzdesi ve çevrimiçi çekirdek sayısı; CLI ve profillerden yönetilebilir.
- **Ekran:** Parlaklık kontrolü ve profil bazında parlaklık. (Yenileme hızı
  Wayland'da taşınabilir değil; GPU geçişi MUX olmadığı için kapsam dışı.)
- **Webcam:** `v4l2-ctl` üzerinden parlaklık, kontrast, doygunluk, gamma,
  keskinlik ve beyaz dengesi (otomatik veya Kelvin) denetimi. **Kamerayı aç**
  ile canlı önizleme yapın; görüntü yalnızca webcam sayfasındayken açık kalır.
  **Kamerayı kapat/aç** düğmesi USB aygıtını güçten keser/yeniden açar
  (`monsterctl webcam status | power on|off`). Seçilen kamera ve değerler
  kaydedilir; root servisi açılışta yeniden uygular.
- **Sistem temizleyici:** paket önbelleği, journal, sistem önbellekleri, çöp
  kutusu, küçük resimler ve uygulama önbelleği.
- **Tam ekran:** F11 ile tam ekran, Esc ile çıkış. Göstergeler her çözünürlükte
  kartların içinde kalacak şekilde ölçeklenir.
- **Tek şifre:** Açılışta bir kez `pkexec` parolası sorulur; root yardımcı
  süreci oturum boyunca komutları parolasız çalıştırır.

![Kontroller ekranı](docs/screenshot-controls.png)

![Sistem ve webcam ekranı](docs/screenshot-system.png)

![Temizlik ekranı](docs/screenshot-cleanup.png)

## Kurulum

Hazır paketler [GitHub Releases](https://github.com/talhayksk/openmonster/releases/latest)
sayfasında. Paketler; `/usr/bin/openmonster`, `/usr/bin/monsterctl`, uygulama menü
kaydı, ikonlar, modprobe/modules-load yapılandırması ve kalıcı otomatik ayar
systemd servisini (`monster-ctrl-profile.service`) kurar.

### Arch Linux / CachyOS (pacman)

```bash
sudo pacman -U openmonster-1.7.1-1-x86_64.pkg.tar.zst
openmonster
```

AUR paket dosyaları [`packaging/aur`](packaging/aur) altında hazır. AUR hesap
kaydı yeniden açıldığında paket AUR'a gönderilecek:

```bash
yay -S openmonster        # veya paru -S openmonster
```

### Debian / Ubuntu (.deb)

```bash
sudo apt install ./openmonster_1.7.1-1_amd64.deb
openmonster
```

Debian 12 ve Ubuntu 24.04 üzerinde test edildi. Eski `apt` sürümlerinde:

```bash
sudo dpkg -i openmonster_1.3.1-1_amd64.deb
sudo apt -f install
```

### Fedora / RPM tabanlı dağıtımlar (.rpm)

```bash
sudo dnf install ./openmonster-1.7.1-1.fc41.x86_64.rpm
openmonster
```

Fedora 41 üzerinde test edildi. `acpi_call` ve NVIDIA sürücüsü Fedora'da
genellikle RPM Fusion'dan gelir; paket bunları yalnızca önerir, zorunlu tutmaz.

### Diğer dağıtımlar (portable arşiv)

```bash
tar -xzf openmonster-1.7.1-portable-x86_64.tar.gz
cd openmonster-1.7.1-portable
sudo ./install.sh
openmonster
```

Portable arşiv, C yardımcısını statik olarak içerir; Python 3 + PyQt6, PolicyKit
(`pkexec`), `kmod` ve `systemd` sistemde bulunmalıdır. Kaldırmak için aynı
dizinde:

```bash
sudo ./uninstall.sh
```

### Kaynaktan

```bash
git clone https://github.com/talhayksk/openmonster.git
cd openmonster
make
sudo make install
openmonster
```

`make install` varsayılan olarak `/usr` altına kurar. Farklı bir yere kurmak
için `PREFIX` ve `DESTDIR` kullanılabilir.

## Güncelleme

Kenar çubuğundaki **Güncelleme** sayfası, GitHub’daki en son sürümü denetler.
Açılışta otomatik kontrol varsayılan olarak açıktır; kapatmak için sayfadaki
**Açılışta otomatik kontrol et** kutusunu kullanın. Yeni sürüm bulunduğunda
menüde `Güncelleme •` olarak işaretlenir.

- Dağıtımınıza uygun paket otomatik seçilir: `.deb`, `.rpm`, Arch
  `.pkg.tar.zst` veya portable `.tar.gz`.
- İndirme sonrası dosya `SHA256SUMS-linux` ile doğrulanır; doğrulama başarısızsa
  kurulum yapılmaz.
- Kurulum `pkexec` ile dağıtımın paket yöneticisini kullanır. Yönetici parolası
  yalnızca bu adımda istenir.
- Kurulum tamamlandığında **Yeniden başlat** düğmesi görünür.

### Gereksinimler

- Python 3 + PyQt6
- `acpi_call` çekirdek modülü (fan/batarya EC erişimi ve salt-okunur tarama)
- `uniwill-laptop` çekirdek modülü (`force=1`; ilk kurulum onayından sonra yüklenir)
- NVIDIA istatistikleri için NVIDIA sürücüsü (isteğe bağlı)
- Webcam görüntü ayarları için `v4l2-ctl` / `v4l-utils` (isteğe bağlı)
- GitHub güncellemeleri için internet erişimi ve `pkexec` (PolicyKit)
- Paket önbelleği temizliği için dağıtımın paket yöneticisi araçları (isteğe bağlı)

Dağıtıma göre paket adları:

| Dağıtım | PyQt6 | acpi_call | NVIDIA | Webcam |
|---|---|---|---|---|
| Arch / CachyOS | `python-pyqt6` | `acpi_call` | `nvidia-utils` | `v4l-utils` |
| Debian / Ubuntu | `python3-pyqt6` | `acpi-call-dkms` | `nvidia-driver` | `v4l-utils` |
| Fedora | `python3-pyqt6` | `akmod-acpi_call` (RPM Fusion) | `akmod-nvidia` (RPM Fusion) | `v4l-utils` |

Kaynaktan kurulumda kalıcı servisi etkinleştirmek için:

```bash
sudo make service
```

## Kalıcı otomatik ayarlar (TCC benzeri)

GUI’de yaptığınız değişiklikler `~/.config/openmonster/settings.json` ve
profiller `profiles.json` içinde saklanır. Root servisi bunları
`/etc/openmonster/autoprofile.conf` üzerinden okur:

```bash
sudo systemctl status monster-ctrl-profile.service
sudo journalctl -u monster-ctrl-profile -f
```

Servis:

- Açılışta son uygulanan ayarları (veya AC/pil için atanmış profili) uygular.
- AC/pil değişimini 2 saniyede bir izler ve uygun profili seçer.
- Fan eğrisini 3 saniyede bir sıcaklığa göre günceller (70 °C üstünde en az %40).
- Webcam ayarlarını açılışta yeniden uygular.
- `acpi_call` ve `uniwill-laptop` modüllerini yükler; böylece fan RPM/görev
  değerleri yeniden başlatma beklemeden görünür.
- GUI’den ayar değiştiğinde dosyayı otomatik yeniden yükler; yeniden başlatma
  gerekmez.

Fan RPM değerleri hâlâ `–` görünüyorsa modülleri ve servisi kontrol edin:

```bash
sudo modprobe -a acpi_call uniwill-laptop
sudo systemctl restart monster-ctrl-profile.service
sensors | grep -A5 uniwill
```

Eski sabit eğri servisi `monster-ctrl-fanprofile.service` alternatif olarak
korunmuştur. Yeni servis kurulumda etkinleştirilir ve eski servis devre dışı
bırakılır; ikisini aynı anda çalıştırmayın.

Manuel uygulama:

```bash
sudo monsterctl autoprofile --config /etc/openmonster/autoprofile.conf --check
sudo monsterctl autoprofile --once       # bir kez uygula
sudo monsterctl autoprofile              # servis olarak sürekli çalış
```

## Arka plan ve sistem tepsisi

- Pencereyi kapattığınızda uygulama tepsiye küçülür ve çalışmaya devam eder.
  Kalıcı fan eğrisi, AC/pil otomasyonu ve webcam ayarları ise GUI açık olmasa da
  `monster-ctrl-profile.service` tarafından uygulanır. Tepsi menüsündeki
  **Root bağlantısını kur / yenile** ile parola bir kez sorulur.
- Tepsi simgesine **sol tık** pencereyi açar, **sağ tık** hızlı menüyü gösterir.
- Menüden: RAM temizle, sistem temizle, klavye rengi/animasyonu, fan profilleri,
  otomatik EC modu, otomatik başlatma ve çıkış.
- Sol menüdeki **“Açılışta arka planda”** kutusu oturum açılışında tepside
  başlatır (`~/.config/autostart/openmonster.desktop`).

## CLI kullanımı

```bash
sudo monsterctl status                # sabit rapor: sıcaklık, fan, batarya, PL
sudo monsterctl probe --json           # salt-okunur donanım/yetenek taraması
sudo monsterctl report                 # kopyalanabilir tanılama raporu
monsterctl hardware status            # kayıtlı yetenek profili
./tests/test_probe.py                 # fixture tabanlı probe testleri
sudo monsterctl fan <0-100> [--fan main|secondary|both]
sudo monsterctl fan dump              # EC fan tablosunu göster
sudo monsterctl fan diag              # EC teşhis (mod/flag/register)
sudo monsterctl fan auto              # orijinal tabloya dön
sudo monsterctl fan factory           # universal kapat & tabloyu sıfırla
sudo monsterctl fanprofile [--interval 3] [--curve 40:30,50:40,60:55,70:70,80:85,90:100]
                                      # 70 °C üstünde en az %40 güvenlik tabanı
sudo monsterctl monitor <sn>
sudo monsterctl battery <10-100|off|status>
sudo monsterctl kbd <0-100|on|off|status>
sudo monsterctl kbd color <R> <G> <B>
sudo monsterctl power status
sudo monsterctl power stat            # anlık CPU paket gücü (W)
sudo monsterctl power pl1 <W> | pl2 <W> | pl4 <W> | <pl1> <pl2>
sudo monsterctl display status
sudo monsterctl display brightness <1-100>
sudo monsterctl cpu status            # governor / EPP / frekans / çekirdek
sudo monsterctl cpu governor <performance|powersave>
sudo monsterctl cpu epp <default|performance|balance_performance|balance_power|power>
sudo monsterctl cpu max <20-100>      # cpuinfo_max_freq yüzdesi
sudo monsterctl cpu cores <1-N>
sudo monsterctl autoprofile [--interval 3] [--check] [--once]
                                      # kalıcı ayar daemon'u / doğrulama
sudo monsterctl sysconfig <base64|dosya>
                                      # /etc/openmonster/autoprofile.conf yaz
sudo monsterctl cleanup ram           # RAM önbelleğini boşalt
sudo monsterctl cleanup journal [MB]  # journal loglarını küçült
sudo monsterctl cleanup pkgcache      # paket önbelleğini temizle
sudo monsterctl cleanup syscache      # debtap/pkgfile/fwupd önbellekleri
monsterctl helper                     # GUI root yardımcısı (doğrudan kullanmayın)
```

## Çalışma mimarisi (GM5AGx / Abra A5 V19.3)

- **EC erişimi:** `acpi_call` + DSDT kapsamı `\_SB.INOU.ECRR/ECRW`.
- **uniwill-laptop çekirdek modülü:** MONSTER DMI whitelist dışında olduğu için
  `force=1` ile yüklenir (`/etc/modprobe.d/monster-ctrl.conf`).
- **Universal fan tablosu:** EC RAM `0x0F00..0x0F5F`, CPU/GPU ayrı iki blok;
  16 adet `[temp_end][temp_start][speed]` girişi. `UNIVERSAL_FAN_CTRL`
  (`0x07C6` bit2) + `SPLIT_TABLES` (`0x07C5` bit7) bayrakları ile etkinleşir.
  Hız yazımı Tuxedo sürücüsüyle aynı: tablo girişi + doğrudan `0x1804` / `0x1809`.
- **Batarya şarj limiti:** EC `0x07B9`, 7-bit yüzde + bit7 "reached".
- **Klavye RGB:** Tercihen `rgb:kbd_backlight` (`tuxedo_keyboard`), yoksa
  `uniwill:multicolor:kbd_backlight` sysfs; kanallar `multi_max_intensity`
  aralığına otomatik ölçeklenir. `kbd.conf` sayesinde renk/parlaklık açılışta
  geri yüklenir; udev kuralı `video` grubuna yazma izni verir. Animasyonlar
  GUI zamanlayıcısıyla sürülür.
- **PL1/PL2/PL4:** `/sys/class/powercap/intel-rapl:0`.
- **CPU performans:** `cpufreq/policy*` altında `scaling_governor`,
  `energy_performance_preference`, `scaling_max_freq`; çekirdekler
  `cpu*/online`. Tüm politikalara uygulanır.
- **Ekran parlaklığı:** `/sys/class/backlight/*/brightness`.
- **Webcam:** `v4l2-ctl --list-ctrls` ile yetenek keşfi, `--set-ctrl` ile
  parlaklık/kontrast/doygunluk/gamma/keskinlik ve beyaz dengesi.
- **Kalıcı daemon:** `monsterctl autoprofile`; `/etc/openmonster/autoprofile.conf`
  dosyasını izler, AC/pil ve fan eğrisi döngüsünü yönetir. GUI ayarları root
  yardımcısına base64 olarak gönderir, yardımcı atomik olarak yazar.
- **Fiziksel mod tuşu:** Klavyedeki gösterge (fan) tuşu (`Uniwill WMI`
  `KEY_F14`; Tuxedo’da `KEY_F6`) Modlar ekranındaki modları görüntüleme
  sırasıyla döndürür (“Otomatik” hariç). Modlar sayfasındaki onay kutusuyla
  kapatılabilir; varsayılan açıktır ve tercih `settings.json` içinde saklanır.
  KDE’de TUXEDO Control Center’ın `Meta+Alt+F6` kısayolu bu tuşla çakışırsa
  OpenMonster açılışta bu kısayolu devre dışı bırakır.
- **Donanım yetenek profili:** İlk kurulum taraması sonucunda
  `/etc/openmonster/hardware.conf` yazılır. Desteklenmeyen veya doğrulanmamış
  donanımda fan/batarya/ekstra/RGB yazımları güvenli modda kapalı kalır; servis
  yalnızca genel CPU/RAPL/ekran/webcam ayarlarını uygular. Ayrıntı:
  `docs/uyumluluk.md`, `monsterctl probe --json`, `monsterctl hardware status`.
- **Clevo backend (deneysel):** `/dev/tuxedo_io` üzerinden fan hızı/otomatik
  fan (`W_CL_FANSPEED`, `W_CL_FANAUTO`), `BAT0/charge_control_end_threshold`
  ile batarya limiti; Clevo modelleri onay sonrası kullanılabilir.
- **Çok bölgeli RGB:** `rgb:kbd_backlight*` (ITE 8291 dört bölge) LED’lerinin
  tümüne renk/parlaklık uygulanır.

## Paket üretme

```bash
./scripts/build-package.sh          # Arch paketi + sha256
./scripts/build-deb.sh              # Debian/Ubuntu .deb
./scripts/build-rpm.sh              # Fedora .rpm
./scripts/build-portable.sh         # Tüm dağıtımlar için portable tar.gz
```

`.deb`, `.rpm` ve portable arşiv, hedef dağıtımın konteynerinde derlenir
(`debian:12`, `fedora:41`); böylece C yardımcısı eski glibc sürümleriyle uyumlu
kalır. Gereksinim: `podman` veya `docker`. Çıktılar `dist/` altına yazılır.

AUR paketini yerelde denemek için:

```bash
cd packaging/aur
makepkg -si
```

Sürüm etiketi yayınlandığında `.github/workflows/packages.yml` üç paketi
otomatik derleyip release'e ekler. Manuel çalıştırma için GitHub Actions
üzerinden **Linux packages → Run workflow** kullanılabilir.

## Yol haritası

- [x] M1: Fan kontrolü (EC universal tablo + CPU/GPU ayrımı), sıcaklık
- [x] M1.5: Klavye RGB (renk/parlaklık)
- [x] M1.6: Batarya şarj limiti
- [x] M1.7: CPU PL1/PL2 (intel-rapl)
- [x] M2: Sıcaklık eğrisi fan profili servisi
- [x] M2.5: Fiziksel profil tuşu, zengin izleme
- [x] M3: RGB efektleri + serbest renk seçici
- [x] M5: Sistem tepsisi, arka plan, özel fan profilleri, paketleme
- [x] M6: Profil 2.0 (fan eğrisi editörü, AC/pil otomasyonu, CPU/ekran denetimi)
- [x] M7: Kalıcı profil daemon'u ve webcam ayarları
- [x] M8: TUI panel ve kısayol komutları (`hotkey`)
- [x] M9: Tanılama, JSON CLI, animasyon kalıcılığı, suspend/resume,
  oyun profili, tray özeti, metrik günlüğü, genişletilmiş temizlik ve CI testleri

## Lisans

[GPL-3.0-or-later](LICENSE). Bu proje Monster/Uniwill ile resmî bir bağlantıya
sahip değildir; marka adları yalnızca uyumluluk bilgisi için kullanılmıştır.
