# Mouse Jiggler (Windows)

Sistem tepsisinde (saatin yanında) çalışan küçük bir uygulama. C# / .NET 10 (Windows Forms) ile yazılmıştır.

- Bilgisayar seçtiğin süre boyunca **boştaysa** fareyi 1 piksel oynatıp geri getirir. Böylece bilgisayar boşta kalmış sayılmaz ve uygulamalar seni "uzakta" göstermez.
- **Ekranın kapanmasını** ve bilgisayarın uyumasını engeller (menüden kapatılabilir).
- Sen fareyi/klavyeyi kullanırken hiçbir şey yapmaz.
- Ayarları hatırlar (`%APPDATA%\MouseJiggler\settings.json`).
- Kendini günceller: yeni sürüm çıkınca indirip exe'yi değiştirir ve yeniden başlar (menüden kapatılabilir).
- Tek bir `MouseJiggler.exe` dosyasıdır; kurulum gerekmez, .NET'in bilgisayarda kurulu olması da gerekmez
  (çalışma zamanı exe'nin içindedir).

## Tepsi menüsü

| Menü | Ne yapar |
|---|---|
| **Aktif** | Aç/kapat. İkona tıklamak da aynı işi yapar. Yeşil ikon = aktif, gri = duraklatıldı |
| **Boşta kalınca oynat** | 30 sn / 1 dk / 2 dk / 5 dk |
| **Ekranı açık tut** | Ekran ve uyku zamanlayıcısını devre dışı bırakır |
| **Windows ile başlat** | İşaretliyse oturum açınca başlar. İşaretli değilken tıklayınca Başlangıç klasörünü açar (aşağıya bak); işaretliyken tıklayınca kaydı kaldırır |
| **Güncelle (vX)** | Yalnızca kendiliğinden kurulamayan bir yeni sürüm varsa görünür; Releases sayfasını açar |
| **Güncellemeleri denetle…** | Şimdi denetler; sonuç bildirim olarak görünür |
| **Güncellemeleri otomatik denetle** | Açıkken açılıştan 1 dk sonra ve günde bir kez denetler, yeni sürümü kurup yeniden başlar |
| **Çıkış** | Uygulamayı kapatır, ekran ayarlarını normale döndürür |

### Windows açılışında başlatma

Uygulama kendini Windows açılışına **kendisi eklemez**. Kayıt defterine ya da Başlangıç klasörüne kendiliğinden
yazan imzasız programlar, antivirüslerin davranış analizinde zararlı yazılım gibi görünür. Bu yüzden:

1. Menüden **Windows ile başlat**'a tıkla. İki klasör açılır: Başlangıç klasörü ve `MouseJiggler.exe`'nin klasörü.
2. `MouseJiggler.exe`'yi **farenin sağ tuşuyla** Başlangıç klasörüne sürükle, bırakınca
   **Kısayolları burada oluştur**'u seç.

Elle yapmak istersen `Win + R` › `shell:startup` ile aynı klasörü açabilirsin. Menüdeki işaret, bu klasörde adı
`MouseJiggler` ile başlayan bir kısayol olup olmadığına bakar. İşaretliyken tıklamak kısayolu siler.

Python sürümünde (v1) "Windows ile başlat" açıldıysa o kayıt çalışmaya devam eder ve menüden kapatılabilir.

## Hazır exe

[Releases](https://github.com/Wedrox-Tufy/UsefulDesktopApps/releases) sayfasından `mouse-jiggler-v…` etiketli en
son sürümdeki `MouseJiggler-<sürüm>-windows.exe` dosyasını indir ve istediğin bir klasöre `MouseJiggler.exe` adıyla
koy.

## Derleme

[.NET 10 SDK](https://dotnet.microsoft.com/download) gerekir. Bu klasörde:

```bat
build.bat
```

Çıktı `dist\MouseJiggler.exe` (ve yayın için `dist\MouseJiggler-<sürüm>-windows.exe`) olur. Visual Studio ile
açmak için `MouseJiggler.slnx` dosyasını kullan.

Sürüm `src\MouseJiggler\MouseJiggler.csproj` içindeki `<Version>` öğesidir. Her push'ta GitHub Actions
(`.github/workflows/windows-mouse-jiggler.yml`) testleri, paketlenmiş exe'nin açıldığını, yayınlanmış Python
sürümünden (v1.0.0) bu sürüme geçişi ve uçtan uca güncelleme testini Windows'ta çalıştırır; sürüm değişince
yeni Release yayınlanır.

## Klasör yapısı

| Yol | İçerik |
|---|---|
| `src/MouseJiggler/Program.cs` | Giriş noktası: tek örnek kilidi, `--version`, güncelleme sonrası `--after-update PID` |
| `src/MouseJiggler/TrayApp.cs` | Tepsi ikonu ve menüsü |
| `src/MouseJiggler/NativeMethods.cs` | Fare hareketi (`SendInput`), boşta kalma süresi, ekranı açık tutma |
| `src/MouseJiggler/StartupRegistration.cs` | "Windows ile başlat" (yalnızca okur ve kaldırır) |
| `src/MouseJiggler/Core/` | Ayarlar ve oynatma döngüsü (Windows'a bağlı değil) |
| `src/MouseJiggler/Updates/` | Otomatik güncelleyici (aşağıya bak) |
| `tests/MouseJiggler.Tests/` | xUnit testleri; Windows gerektirmez |

## Otomatik güncelleme

Depodaki diğer uygulamalarla aynı sistemi kullanır (kök README › Otomatik güncelleme). `Updates/` klasörü,
Python uygulamalarının ortak `updater.py`'sinin C# karşılığıdır ve **aynı protokolü** konuşur: aynı Release
etiketleri (`mouse-jiggler-v<sürüm>`), aynı imzalı `update.json` ve Ed25519 açık anahtarı, aynı durum dosyası
(`%LOCALAPPDATA%\MouseJiggler\update-state.json`) ve aynı exe değiştirme yöntemi (`.old` / `--after-update PID`).
Bu sayede Python sürümü (v1) kendini C# sürümüne güncelleyebilir; C# sürümünün Release'i silinirse de Python
sürümüne geri dönülebilir.

`updater.py` ya da `scripts/make_update_manifest.py` içindeki kurallar değişirse buradaki karşılıkları da
değiştirilmelidir. `tests/MouseJiggler.Tests/Fixtures/make_fixtures.py`, Python güncelleyicisinin imzalı
örnekler için verdiği kararları kaydeder; C# testleri aynı kararı bekler.

## Bilinmesi gerekenler

- Bilgisayar **kilitliyse** (Win+L) fare hareketi gönderilemez.
- İnternete yalnızca güncelleme denetimi için GitHub'a bağlanır (istekte uygulama adı ve sürümü dışında bilgi
  yoktur, kullanıcı verisi gönderilmez); *Güncellemeleri otomatik denetle* kapatılınca kendiliğinden hiç
  bağlanmaz.
- Güncelleme exe'nin bulunduğu klasöre yazabilmelidir; yazamıyorsa menüde *Güncelle (vX)* çıkar.
- Exe kod imzalama sertifikasıyla imzalı değildir; bazı antivirüsler yeni ve imzasız programlara temkinli
  yaklaşabilir.
- Şirket bilgisayarında kullanmadan önce IT politikalarına göz at.

## Test

```bat
dotnet test tests\MouseJiggler.Tests
```
