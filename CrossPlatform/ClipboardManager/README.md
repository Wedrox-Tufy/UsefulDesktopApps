# Clipboard Manager (Windows + macOS)

Kopyaladığın metinleri arka planda saklayan, tek kısayolla açılan, hızlı ve gizlilik odaklı bir pano geçmişi
yöneticisi. Windows'ta sistem tepsisinde, macOS'ta menü çubuğunda yaşar; hesap veya sunucu gerektirmez. İnternete
yalnızca yeni sürüm olup olmadığını denetlemek için bağlanır (kapatılabilir); pano içeriği asla gönderilmez.

![Geçmiş penceresi](docs/popup.png)

## Özellikler

- **Otomatik kayıt:** Kopyalanan metinler algılanır ve en yenisi en üstte olacak şekilde saklanır.
- **Mükerrer kayıt yok:** Aynı metni yeniden kopyalayınca mevcut kayıt en üste taşınır.
- **Kalıcı geçmiş:** Uygulama ya da bilgisayar yeniden başlasa da geçmiş korunur (yerel, şifreli SQLite).
- **Hızlı seçim penceresi:** Arama, yön tuşlarıyla gezinme, Enter/fare ile seçip **etkin uygulamaya doğrudan yapıştırma**.
- **Sabitleme ve silme:** Sık kullanılan içerikleri sabitle; sabitlenenler kapasite/süre temizliğinden etkilenmez.
- **25 kayıt sınırı:** En fazla 25 sabitlenmemiş kayıt tutulur; sınır aşılınca en eski sabitlenmemiş kayıtlar
  silinir (sınır ayarlardan 5–25 arasında düşürülebilir). Sabitlenmiş kayıtlar bu sayıya dahil değildir.
- **Toplu temizleme:** *Sabitlenenler hariç temizle* tüm sabitlenmemiş kayıtları tek seferde siler;
  *Tümünü temizle* sabitlenenler dahil her şeyi siler. Geçmiş penceresinden, tepsi/menü çubuğu menüsünden ve
  Ayarlar › Geçmiş sekmesinden erişilir, her zaman onay ister.
- **Ayarlar:** Kısayol, en fazla kayıt sayısı, saklama süresi, oturum açılışında başlatma, açık/koyu/sistem teması,
  geçmişi temizleme, takibi duraklatma, hariç tutulan uygulamalar.
- **Gizlilik:** Şifre yöneticilerinin ve işletim sisteminin "gizli" olarak işaretlediği içerikler kaydedilmez;
  içerikler diskte AES-256-GCM ile şifrelenir; pano içeriği hiçbir zaman dışarı gönderilmez.
- **Otomatik güncelleme:** Yeni sürümler arka planda indirilip geçmiş penceresi kapalıyken kurulur; uygulama
  kendiliğinden yeniden açılır. Ayarlar'dan kapatılabilir.

## Kısayollar

| | Windows | macOS |
|---|---|---|
| Geçmişi aç / kapat (varsayılan, değiştirilebilir) | `Ctrl+Shift+V` | `⌃⌘V` (Control+Command+V) |
| Kayıtlar arasında gezin | `↑` `↓` `PageUp` `PageDown` | `↑` `↓` `PageUp` `PageDown` |
| Seçili kaydı yapıştır | `Enter` veya tıklama | `↩` veya tıklama |
| N. kaydı yapıştır | `Ctrl+1` … `Ctrl+9` | `⌘1` … `⌘9` |
| Sabitle / sabitlemeyi kaldır | `Ctrl+P` | `⌘P` |
| Sil | `Del` (arama kutusunda imleç sondayken) | `⌘⌫` |
| Yalnızca sabitlenenler | `Tab` | `⇥` |
| Sabitlenenler hariç temizle (onay için iki kez basın) | `Ctrl+Shift+Del` | `⌘⇧⌫` |
| Ayarlar | `Ctrl+,` | `⌘,` |
| Kapat | `Esc` | `esc` |

Satırın üzerine gelince görünen raptiye ve × düğmeleri ile sağ tık menüsü de aynı işleri yapar. Pencere
başlığındaki **Temizle** düğmesine ilk basışta "Onayla (N)" görünür; 4 saniye içinde tekrar basılırsa
sabitlenmemiş N kayıt silinir, başka bir tuşa basmak onayı iptal eder.

**Neden macOS'ta ⌃⌘V?** `⌘⇧V` birçok uygulamada (Chrome, Slack, Google Docs) "biçimsiz yapıştır" için,
`⌘⇧C` Chrome geliştirici araçlarında, `⌥⌘V` Finder'da "taşı" için kullanılır. `⌃⌘V` sistem ve yaygın
uygulama kısayollarıyla çakışmaz.

**Çakışma kontrolü:** Kısayol değiştirilirken (1) değiştiricisiz/yalnızca Shift'li kombinasyonlar, (2) işletim
sisteminin ayırdığı kısayollar (`Win+V`, `⌘Space` …) ve (3) yaygın uygulama kısayolları (`Ctrl+C`, `⌘V` …)
reddedilir; riskli olanlar için uyarı gösterilir. Kısayol başka bir uygulama tarafından zaten kullanılıyorsa
işletim sistemi bunu bildirir; uygulama önceki kısayolu korur ve kullanıcıyı uyarır.

## Kurulum (son kullanıcı)

Paketleri [Releases](https://github.com/Wedrox-Tufy/UsefulDesktopApps/releases) sayfasından indir (`clipboard-manager-v…` etiketli en son sürüm).
Kurduktan sonra yeni sürümler kendiliğinden gelir (bkz. [Güncellemeler](#güncellemeler)).

### Windows
- `ClipboardManager-<sürüm>-windows-setup.exe`: Yönetici izni istemeyen, kullanıcıya özel kurulum
  (`%LOCALAPPDATA%\Programs\ClipboardManager`). Başlat menüsü kısayolu ve isteğe bağlı "Windows ile başlat".
- `ClipboardManager-<sürüm>-windows-portable.zip`: Kurulumsuz; klasörü açıp `ClipboardManager.exe`'yi çalıştır.

Uygulama tepside görünmüyorsa saatin yanındaki `^` okuna tıkla. Tepsi simgesine tıklamak geçmişi açar.

### macOS
`ClipboardManager-<sürüm>-macos.dmg` dosyasını aç, uygulamayı **Applications** klasörüne sürükle.

- Paket Apple Developer kimliğiyle imzalanmadığı için ilk açılışta Finder'da uygulamaya **sağ tık › Aç** de
  (ya da *Sistem Ayarları › Gizlilik ve Güvenlik › Yine de Aç*).
- **Erişilebilirlik izni:** Seçilen içeriği diğer uygulamaya *otomatik yapıştırmak* için gereklidir
  (*Sistem Ayarları › Gizlilik ve Güvenlik › Erişilebilirlik*). İlk yapıştırmada uygulama bunu açıklar ve
  ayarları açar. İzin verilmezse içerik yine panoya kopyalanır; `⌘V` ile yapıştırabilirsin.
  Genel kısayol ve pano takibi için izin **gerekmez**.
- Uygulama Dock'ta görünmez; menü çubuğundaki pano simgesinden yönetilir.

## Güncellemeler

- Uygulama açıldıktan 1 dakika sonra ve sonra günde bir kez GitHub'daki son sürümü denetler. Yeni sürüm varsa
  arka planda indirir, imzasını ve SHA-256 özetini doğrular; geçmiş penceresi kapalıyken kurar ve kendini
  yeniden açar. Geçmiş, ayarlar ve "Windows ile başlat" seçimi korunur.
- *Ayarlar › Güncellemeleri otomatik denetle ve kur* ile kapatılabilir; tepsi/menü çubuğu menüsündeki
  **Güncellemeleri denetle…** her zaman çalışır.
- Taşınabilir zip'ten çalışırken ya da uygulama klasörüne yazma izni yoksa kendiliğinden kurulmaz; menüde
  **Güncelle (vX)** görünür ve Releases sayfasını açar.
- macOS'ta güncelleme `.app`'i yenisiyle değiştirir; uygulama hep aynı sertifikayla imzalandığı için
  Erişilebilirlik izni ve Anahtar Zinciri erişimi korunur.

## Gizlilik ve güvenlik

| Konu | Nasıl ele alınıyor |
|---|---|
| Ağ | Yalnızca güncelleme kontrolü için GitHub'a bağlanır (günde en fazla bir kez; istekte uygulama adı ve sürümü dışında bilgi yoktur). Ayarlar'dan kapatılabilir. Pano verisi asla gönderilmez; telemetri yoktur. |
| Diskte saklama | İçerik ve kaynak uygulama bilgisi AES-256-GCM ile şifrelenir. Anahtar Windows Credential Manager'da / macOS Anahtar Zinciri'nde tutulur. Anahtar deposuna erişilemezse anahtar yalnızca kullanıcının okuyabildiği bir dosyaya yazılır (günlüğe not düşülür). |
| Tekilleştirme | Aynı içeriği tanımak için anahtarlı HMAC kullanılır; düz özet tutulmaz. |
| Silme | SQLite `secure_delete` açıktır; toplu temizleme sonrası veritabanı ayrıca sıkıştırılır (`VACUUM`). |
| Hassas içerik | Windows: `ExcludeClipboardContentFromMonitorProcessing`, `Clipboard Viewer Ignore`, `CanIncludeInClipboardHistory=0`. macOS: `org.nspasteboard.ConcealedType`, `TransientType`, `AutoGeneratedType` (nspasteboard.org). İşaretli içerik okunmaz bile. |
| Hariç uygulamalar | Varsayılan olarak yaygın şifre yöneticileri; *Ayarlar › Gizlilik* bölümünden eklenip çıkarılabilir (Windows: `chrome.exe`, macOS: `com.google.Chrome`). |
| Günlük | Günlük dosyasına pano içeriği asla yazılmaz. |
| Duraklatma | Tepsi menüsünden 15 dk / 1 saat / 8 saat ya da süresiz. Duraklatılmışken kopyalananlar devam edince de kaydedilmez. |

Veri konumları: Windows `%APPDATA%\ClipboardManager`, macOS `~/Library/Application Support/ClipboardManager`.
Kaldırınca geçmiş silinmez; tamamen silmek için önce *Tümünü temizle*, ardından
bu klasörü sil.

## Geliştirme

Gereksinim: Python 3.11+ (CI 3.12 kullanır).

```bash
cd CrossPlatform/ClipboardManager
python -m pip install -r requirements-dev.txt
python -m clipboard_manager --debug        # src klasöründen çalıştırmak için: PYTHONPATH=src
```

Kolaylık için doğrudan `python launcher.py --debug` de kullanılabilir. Faydalı seçenekler:

- `--data-dir <klasör>`: Verileri başka bir klasörde tut (gerçek geçmişine dokunmadan deneme yapmak için).
- `--show`: Açılışta geçmiş penceresini göster.
- `--debug`: Ayrıntılı günlük, konsola da yazar.

Linux'ta uygulama geliştirme amaçlı çalışır (genel kısayol ve otomatik yapıştırma yoktur, pencere tepsi
simgesinden açılır). Hedef platformlar Windows ve macOS'tur.

### Testler

```bash
python -m pytest -v
```

- `tests/unit`: Saf iş mantığı (geçmiş, arama, kısayol, ayarlar, gizlilik, şifreleme, SQLite).
- `tests/integration`: İzleyici + şifreli depo + yapıştırma akışı, geçmiş penceresi (klavye/fare), ayarlar
  penceresi ve tüm uygulama denetleyicisi (sahte platform arka uçlarıyla, Qt ekransız modda).
- `tests/platform`: Gerçek Win32 / AppKit / Carbon API'leriyle pano, hassas içerik işaretleri, genel kısayol
  ve çakışma, otomatik başlatma ve uçtan uca yapıştırma. Yalnızca ilgili işletim sisteminde çalışır;
  diğerlerinde atlanır.

### Derleme ve dağıtım

```bash
python build.py
```

| Platform | Çıktı (`dist/`) |
|---|---|
| Windows | `ClipboardManager/` (taşınabilir), `…-windows-portable.zip`, `…-windows-setup.exe` ([Inno Setup 6](https://jrsoftware.org/isinfo.php) kuruluysa) |
| macOS | `ClipboardManager.app` (ad-hoc imzalı, `LSUIElement`), `…-macos.dmg` |

PyInstaller yapılandırması `ClipboardManager.spec`, Windows kurulum betiği `packaging/windows/ClipboardManager.iss`
dosyasındadır. Her platform kendi paketini kendi üzerinde üretir (çapraz derleme yoktur).

Her push'ta `.github/workflows/crossplatform-clipboard-manager.yml` Windows ve macOS'ta ayrı ayrı:
testleri çalıştırır → paketleri üretir → **paketlenmiş uygulamayı başlatıp** (`--smoke-test`) sorunsuz
açıldığını doğrular → paketleri indirilebilir artifact olarak yükler.

**Resmi dağıtım için (isteğe bağlı):** macOS'ta Developer ID ile imzalama + notarization
(`codesign --options runtime`, `xcrun notarytool`), Windows'ta Authenticode imzası (`signtool`) eklenmesi
SmartScreen/Gatekeeper uyarılarını kaldırır.

## Mimari

Ayrıntılar: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — teknoloji seçimi gerekçesi, katmanlar, klasör
yapısı, veri akışı, platform soyutlamaları, geliştirme aşamaları ve yeni içerik türü (görsel/dosya) ekleme rehberi.

## Bilinen sınırlamalar

- İlk sürüm yalnızca **metin** saklar (mimari görsel/dosya desteğine hazırdır).
- Windows: Yönetici olarak çalışan pencerelere, Clipboard Manager da yönetici olarak çalışmıyorsa otomatik
  yapıştırma yapılamaz (UIPI). İçerik yine panoya kopyalanır.
- macOS: Otomatik yapıştırma `V` tuşunun ANSI klavyedeki konumunu kullanır; Dvorak gibi farklı fiziksel
  düzenlerde `⌘V` yerine başka bir tuş gönderilebilir. Kısayol tuşları da fiziksel konuma göre kaydedilir.
- Kaynak uygulama tespiti en iyi çaba esaslıdır (Windows'ta pano sahibi pencere, macOS'ta öndeki uygulama).
