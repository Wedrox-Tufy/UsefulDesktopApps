# Otomatik güncelleme — tasarım

Durum: **onaylandı** (2026-12-06).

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
- Authenticode / Apple Developer ID imzası (README'de "isteğe bağlı" olarak kalır). macOS'ta bunun yerine
  kendi ürettiğimiz **sabit, kendinden imzalı bir kod imzalama sertifikası** kullanılır (bkz. §8).
- Kaynaktan (`python -m ...`) çalışırken güncelleme: yalnızca paketlenmiş (`sys.frozen`) uygulamalarda çalışır.

## Kesin olarak istenmeyenler (anti-hedefler)

- Doğrulanmamış bir dosyayı çalıştırmak/kurmak. İmza ya da özet tutmazsa güncelleme **asla** uygulanmaz.
- Pano içeriği, dosya adı, ayar gibi kullanıcı verisinin ağa çıkması. İstekler yalnızca GitHub'a gider ve
  kullanıcıya ait hiçbir veri içermez (User-Agent: `UsefulDesktopApps-Updater/<app>/<version>`).
- Kullanıcının işini bölmek: ImageToPdf'te açık bir çalışma varken ya da ForceDelete bir silme yaparken
  yeniden başlatmak; ClipboardManager'da geçmiş penceresi açıkken yeniden başlatmak; kullanıcının kapattığı
  bir uygulamayı güncelleme sonrası kendiliğinden yeniden açmak.
- Güncellemenin kullanıcı verisini ya da izinlerini bozması: ClipboardManager geçmişinin okunamaz hale
  gelmesi, macOS Erişilebilirlik izninin düşmesi, kullanıcının kapattığı bir özelliğin (Windows ile başlat,
  sağ tık menüsü, masaüstü/Gönder kısayolu) güncellemeyle geri açılması.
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

- Her uygulamanın tek sürüm kaynağı vardır (`pyproject.toml`'daki `version` alanı ya dinamik yapılır ya da
  CI'da `__version__` ile eşitliği denetlenir; seçim builder'ın):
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
- **Anahtarları kim üretir (kullanıcının kararı: B):** Ed25519 anahtarı ve macOS sertifikası (§8) uygulama
  sırasında Claude tarafından bu oturumda, depoya eklenecek `scripts/generate_signing_keys.py` ile üretilir.
  Bu oturumun GitHub erişimi Actions secret'larına yazamıyor (API 403), bu yüzden:
  1. Betik, secret değerlerini ve yedeği tek bir dosyada (`signing-keys-backup.txt`, oturumun geçici
     klasöründe, depoya **asla** eklenmez) üretir; dosya kullanıcıya dosya kartı olarak gönderilir.
     Gizli değerler sohbet metnine yazılmaz.
  2. Kullanıcı üç değeri GitHub › Settings › Secrets and variables › Actions'a ekler
     (`UPDATE_SIGNING_KEY`, `MACOS_SIGNING_P12`, `MACOS_SIGNING_P12_PASSWORD`) ve dosyayı parola
     yöneticisinde saklar.
  3. Claude geçici kopyaları siler. Açık anahtar ve sertifikanın ortak adı koda girer.
  Secret'lar eklenene kadar yayın işi imza adımında açık bir hata mesajıyla durur (yarım Release
  oluşturmaz); geri kalan her şey (testler, paketler) çalışmaya devam eder. Aynı betik ileride kullanıcının
  kendi bilgisayarında anahtar yenilemek için de kullanılabilir.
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
- Ağ: yalnızca `https://api.github.com` ve Release varlık indirmeleri (`github.com`'dan GitHub'ın kendi
  depolama alanına yönlendirme). Yönlendirme hedefi ana bilgisayar listesiyle **kısıtlanmaz** (GitHub bu adı
  değiştirebiliyor); güven, HTTPS + imza + SHA-256'ya dayanır. HTTPS sertifika doğrulaması açık; proxy için
  sistem ayarları (`urllib` varsayılanı).
- Hata ayıklama/test için: ortam değişkeni `USEFULAPPS_UPDATE_FEED` (API taban adresi) ve
  `USEFULAPPS_UPDATE_PUBKEY` (açık anahtar, base64) — yalnızca **ikisi birlikte** verilirse geçerli; CI'daki
  uçtan uca test bunları kullanır. Kullanıcıyla aynı yetkiyle çalışan biri zaten istediği kodu
  çalıştırabildiği için ek bir yetki açığı yaratmaz. `USEFULAPPS_DISABLE_UPDATE=1` güncelleyiciyi tamamen
  kapatır.

### 4. Kurulum türlerine göre uygulama

Kurulum türü çalışma anında belirlenir:

- **Windows, Inno ile kurulmuş:** exe'nin klasöründe `unins000.exe` var → setup indirilir ve
  `setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /TASKS="" [/RELAUNCH]` ile çalıştırılır.
  - `/TASKS=""`: güncellemede **hiçbir görev seçilmez**. Böylece Inno, kurulumda seçilmiş ama kullanıcının
    sonradan kapattığı şeyleri (ClipboardManager "Windows ile başlat" kaydı, ForceDelete `--register`
    sağ tık kaydı, ImageToPdf/ForceDelete masaüstü ve Gönder kısayolları) geri yazmaz; açık olanlara da
    dokunmaz (Inno seçilmeyen görevin eski çıktısını silmez). `UsePreviousTasks` davranışına güvenilmez.
    Görevsiz Başlat menüsü kısayolu her zamanki gibi yenilenir. Uçtan uca test hem "açık olan açık kalır"
    hem "kapatılan kapalı kalır" durumunu doğrular.
  - `/RELAUNCH` yalnızca sürekli çalışan uygulamalarda (ClipboardManager) verilir. Inno betiğine bu
    parametre varken uygulamayı kurulum sonunda başlatan bir `[Run]` girdisi eklenir (`Check:` ile komut
    satırı parametresine bakan bir fonksiyon). ImageToPdf ve ForceDelete kapanırken kurulduğu için
    **yeniden açılmaz**.
  - Uygulama setup'ı başlattıktan sonra kendini kapatır; Inno'nun `CloseApplications` ayarı kalan süreci
    kapatır. Bu yüzden ImageToPdf, başka bir ImageToPdf penceresi/süreci açıksa kurulumu başlatmaz, bir
    sonraki kapanışa erteler (çalışan kopyaları denetlemenin yolu builder'ın: ör. adlandırılmış mutex
    sayacı ya da süreç listesi).
- **Windows, taşınabilir zip (ClipboardManager/ImageToPdf/ForceDelete):** otomatik kurulmaz. "Güncelle (vX)"
  Release sayfasını açar.
- **Windows, MouseJiggler tek exe:** yeni exe `MouseJiggler.exe.new` olarak indirilir → çalışan
  `MouseJiggler.exe` → `MouseJiggler.exe.old` olarak yeniden adlandırılır (Windows çalışan exe'nin
  yeniden adlandırılmasına izin verir) → `.new` → `MouseJiggler.exe` → yeni exe
  `--after-update <PID>` ile başlatılır → eski süreç çıkar. Yeni süreç, tek örnek kilidini
  (`Local\MouseJiggler_single_instance`) almadan **önce** verilen PID'in (PyInstaller tek dosya exe'si iki
  süreçtir: başlatıcı + uygulama; beklenecek olan başlatıcıdır, uygulama tarafında `os.getppid()`) bitmesini
  en fazla ~30 sn bekler; sonra `.old`'u silmeyi dener. Klasöre yazma izni yoksa düğmeye düşer.
  "Windows ile başlat" kaydı aynı yolu gösterdiği için değişmez.
- **macOS `.app`:** `…-macos-app.zip` indirilir, `ditto -x -k` ile geçici klasöre açılır, açılan
  paketin `CFBundleIdentifier`'ı beklenenle aynı mı kontrol edilir. `.app`'in üst klasörüne yazma izni
  varsa, uygulamayla aynı birimde bir geçici klasöre taşınır ve küçük bir yardımcı kabuk betiği
  (`/bin/sh`, ayrık süreç) başlatılır: uygulamanın PID'i bitene kadar bekler → eski `.app`'i yanına
  `.old` adıyla taşır → yenisini yerine taşır → `.old`'u siler → `open` ile yeni uygulamayı açar.
  Herhangi bir adım başarısız olursa eski `.app`'i geri koyup onu açar. `open` adımı yalnızca
  ClipboardManager için yapılır; ImageToPdf kapanırken kurulduğu için yeniden açılmaz. Yazma izni yoksa (ör. yönetici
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
  imza anahtarı ve macOS sertifikası secret'ları; Release silmenin geri alma etkisi ve §8'deki veri kuralı),
  kurallara "yeni uygulama güncelleyiciyi kopyalar ve yayın işini ekler" maddesi. CI kuralı ("yalnızca o
  uygulamanın klasörü değiştiğinde çalışır") şu şekilde güncellenir: "… o uygulamanın klasörü ya da depo
  geneli güncelleme altyapısı (`scripts/`, ortak `updater.py`) değiştiğinde çalışır; yayın yalnızca o
  uygulamanın sürümü değişince yapılır".
- Her uygulamanın README'si: güncelleme davranışı, ayar, gizlilik ifadesinin güncellenmesi.
- **Yeni uygulamalar için rehber (kullanıcı isteği):** Kök `README.md`'ye "Yeni bir uygulamaya otomatik
  güncelleme ekleme" bölümü: yeni yazılan her uygulamanın bu sistemi kullanması beklenir. Adım adım
  kontrol listesi: (1) `updater.py`'yi kopyala ve `scripts/check_updater_copies.py` listesine ekle,
  (2) tek bir `__version__` kaynağı ve slug belirle, (3) `build.py` çıktı adlarını tablodaki desene uydur
  (macOS için `…-macos-app.zip`), (4) Inno betiğine `/RELAUNCH` girdisini ekle (sürekli çalışan
  uygulamalarda), (5) iş akışına `release` işini ve `paths:` girdilerini ekle, (6) uygulamaya ayar +
  "Güncellemeleri denetle…" + "Güncelle (vX)" arayüzünü ekle, (7) README'ye güncelleme ve gizlilik
  notunu yaz, (8) §8'deki veri uyumluluğu kuralına uy. Kökteki "Kurallar" listesine de "Yeni uygulamalar
  otomatik güncelleme sistemini kullanır" maddesi eklenir ve bölüme bağlantı verilir. `MacOS/README.md`
  ve CI kuralı metni de buna göre güncellenir.

### 8. Güncellemenin veriyi ve izinleri bozmaması

- **macOS kod imzası:** Bugün `build.py` her derlemede yeni bir ad-hoc imza atıyor; macOS her derlemeyi
  ayrı bir uygulama sayıyor. Sonuç: her güncellemeden sonra ClipboardManager'ın Erişilebilirlik izni
  (yapıştırma) sessizce düşer ve anahtar zinciri, geçmişin şifreleme anahtarını okumak için parola sorar.
  Çözüm: kendinden imzalı, uzun ömürlü **sabit bir kod imzalama sertifikası** (Code Signing EKU) üretilir;
  `.p12` dosyası ve parolası GitHub secret'ı olarak saklanır (`MACOS_SIGNING_P12`,
  `MACOS_SIGNING_P12_PASSWORD`); macOS CI işi bunu geçici bir anahtar zincirine alıp
  `codesign --force --deep --sign "<sertifika adı>"` ile imzalar. Böylece uygulamanın kimliği
  ("designated requirement") derlemeler arasında aynı kalır ve izinler korunur. Secret yoksa (fork, PR,
  yerel derleme) bugünkü ad-hoc imzaya düşülür. Gatekeeper ilk kurulumda yine "sağ tık › Aç" ister
  (Developer ID değil); bu README'de zaten anlatılıyor. Sertifikaya geçişten önceki ad-hoc sürümden ilk
  güncellemede izin bir kez daha verilmelidir; ClipboardManager bunu algılayıp mevcut izin isteme akışını
  gösterir.
- **Şifreleme anahtarı güvencesi (ClipboardManager):** `load_or_create_master_key` bugün anahtarı
  okuyamazsa sessizce yeni anahtar üretiyor; eski kayıtlar çözülemez hale geliyor. Değişiklik: veritabanında
  kayıt varken anahtar okunamazsa yeni anahtar üretilmez; kullanıcıya "Geçmiş şifreleme anahtarına
  erişilemedi" denir ve iki seçenek sunulur: *Tekrar dene* (anahtar zinciri iznini yeniden ister) ya da
  *Yeni geçmiş başlat* (eski veritabanı silinmez, `history-unreadable-<tarih>.db` olarak kenara alınır).
- **Geri alma güvenliği:** "Release'i silince herkes önceki sürüme döner" kuralı ancak önceki sürüm veriyi
  okuyabiliyorsa işe yarar (ClipboardManager `_migrate` yeni şema sürümünde başlamayı reddediyor; ayar
  dosyalarında da sürüm alanı var). Kural (kök README'ye yazılır): **bir sürüm, bir önceki sürümün
  okuyamayacağı bir veri/şema değişikliği yapmaz.** Kırıcı bir değişiklik gerekiyorsa iki sürüme bölünür:
  önce okuyabilen sürüm, sonra yazan sürüm. Bu kuralın otomatik denetimi yok; README ve PR açıklamasındaki
  bir madde ile korunur.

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
