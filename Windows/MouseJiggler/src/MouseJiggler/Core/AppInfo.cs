using System.Reflection;

namespace MouseJiggler.Core;

public static class AppInfo
{
    public const string Name = "MouseJiggler";
    public const string DisplayName = "Mouse Jiggler";
    /// <summary>Güncelleme etiketleri: <c>mouse-jiggler-v&lt;sürüm&gt;</c>.</summary>
    public const string UpdateSlug = "mouse-jiggler";
    /// <summary>Python sürümüyle aynı ad: iki sürüm aynı anda çalışamaz.</summary>
    public const string SingleInstanceMutex = @"Local\MouseJiggler_single_instance";

    /// <summary>Proje dosyasındaki <c>Version</c> (ör. "2.0.0"); manifestteki sürümle birebir karşılaştırılır.</summary>
    public static string Version { get; } =
        typeof(AppInfo).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion
        ?? "0.0.0";

    /// <summary>
    /// Tek dosya olarak yayımlanmış exe mi? (<c>dotnet run</c> ile kaynaktan çalışırken değil.)
    /// Tek dosyalı pakette derlemelerin diskte bir yolu yoktur.
    /// </summary>
#pragma warning disable IL3000 // Tek dosyada boş dönmesi tam olarak aradığımız bilgi.
    public static bool IsPackaged => string.IsNullOrEmpty(typeof(AppInfo).Assembly.Location);
#pragma warning restore IL3000
}
