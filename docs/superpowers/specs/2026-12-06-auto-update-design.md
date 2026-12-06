# Otomatik güncelleme — tasarım

Tarih: 2026-12-06 · Kapsam: depodaki tüm uygulamalar (ClipboardManager, ImageToPdf, ForceDelete, MouseJiggler)
ve ileride eklenecek uygulamalar.

## Amaç ve neden

Kullanıcılar yeni sürümleri elle indirip kurmak zorunda kalmasın: uygulama yeni bir sürüm yayınlandığını
kendisi fark etsin, indirsin, doğrulasın ve kursun. Kendiliğinden kuramadığı durumlarda kullanıcıya tek
tıkla güncelleme sunsun. Uygulamalar birbirinden bağımsız yayınlanır; bir uygulamanın yeni sürümü ya da
yeni bir uygulamanın eklenmesi diğerlerini etkilemez.

## Hedefler

- Her uygulama, `main`'de sürüm numarası değişince CI tarafından otomatik yayınlanır (GitHub Release).
- Uygulama, kendi uygulamasının **en son yayınlanan** sürümü çalışan sürümden **farklıysa** onu kurar.
  (Kullanıcının kuralı. Sonuç: kötü bir Release silinirse herkes bir önceki sürüme döner.)
- İndirilen her şey kurulmadan önce Ed25519 imzası ve SHA-256 özeti ile doğrulanır.
- Kendiliğinden kurulamazsa (yazma izni yok, taşınabilir sürüm, kurulum hatası) menüde/pencerede
  **"Güncelle (vX)"** seçeneği çıkar; o da olmazsa Release sayfası açılır.
- Her uygulamada "Güncellemeleri otomatik denetle" ayarı, **varsayılan açık**. Kapalıyken hiçbir ağ
  bağlantısı açılmaz. Ayrıca elle "Güncellemeleri denetle…" komutu bulunur.

## Hedef olmayanlar

- Eski sürümün yedeğini tutmak / geri alma düğmesi (yer değiştirme sırasındaki geçici kopya hariç).
- Fark (delta) güncellemeleri, beta/kanal seçimi, kademeli dağıtım.
- Authenticode / Apple Developer ID imzası (README'de "isteğe bağlı" olarak kalır).
- Kaynaktan (`python -m ...`) çalışırken güncelleme: yalnızca paketlenmiş (`sys.frozen`) uygulamalarda çalışır.

## Kesin olarak istenmeyenler (anti-hedefler)

- Doğrulanmamış bir dosyayı çalıştırmak/kurmak. İmza ya da özet tutmazsa güncelleme **asla** uygulanmaz.
- Pano içeriği, dosya adı, ayar gibi kullanıcı verisinin ağa çıkması. İstekler yalnızca GitHub'a gider ve
  kullanıcıya ait hiçbir veri içermez (User-Agent: `UsefulDesktopApps-Updater/<app>/<version>`).
- Kullanıcının işini bölmek: ImageToPdf'te açık bir çalışma varken ya da ForceDelete bir silme yaparken
  yeniden başlatmak; ClipboardManager'da geçmiş penceresi açıkken yeniden başlatmak.
- Bir uygulamanın yayınının başka bir uygulamanın CI'ını, etiketini ya da güncellemesini etkilemesi.

## Kısıtlar

- Depo kuralı: uygulamaya ait her şey kendi klasöründe kalır. Ortak klasör yok.
- Depo herkese açık: Release'ler kimlik doğrulamasız okunabilir (GitHub API sınırı IP başına saatte 60
  istek; günde bir kontrol için yeterli).
- Paketler imzasız: macOS'ta uygulamanın kendi indirdiği dosyaya karantina özniteliği eklenmez
  (`LSFileQuarantineEnabled` ayarlı değil), bu yüzden Gatekeeper uyarısı çıkmaz; yine de ad-hoc imza
  korunmalı (zip'leme `ditto -c -k --keepParent`, açma `ditto -x -k`).
- ForceDelete ve MouseJiggler'ın `cryptography` bağımlılığı yok ve eklenmeyecek → imza doğrulaması saf
  Python (RFC 8032 Ed25519 doğrulama).
- Windows Inno kurulumları kullanıcı başına (`PrivilegesRequired=lowest`, `%LOCALAPPDATA%\Programs\<App>`):
  sessiz kurulum yönetici izni istemez.
- README'lerdeki "ağ bağlantısı açmaz" ifadeleri "yalnızca güncelleme kontrolü için GitHub'a bağlanır;
  ayarlardan kapatılabilir" olarak güncellenir (ClipboardManager README › Gizlilik tablosu "Ağ" satırı ve
  giriş paragrafı; diğer uygulamalarda benzer ifadeler).

## Yaklaşımlar

1. **Kendi küçük güncelleyicimiz (seçilen).** CI imzalı `update.json` + paketleri Release'e koyar;
   uygulama okur, doğrular, platforma göre kurar. Yeni bağımlılık yok, mevcut Inno/DMG/PyInstaller
   akışına oturur. Bedeli: yer değiştirme/yeniden başlatma mantığını kendimiz yazıp CI'da uçtan uca test
   etmek.
2. **tufup (TUF).** En güçlü güvenlik modeli ama ayrı meta veri deposu, süreli imzaların düzenli
   yenilenmesi gerekir; Inno kurulumunu atladığı için kısayol/kaldırma kaydı güncellenmez. Bu depo için ağır.
3. **Sparkle + WinSparkle.** Yerel görünüm ama iki ayrı kütüphane, Sparkle'ı PyInstaller'a gömmek zahmetli,
   WinSparkle tam sessiz kurulumu desteklemiyor (istenen "kendiliğinden ilerlesin" davranışına aykırı).

Kullanıcı 1'i seçti.

## Tasarım

### 1. Sürümleme ve yayın (CI)

- Her uygulamanın tek sürüm kaynağı vardır:
  - ClipboardManager: `src/clipboard_manager/__init__.py` `__version__`
  - ImageToPdf: `src/image_to_pdf/__init__.py` `__version__`
  - ForceDelete: `src/force_delete/__init__.py` `__version__`
  - MouseJiggler: `jiggler.py` içine eklenecek `__version__ = "1.0.0"` (bugün sürüm numarası yok).
- **Etiket biçimi:** `<app-slug>-v<sürüm>`; slug'lar: `clipboard-manager`, `image-to-pdf`, `force-delete`,
  `mouse-jiggler`. Her uygulama yalnızca kendi önekine bakar → uygulamalar birbirini etkilemez.
- **Yayın tetikleyicisi:** Uygulamanın mevcut iş akışına `main`'e push'ta çalışan bir `release` işi eklenir.
  İş, sürümü okur; `<slug>-v<sürüm>` etiketi **yoksa** yayın yapar, varsa hiçbir şey yapmaz. (İlk sürüm de
  böyle yayınlanır; "sürüm değişti mi" diff'ine gerek kalmaz.) Testler ve paketleme her işletim sisteminde
  başarılı olmadan yayın yapılmaz (`needs:` ile derleme işlerine bağlı).
- Yayın işi: derleme işlerinin artifact'larını indirir → `update.json` üretir → imzalar → etiketi ve
  Release'i oluşturur (başlık `<Uygulama Adı> <sürüm>`), varlıkları yükler. `permissions: contents: write`
  yalnızca bu işte. Release "latest" olarak işaretlenmez (`make_latest: false`), çünkü depo genelinde tek bir
  "latest" var ve uygulamalar arası karışıklığa yol açar.
- Yayın işi yalnızca `refs/heads/main` push'larında ve depo `Wedrox-Tufy/UsefulDesktopApps` iken çalışır
  (fork'larda ve PR'larda çalışmaz).
- Release varlıkları:
  | Uygulama | Windows | macOS |
  |---|---|---|
  | ClipboardManager | `ClipboardManager-<v>-windows-setup.exe`, `…-windows-portable.zip` | `ClipboardManager-<v>-macos.dmg`, `ClipboardManager-<v>-macos-app.zip` |
  | ImageToPdf | aynı desen | aynı desen |
  | ForceDelete | `ForceDelete-<v>-windows-setup.exe`, `…-windows-portable.zip` | — |
  | MouseJiggler | `MouseJiggler-<v>-windows.exe` | — |
  `…-macos-app.zip` yeni: `build.py` `ditto -c -k --keepParent <App>.app` ile üretir. DMG insanlar için
  kalır; güncelleyici zip'i kullanır. Kurulum dosya adlarının bugünkü `build.py`/Inno çıktısıyla aynı
  olduğunu kontrol et, farklıysa tablo değil `build.py` esas alınır ve `update.json` ona göre yazılır.

### 2. `update.json` ve imza

```json
{
  "schema": 1,
  "app": "clipboard-manager",
  "version": "0.2.0",
  "published_at": "2026-12-06T10:00:00Z",
  "notes_url": "https://github.com/Wedrox-Tufy/UsefulDesktopApps/releases/tag/clipboard-manager-v0.2.0",
  "assets": {
    "windows-installer": {"name": "ClipboardManager-0.2.0-windows-setup.exe", "sha256": "…", "size": 123},
    "windows-portable":  {"name": "ClipboardManager-0.2.0-windows-portable.zip", "sha256": "…", "size": 123},
    "macos-app":         {"name": "ClipboardManager-0.2.0-macos-app.zip", "sha256": "…", "size": 123}
  }
}
```

- MouseJiggler'da tek anahtar `windows-exe`.
- `update.json.sig`: `update.json`'ın **ham baytları** üzerinde Ed25519 imzası (64 bayt, base64 metin).
- İmza anahtarı: tek bir depo geneli anahtar çifti. Özel anahtar GitHub Actions secret'ı
  `UPDATE_SIGNING_KEY` (32 baytlık seed, base64). Açık anahtar her uygulamanın `updater.py`'sine sabit
  olarak gömülür. CI'da imzalama `cryptography` ile yapılır (yalnızca yayın işinde kurulur).
- Anahtar çiftini uygulama sırasında Claude üretir; özel anahtarı sohbete yazmadan GitHub API ile secret
  olarak kaydeder (kullanıcının onayıyla) ve yerel kopyayı siler. Açık anahtar koda girer.
- Doğrulama sırası: imza → `app` alanı beklenen slug mu → `version` alanı Release etiketiyle aynı mı →
  indirilen varlığın boyutu ve SHA-256'sı. Herhangi biri tutmazsa güncelleme iptal, hata günlüğe yazılır,
  kullanıcıya rahatsız edici bir uyarı gösterilmez (bir sonraki kontrolde yeniden denenir).

### 3. İstemci: ortak `updater.py`

- Tek dosya, yalnızca standart kütüphane, Qt/Tk/pystray bağımsız. Her uygulamaya birebir kopyalanır:
  - `CrossPlatform/ClipboardManager/src/clipboard_manager/updater.py`
  - `CrossPlatform/ImageToPdf/src/image_to_pdf/updater.py`
  - `Windows/ForceDelete/src/force_delete/updater.py`
  - `Windows/MouseJiggler/updater.py`
- "Kaynak" kopya ClipboardManager'daki. Kökte `scripts/check_updater_copies.py` dört kopyanın bayt bayt
  aynı olduğunu doğrular; her uygulamanın iş akışı bu betiği çalıştırır (iş akışlarının `paths:` listesine
  dört `updater.py` ve betik eklenir, böylece ortak dosyadaki değişiklik dört uygulamanın da CI'ını çalıştırır).
  Uygulamaya özgü her şey (slug, sürüm, kurulum türü, UI) çağıran tarafta parametredir.
- Ana parçalar (adlar builder'a bırakılabilir):
  - `Ed25519` saf Python doğrulama (RFC 8032 §5.1.7), RFC 8032 test vektörleriyle test edilir.
  - `fetch_latest(slug)`: `GET https://api.github.com/repos/Wedrox-Tufy/UsefulDesktopApps/releases?per_page=100`,
    etiketi `<slug>-v` ile başlayan, taslak olmayan, ön sürüm olmayan Release'ler arasından
    `published_at`'e göre en yenisini seçer; `update.json` ve `.sig` varlıklarını indirir ve doğrular.
  - Karar: `manifest.version != current_version` ise güncelleme var.
  - `download(asset)`: geçici klasöre (`<veri klasörü>/updates/`), boyut sınırı manifestteki `size`,
    SHA-256 doğrulaması. Zaman aşımı 30 sn bağlantı, indirme ilerlemesi kesilirse iptal.
  - `apply(...)`: platform/kurulum türüne göre (aşağıda). Uygulama süreci kapanmadan önce bir "yardımcı"
    başlatır, sonra uygulama kendini kapatır.
  - Durum dosyası `<veri klasörü>/update-state.json`: son kontrol zamanı, son hata, "kuruldu, yeniden
    açılınca bildir" işareti.
- Ağ: yalnızca `https://api.github.com` ve Release varlık indirmeleri (`github.com` →
  `objects.githubusercontent.com` yönlendirmesi). HTTPS sertifika doğrulaması açık; proxy için sistem
  ayarları (`urllib` varsayılanı).
- Hata ayıklama/test için: ortam değişkeni `USEFULAPPS_UPDATE_FEED` (API taban adresi) ve
  `USEFULAPPS_UPDATE_PUBKEY` (açık anahtar, base64) — yalnızca **ikisi birlikte** verilirse geçerli; CI'daki
  uçtan uca test bunları kullanır. Kullanıcıyla aynı yetkiyle çalışan biri zaten istediği kodu
  çalıştırabildiği için ek bir yetki açığı yaratmaz. `USEFULAPPS_DISABLE_UPDATE=1` güncelleyiciyi tamamen
  kapatır.

### 4. Kurulum türlerine göre uygulama

Kurulum türü çalışma anında belirlenir:

- **Windows, Inno ile kurulmuş:** exe'nin klasöründe `unins000.exe` var → setup indirilir ve
  `setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /RELAUNCH` ile çalıştırılır. Inno betiğine
  `/RELAUNCH` parametresi varken (yalnız sessiz modda) uygulamayı kurulum sonunda başlatan bir `[Run]`
  girdisi eklenir (`Check:` ile komut satırı parametresine bakan bir fonksiyon). Uygulama setup'ı başlattıktan
  sonra kendini kapatır; Inno'nun `CloseApplications` ayarı kalan süreci kapatır. Mevcut görevler
  (ForceDelete'in sağ tık menüsü kaydı, "Windows ile başlat") sessiz kurulumda önceki seçimlerle korunur
  (Inno `UsePreviousTasks` varsayılanı) — bu, uçtan uca testte doğrulanmalı.
- **Windows, taşınabilir zip (ClipboardManager/ImageToPdf/ForceDelete):** otomatik kurulmaz. "Güncelle (vX)"
  Release sayfasını açar.
- **Windows, MouseJiggler tek exe:** yeni exe `MouseJiggler.exe.new` olarak indirilir → çalışan
  `MouseJiggler.exe` → `MouseJiggler.exe.old` olarak yeniden adlandırılır (Windows çalışan exe'nin
  yeniden adlandırılmasına izin verir) → `.new` → `MouseJiggler.exe` → yeni exe başlatılır → eski süreç
  çıkar. Yeni süreç açılışta `.old`'u silmeyi dener. Klasöre yazma izni yoksa düğmeye düşer.
  "Windows ile başlat" kaydı aynı yolu gösterdiği için değişmez.
- **macOS `.app`:** `…-macos-app.zip` indirilir, `ditto -x -k` ile geçici klasöre açılır, açılan
  paketin `CFBundleIdentifier`'ı beklenenle aynı mı kontrol edilir. `.app`'in üst klasörüne yazma izni
  varsa, uygulamayla aynı birimde bir geçici klasöre taşınır ve küçük bir yardımcı kabuk betiği
  (`/bin/sh`, ayrık süreç) başlatılır: uygulamanın PID'i bitene kadar bekler → eski `.app`'i yanına
  `.old` adıyla taşır → yenisini yerine taşır → `.old`'u siler → `open` ile yeni uygulamayı açar.
  Herhangi bir adım başarısız olursa eski `.app`'i geri koyup onu açar. Yazma izni yoksa (ör. yönetici
  `/Applications`'a kurmuş ve kullanıcı yönetici değil) düğmeye düşer; düğme Release sayfasını açar.
- **Kaynaktan çalışma (`sys.frozen` yok):** güncelleyici devre dışı.

### 5. Uygulama başına zamanlama ve arayüz

| Uygulama | Kontrol | Kurulum anı | Arayüz |
|---|---|---|---|
| ClipboardManager | Açılıştan 1 dk sonra, sonra 24 saatte bir (mevcut saatlik zamanlayıcıya bağlanabilir) | İndirme bitince, geçmiş penceresi kapalıyken hemen; açıksa kapanınca | Ayarlar › Genel: "Güncellemeleri otomatik denetle". Tepsi: "Güncellemeleri denetle…", gerektiğinde "Güncelle (vX)". Güncelleme sonrası ilk açılışta tepsi bildirimi "vX sürümüne güncellendi". |
| MouseJiggler | Açılıştan 1 dk sonra, sonra 24 saatte bir | İndirme bitince hemen | Tepsi: "Güncellemeleri otomatik denetle" (işaretli öğe), "Güncellemeleri denetle…", gerektiğinde "Güncelle (vX)". Ayar `settings.json`'a. |
| ImageToPdf | Açılışta (son kontrolden 24 saat geçtiyse) | Uygulama kapanırken (indirme bitmişse); yoksa bir sonraki açılışta | Yardım/uygulama menüsü: "Güncellemeleri denetle…", "Güncellemeleri otomatik denetle" (işaretli). Hazır güncelleme varsa durum çubuğunda/ menüde "Kapatınca vX kurulacak · Şimdi güncelle". `QSettings`. |
| ForceDelete | Açılışta (son kontrolden 24 saat geçtiyse), arka planda | Pencere kapanırken (indirme bitmişse ve silme işlemi sürmüyorsa); `--cli`/`--register`/`--unregister`/smoke modlarında **hiç** kontrol yok | Ana pencerede küçük bir menü ya da bağlantı: "Güncellemeleri denetle…", otomatik denetleme ayarı. Ayar için `%APPDATA%\ForceDelete\settings.json` (yeni). |

Elle "Güncellemeleri denetle…" her zaman sonucu söyler: "Güncel (vX)", "vY indiriliyor…", hata metni.
Otomatik kontrol sessizdir; yalnızca başarılı güncellemeden sonra ve kendiliğinden kurulamayan bir
güncelleme olduğunda (bir kez) bildirir.

Ağ istekleri ve indirme arka plan iş parçacığında yapılır; UI'ye sonuç her çerçevenin kendi yoluyla
(Qt sinyali, Tk `after`, pystray menü güncellemesi) iletilir.

### 6. Testler

- **Birim (her uygulamada aynı test dosyası da kopyalanabilir ya da yalnızca ClipboardManager'da tam set +
  diğerlerinde duman testi):** Ed25519 RFC 8032 vektörleri ve bozuk imza; manifest seçimi (öneki farklı
  etiketler yok sayılır, taslak/ön sürüm yok sayılır, en yeni `published_at` seçilir); `!=` kuralı (eski
  sürüm de kurulur); SHA/boyut uyuşmazlığı; ağ hataları; durum dosyası ve 24 saat kuralı; kapalı ayar ağ
  isteği yapmaz.
- **Entegrasyon:** yerel `http.server` ile sahte API + varlıklar, test anahtarıyla imzalı manifest.
- **Uçtan uca (CI, her işletim sistemi):** paketlenmiş uygulamanın N sürümü kurulur; aynı işte sürümü
  N+1 yapılmış bir derleme sahte beslemeden (ortam değişkenleri) sunulur; uygulama başlatılır ve
  güncellemesi beklenir; yeni sürümün çalıştığı (ör. `--version` ya da smoke testi günlüğü) ve
  ForceDelete sağ tık kaydı / ClipboardManager "Windows ile başlat" kaydının korunduğu doğrulanır.
  Süreyi kısaltmak için smoke-test modu "hemen kontrol et" bayrağı alabilir.
- `scripts/check_updater_copies.py` her iş akışında çalışır.

### 7. Belgeler

- Kök `README.md`: "Sürüm yayınlama" bölümü (sürümü artır → `main`'e push → CI yayınlar; etiket biçimi;
  imza anahtarı secret'ı; Release silmenin geri alma etkisi) ve kurallara "yeni uygulama güncelleyiciyi
  kopyalar ve yayın işini ekler" maddesi.
- Her uygulamanın README'si: güncelleme davranışı, ayar, gizlilik ifadesinin güncellenmesi.

## Builder'a bırakılanlar

- Fonksiyon/sınıf adları, `updater.py` iç yapısı, UI metinlerinin son hali (Türkçe, mevcut üslupta).
- Yayın işinin tek iş akışında mı (her uygulamanın kendi yml'inde bir `release` işi) yoksa yeniden
  kullanılabilir bir iş akışında mı yazılacağı — tercih: her uygulamanın kendi yml'inde, ortak adımlar için
  kökte `scripts/make_update_manifest.py` (imza + manifest). Bu betik uygulamaya ait değil, depo
  altyapısıdır; kökteki `scripts/` klasörü bu tür depo geneli araçlar için açılır.
- ClipboardManager ve ImageToPdf için uygulamanın kurulum anında açık pencereleri nasıl kapatacağı.

## Açık riskler

- GitHub API oran sınırı (60/saat/IP): aynı NAT arkasında çok kullanıcı varsa nadiren 403 alınabilir; sessizce
  bir sonraki güne ertelenir.
- İmza anahtarı sızarsa: yeni anahtar üretilir, uygulamalara gömülür ve bir sürüm yayınlanır; eski sürümdeki
  kullanıcılar eski anahtarla imzalanmış son sürüme kadar güncellenebilir (anahtar devri desteklenmiyor —
  kabul edilmiş risk).
