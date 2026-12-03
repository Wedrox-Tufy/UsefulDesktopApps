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
  yalnızca o uygulamanın klasörü değiştiğinde çalışır (`CrossPlatform/` için platform adı `crossplatform`;
  iş akışı desteklenen her işletim sisteminde ayrı ayrı çalışır).
- Yeni uygulama ekleyince aşağıdaki tabloya da bir satır ekle.

## Uygulamalar

| Uygulama | Platform | Açıklama |
|---|---|---|
| [MouseJiggler](Windows/MouseJiggler) | Windows | Bilgisayar boştayken fareyi fark edilmeyecek kadar oynatır, ekranın kapanmasını ve uykuya geçmeyi engeller. Sistem tepsisinden yönetilir. |
| [ForceDelete](Windows/ForceDelete) | Windows | Gezgin'in silemediği dosya ve klasörleri sağ tık › *Kilidi aç ve sil* ile güvenli yoldan siler: kullanan programı bulup kapatır, izin/uzun yol/ayrılmış ad sorunlarını çözer, gerekirse yeniden başlatınca siler. Sistem konumlarına dokunmaz. |
| [ClipboardManager](CrossPlatform/ClipboardManager) | Windows, macOS | Kopyalanan metinlerin şifreli, kalıcı geçmişini tutar; kısayolla açılan pencereden arayıp seçilen içeriği etkin uygulamaya yapıştırır. Tepsiden / menü çubuğundan yönetilir. |
| [ImageToPdf](CrossPlatform/ImageToPdf) | Windows, macOS | Görselleri (JPEG, PNG, HEIC, WebP, TIFF…) istenen sırayla tek bir PDF'te birleştirir; sürükle-bırak ile sıralama, döndürme, sayfa boyutu/kenar boşluğu/kalite seçenekleri. |

## Lisans

[MIT](LICENSE)
