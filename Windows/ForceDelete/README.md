# ForceDelete (Windows)

Gezgin'in "dosya başka bir programda açık", "erişim engellendi" ya da "öğe bulunamadı" diyerek silmediği dosya
ve klasörleri silen küçük bir araç. Gezgin'de öğeye **sağ tık › Kilidi aç ve sil** demen yeterli.

Bunu "zorla" yapmaz, **güvenli yoldan** yapar. Eski Unlocker gibi araçlar dosyayı başka bir programın elinden
koparır (handle kapatır); bu, o programda veri bozulmasına ya da çökmeye yol açabilir. ForceDelete önce
sorunun nedenini bulur, sonra o soruna uygun en hafif çözümü uygular:

| Neden | ForceDelete ne yapar |
|---|---|
| Dosyayı bir program açık tutuyor | Windows'un kendi **Restart Manager** API'siyle hangi programın tuttuğunu gösterir. *Programı kapat* o programa normal "kapat" isteği gönderir (kaydedilmemiş değişiklik varsa program sorar). Kapanmazsa onayınla *Zorla sonlandır*. |
| Dosyayı Windows Gezgini tutuyor (önizleme, küçük resim) | Onayınla Gezgin'i yeniden başlatır. |
| Kilit hiç açılmıyor (hizmet, sürücü) | **Yeniden başlatınca sil**: Windows'un resmi yöntemiyle (`MoveFileEx`) öğe bir sonraki açılışta, hiçbir program onu açmadan silinir. |
| İzin / sahiplik sorunu (ör. TrustedInstaller) | Yönetici olarak açıldıysa sahipliği alıp izni düzeltir ve tekrar dener. Değilse *Yönetici olarak aç* düğmesini önerir. |
| Yol 260 karakterden uzun, ad `CON`/`NUL`/`AUX` gibi ayrılmış, ya da sonu nokta/boşlukla bitiyor | `\\?\` önekiyle doğrudan siler (Gezgin bunları silemez). |
| Salt okunur dosya | Özniteliği kaldırıp siler. |

### Güvenlik kuralları

- **Korunan konumlar silinmez:** `C:\Windows` ve içi, sürücü kökleri, `pagefile.sys` gibi kök sistem
  dosyaları. *Program Files*, *ProgramData*, *Kullanıcılar*, kullanıcı profili, Masaüstü/Belgeler/İndirilenler
  gibi klasörlerin **kendisi** de silinmez (içlerindeki öğeler silinebilir).
- **Varsayılan olarak Geri Dönüşüm Kutusu'na taşır.** Kalıcı silme ayrıca seçilir ve onay ister.
  Geri Dönüşüm Kutusu'nun alamadığı öğeler (USB bellek, ağ konumu, çok uzun yol) için ayrıca sorulur.
- **Sistem süreçleri ve Windows hizmetleri kapatılmaz.** Zorla sonlandırma her zaman onay ister.
- Bir programı kapatmadan önce sürecin başlangıç zamanı doğrulanır; aynı PID'yi sonradan almış başka bir
  program yanlışlıkla kapatılmaz.
- **Bağlantılar izlenmez:** Sembolik bağlantı ya da junction içeren bir klasör silinirken bağlantının
  gösterdiği yerdeki dosyalara dokunulmaz, yalnızca bağlantının kendisi silinir.
- Handle kapatma ya da çekirdek sürücüsü **yoktur**. İnternete yalnızca güncelleme denetimi için bağlanır
  (bkz. [Güncellemeler](#güncellemeler)); dosya adları ya da yolları hiçbir zaman gönderilmez.

## Kullanım

1. Gezgin'de silinemeyen dosya/klasörü (birden çok da olur) seç, **sağ tık › Kilidi aç ve sil**.
   Windows 11'de komut klasik menüdedir: *Daha fazla seçenek göster* (ya da **Shift + sağ tık**).
2. Pencere açılır ve öğeleri inceler. *Kullanan programlar* listesinde dosyayı tutan programlar görünür.
3. Gerekirse programı seçip **Programı kapat**, sonra **Sil**.
4. Yine silinmiyorsa **Yeniden başlatınca sil** (yönetici izni ister).

Birden çok öğe seçip sağ tıklayınca hepsi aynı pencerede toplanır. Uygulamayı Başlat menüsünden açarsan
*Dosya ekle… / Klasör ekle…* ile de kullanabilirsin. Kısayollar: `Enter` sil, `Del` listeden çıkar, `Esc` kapat.

## Kurulum

Paketleri [Releases](https://github.com/Wedrox-Tufy/UsefulDesktopApps/releases) sayfasından indir (`force-delete-v…` etiketli en son sürüm).
Kurduktan sonra yeni sürümler kendiliğinden gelir.

- `ForceDelete-<sürüm>-windows-setup.exe`: Yönetici izni istemeyen, kullanıcıya özel kurulum
  (`%LOCALAPPDATA%\Programs\ForceDelete`). Sağ tık menüsü kurulumda eklenir, kaldırınca silinir.
- `ForceDelete-<sürüm>-windows-portable.zip`: Kurulumsuz. Klasörü kalıcı bir yere çıkar, `ForceDelete.exe`'yi
  aç ve sağ alttaki **Menüye ekle**'ye bas. (Klasörü sonra taşırsan menüye tekrar eklemen gerekir.)

Sağ tık kaydı yalnızca senin kullanıcı hesabına (`HKCU\Software\Classes`) yazılır; yönetici izni gerekmez.

> PyInstaller ile üretilen `.exe` dosyaları imzasız olduğu için Windows SmartScreen ilk açılışta uyarı
> gösterebilir (*Ek bilgi › Yine de çalıştır*). Bazı antivirüsler de bu tür paketleri yanlışlıkla şüpheli
> bulabilir.

## Güncellemeler

- Pencere açılınca (son denetimden 24 saat geçtiyse) GitHub'daki son sürüm arka planda denetlenip indirilir.
  Hazır olunca alt satırda *Kapatınca vX kurulacak* yazar; güncelleme pencereyi kapatınca kurulur (bir silme
  sürüyorsa beklenir). Kapatma indirmeden önce olursa ya da kurulum yapılamazsa sonraki açılışta beklemeden
  yeniden denenir (bitmiş indirme yeniden kullanılır). Sağ tık menüsü kaydı olduğu gibi kalır: açıksa açık, kapattıysan kapalı.
- Alt satırdaki **Güncellemeleri denetle** ile elle denetlenir, **Otomatik** kutusuyla kapatılır
  (`%APPDATA%\ForceDelete\settings.json`).
- Komut satırı modları (`--cli`, `--register`, `--unregister`) hiçbir zaman ağa bağlanmaz.
- Taşınabilir zip'ten çalışırken kendiliğinden kurulmaz; alt satırdaki **Güncelle (vX)** Releases sayfasını açar.

## Komut satırı

```bat
ForceDelete.exe --cli [--permanent] [--close-lockers] [--on-reboot] [--report sonuc.json] YOL...
```

- `--cli`: Pencere açmadan siler, sonucu JSON olarak yazar. Hepsi silindiyse çıkış kodu 0, değilse 1.
- `--permanent`: Geri Dönüşüm Kutusu yerine kalıcı siler.
- `--close-lockers`: Kullanan programları kapatır, kapanmazsa sonlandırır (sistem süreçleri ve hizmetler hariç).
- `--on-reboot`: Yine silinemeyenleri yeniden başlatınca silinmek üzere işaretler (yönetici gerekir).
- `--register` / `--unregister`: Sağ tık menüsüne ekler / kaldırır.

`YOL` verilip `--cli` verilmezse öğeler pencerede açılır.

## Geliştirme

Gereksinim: Python 3.11+ (CI 3.12 kullanır). Çalışma zamanı bağımlılığı yoktur (tkinter, ctypes, winreg).

```bat
cd Windows\ForceDelete
python -m pip install -r requirements-dev.txt
python launcher.py
python build.py
```

`build.py`; simgeyi çizer, PyInstaller ile `dist\ForceDelete\` klasörünü, taşınabilir zip'i ve Inno Setup
kuruluysa kurulum dosyasını üretir. Tek dosya yerine klasör çıktısı kullanılır, çünkü sağ tıklayınca pencere
böylece çok daha hızlı açılır.

### Mimari

```
src/force_delete/
├── app.py               # giriş noktası: arayüz, --cli, --register/--unregister
├── single_instance.py   # çoklu seçimde tek pencere (adlandırılmış kanal)
├── core/
│   ├── paths.py         # \\?\ uzun yol, korunan konumlar, Geri Dönüşüm Kutusu uyumluluğu
│   ├── deleter.py       # inceleme, silme, teşhis, yeniden başlatınca silme
│   ├── lockers.py       # Restart Manager ile kilitleyen süreçleri bulma
│   ├── processes.py     # programı kapatma / sonlandırma (PID doğrulamalı)
│   ├── ownership.py     # sahiplik alma (icacls, SID ile; dil bağımsız)
│   ├── elevation.py     # yönetici denetimi, UAC ile yeniden başlatma
│   ├── context_menu.py  # sağ tık menüsü kaydı
│   ├── backend.py       # arayüzün kullandığı tek giriş noktası
│   ├── models.py        # veri tipleri
│   └── win32.py         # ctypes Windows API bağlamaları
└── ui/main_window.py    # tkinter penceresi
```

Arayüz için Qt yerine tkinter seçildi: sağ tıklayınca pencerenin hızlı açılması ve paketin küçük olması
(Python'la birlikte gelir) bu uygulamada daha önemli.

### Testler

```bat
python -m pytest -v
```

- `tests/unit`: Yol kuralları, silme mantığı (bağlantılar, 1200 seviye iç içe klasör, hata teşhisi), tek
  pencere iletişimi, komut satırı ve sahte backend ile tkinter arayüz akışı. Linux'ta da çalışır
  (arayüz testleri için `xvfb-run`).
- `tests/windows`: Gerçek Windows API'leriyle: başka bir sürecin açık tuttuğu dosyayı Restart Manager ile
  bulma, kapatıp silme, PID yeniden kullanımı koruması, Geri Dönüşüm Kutusu, uzun yollar ve `CON`/`NUL` gibi
  adlar, junction hedefinin korunması, sahiplik alma (yönetici), yeniden başlatınca silme sırası, sağ tık kaydı.
- `scripts/smoke_test.py`: Paketlenmiş `.exe`'yi aynı senaryolarla uçtan uca çalıştırır (CI).
