# Mouse Jiggler (Windows)

Sistem tepsisinde (saatin yanında) çalışan küçük bir uygulama:

- Bilgisayar seçtiğin süre boyunca **boştaysa** fareyi 1 piksel oynatıp geri getirir. Böylece bilgisayar boşta kalmış sayılmaz ve uygulamalar seni "uzakta" göstermez.
- **Ekranın kapanmasını** ve bilgisayarın uyumasını engeller (menüden kapatılabilir).
- Sen fareyi/klavyeyi kullanırken hiçbir şey yapmaz.
- Ayarları hatırlar (`%APPDATA%\MouseJiggler\settings.json`). İstersen Windows açılınca kendiliğinden başlar.

## Tepsi menüsü

| Menü | Ne yapar |
|---|---|
| **Aktif** | Aç/kapat. İkona tıklamak da aynı işi yapar. Yeşil ikon = aktif, gri = duraklatıldı |
| **Boşta kalınca oynat** | 30 sn / 1 dk / 2 dk / 5 dk |
| **Ekranı açık tut** | Ekran ve uyku zamanlayıcısını devre dışı bırakır |
| **Windows ile başlat** | Oturum açınca otomatik başlar |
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

Çıktı `dist\MouseJiggler.exe` olur. Python kurulu olmayan bilgisayarlarda da çalışır.

Her push'ta GitHub Actions (`.github/workflows/windows-mouse-jiggler.yml`) testleri Windows'ta çalıştırır ve
`MouseJiggler.exe` dosyasını Actions sayfasından indirilebilir "artifact" olarak üretir.

## Bilinmesi gerekenler

- Bilgisayar **kilitliyse** (Win+L) fare hareketi gönderilemez.
- PyInstaller ile üretilen `.exe` dosyalarını bazı antivirüsler (yanlışlıkla) şüpheli bulabilir.
- Şirket bilgisayarında kullanmadan önce IT politikalarına göz at.

## Test

```bat
python -m unittest -v
```
