# UsefulDesktopApps

Günlük işleri kolaylaştıran küçük masaüstü uygulamaları. Her uygulama, çalıştığı işletim sisteminin klasöründe
kendi alt klasöründe durur.

## Klasör yapısı

```
UsefulDesktopApps/
├── Windows/                 # Windows uygulamaları
│   ├── MouseJiggler/
│   │   ├── README.md        # uygulamanın kendi açıklaması ve kurulumu
│   │   └── ...              # kaynak kod, build script'i, testler
│   └── ForceDelete/
├── MacOS/                   # macOS uygulamaları
│   └── README.md
├── CrossPlatform/           # birden fazla işletim sisteminde çalışan uygulamalar
│   ├── ClipboardManager/
│   └── ImageToPdf/
└── .github/workflows/       # her uygulamanın derleme/test iş akışı
```

### Kurallar

- **Platform klasörü:** Uygulama hangi işletim sistemi içinse `Windows/` veya `MacOS/` altına girer.
  Tek bir ortak kod tabanıyla birden fazla işletim sisteminde çalışan uygulamalar `CrossPlatform/` altına girer.
- **Uygulama klasörü:** Her uygulamanın kendi klasörü vardır ve adı PascalCase yazılır (ör. `MouseJiggler`).
  Uygulamaya ait her şey (kod, bağımlılıklar, build script'i, testler) bu klasörün içinde kalır.
- **README:** Her uygulama klasöründe, uygulamanın ne yaptığını, nasıl çalıştırıldığını ve nasıl derlendiğini
  anlatan bir `README.md` bulunur.
- **CI:** Uygulamanın derleme/test iş akışı `.github/workflows/<platform>-<uygulama>.yml` adıyla eklenir ve
  yalnızca o uygulamanın klasörü ya da depo geneli güncelleme altyapısı (`scripts/`, ortak `updater.py`
  kopyaları) değiştiğinde çalışır (`CrossPlatform/` için platform adı `crossplatform`; iş akışı desteklenen
  her işletim sisteminde ayrı ayrı çalışır). Yayın yalnızca o uygulamanın sürümü değişince yapılır.
- **Otomatik güncelleme:** Yeni uygulamalar depodaki otomatik güncelleme sistemini kullanır; nasıl
  ekleneceği [Yeni bir uygulamaya otomatik güncelleme ekleme](#yeni-bir-uygulamaya-otomatik-güncelleme-ekleme)
  bölümünde adım adım anlatılıyor.
- Yeni uygulama ekleyince aşağıdaki tabloya da bir satır ekle.

## Uygulamalar

| Uygulama | Platform | Açıklama |
|---|---|---|
| [MouseJiggler](Windows/MouseJiggler) | Windows | Bilgisayar boştayken fareyi fark edilmeyecek kadar oynatır, ekranın kapanmasını ve uykuya geçmeyi engeller. Sistem tepsisinden yönetilir. Tek exe, C#/.NET 10. |
| [ForceDelete](Windows/ForceDelete) | Windows | Gezgin'in silemediği dosya ve klasörleri sağ tık › *Kilidi aç ve sil* ile güvenli yoldan siler: kullanan programı bulup kapatır, izin/uzun yol/ayrılmış ad sorunlarını çözer, gerekirse yeniden başlatınca siler. Sistem konumlarına dokunmaz. |
| [ClipboardManager](CrossPlatform/ClipboardManager) | Windows, macOS | Kopyalanan metinlerin şifreli, kalıcı geçmişini tutar; kısayolla açılan pencereden arayıp seçilen içeriği etkin uygulamaya yapıştırır. Tepsiden / menü çubuğundan yönetilir. |
| [ImageToPdf](CrossPlatform/ImageToPdf) | Windows, macOS | Görselleri (JPEG, PNG, HEIC, WebP, TIFF…) istenen sırayla tek bir PDF'te birleştirir; sürükle-bırak ile sıralama, döndürme, sayfa boyutu/kenar boşluğu/kalite seçenekleri. |

## Otomatik güncelleme

Kurulu uygulamalar yeni sürümleri kendiliğinden bulur ve kurar. Her uygulama günde en fazla bir kez
(GitHub'a yalnızca "son sürüm ne?" sorusunu soran) bir istek atar; kullanıcı verisi hiçbir zaman gönderilmez.
Güncelleme her uygulamanın ayarlarından kapatılabilir ve elle "Güncellemeleri denetle…" ile denetlenebilir.

- Her sürüm GitHub Release olarak yayınlanır; etiket `<slug>-v<sürüm>` biçimindedir (`clipboard-manager`,
  `image-to-pdf`, `force-delete`, `mouse-jiggler`). Her uygulama yalnızca kendi etiketlerine bakar;
  bir uygulamanın yeni sürümü diğerlerini etkilemez.
- Her Release'te paketlerin SHA-256 özetlerini içeren `update.json` ve bunun Ed25519 imzası
  (`update.json.sig`) bulunur. Uygulamalar imzayı içlerine gömülü açık anahtarla doğrular; imzası tutmayan,
  boyutu ya da özeti farklı olan hiçbir dosya kurulmaz.
- Kurulum türüne göre: Windows kurulumu (Inno Setup) sessizce yeniden çalıştırılır, macOS'ta `.app`
  yenisiyle değiştirilir, MouseJiggler kendi exe'sini değiştirir. Taşınabilir zip'ler ve yazma izni olmayan
  konumlar kendiliğinden güncellenmez; uygulama "Güncelle (vX)" ile Release sayfasını açar.
- Güncelleme kullanıcının kapattığı seçenekleri ("Windows ile başlat", sağ tık menüsü, kısayollar) geri
  açmaz, açık olanları da kapatmaz.

### Sürüm yayınlama

1. Uygulamanın sürümünü artır: `__version__` (ClipboardManager, ImageToPdf, ForceDelete için
   `src/<paket>/__init__.py`) ve varsa `pyproject.toml` içindeki `version`; MouseJiggler için
   `src/MouseJiggler/MouseJiggler.csproj` içindeki `<Version>`.
   İkisi aynı olmalı ve yalnızca sayılardan oluşmalı (ör. `0.3.0`); CI bunu denetler.
2. Değişikliği `main`'e gönder. Uygulamanın iş akışı testleri, paketlemeyi ve uçtan uca güncelleme testini
   (eski sürümü kurup yerel sahte bir sunucudan yeni sürüme güncellenmesini izler) her işletim sisteminde
   çalıştırır.
3. Hepsi başarılıysa `release` işi bu sürümün etiketi yoksa imzalı `update.json` üretir ve Release'i
   yayınlar. Etiket zaten varsa hiçbir şey yapmaz; sürümü artırmadan yapılan değişiklikler yayınlanmaz.

Gerekli GitHub secret'ları (Settings › Secrets and variables › Actions):

| Secret | Ne işe yarar |
|---|---|
| `UPDATE_SIGNING_KEY` | `update.json`'u imzalayan Ed25519 özel anahtarı (base64). Yoksa yayın işi başarısız olur ve Release oluşmaz. |
| `MACOS_SIGNING_P12` | macOS uygulamalarını hep aynı kimlikle imzalayan kendinden imzalı kod imzalama sertifikası (base64 `.p12`). Bu sayede güncellemeden sonra macOS izinleri (Erişilebilirlik) ve anahtar zinciri erişimi korunur. Yoksa ad-hoc imza kullanılır. |
| `MACOS_SIGNING_P12_PASSWORD` | `.p12` dosyasının parolası. |

Anahtarlar `python scripts/generate_signing_keys.py --out <dosya>` ile üretilir; dosya yalnızca secret'lar
eklenene kadar saklanır, depoya **asla** eklenmez. Açık anahtar her uygulamanın `updater.py`'sinde
`PUBLIC_KEY_B64` olarak (MouseJiggler'da `Updates/UpdateFeed.cs` › `PublicKeyBase64`) durur. İmza anahtarı değişirse eski sürümler yeni Release'leri doğrulayamaz; bu
durumda kullanıcılar bir kez elle güncellemelidir.

**Geri alma:** Hatalı bir sürümün Release'i silinirse uygulamalar bir önceki Release'i en son sürüm sayar
ve (sürüm farklı olduğu için) ona geri döner. Bunun çalışması için şu kurala uyulur:
**bir sürüm, bir önceki sürümün okuyamayacağı bir veri/şema değişikliği yapmaz.** Kırıcı bir değişiklik
gerekiyorsa iki sürüme bölünür: önce yeni biçimi okuyabilen sürüm, sonra yeni biçimi yazan sürüm.

### Yeni bir uygulamaya otomatik güncelleme ekleme

Yeni yazılan her uygulamanın bu sistemi kullanması beklenir. Kontrol listesi:

1. **Güncelleyici:** [`CrossPlatform/ClipboardManager/src/clipboard_manager/updater.py`](CrossPlatform/ClipboardManager/src/clipboard_manager/updater.py)
   dosyasını uygulamanın paketine kopyala (yalnızca standart kütüphaneyi kullanır) ve yolunu
   [`scripts/check_updater_copies.py`](scripts/check_updater_copies.py) içindeki `COPIES` listesine ekle.
   Kopyalar birebir aynı kalmalı; değişiklik yaparsan `python scripts/check_updater_copies.py --sync` çalıştır.
   .NET uygulamaları için güncelleyicinin C# karşılığı
   [`Windows/MouseJiggler/src/MouseJiggler/Updates/`](Windows/MouseJiggler/src/MouseJiggler/Updates) altındadır;
   aynı protokolü konuşur. `updater.py`'deki kurallar değişirse oradaki karşılıkları da değiştir (MouseJiggler
   testleri Python güncelleyicisinin kararlarıyla karşılaştırma yapar).
2. **Sürüm ve slug:** Tek bir `__version__` kaynağı belirle (`pyproject.toml` varsa aynı değeri taşısın;
   [`scripts/read_version.py`](scripts/read_version.py) denetler) ve küçük harfli, tireli bir slug seç
   (ör. `my-app`). Etiketler `my-app-v<sürüm>` olur.
3. **Paket adları:** `build.py` çıktıları şu desene uymalı (güncelleyici dosya adından türü anlar):
   `<Uygulama>-<v>-windows-setup.exe`, `<Uygulama>-<v>-windows-portable.zip`, `<Uygulama>-<v>-macos.dmg`,
   `<Uygulama>-<v>-macos-app.zip` (`ditto -c -k --keepParent <Uygulama>.app`), tek exe için
   `<Uygulama>-<v>-windows.exe`. Paketin içine `version.txt` yaz (uçtan uca test kurulu sürümü oradan okur).
   macOS'ta imzayı `MACOS_SIGNING_IDENTITY` varsa onunla at (bkz. ClipboardManager `build.py` › `signing_command`).
4. **Inno Setup:** Sürekli çalışan (tepside duran) uygulamalarda güncelleme sonrası yeniden açılış için
   `[Run]` bölümüne `Check: WizardSilent and IsRelaunch` girdisini ve `/RELAUNCH` parametresini okuyan
   `IsRelaunch` fonksiyonunu ekle (bkz. [`ClipboardManager.iss`](CrossPlatform/ClipboardManager/packaging/windows/ClipboardManager.iss)).
   Görevlere (`[Tasks]`) bağlı kayıtlar güncellemede yeniden yazılmaz; bunu bozacak `[Run]` adımı ekleme.
5. **CI:** İş akışının `paths:` listesine `scripts/**` ve dört `updater.py` kopyasını ekle; derleme işine
   "Updater copies and version", `USEFULAPPS_DISABLE_UPDATE: "1"`, macOS sertifika adımı ve "End-to-end update
   test" adımlarını, sonuna da `release` işini ekle (bkz.
   [`crossplatform-image-to-pdf.yml`](.github/workflows/crossplatform-image-to-pdf.yml)).
6. **Arayüz:** Açılışta (ya da sürekli çalışan uygulamalarda 1 dk sonra) `Updater.check()` çağır; ayarlara
   "Güncellemeleri otomatik denetle" seçeneği (varsayılan açık), elle "Güncellemeleri denetle…" ve
   kendiliğinden kurulamayan durumlar için Release sayfasını açan "Güncelle (vX)" ekle. Kullanıcının işini
   bölme: pencereli uygulamalarda güncellemeyi kapanışta kur. Örnekler:
   [`image_to_pdf/update_controller.py`](CrossPlatform/ImageToPdf/src/image_to_pdf/update_controller.py) (Qt),
   [`force_delete/update_controller.py`](Windows/ForceDelete/src/force_delete/update_controller.py) (tkinter),
   [`AutoUpdate.cs`](Windows/MouseJiggler/src/MouseJiggler/Updates/AutoUpdate.cs) (C#, tepsi).
7. **README:** Uygulamanın README'sine güncelleme davranışını, ayarı ve gizlilik notunu ("yalnızca sürüm
   bilgisi için GitHub'a bağlanır, kullanıcı verisi gönderilmez, ayarlardan kapatılabilir") yaz.
8. **Veri uyumluluğu:** Yukarıdaki geri alma kuralına uy; ayar ve veri dosyalarında bir önceki sürümün
   okuyamayacağı bir değişiklik yapma.

## Lisans

[MIT](LICENSE)
