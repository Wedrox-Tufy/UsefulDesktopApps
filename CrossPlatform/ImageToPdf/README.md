# Image to PDF (Windows + macOS)

Birden fazla görseli **istediğin sırayla** tek bir PDF dosyasında birleştiren masaüstü uygulaması. Görselleri
pencereye sürükle, sırayı sürükleyerek ayarla, gerekirse döndür, **PDF oluştur**'a bas. İnternet, hesap veya
sunucu gerektirmez; dosyaların bilgisayarından çıkmaz.

![Ana pencere](docs/screenshot.png)

## Özellikler

- **Kolay ekleme:** *Görsel ekle* düğmesi, Finder/Gezgin'den sürükle-bırak (klasör de bırakılabilir),
  macOS'ta *Birlikte Aç* / Dock simgesine bırakma, Windows'ta *Sağ tık › Gönder › Image to PDF*.
- **Sıralama:** Küçük resimleri sürükleyerek, *Öne al / Arkaya al / En başa / En sona* komutlarıyla ya da
  *Sırala* menüsüyle (ada göre A→Z / Z→A, değiştirilme tarihine göre, ters çevir). Her sayfanın numarası
  küçük resminin üzerinde görünür. Birden çok sayfa seçilip birlikte taşınabilir.
- **Döndürme:** Sola/sağa 90°. Telefon fotoğraflarının EXIF yönü otomatik uygulanır (fotoğraf, galeride nasıl
  görünüyorsa PDF'te de öyle görünür).
- **Sayfa ayarları:** A4, A3, A5, Letter, Legal ya da *görselin kendi boyutu*; otomatik/dikey/yatay yön;
  kenar boşluğu (yok, 5, 10, 20 mm). Sağdaki önizleme seçili görselin sayfada nasıl duracağını gösterir.
- **Kalite:**
  - *Orijinal (kayıpsız):* JPEG'ler hiç yeniden sıkıştırılmadan bayt bayt gömülür; PNG/TIFF/BMP/GIF kayıpsız
    eklenir. Döndürme bile pikselleri değiştirmez (PDF dönüşüm matrisiyle yapılır).
  - *Yüksek (en çok 3000 px)* ve *Küçük dosya (en çok 1600 px)*: Görseller küçültülüp JPEG olarak sıkıştırılır;
    e-postayla göndermek ya da bir siteye yüklemek için.
- **Biçimler:** JPEG, PNG, HEIC/HEIF (iPhone), WebP, TIFF (çok sayfalı TIFF'in her sayfası ayrı sayfa olur),
  BMP, GIF ve Pillow destekliyorsa AVIF. Saydam alanlar beyaz zemine oturur.
- **Arayüz donmaz:** Küçük resimler ve PDF arka planda üretilir; uzun işlemler iptal edilebilir. PDF önce geçici
  dosyaya yazılır; iptal ya da hata olursa yarım dosya kalmaz, var olan dosya bozulmaz.
- Ayarlar (sayfa boyutu, yön, kenar boşluğu, kalite, son klasörler, pencere boyutu) hatırlanır.

## Kısayollar

| | Windows | macOS |
|---|---|---|
| Görsel ekle | `Ctrl+O` | `⌘O` |
| PDF oluştur | `Ctrl+S` | `⌘S` |
| Seçili sayfaları kaldır | `Del` / `Backspace` | `⌫` |
| Sola / sağa döndür | `Ctrl+L` / `Ctrl+R` | `⌘L` / `⌘R` |
| Bir öne / bir arkaya al | `Ctrl+↑` / `Ctrl+↓` | `⌘↑` / `⌘↓` |
| En başa / en sona taşı | `Ctrl+Shift+↑` / `Ctrl+Shift+↓` | `⌘⇧↑` / `⌘⇧↓` |
| Tümünü seç | `Ctrl+A` | `⌘A` |

Küçük resimlere sağ tıklayınca aynı komutlar ve *Dosyayı klasörde göster* çıkar.

## Kurulum (son kullanıcı)

Paketleri [Releases](https://github.com/Wedrox-Tufy/UsefulDesktopApps/releases) sayfasından indir (`image-to-pdf-v…` etiketli en son sürüm).
Kurduktan sonra yeni sürümler kendiliğinden gelir (bkz. [Güncellemeler](#güncellemeler)).

### Windows
- `ImageToPdf-<sürüm>-windows-setup.exe`: Yönetici izni istemeyen, kullanıcıya özel kurulum
  (`%LOCALAPPDATA%\Programs\ImageToPdf`). Başlat menüsü kısayolu; isteğe bağlı masaüstü kısayolu ve
  *Gönder* menüsü girişi (Gezgin'de görselleri seç › sağ tık › *Gönder* › *Image to PDF*).
- `ImageToPdf-<sürüm>-windows-portable.zip`: Kurulumsuz; klasörü açıp `ImageToPdf.exe`'yi çalıştır.

### macOS
`ImageToPdf-<sürüm>-macos.dmg` dosyasını aç, uygulamayı **Applications** klasörüne sürükle.

- Paket Apple Developer kimliğiyle imzalanmadığı için ilk açılışta Finder'da uygulamaya **sağ tık › Aç** de
  (ya da *Sistem Ayarları › Gizlilik ve Güvenlik › Yine de Aç*).
- Finder'da görselleri seçip *sağ tık › Birlikte Aç › Image to PDF* diyebilir ya da Dock simgesine
  bırakabilirsin. Özel bir izin gerekmez.

## Güncellemeler

- Uygulama açılışta (son denetimden 24 saat geçtiyse) GitHub'daki son sürümü arka planda denetler ve indirir.
  Hazır olunca durum çubuğunda *Kapatınca vX kurulacak* yazar; güncelleme sen uygulamayı kapatınca kurulur,
  çalışmanın ortasında hiçbir şey kesilmez. *Yardım › Şimdi güncelle* hemen kapatıp kurar. İndirme
  bitmeden kapatırsan ya da başka bir pencere hâlâ açıksa güncelleme sonraki açılışta beklemeden hazırlanır
  (bitmiş indirme yeniden kullanılır).
- *Yardım › Güncellemeleri otomatik denetle* ile kapatılabilir; *Yardım › Güncellemeleri denetle…* her zaman
  çalışır. Başka bir ImageToPdf penceresi açıksa kurulum son pencere kapanınca yapılır.
- **Gizlilik:** İnternete yalnızca bu sürüm denetimi için bağlanır (istekte uygulama adı ve sürümü dışında
  bilgi yoktur). Görsellerin ve PDF'lerin hiçbiri internete gönderilmez.
- Taşınabilir zip'ten çalışırken kendiliğinden kurulmaz; *Yardım › Güncelle (vX)* Releases sayfasını açar.

## Komut satırı

Aynı uygulama, `--output` verilirse arayüz açmadan dönüştürür (dosyalar verilen sırayla; klasörler ada göre):

```bash
ImageToPdf foto1.jpg foto2.heic tarama.tiff -o belge.pdf --page-size A4 --margin 10 --quality high
```

Seçenekler: `--page-size {A3,A4,A5,Letter,Legal,image}`, `--orientation {auto,portrait,landscape}`,
`--margin <mm>`, `--quality {original,high,small}`, `--title <başlık>`. `--output` olmadan verilen dosyalar
arayüzde listeye eklenir.

## Geliştirme

Gereksinim: Python 3.11+ (CI 3.12 kullanır).

```bash
cd CrossPlatform/ImageToPdf
python -m pip install -r requirements-dev.txt
python launcher.py                    # ya da: PYTHONPATH=src python -m image_to_pdf
```

Linux'ta da geliştirme amaçlı çalışır; hedef platformlar Windows ve macOS'tur.

### Mimari

```
src/image_to_pdf/
├── app.py              # giriş noktası: arayüz, komut satırı, macOS dosya açma olayları, CI duman testi
├── core/               # Qt'den bağımsız iş mantığı
│   ├── images.py       # Pillow ile okuma (HEIC: pillow-heif), PDF'e gömülecek veriyi üretme
│   ├── orientation.py  # EXIF yönü + kullanıcı döndürmesi → PDF dönüşüm matrisi (kayıpsız döndürme)
│   ├── layout.py       # sayfa boyutu/yön/kenar boşluğu seçenekleri ve görselin sayfaya yerleşimi
│   ├── pdf_writer.py   # bağımlılıksız, akış halinde yazan küçük PDF yazıcısı
│   ├── converter.py    # sıralı sayfaları PDF'e dönüştürme (ilerleme, iptal, atomik kayıt)
│   └── files.py        # klasör açma, doğal sıralama ("foto2" < "foto10")
└── ui/                 # PySide6 arayüzü
    ├── main_window.py  # pencere, menüler, araç çubuğu, ayarlar
    ├── image_list.py   # sürükle-bırakla sıralanan küçük resim ızgarası
    ├── page_preview.py # sayfa önizlemesi
    ├── thumbnails.py   # arka planda küçük resim üretimi
    ├── worker.py       # arka planda PDF oluşturma
    └── icons.py        # kodla çizilen simgeler
```

PDF'i doğrudan yazmak (img2pdf/reportlab yerine) JPEG'leri yeniden sıkıştırmadan gömmeyi, PNG verisini PNG
öngörücüsüyle (küçük dosya) taşımayı ve yüzlerce sayfayı belleği doldurmadan akış halinde yazmayı sağlar.

### Testler

```bash
python -m pytest -v
```

- `tests/unit`: Yön dönüşümleri, sayfa yerleşimi, görsel kodlama (JPEG/PNG/HEIC/WebP/TIFF/CMYK/16-bit/1-bit),
  PDF yazıcı ve dönüştürme, komut satırı. Üretilen PDF'ler **pypdfium2 ile render edilip** piksel düzeyinde
  doğrulanır (ör. 8 EXIF yönü × 4 döndürme × 2 kalite için sonucun bir fotoğraf görüntüleyicisiyle aynı olması).
- `tests/integration`: Ana pencere (ekleme, sürükle-bırak ile sıralama, taşıma, döndürme, sıralama, önizleme,
  ayarların hatırlanması, uçtan uca PDF oluşturma ve hata bildirimi), Qt ekransız modda.

### Derleme ve dağıtım

```bash
python build.py
```

| Platform | Çıktı (`dist/`) |
|---|---|
| Windows | `ImageToPdf/` (taşınabilir), `…-windows-portable.zip`, `…-windows-setup.exe` ([Inno Setup 6](https://jrsoftware.org/isinfo.php) kuruluysa) |
| macOS | `ImageToPdf.app` (ad-hoc imzalı), `…-macos.dmg` |

PyInstaller yapılandırması `ImageToPdf.spec`, Windows kurulum betiği `packaging/windows/ImageToPdf.iss`
dosyasındadır. Her platform kendi paketini kendi üzerinde üretir (çapraz derleme yoktur).

Her push'ta `.github/workflows/crossplatform-image-to-pdf.yml` Windows ve macOS'ta ayrı ayrı: testleri çalıştırır →
paketleri üretir → `scripts/smoke_test.py` ile **paketlenmiş uygulamayı** gerçek JPEG (EXIF yönlü), PNG, HEIC ve
çok sayfalı TIFF dosyalarıyla hem komut satırından hem arayüzden çalıştırıp ürettiği PDF'leri doğrular →
paketleri indirilebilir artifact olarak yükler.

**Resmi dağıtım için (isteğe bağlı):** macOS'ta Developer ID ile imzalama + notarization
(`codesign --options runtime`, `xcrun notarytool`), Windows'ta Authenticode imzası (`signtool`) eklenmesi
SmartScreen/Gatekeeper uyarılarını kaldırır.

## Bilinen sınırlamalar

- Aynı anda eklenen dosyalar ada göre (doğal) sıralanarak eklenir; çünkü Finder/Gezgin seçim sırasını
  güvenilir biçimde iletmez. Sonrasında sıra serbestçe değiştirilebilir.
- Animasyonlu GIF/WebP'nin yalnızca ilk karesi kullanılır.
- Renk profilleri (ICC) PDF'e taşınmaz; geniş gamlı (Display P3) fotoğraflarda renkler biraz soluk görünebilir.
- *Orijinal* kalitede HEIC/AVIF gibi PDF'e doğrudan gömülemeyen biçimler %95 kaliteli JPEG'e çevrilir.
