# Clipboard Manager — Mimari

## 1. Teknoloji seçimi

**Python 3.12 + PySide6 (Qt 6, yalnızca `PySide6-Essentials`) + platforma özgü yerel API'ler (ctypes / PyObjC).**

| Gereksinim | Karşılığı |
|---|---|
| Windows ve macOS için ortak kod tabanı | Qt arayüzü ve tüm iş mantığı ortak; platforma özgü kısım yalnızca `platform/windows` ve `platform/macos` altındaki ~600 satır. |
| Doğal kullanım deneyimi | Qt yerel pencere/menü/tepsi bileşenleri kullanır (Windows 11 stili, macOS menü çubuğu "template" simgesi, `LSUIElement`). Web görünümü yoktur. |
| Düşük CPU ve RAM | Pano, işletim sisteminin değişiklik sayacı üzerinden izlenir (Windows `GetClipboardSequenceNumber`, macOS `NSPasteboard.changeCount`): 400 ms'de bir yapılan tek bir tam sayı okumasıdır; içerik yalnızca sayaç değişince okunur. Boşta CPU kullanımı ölçülemeyecek kadar düşüktür. Arayüz pencereleri bir kez oluşturulup gizlenir/gösterilir. |
| Genel kısayol, odak, otomatik yapıştırma | Doğrudan işletim sistemi API'leri: `RegisterHotKey`/`SendInput`/`SetForegroundWindow` (Win32), Carbon `RegisterEventHotKey`/`CGEventPost`/`NSRunningApplication` (macOS). Üçüncü taraf kanca kütüphanesi yok; tuş vuruşları izlenmez. |
| Kurulum paketleri | PyInstaller (onedir, hızlı açılış) + Inno Setup (Windows) + `hdiutil` DMG (macOS). |
| Depo standartlarıyla uyum | Depodaki mevcut uygulama (MouseJiggler) da Python + ctypes + PyInstaller + GitHub Actions kullanır. Aynı araç zinciri, bakım maliyetini düşürür. |
| Test edilebilirlik | İş mantığı Qt'den ve işletim sisteminden bağımsız saf Python; Qt arayüzü `pytest-qt` ile ekransız test edilir; platform kodu gerçek işletim sistemlerinde CI'da test edilir. |

Değerlendirilip seçilmeyenler:

- **Electron:** Her biri ayrı Chromium süreci; boşta 150–300 MB RAM. "Hafif" hedefiyle çelişir.
- **Tauri (Rust + WebView):** Küçük paket boyutu avantajı var; ancak Windows'ta WebView2 kendi çoklu süreçleri
  nedeniyle RAM'de Qt'den hafif değildir, ve global kısayol/odak/hassas pano biçimleri yine platforma özgü
  Rust kodu gerektirir. Depodaki Python araç zincirinden kopuk ikinci bir dil/yapı sistemi eklerdi.
- **İki ayrı yerel uygulama (C#/WPF + Swift):** En iyi yerel deneyim, fakat "ortak kod tabanı" gereksinimini karşılamaz.

## 2. Katmanlar

```
┌──────────────────────────────────────────────────────────────────────┐
│ app.py  (bileşim kökü: nesneleri oluşturur, birbirine bağlar)          │
├───────────────┬──────────────────────────────┬───────────────────────┤
│ ui/  (Qt)     │ services/  (Qt'siz akışlar)  │ platform/  (OS'a özgü)│
│  popup        │  monitor  : sayaç→oku→karar  │  base     : arayüzler │
│  settings     │  paste    : yaz→gizle→odak   │  windows  : Win32     │
│  tray         │             →Ctrl+V/⌘V       │  macos    : AppKit,   │
│  hotkey_edit  │                              │             Carbon    │
│  theme, icons │                              │  generic  : Qt (dev)  │
├───────────────┴──────────────────────────────┴───────────────────────┤
│ core/  (saf Python: models, history, search, hotkey, settings,        │
│         privacy, paths)                                              │
├──────────────────────────────────────────────────────────────────────┤
│ storage/  (crypto: AES-GCM + HMAC + anahtar deposu; sqlite_repository) │
└──────────────────────────────────────────────────────────────────────┘
```

Bağımlılık yönü yukarıdan aşağıya doğrudur: `core` hiçbir şeye bağımlı değildir; `services` yalnızca `core` ve
`platform/base` arayüzlerini bilir; `ui` Qt'ye bağlıdır ama işletim sistemi kodu içermez.

## 3. Klasör yapısı

```
CrossPlatform/ClipboardManager/
├── README.md                  kullanıcı + geliştirici belgesi
├── ClipboardManager.spec      PyInstaller yapılandırması (Windows + macOS)
├── build.py                   simge üretimi → PyInstaller → zip/kurulum/dmg
├── launcher.py                paketlenmiş uygulamanın giriş noktası
├── requirements.txt / requirements-dev.txt / pyproject.toml
├── packaging/windows/ClipboardManager.iss   Inno Setup betiği
├── docs/                      mimari belgesi, ekran görüntüsü
├── src/clipboard_manager/
│   ├── app.py                 AppController + main()
│   ├── updater.py             otomatik güncelleme (depodaki tüm uygulamalarda birebir aynı kopya)
│   ├── core/                  models, history, search, hotkey, settings, privacy, paths, osinfo
│   ├── storage/               crypto, sqlite_repository
│   ├── services/              monitor, paste
│   ├── platform/              base, autostart_files, generic, windows/, macos/
│   └── ui/                    popup, history_view, settings_dialog, hotkey_edit, tray, theme, icons, …
└── tests/
    ├── fakes.py               sahte platform arka uçları
    ├── unit/                  saf mantık testleri
    ├── integration/           servisler + Qt arayüzü + uygulama denetleyicisi
    └── platform/              gerçek Windows / macOS API testleri
```

## 4. Platform soyutlamaları (`platform/base.py`)

| Arayüz | Windows | macOS |
|---|---|---|
| `ClipboardBackend` (`change_count`, `read`, `write`) | `GetClipboardSequenceNumber`, `CF_UNICODETEXT`, gizlilik biçimleri, `GetClipboardOwner` → süreç adı | `NSPasteboard.changeCount`, `NSPasteboardTypeString`, nspasteboard.org türleri, öndeki uygulama |
| `HotkeyBackend` (`register`, `unregister`) | `RegisterHotKey` + kendi mesaj döngüsünü çalıştıran iş parçacığı; `ERROR_HOTKEY_ALREADY_REGISTERED` → çakışma | Carbon `RegisterEventHotKey(kEventHotKeyExclusive)`; `eventHotKeyExistsErr` → çakışma. İzin gerektirmez. |
| `FocusBackend` (`capture`, `restore`, `activate_self`) | `GetForegroundWindow` / `SetForegroundWindow` (+ `AttachThreadInput`) | `NSWorkspace.frontmostApplication` / `activateWithOptions_` |
| `PasteBackend` (`send_paste`) | `SendInput` Ctrl+V | `CGEventPost` ⌘V (Erişilebilirlik izni gerekir) |
| `AutostartBackend` | `HKCU\…\Run` | `~/Library/LaunchAgents/<bundle-id>.plist` |
| `PermissionsBackend` | izin gerekmez | `AXIsProcessTrusted(WithOptions)` + Sistem Ayarları bağlantısı |

Platform seçimi tek bir yerde yapılır: `platform.create_platform_services()`. Başarısız kısayol kaydı her iki
platformda da önceki kısayolu geri yükler.

## 5. Veri akışları

**Kopyalama:** `QTimer(400 ms)` → `ClipboardMonitor.tick()` → sayaç değişti mi? → (duraklatıldıysa sayaç
kaydedilir, içerik okunmaz) → `backend.read()` → `CapturePolicy.evaluate()` (geçici, hassas, hariç uygulama,
boş, boyut) → `HistoryService.add()` (HMAC ile tekilleştir, en üste taşı, kapasite/süre) → şifreli SQLite →
gözlemciler (açık pencere ve tepsi) güncellenir.

**Yapıştırma:** Kısayol (herhangi bir iş parçacığı) → Qt sinyali (ana iş parçacığı) → `PasteController.begin()`
öndeki pencereyi kaydeder → pencere imlecin yanında açılır → seçim → içerik panoya yazılır, sayaç "kendi
yazımımız" olarak işaretlenir (geçmişe ikinci kez girmez), kayıt en üste taşınır → pencere gizlenir → önceki
pencerenin odağı geri yüklenir → 120 ms sonra Ctrl+V/⌘V gönderilir. İzin yoksa veya "otomatik yapıştır"
kapalıysa içerik yalnızca panoda kalır.

## 6. Depolama

- `settings.json`: Hassas olmayan ayarlar; atomik yazma (geçici dosya + `os.replace`), şema sürümü, bilinmeyen
  alanlar yok sayılır, hatalı değerler varsayılana çekilir.
- `history.db` (SQLite, WAL): `kind, digest(HMAC), payload(AES-GCM), meta(AES-GCM), size, pinned, copy_count,
  created_at, last_used_at`. Şema sürümü `PRAGMA user_version` ile yönetilir; geçişler `_MIGRATIONS` sözlüğüne
  eklenir. Çözülemeyen satırlar (anahtar kaybı) güvenle atılır.
- Ana anahtar: işletim sistemi anahtar deposu (`keyring`), olmazsa `history.key` (0600). Veritabanında kayıt
  varken anahtar okunamazsa yeni anahtar üretilmez: kullanıcıya *Tekrar dene* / *Yeni geçmiş başlat* sorulur;
  ikincisinde eski veritabanı `history-unreadable-<tarih>.db` olarak kenara alınır, silinmez.
- **Geri alma kuralı:** Bir sürüm, bir önceki sürümün okuyamayacağı bir şema/ayar değişikliği yapmaz (Release
  silinince uygulamalar önceki sürüme döner). Kırıcı değişiklik iki sürüme bölünür.

## 6a. Otomatik güncelleme (`updater.py`)

Yalnızca standart kütüphaneyle yazılmış, depodaki dört uygulamada birebir aynı olan modül
(`scripts/check_updater_copies.py` denetler; ayrıntılar kök README › Otomatik güncelleme).

- **Bulma:** `GET api.github.com/repos/<depo>/releases?per_page=100` → yalnızca `clipboard-manager-v*` etiketli,
  taslak/ön sürüm olmayan en yeni Release. İstekte `User-Agent: UsefulDesktopApps-Updater/<slug>/<sürüm>`
  dışında bilgi yoktur.
- **Doğrulama:** `update.json`'un Ed25519 imzası koda gömülü açık anahtarla (saf Python, RFC 8032) doğrulanır;
  manifestteki uygulama/sürüm etiketle aynı olmalı, dosya adları güvenli olmalı ve Release varlıklarıyla
  eşleşmeli. İndirme `.part` dosyasına yapılır; boyut ve SHA-256 tutmazsa silinir.
- **Karar:** Sürüm çalışan sürümden **farklıysa** (daha yeni olması gerekmez; Release silinince geri dönülür)
  kurulum türüne göre `windows-installer` (Inno `/VERYSILENT … /TASKS= /RELAUNCH`) ya da `macos-app`
  (`ditto` + ayrık `/bin/sh` yardımcısı `.app`'i takas edip `open` ile açar). Taşınabilir kurulumda ya da
  yazma izni yoksa yalnızca "Güncelle (vX)" sunulur.
- **Zamanlama:** `AppController` açılıştan 60 sn sonra ve saatte bir `check()` çağırır; güncelleyici son
  denetimden 24 saat (hatadan sonra 6 saat) geçmediyse ağa çıkmaz. Son denetim zamanı ancak sonuç belli
  olunca (güncel / indirme bitti / hata) yazılır; doğrulanmış ama kurulmamış indirme (`ready_version`)
  sonraki açılışta beklemeden yeniden kullanılır, en güncel sürüm artık farklıysa silinir. Hazır güncelleme
  geçmiş ve ayarlar penceresi (ve her türlü uyarı) kapalıyken uygulanır. `Settings.auto_update` kapalıysa yalnızca elle denetim çalışır.
- **Test beslemesi:** `USEFULAPPS_UPDATE_FEED` + `USEFULAPPS_UPDATE_PUBKEY` (ikisi birlikte) yerel bir
  sunucuya yönlendirir; `USEFULAPPS_UPDATE_SMOKE=1` hemen denetler; `USEFULAPPS_DISABLE_UPDATE=1` kapatır.
  Paketlenmemiş (kaynaktan) çalışmada güncelleyici hiç oluşturulmaz.

## 7. Genişletme rehberi: görsel / dosya desteği

1. `core/models.py`: `ContentKind.IMAGE` ekle, `ImageContent(ClipContent)` yaz (`to_bytes` = PNG baytları,
   `preview` = "Görsel 1280×720", `search_text` = boş veya OCR metni) ve `CONTENT_TYPES`'a kaydet.
2. `platform/windows/clipboard.py` (`CF_DIB`/`PNG`) ve `platform/macos/clipboard.py` (`NSPasteboardTypePNG`)
   içinde okuma/yazmayı ekle; `ClipboardSnapshot.contents` birden çok biçimi zaten taşıyabilir.
3. `ui/history_view.py`: Tür görsel ise küçük resim çiz.
4. Depolama, tekilleştirme, şifreleme, arama ve geçmiş mantığı türden bağımsızdır; değişiklik gerekmez.
   Büyük içerikler için `max_item_kb` sınırı zaten uygulanır.

## 8. Geliştirme aşamaları

| Aşama | Kapsam | Durum |
|---|---|---|
| 1. Çekirdek | Modeller, geçmiş servisi, arama, ayarlar, kısayol modeli, gizlilik politikası + birim testleri | ✅ |
| 2. Depolama ve güvenlik | AES-GCM/HMAC, anahtar deposu, şifreli SQLite, şema geçişleri | ✅ |
| 3. Platform katmanı | Windows (Win32) ve macOS (AppKit/Carbon/Quartz) arka uçları, geliştirme için Qt arka ucu | ✅ |
| 4. Arayüz (MVP) | Geçmiş penceresi, ayarlar, tepsi/menü çubuğu, tema, kısayol kaydedici, tek örnek | ✅ |
| 5. Paketleme ve CI | PyInstaller spec, Inno Setup, DMG, Windows + macOS CI, paket duman testi | ✅ |
| 6. Sonraki adımlar | Görsel/dosya desteği, Developer ID imzalama + notarization, Authenticode, macOS'ta klavye düzenine duyarlı ⌘V, çoklu dil | ⏳ |

## 9. Platform doğrulama matrisi

Her push'ta CI iki işletim sisteminde ayrı ayrı çalışır:

| Doğrulama | Windows | macOS |
|---|---|---|
| Birim + entegrasyon testleri (Qt arayüzü dahil) | ✅ | ✅ |
| Gerçek pano okuma/yazma, Unicode | ✅ | ✅ |
| Hassas içerik işaretleri | `ExcludeClipboardContentFromMonitorProcessing`, `CanIncludeInClipboardHistory` | `ConcealedType`, `TransientType`, `AutoGeneratedType`, `org.nspasteboard.source` |
| Genel kısayol kaydı / değiştirme / çakışma | ✅ (+ `SendInput` ile gerçek tetikleme) | ✅ |
| Otomatik başlatma | Kayıt defteri | LaunchAgent (birim testi) |
| Uçtan uca yapıştırma (`SendInput` → Qt metin kutusu) | ✅ (etkileşimli masaüstü yoksa atlanır) | — (Erişilebilirlik izni CI'da verilemez) |
| Paketlenmiş uygulamanın açılışı (`--smoke-test`) | ✅ `.exe` | ✅ `.app` |
