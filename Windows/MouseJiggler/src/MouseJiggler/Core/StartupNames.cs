namespace MouseJiggler.Core;

/// <summary>"Windows ile başlat" için platformdan bağımsız kurallar.</summary>
public static class StartupNames
{
    /// <summary>Python sürümünün <c>HKCU\...\Run</c> altına yazdığı değerin adı.</summary>
    public const string LegacyRunValue = AppInfo.Name;

    /// <summary>
    /// Başlangıç klasöründeki bir kısayol bu uygulamanın mı? Gezgin'in "Kısayol oluştur" komutu adı
    /// "MouseJiggler.exe - Kısayol.lnk" / "MouseJiggler.exe - Shortcut.lnk" gibi üretir.
    /// </summary>
    public static bool IsOurShortcut(string fileName) =>
        fileName.StartsWith(AppInfo.Name, StringComparison.OrdinalIgnoreCase)
        && fileName.EndsWith(".lnk", StringComparison.OrdinalIgnoreCase);
}
