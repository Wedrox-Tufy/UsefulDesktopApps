# Mouse Jiggler (Windows)

Sistem tepsisinde (saatin yanında) çalışan küçük bir uygulama:

- Bilgisayar seçtiğin süre boyunca **boştaysa** fareyi 1 piksel oynatıp geri getirir. Böylece bilgisayar boşta kalmış sayılmaz ve uygulamalar seni "uzakta" göstermez.
- **Ekranın kapanmasını** ve bilgisayarın uyumasını engeller (menüden kapatılabilir).
- Sen fareyi/klavyeyi kullanırken hiçbir şey yapmaz.
- Ayarları hatırlar (`%APPDATA%\MouseJiggler\settings.json`). İstersen Windows açılınca kendiliğinden başlar.
- Kendini günceller: yeni sürüm çıkınca indirip exe'yi değiştirir ve yeniden başlar (menüden kapatılabilir).

## Tepsi menüsü

| Menü | Ne yapar |
|---|---|
| **Aktif** | Aç/kapat. İkona tıklamak da aynı işi yapar. Yeşil ikon = aktif, gri = duraklatıldı |
| **Boşta kalınca oynat** | 30 sn / 1 dk / 2 dk / 5 dk |
| **Ekranı açık tut** | Ekran ve uyku zamanlayıcısını devre dışı bırakır |
| **Windows ile başlat** | Oturum açınca otomatik başlar |
| **Güncelle (vX)** | Yalnızca kendiliğinden kurulamayan bir yeni sürüm varsa görünür; Releases sayfasını açar |
| **Güncellemeleri denetle…** | Şimdi denetler; sonuç bildirim olarak görünür |
| **Güncellemeleri otomatik denetle** | Açıkken açılıştan 1 dk sonra ve günde bir kez denetler, yeni sürümü kurup yeniden başlar |
| **Çıkış** | Uygulamayı kapatır, ekran ayarlarını normale döndürür |

## Çalıştırma (Python ile)

Bu klasörde:

```bat
pip install -r requirements.txt
pythonw jiggler.py
```

`pythonw` konsol penceresi açmadan başlatır. Uygulama tepsiye yerleşir; görmüyorsan saatin yanındaki `^` okuna tıkla.

## Tek .exe dosyası yapma

```bat
build.bat
```

Çıktı `dist\MouseJiggler.exe` (ve yayın için `dist\MouseJiggler-<sürüm>-windows.exe`) olur. Python kurulu
olmayan bilgisayarlarda da çalışır.

Hazır exe'yi [Releases](https://github.com/Wedrox-Tufy/UsefulDesktopApps/releases) sayfasından (`mouse-jiggler-v…` etiketli en son sürüm) indirip istediğin bir
klasöre `MouseJiggler.exe` adıyla koyabilirsin. Her push'ta GitHub Actions
(`.github/workflows/windows-mouse-jiggler.yml`) testleri ve uçtan uca güncelleme testini Windows'ta çalıştırır;
sürüm (`jiggler.py` › `__version__`) değişince yeni Release yayınlanır.

## Bilinmesi gerekenler

- Bilgisayar **kilitliyse** (Win+L) fare hareketi gönderilemez.
- İnternete yalnızca güncelleme denetimi için GitHub'a bağlanır (istekte uygulama adı ve sürümü dışında bilgi
  yoktur); *Güncellemeleri otomatik denetle* kapatılınca kendiliğinden hiç bağlanmaz.
- Güncelleme exe'nin bulunduğu klasöre yazabilmelidir; yazamıyorsa menüde *Güncelle (vX)* çıkar.
- PyInstaller ile üretilen `.exe` dosyalarını bazı antivirüsler (yanlışlıkla) şüpheli bulabilir.
- Şirket bilgisayarında kullanmadan önce IT politikalarına göz at.

## Test

```bat
python -m unittest -v
```
