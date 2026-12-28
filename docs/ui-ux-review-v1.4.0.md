# OpenMonster v1.4.0 — UI/UX İnceleme Raporu

| | |
|---|---|
| **Ürün / sürüm** | OpenMonster 1.4.0 (`monster-ctrl`, PyQt6 / Fusion, Linux) |
| **İnceleme tabanı** | `git 57f15fd` (v1.4.0). İnceleme sırasında çalışma ağacında başka bir oturumun commit edilmemiş değişiklikleri vardı (klavye boşta kapanma, webcam gücü); bunlar kapsam dışıdır, satır numaraları HEAD'e aittir. |
| **Tarih** | 28 Aralık 2026 |
| **Kapsam** | `gui/monstergui.py` (6542 satır), `gui/modes.py`, `README.md`, `docs/mode-profiles-design.md`; 17 offscreen render (`/tmp/opencode/ui-review/`) |
| **Yöntem** | Tüm görseller okundu (1280×860 ana pencere; ModeEditor 700×760; otomatik kurallar 640×700). Bulgular kod satırlarıyla eşleştirildi. Ek doğrulama: (a) HEAD QSS'i ile offscreen `QDialog` / `QMessageBox` palet probu, (b) `QFontMetrics` ile kart metni genişlik ölçümü, (c) WCAG 2.1 bağıl parlaklık/kontrast hesabı. |
| **Değişiklik** | Kod değiştirilmedi, AUR'a dokunulmadı. Repoda `.team/` dizini bulunmadığı için hafıza günlüğü yazılmadı. |

Efor ölçeği: **S** ≈ yarım güne kadar, **M** ≈ 1–2 gün, **L** ≈ 3 gün ve üzeri (tasarım + geliştirme + doğrulama).

---

## 1. Yönetici özeti

**Genel izlenim: 5.5 / 10.** Ana pencere (İzleme, Kontroller, Sistem) koyu temada tutarlı, kart dili ve tipografi hiyerarşisi oturmuş; mod v2 modeli (kart → tek tıkla uygula, "dokunma" mantığı, Otomatik kuralları) doğru yönde ve README'de iyi anlatılmış. Buna karşılık **diyaloglar koyu temanın dışında kalıyor ve okunamıyor**, **Kontroller sayfasındaki eski fan profili kontrolleri yeni mod sistemiyle aynı ekranda üç farklı "Otomatik" anlamı üretiyor**, mod kartı şeridi varsayılan pencere boyutunda modların çoğunu gizliyor ve **klavye odağı, kontrast, devre dışı durum, erişilebilir ad** gibi WCAG 2.1 AA gereksinimleri büyük ölçüde karşılanmıyor. İlk bakışta "çalışan" görünen birkaç kontrol (Simge seçici, webcam kaydırıcıları, "Test et" düğmesi) ise kullanıcıyı yanıltıyor.

| Alan | Puan | Kısa gerekçe |
|---|---|---|
| Görsel tutarlılık / tema | 5/10 | Ana pencere iyi; QDialog, QMessageBox, yatay kaydırma çubuğu, devre dışı durumlar temanın dışında |
| Bilgi mimarisi / kavram netliği | 5/10 | Çift "Otomatik", eski profil kontrolleri, 9 sekmeli editör |
| Erişilebilirlik (WCAG 2.1 AA) | 4/10 | Vurgu düğmesi kontrastı 3.22:1, odak göstergesi yok, durum renk/metinle sınırlı |
| Durum geri bildirimi ve güven | 5/10 | İyimser toast'lar, "uygulanıyor/başarısız" durumu yok, önizlemede sayaç yok |
| İlk kullanım / keşfedilebilirlik | 5/10 | Sağ tık menüsü, `Ctrl+Alt+1..9`, mod kavramı ilk açılışta açıklanmıyor |

**Toplam 15 bulgu: 2 P0, 8 P1, 5 P2.**

| ID | Öncelik | Başlık | Efor |
|---|---|---|---|
| P0-1 | P0 | Diyaloglar açık temada kalıyor; "Test et" ve onay/uyarı metinleri okunamıyor | S |
| P0-2 | P0 | Kontroller sayfasındaki eski fan profili bloğu ve üç ayrı "Otomatik" kavramı | M |
| P1-1 | P1 | "Simge" alanı işlevsiz; kartlarda yalnızca renkli nokta var | S–M |
| P1-2 | P1 | Mod şeridi taşıyor: aktif kart ekran dışında, kırpılan metinler, stilize olmayan yatay kaydırma çubuğu | M |
| P1-3 | P1 | Düzenle/kopyala/sil/sıfırla yalnızca sağ tıkta; sıfırlama onaysız, silme otomatik kuralları sessizce değiştiriyor | M |
| P1-4 | P1 | 9 sekmeli editör taşıyor, sabit 700 px yükseklik boş alan üretiyor, "dahil et" modeli özetlenmiyor | M |
| P1-5 | P1 | Devre dışı durumlar ayırt edilmiyor; webcam'de ölü kaydırıcılar | S |
| P1-6 | P1 | Klavye odağı görünmüyor; aktif/çözümlenen mod erişilebilir durum olarak bildirilmiyor; "Uygula" ×5 | M |
| P1-7 | P1 | Vurgu düğmelerinde beyaz metin kontrastı 3.22:1 (AA altı) | S |
| P1-8 | P1 | Uygulama/önizleme/ekstra geri bildirimi iyimser ve durumsuz | M |
| P2-1 | P2 | Sistem Ekstraları: yanıltıcı "Touchpad kısayolu (Fn)" etiketi, kalıcılık ve batarya kavram karmaşası | S |
| P2-2 | P2 | Doğrulama hataları modal kutu; ilgili sekmeye/ alana götürmüyor, boş mod kaydedilebiliyor | S |
| P2-3 | P2 | Tray menüsü: "Modlar" gömülü, EC fan Modlar içinde, Otomatik'te çözümlenen mod yok, README eski | S |
| P2-4 | P2 | Türkçe yazım ve terminoloji tutarsızlıkları (Izleme/Canli/Çıktı–Günlük/Pil–Batarya) | S |
| P2-5 | P2 | Kısayollar ve mod etkileşimleri arayüzde görünmüyor; ilk açılış keşfi yok | S |

---

## 2. Bulgular

### P0 — Kritik / kullanıcıyı yanıltan veya engelleyen

#### P0-1 — Diyaloglar açık temada kalıyor; "Test et" ve onay/uyarı metinleri okunamıyor
- **Sorun:** Koyu tema yalnızca `QMainWindow` ve `#rootRoot` üzerinde tanımlı. `QDialog`, `QMessageBox`, `QColorDialog` gibi pencereler Fusion'ın varsayılan açık paletiyle (`#efefef`) çiziliyor, fakat global `QWidget { color: #e6edf7 }` kuralı bu pencerelerdeki metni de açık renge çeviriyor. Sonuç: editörün çerçevesi ve alt düğme şeridi açık gri; `ghost` stilli **"Test et (60 sn)" düğmesi açık zemin üzerinde açık renk metinle tamamen okunmaz**; `QMessageBox` ile gösterilen tüm doğrulama, silme onayı ve uyarı metinleri de aynı sınıf olduğundan pratikte görünmez.
- **Kanıt:** `05-editor-0-genel.png` … `05-editor-8-otomatik.png` (700×760) ve `06-auto-rules.png` (640×700): dialog zemini `#efefef`, "Test et (60 sn)" metni `#e7edf6`, zemin `#efefef` (≈1.0:1). Kod: QSS 1891–2229 içinde `QDialog`/`QMessageBox` kuralı yok, `main()` 6489–6490 yalnız `setStyle("Fusion")` + `setStyleSheet(QSS)` (koyu palet yok). `preview_btn.setObjectName("ghost")` 1375–1376; `QPushButton#ghost` `background: transparent` 2026–2034. HEAD QSS ile offscreen prob: `QDialog` ve `QMessageBox` `Window=#efefef`, `WindowText=#e6edf7` → **1.02:1**. `QMessageBox.warning` çağrıları 1753–1780 ve silme onayı 3720–3724 aynı sınıfı kullanıyor.
- **Öneri:** `app.setPalette(...)` ile koyu Fusion paleti ekle (Window `#0b0f16`, WindowText `#e6edf7`, Base `#0f1520`, Button `#121826`, ToolTipBase `#121826`, ToolTipText `#e6edf7`, PlaceholderText `#8b98ab`, Highlight `#2a63cf`); QSS'e `QDialog, QMessageBox { background: #0b0f16; }`, `QMessageBox QLabel { color: #e6edf7; }`, `QToolTip`, `QColorDialog`, `QInputDialog`, `QAbstractItemView` kuralları ekle. `Test et` için zemine bağımlı `ghost` yerine opak ikincil stil (`background:#141d2c; border:1px solid #2b3950`) kullan veya düğmeyi `QDialogButtonBox` yanında birincil olmayan açık bir "secondary" sınıfına bağla.
- **Efor:** S

#### P0-2 — Kontroller sayfasındaki eski fan profili bloğu ve üç ayrı "Otomatik" kavramı
- **Sorun:** Fan kartında aynı anda (1) **"Otomatik (EC)"** düğmesi (yalnız fanı EC otomatiğine alır), (2) **mod listesi** içeren bir açılır kutu + "Uygula" (fan profili gibi görünür ama `select_mode` çağırarak fan + güç limitleri + CPU + parlaklık dahil tüm modu uygular), (3) **"Açılışta ve AC/pilde otomatik uygula"** onay kutusu (fanı değil, **"Otomatik" modunu** seçer/kapatır) bulunuyor. Üstteki "Mod: …" etiketi ve İzleme'deki "Otomatik" kartıyla birlikte kullanıcı aynı ekranda üç farklı "otomatik" ile karşı karşıya. Ayrıca eski kontroller yeni modelle sayısal olarak da tutarsız: canlı güç limiti alanları 5–255 W kabul ederken (4143–4156) mod editörü 45/215 W ile sınırlıyor (1501–1521) ve "Sıfırla" ipucu "Dengeli profil varsayılanı" diyor (4140) — oysa Dengeli modu kullanıcı tarafından değiştirilmiş olabilir.
- **Kanıt:** `02-controls.png` Fan kartı; kod 3949–3953 (`Otomatik (EC)` → `fan_ec_auto`), 3957–3990 (profil combo, `+`, `⋯`, `↺`), 3991–3997 (`auto_profile_cb` → `_toggle_auto_profiles` 6055–6067 → `select_mode(AUTO_ID)`), 6124–6128 (combo mod adları), 6143–6146 + 6041–6053 (`apply_profile` → `select_mode`), 3672–3708 (kopyala vb. aynı listeye bağlı). Tasarım dokümanı §3 (satır 98–105) "Otomatik mod = seçim politikası, EC otomatik fan = fan sürüş biçimi" ayrımını açıkça tanımlıyor; arayüz bu ayrımı bozuyor.
- **Öneri:** (a) "Otomatik (EC)" → **"EC otomatik fan"**; (b) profil satırını Fan kartından çıkar — ya tamamen kaldır (mod seçimi İzleme kartları + tray'de zaten var) ya da sayfanın en üstüne **"Mod"** başlıklı, "Fan, güç, CPU ve ekranı birlikte uygular" açıklamalı ayrı bir satır olarak taşı ve düğmeyi "Modu uygula" yap; (c) "Açılışta ve AC/pilde otomatik uygula" onay kutusunu Fan kartından kaldır, "Otomatik" seçimiyle ilgili kısa açıklama + İzleme'ye götüren bağlantı bırak; (d) canlı PL kutularının üst sınırlarını `mode_caps_now()` ile 45/215'e bağla ve "Dengeli profil" yerine "güvenli varsayılan" dilini kullan.
- **Efor:** M

---

### P1 — Yüksek etki

#### P1-1 — "Simge" alanı işlevsiz; kartlarda yalnızca renkli nokta var
- **Sorun:** Mod editörünün Genel sekmesinde 10 seçenekli bir **"Simge"** alanı var ("Güç Tasarrufu (yaprak)", "Oyun (kol)" vb.) ve `mode["icon"]` olarak kaydediliyor; ancak arayüzün hiçbir yerinde bu simge çizilmiyor. Kartlar yalnızca `mode_color_icon()` ile çizilen 14 px'lik **düz renkli daire** kullanıyor. Kullanıcı "Oyun (kol)" seçip kaydettiğinde kartta hiçbir değişiklik görmez; tüm modlar aynı şekle sahip olduğundan ayırt edicilik de yalnızca renge kalır.
- **Kanıt:** `05-editor-0-genel.png` ("Simge: Oyun (kol)") ile `01-monitor-modes.png` kartları; `ICON_ITEMS` 1305–1316, `icon_combo` 1436–1441, `mode["icon"]` 1811; `mode_color_icon` 402–415 (sadece `drawEllipse`), kart ikonu 3420 ve 3434; `mode["icon"]` render tarafında hiç okunmuyor. `modes.py` `ICONS` 23–24, 318.
- **Öneri:** `mode_color_icon(color, icon)` → `QPainter` ile 10 simgeyi (yaprak, bina, terazi, yıldırım, kol, roket, kod, medya, döngü, özel) çizen bir ikon haritası; renk yalnızca vurgu/çerçeve olsun, şekil modu ayırsın (WCAG 1.4.1). Simgeleri çizmek istenmiyorsa **"Simge" alanını ve `ICONS` listesini kaldırın**, yerine yalnızca renk seçici bırakın.
- **Efor:** S–M

#### P1-2 — Mod şeridi taşıyor: aktif kart ekran dışında, metinler kırpılıyor, yatay kaydırma çubuğu temaya uymuyor
- **Sorun:** Taze kurulumda 9 yerleşik mod + Otomatik + "+ Yeni mod" = **11 kart**, 224×86 sabit boyutta tek yatay satırda. 1280 px genişlikte yalnız ~4.5 kart, varsayılan 1080 px pencerede ~3.5 kart görünür. Active mod (ör. sıralamada sonlarda olan "Oyun", "Yeni mod") açılışta görünür alana kaydırılmıyor; kullanıcı yalnızca sağ üstteki küçük "Mod: …" metninden haberdar olur. Kart başlığı ve özeti `QPushButton` metni olduğu için elide edilmiyor: `"● Otomatik → En Yüksek Performans"` ölçülen 208 px, `"AC→Dengeli · Pil→Sessiz · Oyun→Oyun"` 215 px, kullanılabilir alan ~182 px. Koddaki 40 karakter sınırı (3483–3484) bu genişliğe göre çok uzun; ekran görüntüsünde "performanc…" ve "Oyu…" ortadan kırpılıyor. Yatay kaydırma çubuğu QSS'te tanımlı değil (yalnız `QScrollBar:vertical` var): Fusion'ın açık gri (`#f7f7f7`) çubuğu ve ok düğmeleri koyu temada bariz şekilde sırıtıyor. Yeni mod kaydedilince `modes.append` (3654) ile sona ekleniyor; şerit ona kaydırılmıyor ve mod seçilmiyor. Fare tekerleği yatay kaydırmaya bağlanmamış.
- **Kanıt:** `01-monitor-modes.png` (sağda "Son ayarlar" kartı yarım kırpık, altta beyaz kaydırma çubuğu); kod 3381–3399 (`setFixedHeight(114)`), 3419, 3434, 3475–3494 (`ensureWidgetVisible` yok), 3483–3484, QSS 2162–2168; `modes.py` 39–120, 413–428 (11 kart). Tasarım dokümanı (223–226) taze kurulumda 7 yerleşik mod + katalog hedefliyordu.
- **Öneri:** Kartları sabit yatay şerit yerine **sarmalı ızgara** (örn. 2 satır, `FlowLayout`) veya 4–5 sabit kart + "Diğer modlar" menüsü ile sun; aktif kart ve yeni eklenen kart için `ensureWidgetVisible` + geçici vurgu; başlık/özeti `QFontMetrics.elidedText` ile gerçek genişliğe göre kısalt, özeti Fan/PL/CPU için kısa etiketlerle sadeleştir (detay tooltip'te); `QScrollBar:horizontal`'ı dikeyle aynı stile getir veya yatay kaydırmayı tamamen kaldır; tekerlekle yatay kaydırma ekle; taze kurulumda yalnız çekirdek 7 modu gösterip Eğlence/Yazılımcı'yı "+ Yeni mod" içinden "Dahili mod ekle" listesine taşı.
- **Efor:** M

#### P1-3 — Düzenle/kopyala/sil/sıfırla yalnızca sağ tıkta; yıkıcı işlemlerin onayları tutarsız
- **Sorun:** Mod kartlarında menü açacak görünür bir ipucu yok; tooltip yalnızca açıklamayı gösteriyor, sağ tıktan söz etmiyor. Kartlarla ilk kez karşılaşan kullanıcı düzenleme, kopyalama, silme veya sıfırlamanın varlığını keşfedemiyor. Sağ tık menüsünde: **"Varsayılana sıfırla" hiç onay sormadan** uygulanıyor (ve mod aktifse hemen donanıma yazılıyor); **"Sil"** onay kutusu `'X' modu silinsin mi?` diyor, ancak mod Otomatik kurallarında kullanılıyorsa kural sessizce varsayılan moda (Oyun/Dengeli/Eco) çevriliyor — kullanıcı sonradan neden Otomatik'in başka mod seçtiğini anlamıyor.
- **Kanıt:** `01-monitor-modes.png`; kod 3416–3427 (`CustomContextMenu`), 3486–3489 (tooltip), 3787–3817 (`_mode_card_menu`), 3747–3767 (`_reset_mode`, onay yok, `apply_active`), 3720–3724 (silme onayı), 3730–3742 (kural değişimi).
- **Öneri:** Karta erişilebilir adı olan küçük bir **"⋯" (menü) düğmesi** ekle (sağ tık hızlı yol olarak kalsın; `Menu` tuşu da çalışsın). "Sıfırla" için onay: "Bu yerleşik modun özelleştirmeleri silinecek. Devam edilsin mi?"; "Sil" onayında etkilenen otomatik kuralları listele ("Otomatik'te AC takılıyken 'Dengeli' kullanılacak") ve silme/sıfırlama sonrası toast'ta "Geri al" sun.
- **Efor:** M

#### P1-4 — 9 sekmeli editör taşıyor, sabit 700 px yükseklik boş alan üretiyor, "dahil et" modeli özetlenmiyor
- **Sorun:** `ModeEditorDialog` 9 sekmeye (Genel, Fan, Güç, CPU, Ekran, Klavye, Batarya, Ekstralar, Otomatik) ve `setMinimumSize(640, 700)` ile sabit bir minimuma sahip. 700 px genişlikte sekme çubuğu taşıyor: sağda kaydırma okları beliriyor, son sekme **"Otom…"** olarak kesiliyor; Otomatik sekmeye geçince çubuk yana kayıyor ve bu kez ilk sekme **"el"** olarak görünüyor. `rules_only` penceresinde tek sekmeli boş bir sekme çubuğu (sadece "Otomatik") duruyor. Sekmelerin çoğu 1–5 satırlık içerik barındırırken dialog her zaman 700 px yüksek; Genel, Ekran, Batarya sekmelerinde ekranın yarısı boş. Ayrıca "bu moda dahil et" onay kutusu 8 sekmede tekrarlanıyor; Genel sekmesinde veya dialog başlığında "bu mod neleri içeriyor" özeti yok — kullanıcı bir modun fan/güç/CPU/kablosuz neyi kapsadığını görmek için tüm sekmeleri tek tek dolaşmak zorunda.
- **Kanıt:** `05-editor-0-genel.png` (sağda kesik "Otom…" + oklar), `05-editor-8-otomatik.png` (solda "el"), `06-auto-rules.png` (tek sekmeli çubuk); kod 1348, 1353–1362, 1366–1385; QSS 2196–2212 (`padding: 7px 16px`).
- **Öneri:** Sekmeleri **5 başlıkta** birleştir (ör. Genel · Performans [Fan + Güç + CPU] · Görüntü [Ekran + Klavye] · Sistem [Batarya + Ekstralar] · Otomatik) veya sol dikey adım listesi kullan. `setMinimumSize` sabitini kaldır, `adjustSize()` + ekran yüksekliğinin en fazla %85'i + gerekirse iç kaydırma. `rules_only` modunda sekme çubuğunu gizle. Dialog üstüne "İçerik: Fan, Güç, CPU, Ekran" gibi **özet çipleri** ekle; her sekmede "dahil et" yerine tek bir üst anahtar + pasif sekmeler yerine içerik özeti düşünülebilir (en azından etkin grupların işaretleri sekme başlığında/özet çubukta görünsün).
- **Efor:** M

#### P1-5 — Devre dışı durumlar ayırt edilmiyor; webcam'de ölü kaydırıcılar
- **Sorun:** QSS'te `QCheckBox::indicator`, `QSlider`, `QComboBox`, `QSpinBox` için `:disabled` kuralı yok; devre dışı öğeler de etkin öğelerle aynı doygun maviyle çiziliyor. Sonuçlar: (a) Editörde grup için "dahil et" kutusu boşken alt kontroller devre dışı ama Klavye sekmesinde "Renk uygula" ve "Parlaklık uygula" hâlâ **mavi işaretli**, renk seçici ve spinbox etkin görünüyor; Batarya sekmesinde açılır kutu ve Ekstralar sekmesindeki 5 kutu "Dokunma" değerine rağmen parlak. Kullanıcı değer girip kaydediyor, sonra "bu ayarlar neden uygulanmadı?" oluyor. (b) Sistem sayfasında `v4l2-ctl` yoksa yalnızca "Uygula / Yenile / Kamerayı aç" düğmeleri devre dışı bırakılıyor (4549–4558); kamera açılır kutusu, 6 kaydırıcı ve onay kutuları etkin kalıyor, kaydırıcılar sürüklenebiliyor ve değer etiketleri değişiyor, ama hiçbir şey uygulanamıyor.
- **Kanıt:** `05-editor-5-klavye.png`, `05-editor-6-batarya.png`, `05-editor-7-ekstralar.png` (üst onay kutusu boş, alt kontroller mavi/parlak); `03-system.png` ("v4l2-ctl bulunamadı…" mesajına karşın mavi kaydırıcılar ve "–" değerleri). Kod `_group_tab` 1390–1405, `_build_keyboard_tab` 1621–1645 (`kb` yokken alt kutular `True`), 4442–4560, 4561–4569; QSS 2082–2137 (disabled kuralı yok, `QCheckBox::indicator:checked` 2108 her durumda mavi).
- **Öneri:** Tüm etkileşimli öğeler için `:disabled` kuralları: onay kutusu işareti `background:#16202e; border-color:#2b3950`, kaydırıcı alt çubuğu `#26313f`, metin `#63718a`, açılır kutu/spin zemin `#0d121b`; ayrıca devre dışı grubun tamamını `setEnabled(False)` ile kapat ve üstüne kısa bir "Bu grup bu moda dahil değil" notu koy. Webcam'de `_webcam_set_controls_enabled(False)` çağır, kamera açılır kutusunu da devre dışı bırak ve boş durumu 13 px açıklayıcı metinle göster (kaydırıcıları "ölü" bırakma).
- **Efor:** S

#### P1-6 — Klavye odağı görünmüyor; aktif/çözümlenen mod erişilebilir durum olarak bildirilmiyor; tekrarlanan "Uygula" etiketleri
- **Sorun:** QSS'te `:focus` yalnızca `QSpinBox` (2138) ve `QLineEdit` (2176) için var. `QPushButton` (nav, primary, ghost, seg, modeCard, renk düğmeleri), `QComboBox`, `QCheckBox`, `QTabBar::tab`, `QSlider` için odak kuralı yok; stil sayfası kenarlık çizdiği için Fusion'ın odak dikdörtgeni de bastırılıyor. Klavyeyle gezen kullanıcı nerede olduğunu göremiyor. Mod kartları `QPushButton` ve `checkable` değil; aktiflik metne eklenen `"● "` karakteri + kenarlık rengiyle, çözümlenen mod ise yalnızca **1 px yeşil kenarlıkla** (`resolved` 3477, QSS 2072–2074) anlatılıyor. Ekran okuyucu kartı "düğme, ● Oyun…" diye okur; "seçili" durumunu bildirmez, erişilebilir ad/açıklama atanmamıştır (`setAccessibleName`/`setAccessibleDescription` hiç kullanılmıyor). Kontroller sayfasında beş ayrı düğme aynı **"Uygula"**, altı ayrı düğme aynı **"Sıfırla"** adını taşıyor; ekran okuyucu listesinde ayırt edilemez. Sadece renkle verilen çözümlenmiş durum WCAG 1.4.1'e de aykırıdır.
- **Kanıt:** QSS 2016–2137, 2196–2228 (focus/disabled yok); `_refresh_mode_ui` 3475–3494; `_rebuild_mode_cards` 3416–3428; `03-controls` metinleri `02-controls.png`; `grep setAccessible` → 0 sonuç. `resolved` kenarlığı `#34d399`, normal kenarlık `#1e2736`.
- **Öneri:** `:focus` için tüm etkileşimli öğelerde görünür 2 px `#9cc2ff` çerçeve + `outline` kaldırılmamış olsun; `QPushButton#modeCard:focus { border: 2px solid #9cc2ff; }`. Kartları `setCheckable(True)` + `QButtonGroup(exclusive)` yap (Space/Enter ile seçim, ekran okuyucu "işaretli" der); `setAccessibleName(f"Mod: {name}")`, `setAccessibleDescription(...)` ("Otomatik mod tarafından seçildi" dahil). Çözümlenen kartta renk yanında **"Otomatik seçimi"** rozeti/metni göster. "Uygula" düğmelerine bağlam ekle: görünür metin "Fanı uygula" / "Gücü uygula" ya da en azından `setAccessibleName`; "Sıfırla" için "Fanı sıfırla" vb. `●` karakteri yerine `●` ikon + `accessibleName` kullan.
- **Efor:** M

#### P1-7 — Vurgu düğmelerinde beyaz metin kontrastı 3.22:1 (WCAG AA altı)
- **Sorun:** Birincil düğmeler (`#primary`) ve varsayılan dialog düğmesi (Kaydet) `#4f8cff` zemin + `#ffffff` metin, 13 px/600. Hesaplanan kontrast **3.22:1**; AA normal metin için 4.5:1 ister (13 px kalın "büyük metin" sayılmaz). Hover durumu `#6a9dff` ile **2.67:1**'e düşüyor. Bu renk aynı zamanda tüm "Uygula" düğmeleri, "Ekstraları uygula", "Kaydet", "Başlat", "Kamerayı aç" gibi ana eylemlerde kullanılıyor.
- **Kanıt:** QSS 2016–2024, 2223–2228; renk tanımı 190–194; `02-controls.png`, `05-editor-*.png` alt sağ "Kaydet" düğmesi, `04-extras-card.png`.
- **Öneri:** Dolu düğme için ayrı token: `C_ACCENT_FILL = "#2a63cf"` (beyazla **5.55:1**), hover `#2f6fe0` (**4.70:1**); `#4f8cff` yalnızca kenarlık, ikon, odak halkası ve seçili zemin vurgusu için kalsın (aktif kart kenarlığı 4.89:1, uygun). Metin/ikon düğmelerinde `#4f8cff` zaten metin olarak kullanılmıyor, sorun yok.
- **Efor:** S

#### P1-8 — Uygulama, önizleme ve ekstra geri bildirimleri iyimser ve durumsuz
- **Sorun:** Bir mod karta tıklandığında kart hemen "aktif" boyanıyor, toast `Mod: X` (başarı görünümlü) çıkıyor; oysa donanıma yazma root yardımcısı/servis üzerinden asenkron yapılıyor. Root bağlantısı yoksa `run_root` işlemi sessizce kuyruğa alıyor (2861–2869), kullanıcı pkexec'i iptal ederse ya da servis kapalıysa kart yine de "aktif" kalıyor; "uygulanıyor…" veya "uygulanamadı" durumu yok, hata yalnızca `state.json` zaman damgası değişirse toast olarak çıkıyor (3450–3469). Önizlemede "Test et (60 sn)" tıklandıktan sonra buton `Test et (60 sn) · yeniden gönder` oluyor; geri sayım, kalan süre, önizlemenin aktif olduğuna dair ana pencerede hiçbir gösterge yok (kullanıcı 60 saniyenin ne zaman biteceğini bilmiyor). "Ekstraları uygula" ise `run_root` çağrılarını gönderdikten hemen sonra `Sistem ekstraları uygulandı` toast'ı basıyor (4904–4916) — komut sonucu beklenmiyor, hata/başarısızlık kullanıcıya yansımıyor; desteklenmeyen satırlar sessizce atlanıyor.
- **Kanıt:** `select_mode` 3516–3550, `_refresh_mode_ui` 3444–3505, `_test_preview` 1787–1793 + `_preview_mode_candidate` 3552–3581, `_extras_apply` 4904–4916, `run_root` 2861–2869; `04-extras-card.png` (butonun yanında/devamında durum yok).
- **Öneri:** Mod şeridinin altına tek satırlık canlı durum çubuğu: `Uygulanıyor…` → `Uygulandı • 12:04` / `Kısmen uygulandı: …` / `Uygulanamadı: root bağlantısı yok`. Aktif kartta bekleyen durumda küçük spinner/`…`, hata durumunda `!` ikonu ve gösterge; `state.json` gelmeden "aktif" stilini "seçili, uygulanıyor" olarak ayır. Önizleme için `QTimer` ile `Önizleme: X — kalan 0:42 [Bitir]` çipi ve dialogda canlı sayaç; önizleme sürerken "Kaydet" tıklanınca önizlemenin kayda dönüşeceğini belirt. Ekstralar'da düğmeyi işlem sırasında devre dışı bırak, toast'ı `cb` sonucunda "4/5 ayar uygulandı, 1 ayar bu donanımda yok" biçiminde göster; başarısızlıkta `ok=False`.
- **Efor:** M

---

### P2 — İyileştirme

#### P2-1 — Sistem Ekstraları: yanıltıcı "Touchpad kısayolu (Fn)" etiketi, kalıcılık ve batarya kavram karmaşası
- **Sorun:** "Touchpad kısayolu (Fn)" onay kutusu, dokunmatik yüzeyin açık/kapalı olduğunu göstermez; Uniwill sürücüsünün Fn ile touchpad değiştirme işlevinin etkin olup olmadığını belirtir. Bu açıklama yalnızca kartın en altındaki 11 px soluk ipuçta ve tooltip'te var; kutunun yanında yok, bu yüzden işaretli olması "touchpad açık" gibi okunabiliyor. "Fn tuş kilidi" de ne yaptığını tek başına söylemiyor. "Ekstraları uygula" düğmesi anlık sysfs yazımı yapar; kalıcı değildir — kalıcılık için mod editörüne yönlendiren ipucu düğmenin altındadır. Aynı ekranda "Pil şarj profili" (şarj profili) ile Kontroller sayfasındaki "Batarya şarj limiti (%)" ve editördeki "Batarya" sekmesi (yalnız şarj profili) üç ayrı batarya kavramı gibi duruyor; kullanıcı hangisinin neyi kalıcı yaptığını ayırt etmekte zorlanıyor.
- **Kanıt:** `04-extras-card.png`; `EXTRA_SYSFS` 78–95, `_extras_card` 4830–4880, `_extras_refresh` 4882–4902; editör "Batarya" sekmesi 1667–1684; Kontroller "BATARYA ŞARJ LİMİTİ" 4092–4131; README 47–53 ve 94–102 terminolojiyi farklı adlarla anıyor.
- **Öneri:** Etiketleri eylem odaklı yap: **"Fn ile touchpad aç/kapat kısayolu"** + kutu altında tek satır "Dokunmatiği kapatmaz; yalnızca Fn kısayolunu açar."; "Fn tuş kilidi" → "Fn tuş davranışı kilidi (Fn+Esc)" gibi açıklayıcı ad + inline açıklama (tooltip'e güvenme). Bölüm başlığını "Hemen uygula (kalıcı değil)" yap ve editöre giden bir "Moda ekle…" bağlantısı koy; "Pil şarj profili" ibaresini her yerde aynı kullan ("Şarj profili") ve "Batarya şarj limiti (%)" ile ilişkisini tek cümleyle ayır.
- **Efor:** S

#### P2-2 — Doğrulama hataları modal kutu; ilgili sekmeye gitmiyor, boş mod kaydedilebiliyor
- **Sorun:** `_validate()` tüm hataları `QMessageBox.warning` ile gösterip `False` dönüyor; hangi sekmede olursa olsun kullanıcı aynı sekmede kalıyor, hatalı alan odaklanmıyor/vurgulanmıyor. Tasarım dokümanı (satır 268) "doğrulama anında alan altında gösterilir" diyor. Ayrıca hiçbir ayar grubu işaretli olmayan bir mod ("Seçili ayarlar" özetli) uyarısız kaydedilebiliyor.
- **Kanıt:** 1748–1781; `05-editor-*.png`; `docs/mode-profiles-design.md` 268.
- **Öneri:** Alan altına `error` özellikli `QLabel` (QSS `[error="true"] { color:#f87171; }`) ve hatalı sekmeye otomatik geçiş + `setFocus()`; mesaj kutusunu yalnızca gerçekten modal gereken durumlar için sakla. Tüm gruplar kapalıysa "Bu mod hiçbir ayarı değiştirmeyecek" uyarısı ve "Yine de kaydet" seçeneği.
- **Efor:** S

#### P2-3 — Tray menüsü: "Modlar" gömülü, EC fan Modlar içinde, Otomatik'te çözümlenen mod yok, README eski
- **Sorun:** Tray menüsünde "Modlar" alt menüsü 7. sırada (Klavye rengi/animasyonundan sonra); hızlı mod geçişi için ana menüde değil. Alt menünün sonundaki **"Fanı EC otomatiğine al"** fan sürüş biçimiyle ilgili olduğu hâlde mod listesinin içinde. Tray özet satırı Otomatik aktifken yalnızca `Mod Otomatik` yazıyor, çözümlenen modu (`→ Oyun`) göstermiyor; klavye rengi/animasyonu alt menülerinde mevcut seçim işaretli değil. README hâlâ tepsi menüsünde "fan profilleri, otomatik EC modu" olduğunu yazıyor (gerçek menüde bunlar Modlar içinde).
- **Kanıt:** `07-tray-menu.png`; kod 2753–2827 (`Modlar` 2785, EC fan 2803, özet 2721–2751); README 281–291.
- **Öneri:** Özet satırını `Mod: Otomatik → Oyun` biçiminde çözümle; "Modlar"ı menünün üstüne (Kontrol merkezini aç'ın altına) al; EC fanı Modlar'dan çıkarıp ayrı bir üst düzey "EC otomatik fan" öğesi yap; renk/animasyon alt menülerine onay işareti ekle; README'yi güncelle.
- **Efor:** S

#### P2-4 — Türkçe yazım ve terminoloji tutarsızlıkları
- **Sorun:** Görünür metinlerde yazım hataları ve terim ikizlikleri var: sayfa başlığı **"Izleme"** (kenar çubuğunda "İzleme"), **"Canli durum"**, pill'de **"baglaniyor..."**, günlükte **"hazir"**, **"Root baglantisi hazir"**; Sistem sayfası ipucu "Ayrıntılar **Günlük** sayfasına yazılır" derken kenar çubuğu ve sayfa başlığı **"Çıktı"**; "Pil" ve "Batarya" aynı kavram için karışık kullanılıyor; şarj profili adları editör/kartta "Yüksek Kapasiteli (Hızlı Şarj) / Dengeli Şarj / Sabit Mod (Yavaş Şarj)", README'de "Hızlı Şarj / Dengeli / Sabit Yavaş Şarj"; mod kartı özetlerinde ham İngilizce `powersave`, `performance` token'ları görünüyor. Başlıklarda 10–11 px (brandsub 10 px, kart başlıkları/ipuçları 11 px) küçük ve harf aralıklı.
- **Kanıt:** 2566, 2568, 2407, 5972, 2431, 6275, 5114 vs 3230–3231, 4097/4860/1667, 1674–1676/4862–4864, README 48–49, 94–102, 3369–3370; QSS 1938, 1951, 1962.
- **Öneri:** Tek seferlik Türkçe metin düzeltmesi ve küçük bir terim sözlüğü: `İzleme`, `Canlı durum`, `bağlanıyor…`, `hazır`, sayfa adı olarak `Çıktı` (ipuçlarında da `Çıktı`), cihaz için `Batarya`, durum için `Pil` (Otomatik kuralı "Pilde"); kart özetlerinde `Pil dostu / Dengeli / Performans` gibi Türkçe karşılıklar. İpucu/muted 11→12 px, kart başlığı 11→12 px, brandsub 10→11 px.
- **Efor:** S

#### P2-5 — Kısayollar ve mod etkileşimleri arayüzde görünmüyor; ilk açılış keşfi yok
- **Sorun:** `Ctrl+Alt+1..9` mod kısayolları atanıyor (3769–3785) ama kartlarda, tooltip'lerde, tray menüsünde veya bir kısayol yardım penceresinde hiçbir yerde gösterilmiyor; ayrıca kısayolun hangi moda denk geldiği mod sırasına bağlı olduğundan kopyalama/silme sonrası değişiyor. İlk açılışta mod kartlarının "tıkla → tüm ayarları uygula", sağ tık → düzenle" davranışını anlatan hiçbir ipucu yok. Aktif mod bilgisi yalnızca başlık satırının sağ ucundaki 11 px soluk "Mod: …" etiketiyle veriliyor; 1280 px'te bile gözden kaçıyor.
- **Kanıt:** `_init_shortcuts` 3282–3291, `_rebuild_mode_shortcuts` 3769–3785, tooltip 3486–3489, başlık 2574–2576; `01-monitor-modes.png` sağ üst "Mod: Son ayarlar"; tray 2785–2802'de kısayol ipucu yok.
- **Öneri:** Kart tooltip'ine `Ctrl+Alt+N` ve "Sağ tık: düzenle" satırı ekle; tray "Modlar" öğelerinde kısayolu göster; mod etiketini sayfa başlığının yanında 12–13 px bir **pill** yap ("Aktif mod: Son ayarlar" / "Otomatik → Oyun"). İzleme sayfasında bir kez gösterilen, kapatılabilir ince ipucu şeridi: "Karta tıkla → modu uygula · Sağ tık → düzenle/kopyala · Ctrl+Alt+1–9". "Hakkında" veya Çıktı sayfasında kısayol listesi.
- **Efor:** S

---

## 3. Önerilen ilk düzeltmeler (sıralı plan)

1. **Tema temeli ve kontrast (P0-1, P1-7) — en yüksek getiri, S efor.**
   Koyu `QPalette` + `QDialog/QMessageBox/QToolTip/QColorDialog` QSS kuralları; dolu düğme için yeni token `C_ACCENT_FILL="#2a63cf"` (hover `#2f6fe0`), `#4f8cff` kenarlık/odak için; `Test et (60 sn)` düğmesine opak ikincil stil; `QScrollBar:horizontal` dikey stille eşit. Doğrulama: editör screenshot'ı ve `QMessageBox` probe'u ile kontrast ≥ 4.5:1.
2. **Kontroller sayfası Fan kartı ve "Otomatik" terminolojisi (P0-2) — M.**
   "Otomatik (EC)" → "EC otomatik fan"; profil combo + `+ ⋯ ↺` satırını Fan kartından çıkar (ya kaldır ya sayfa başına "Modu uygula" bloğu yap); `auto_profile_cb`'yi kaldır; PL canlı kutularının sınırlarını `mode_caps_now()` ile hizala. Label/tooltip değişiklikleri tek dosyada.
3. **Mod kartı şeridi (P1-1, P1-2, P1-3) — M.**
   Kart ızgarası/sarmalama + `ensureWidgetVisible` (aktif ve yeni mod), `elidedText`, stilize yatay çubuk; "⋯" menü düğmesi + `CustomContextMenu`; sıfırlama onayı ve silme onayında kural etkisi; "Simge" alanını ya gerçekten çiz (renk + şekil) ya kaldır. Bu üçü birlikte ana ekranın ilk izlenimini düzeltir.
4. **Mod editörü (P1-4, P1-5, P2-2) — M.**
   9 sekmeyi 5 başlığa indir veya dikey adım listesi; `setMinimumSize(640,700)` yerine içeriğe göre boyut + ekran sınırı; `rules_only`'de sekme çubuğunu gizle; `:disabled` QSS ve tüm grubu devre dışı bırakma; alan altı hata + ilgili sekmeye geçiş.
5. **Durum, önizleme ve metin cilası (P1-8, P1-6, P2-1, P2-3, P2-4, P2-5) — M.**
   Şerit altı durum çubuğu (`Uygulanıyor…/Uygulandı/Kısmen/Uygulanamadı`), önizleme geri sayım çipi, ekstralar toast'ının callback'e taşınması; `:focus` halkaları, kartlarda `setCheckable` + `accessibleName`, bağlamlı "Uygula" adları; "Touchpad kısayolu (Fn)" ve "Izleme/Canli/Çıktı–Günlük/Pil–Batarya" metin düzeltmeleri; tray özeti `Otomatik → X`; kısayol görünürlüğü.

---

## 4. Kapsam ve doğrulama notları

- Görsellerin tamamı (`01`–`07`, editörün 9 sekmesi dahil) okunabildi ve değerlendirildi.
- `QToolTip` ve `QColorDialog` görsel olarak ayrıca doğrulanmadı; P0-1'deki palet/QSS düzeltmesi bu pencereleri de kapsayacak şekilde planlanmalı.
- Gerçek ekran okuyucu (Orca) ve klavye odak turu çalıştırılmadı; P1-6'daki bulgular QSS/kod incelemesine ve erişilebilirlik API'sinin hiç kullanılmamasına dayanıyor. Düzeltme sonrası Orca + yalnız klavye ile kısa bir doğrulama önerilir.
- Kontrast oranları WCAG 2.1 bağıl parlaklık formülüyle hesaplandı; metin genişlikleri HEAD QSS fontuyla `QFontMetrics` üzerinden ölçüldü (DejaVu Sans 13 px/600; Noto Sans kurulu ortamlarda birkaç piksel sapma olabilir, sonuç değişmez).
- Çalışma ağacındaki commit edilmemiş klavye boşta kapanma / webcam gücü değişiklikleri bu raporun kapsamı dışındadır; rapordaki satır numaraları `57f15fd` commit'ine göredir.

## 5. Sonuç

OpenMonster v1.4.0'ın ana penceresi ve mod v2 modeli sağlam bir temel sunuyor; ancak diyalogların koyu temanın dışında kalması (P0-1) ve Kontroller sayfasındaki eski fan profili kontrollerinin yeni mod sistemiyle aynı ekranda yarattığı "Otomatik" karmaşası (P0-2) kullanıcı güvenini doğrudan zedeliyor. Mod kartı şeridinin taşması, sağ tık keşfedilebilirliği, 9 sekmeli editör, devre dışı durumların görünmemesi ve klavye odak/kontrast eksikleri ise günlük kullanımda sürekli sürtünme üretiyor. İlk iki P0 ve ardından kart şeridi + editör düzeltmeleri tamamlandığında arayüz, arkasındaki yetenekli mod motoruyla aynı seviyeye çıkacak; kalan P2'ler düşük eforlu metin ve tutarlılık işleri olarak tek bir "cila" turunda kapatılabilir.

---

## 6. Düzeltme sonrası doğrulama (v1.4.1 taslak)

**İnceleme:** 28 Aralık 2026, `/tmp/opencode/ui-review-after2/` altındaki 11 görsel (1280×860 ana pencere; editör 700×760; otomatik kurallar 640×460) ve güncel `gui/monstergui.py` (7032 satır, çalışma ağacı). Ek offscreen problar: koyu palet (`QMessageBox` `Window=#0b0f16`, `WindowText=#e6edf7`), odaklı `#primary` düğme görünümü, etkin/devre dışı `QSlider` karşılaştırması, `QMessageBox` düğme metinleri. Kod değiştirilmedi.

### 6.1 Önceki bulguların durumu

| Bulgu | Durum | Kısa kanıt / not |
|---|---|---|
| P0-1 Diyaloglar açık temada | **Düzeldi** | `05-editor-*`, `06-auto-rules` tamamen koyu; "Test et (60 sn)" `secondary` stilde okunaklı; probe: `QMessageBox` koyu zemin/açık metin; `QDialog/QMessageBox/QToolTip/QColorDialog` QSS ve `dark_palette()` eklendi. |
| P0-2 Kontroller/Fan kartı + "Otomatik" karmaşası | **Düzeldi** | `02-controls`: profil combo'su ve "otomatik uygula" kutusu yok; "EC otomatik fan"; PL1/PL2 45 W, PL4 215 W; "Fanı uygula / Limiti uygula / Gücü uygula / Parlaklığı uygula"; kart altı ipucu mod kartlarına yönlendiriyor. |
| P1-1 "Simge" işlevsiz | **Düzeldi** | Kartlarda gerçek simgeler: Otomatik halka, Dengeli denge, Performans şimşek; `custom` = yıldız (Sessiz, Son ayarlar). Editördeki Simge artık sonucu görünüyor. |
| P1-2 Mod şeridi taşması | **Kısmen** | `elidedText` çalışıyor ("Perform…"), yatay çubuk koyu/stilize, ⋯ ve ipucu satırı var; ancak ilk açılışta etkin kart hâlâ sağ kenarda kırpık (aşağıda R1). |
| P1-3 Sağ tık keşfi / onaylar | **Düzeldi** | Kart başına "⋯" düğmesi + tooltip; sıfırlama ve silme onayları eklendi; silme onayı etkilenen Otomatik kurallarını listeliyor (kod 4096–4150). |
| P1-4 Editör sekmeleri / yükseklik | **Kısmen** | 5 sekme (Genel, Performans, Görüntü, Sistem, Otomatik) taşmadan sığıyor; içerik özeti ve `rules_only`'de gizli sekme çubuğu var; içerik yüksekliği hâlâ içeriğe göre değil (R6), Otomatik sekmesi IA sorunu (R7). |
| P1-5 Devre dışı durumlar | **Kısmen** | Editörde onay kutuları/açılır kutular soluk ve ayırt edilebilir (`05-editor-2`, `-3`); ancak `QSlider:disabled` yalnız metin rengini değiştiriyor, kaydırıcılar hâlâ etkin görünüyor (R2). |
| P1-6 Odak / erişilebilir durum | **Kısmen** | Kartlarda `checkable` grup, `accessibleName/Description`, `resolved` açıklaması, odak halkaları (nav, ghost, secondary, cardMenu, modeCard, dialog default) var; `#primary` düğmelerde odak yok (R3), ⋯ adları bağlamsız (R8). |
| P1-7 Vurgu kontrastı | **Düzeldi** | `#2a63cf` + beyaz = 5.55:1; hover `#2f6fe0` = 4.70:1; secondary koyu zeminli. |
| P1-8 Geri bildirim | **Büyük ölçüde** | Mod durum çubuğu ("Seçili mod…", "Mod uygulanıyor…", "✓ … uygulandı • saat", hata), önizleme sayacı, callback'li ekstralar toast'ı eklendi; root bağlanmazsa "Mod uygulanıyor…" zaman aşımına/başarısızlığa geçmiyor (küçük kalan). |
| P2-1 Ekstralar etiketleri | **Büyük ölçüde** | "Fn touchpad kısayolu (dokunmatiği kapatmaz)", "Fn tuş davranışı kilidi (Fn+Esc)", "Hemen uygula (kalıcı değil)" iyi; ipuçtaki eski sekme adları düzeltilmeli (R4). |
| P2-2 Doğrulama | **Düzeldi** | Modal uyarı yerine üstte `error` satırı, ilgili sekmeye geçiş ve odak; boş mod için "hiçbir ayarı değiştirmiyor" uyarısı. |
| P2-3 Tray | **Düzeldi** | Modlar üstte, "EC otomatik fan" ayrı üst öğe, renk/animasyon işaretleri, `Otomatik → çözümlenen` özeti, `Ctrl+Alt+N` görünür. |
| P2-4 Türkçe / terminoloji | **Büyük ölçüde** | "İzleme", "Canlı durum", tray özeti, Türkçe governor etiketleri ("Düşük güç", "Performans") düzeltildi; Klavye kartındaki "Parlaklık" düğmesi hâlâ bağlamsız (R8). |
| P2-5 Keşfedilebilirlik | **Büyük ölçüde** | İpucu satırı ("Karta tıkla → … Sağ tık / ⋯ … Ctrl+Alt+1–9"), tooltip'lerde kısayol, tray'de kısayol sütunu var. |

**Yeni P0 bulgusu yok.** P0-1, P0-2 ve P1-1, P1-3, P1-7 tamamen kapandı.

### 6.2 Kalan ve yeni bulgular

- **R1 — P1 (P1-2 kalanı): İlk açılışta etkin mod kartı hâlâ görünür alanda değil.** `01-monitor-modes.png`: etkin "Son ayarlar" kartının yalnız sol ~40 px'i sağ kenarda görünüyor, kaydırma çubuğu en solda; oysa üstte "Son ayarlar" pill'i ve altta "Seçili mod: Son ayarlar" yazıyor. `_scroll_mode_into_view` yalnız `_rebuild_mode_cards` sonunda `QTimer.singleShot(0, …)` ile çağrılıyor (3747); pencere gösterilip yerleşim oturduktan sonra (showEvent / ilk resize) tekrar çağrılmıyor. *Öneri:* `showEvent`/ilk `resizeEvent` sonrası bir kez `ensureWidgetVisible` veya `QTimer.singleShot(150, …)`; uzun vadede kartları 2 satıra sarma. **S**
- **R2 — P1 (P1-5 kalanı): Devre dışı kaydırıcılar etkin görünüyor.** `03-system.png`: "v4l2-ctl bulunamadı; webcam denetimi devre dışı" olmasına rağmen 6 kaydırıcı parlak mavi, beyaz tutamaçlı. QSS'te `QSlider:disabled { color: #63718a; }` yalnız yazı rengini değiştiriyor; `sub-page`/`handle` kurallarında `:disabled` yok; offscreen probda etkin ve devre dışı kaydırıcı birebir aynı çiziliyor. *Öneri:* `QSlider::sub-page:horizontal:disabled { background:#26313f; }`, `QSlider::handle:horizontal:disabled { background:#63718a; }`, groove'u soluklaştır. **S**
- **R3 — P1 (P1-6 kalanı): `#primary` düğmelerde klavye odak halkası yok.** QSS'te `QPushButton#primary` `border: none` (2172–2181) ve `#primary:focus` kuralı yok; genel `QAbstractButton:focus` kuralı ID seçicisi tarafından eziliyor. Prob: odaklı "Kaydet" `#primary` düğmesi halkasız. *Öneri:* `QPushButton#primary:focus { border: 2px solid #9cc2ff; }` (ve gerekirse padding'i 2 px azaltarak zıplamayı önle). **S**
- **R4 — P2 (yeni regresyon, P2-1 devamı): Ekstralar kartı eski sekme adlarına yönlendiriyor.** `04-extras-card.png` ve kod 5310: "mod editörünün **Ekstralar/Batarya** sekmelerini kullanın" — editörde artık yalnız **Sistem** sekmesi var. Aynı touchpad açıklaması kart altındaki ipuçta bir kez daha tekrarlanıyor. *Öneri:* "mod editörünün **Sistem** sekmesini kullanın"; alt ipucunu kısalt. **S**
- **R5 — P2 (yeni görünürlük): Onay/uyarı kutularının düğmeleri İngilizce.** Koyu tema düzeltmesiyle görünür olan `QMessageBox` düğmeleri "&Yes / &No / OK" (prob doğruladı); silme/sıfırlama onayları Türkçe arayüzde İngilizce düğmeli. *Öneri:* `setButtonText` ile "Sil / Vazgeç", "Sıfırla / Vazgeç", "Tamam" veya Qt Türkçe çeviricisi. **S**
- **R6 — P2 (P1-4 kalanı): Editör açılış yüksekliği hâlâ büyük.** `resize(min(760, 0.72w), min(780, 0.82h))` (1396–1401) → 1080p'de ~780 px; `05-editor-0`, `-3`, `-4`'te 350–400 px boş alan (görseller 760 px yüksekliğe zorlanmış olsa da kod aynı sonucu verir). *Öneri:* içeriğe göre boyut (`adjustSize`/~600 px başlangıç), uzun "Performans" sekmesinde iç kaydırma kalsın. **S–M**
- **R7 — P2 (IA): Her mod editöründe global "Otomatik" sekmesi.** `05-editor-4-otomatik.png` "Oyun" modu düzenlenirken AC/pil/oyun kuralları gösteriliyor; üstteki özet yalnız "Fan, Güç, CPU, Ekran" diyor. Kullanıcı bu kuralların o moda ait olduğunu sanabilir; kaydetmek global kuralları da yazar. *Öneri:* sekmeyi "Otomatik mod kuralları (tüm modlar)" yap veya yalnız Otomatik kartı menüsünden aç. **S**
- **R8 — P2 (P1-6 kalanı): Bağlamsız erişilebilir adlar.** Kartlardaki tüm "⋯" düğmeleri `accessibleName="Mod menüsü"`; Klavye kartındaki birincil düğme görünürde "Parlaklık" ve `accessibleName` atanmamış (4386–4391). *Öneri:* `f"Mod menüsü: {name}"` ve `"Klavye parlaklığını uygula"`. **S**
- **R9 — P2 (yeni düzen regresyonu): İzleme sayfasında batarya ve güç kartları ilk görünümden çıktı.** Şerit üstüne eklenen durum + ipucu satırları (~60 px) nedeniyle 1280×860'ta `01-monitor-modes.png` yalnız 6 göstergeyi gösteriyor; eski sürümde altta görünen BATARYA ve GÜÇ LİMİTLERİ kartları artık kaydırma gerektiriyor. *Öneri:* durum ve ipucu satırını tek satırda birleştir veya ipucunu kapatılabilir yap; şerit yüksekliğini 104–108 px'e çek. **S**

### 6.3 Sonuç

Düzeltme turu ana hedefleri büyük ölçüde tutturdu: koyu tema diyalogları, kontrast, Kontroller sayfasındaki kavram karmaşası, kart simgeleri, menü keşfi, tray ve editör bilgi mimarisi belirgin şekilde iyileşti; yeni P0 yok. Bir sonraki kısa turda R1–R3 (etkin kartın ilk açılışta görünmesi, devre dışı kaydırıcı stili, `#primary` odak halkası) ve S eforlu R4–R9 metin/boyut düzeltmeleri kapatılırsa önceki rapordaki P1'lerin tamamı kapanmış olur.

---

## 7. Sekmeli Kontroller/Sistem ve ikon doğrulaması (v1.4.2 taslak)

**İnceleme:** 28 Aralık 2026; `/tmp/opencode/ui-review-tabs2/` altındaki 10 görsel (01-monitor, 4 Kontroller sekmesi, 4 Sistem sekmesi, 04-sidebar) ve güncel `gui/monstergui.py` (QSS, `nav_icon`, `_add_scroll_tab`, `_init_section_tab`). Kod değiştirilmedi.

### 7.1 Sidebar ikonları
- **Doğrulandı, düzeldi.** `04-sidebar.png`: altı ikon da (İzleme, Kontroller, Sistem, Temizlik, Güncelleme, Çıktı) 22×22 mantıksal tuval içinde tam ve kesilmeden görünüyor; metin hizası ve çizgi kalınlıkları tutarlı. 44×44 @2x + `iconSize=22` çözümü doğru sonuç vermiş.

### 7.2 Sekmeli düzen değerlendirmesi
- **Hiyerarşi ve keşfedilebilirlik:** Sayfa başlığı → sekmeye göre değişen alt başlık → ikonlu sekmeler → kart sırası net; seçili sekme metni/ikonu `#9cc2ff`, diğerleri soluk; tooltip ve son sekmenin hatırlanması çalışıyor. 4 sekme 1280 px'te ~600 px, 880 px minimumda ~636 px içerikte taşmadan sığıyor.
- **Kontroller:** Sıra mantıklı (Soğutma → Performans → Işık & Ekran → Batarya). "Pil şarj profili"nin Sistem'den Batarya'ya taşınması kavramsal olarak doğru; "Limiti uygula"/"Profili uygula" ayrımı net. Batarya ve Performans sekmeleri dengeli; Soğutma tek kartla seyrek.
- **Sistem:** 4 sekme iyi bölünmüş. Depolama'daki 3×220 px kart satırı dengeli; Webcam kartı viewport'a rahat sığıyor ve devre dışı kaydırıcılar artık gri (R2 doğrulandı); Ekstralar ve Araçlar sade.
- **Boş alan / kart yükseklikleri:** Tek kartlı sekmelerde kart ~1010 px'e yayılıyor ve alt yarı tamamen boş (Soğutma, Ekstralar). İki kolonlu sekmelerde eşit satır yüksekliği kısa kartlarda iç boşluk üretiyor: Performans'ta "CPU Güç Limitleri" kartında ~70 px, Işık & Ekran'da "Ekran" kartında ~120 px. Depolama'daki sabit 220 px yükseklik iyi çalışıyor; diğer sekmelerde de içerik yüksekliğine oturan kartlar daha derli toplu durur.
- **İkon tutarlılığı:** Sekme ikonları sidebar ailesiyle uyumlu (fan, gösterge, güneş, pil, disk, webcam, kaydırıcı, anahtar). Tek anlam çakışması: "Ekstralar" sekmesi, sidebar'daki "Kontroller" ile aynı üç kaydırıcı ikonunu kullanıyor.

### 7.3 Yeni regresyonlar ve kalan notlar
- **Y1 — P2 (yeni, görünür etiket): "Işık & Ekran" sekmesi "Işık _Ekran" olarak çiziliyor.** `addTab(..., "Işık & Ekran")` (satır 4553) içindeki `&` Qt tarafından mnemonic işareti sayılıyor ve alt çizgiye dönüşüyor; `02-controls-2-Işık__Ekran.png`'de "Işık _Ekran" görünüyor. *Öneri:* etiketi **"Işık ve Ekran"** yap veya mnemonic istemiyorsan **"Işık && Ekran"** kullan. **S**
- **Y2 — P2 (yeni, boş alan dengesi):** Tek kartlı sekmelerde aşırı geniş kart + boş alt yarı, iki kolonlu sekmelerde eşit yükseklik yüzünden kart içi ölü alan var (7.2). *Öneri:* tek kartlı sekmelerde karta `setMaximumWidth(760–820)` ve sola hizalama; iki kolonlu ızgarada kartlara dikey `QSizePolicy.Maximum` verip içeriğe göre yükseklik (veya kısa karta anlamlı ikinci satır: Ekran → AC/Pil parlaklıkları, Güç → anlık PL1/PL2 W). **S–M**
- **Y3 — P2 (kalan): Toast kart içeriğinin üstüne biniyor.** Konum hâlâ `y = height × 0.36` (3016–3017). Dört görselde "Güncelleme yok; sürümünüz güncel" toast'ı Webcam önizlemesi, Ekstralar ipucu, Batarya ve Araçlar kartlarının üzerinde. *Öneri:* toast'ı başlık altına (sağ üst) veya sağ alta taşı; `Qt.WidgetAttribute.WA_TransparentForMouseEvents` ekle. **S**
- **Y4 — P3 (kopya):** Ekstralar başlığındaki "Pil şarj profili Batarya sekmesine taşındı." göç notu gibi duruyor → "Pil şarj profili Batarya sekmesindedir."; kart altındaki touchpad cümlesi etiketi ("dokunmatiği kapatmaz") tekrar ediyor, tek satıra indirilebilir. **S**
- **Y5 — P3 (düşük):** "Ekstralar" sekme ikonu yerine toggle/list ikonu anlam ayrımını netleştirir. `01-monitor.png`'de mod şeridinin iki ucu başlıksız yarım kart gösteriyor (kaydırmanın göstergesi olarak kabul edilebilir; kenar fade'i okunabilirliği artırır); altta BATARYA / GÜÇ LİMİTLERİ kartlarının yalnız başlıkları görünüyor, değerler hâlâ kaydırmada (R9 artığı).

### 7.4 Önceki R1–R9 durumu
R1 (etkin kart görünürlüğü: `showEvent` + gecikmeli tekrar deneme), R2 (devre dışı kaydırıcı stili), R3 (`#primary:focus`), R4 (Sistem sekmesi metni), R6 (editör yüksekliği %58 / en fazla 640 px), R7 ("Otomatik kurallar" sekme adı), R8 (bağlamlı `accessibleName`'ler) ve R5 (`ask_confirm` / `show_message` ile Türkçe düğmeler) **kapandı**. R9 kısmen: kart başlıkları ilk görünümde ama değerler ekran altında.

### 7.5 Sonuç
Sidebar ikon kırpılması tamamen düzeldi; sekmeli Kontroller/Sistem düzeni önceki tek uzun sayfalara göre belirgin şekilde daha taranabilir ve ilk bakışta anlaşılır. Yeni P0/P1 yok. Kalan işler düşük eforlu: Y1 etiket düzeltmesi, Y2 kart genişlik/yükseklik politikası, Y3 toast konumu ve Y4–Y5 kopya/ikon cilası.
