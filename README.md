# UsefulDesktopApps

Günlük işleri kolaylaştıran küçük masaüstü uygulamaları. Her uygulama, çalıştığı işletim sisteminin klasöründe
kendi alt klasöründe durur.

## Klasör yapısı

```
UsefulDesktopApps/
├── Windows/                 # Windows uygulamaları
│   └── MouseJiggler/
│       ├── README.md        # uygulamanın kendi açıklaması ve kurulumu
│       └── ...              # kaynak kod, build script'i, testler
├── MacOS/                   # macOS uygulamaları
│   └── README.md
└── .github/workflows/       # her uygulamanın derleme/test iş akışı
```

### Kurallar

- **Platform klasörü:** Uygulama hangi işletim sistemi içinse `Windows/` veya `MacOS/` altına girer.
- **Uygulama klasörü:** Her uygulamanın kendi klasörü vardır ve adı PascalCase yazılır (ör. `MouseJiggler`).
  Uygulamaya ait her şey (kod, bağımlılıklar, build script'i, testler) bu klasörün içinde kalır.
- **README:** Her uygulama klasöründe, uygulamanın ne yaptığını, nasıl çalıştırıldığını ve nasıl derlendiğini
  anlatan bir `README.md` bulunur.
- **CI:** Uygulamanın derleme/test iş akışı `.github/workflows/<platform>-<uygulama>.yml` adıyla eklenir ve
  yalnızca o uygulamanın klasörü değiştiğinde çalışır.
- Yeni uygulama ekleyince aşağıdaki tabloya da bir satır ekle.

## Uygulamalar

| Uygulama | Platform | Açıklama |
|---|---|---|
| [MouseJiggler](Windows/MouseJiggler) | Windows | Bilgisayar boştayken fareyi fark edilmeyecek kadar oynatır, ekranın kapanmasını ve uykuya geçmeyi engeller. Sistem tepsisinden yönetilir. |

## Lisans

[MIT](LICENSE)
