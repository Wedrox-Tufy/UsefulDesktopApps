using System.Text.Json;

namespace MouseJiggler.Core;

/// <summary>
/// Kullanıcı ayarları: <c>%APPDATA%\MouseJiggler\settings.json</c>.
/// Dosya biçimi (anahtar adları ve türleri) Python sürümüyle (v1) aynıdır; bir önceki sürüme geri dönülürse
/// ayarlar okunmaya devam eder (kök README › Geri alma kuralı).
/// </summary>
public sealed class Settings
{
    public static readonly int[] IntervalChoices = [30, 60, 120, 300];
    public const int DefaultInterval = 60;

    public bool Active { get; set; } = true;
    public int Interval { get; set; } = DefaultInterval;
    public bool KeepDisplayOn { get; set; } = true;
    /// <summary>Yalnızca bilgi amaçlı: Windows açılışında başlatma kaydının o anki durumu.</summary>
    public bool StartWithWindows { get; set; }
    public bool AutoUpdate { get; set; } = true;

    public static string DefaultPath()
    {
        var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        if (string.IsNullOrEmpty(appData))
        {
            appData = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        }
        return Path.Combine(appData, AppInfo.Name, "settings.json");
    }

    /// <summary>Dosya yoksa, bozuksa ya da bir değer geçersizse varsayılanlar kullanılır.</summary>
    public static Settings Load(string path)
    {
        var settings = new Settings();
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(path)); // ReadAllText başta BOM varsa atlar
            var root = doc.RootElement;
            if (root.ValueKind != JsonValueKind.Object)
            {
                return settings;
            }
            settings.Active = ReadBool(root, "active", settings.Active);
            settings.KeepDisplayOn = ReadBool(root, "keep_display_on", settings.KeepDisplayOn);
            settings.StartWithWindows = ReadBool(root, "start_with_windows", settings.StartWithWindows);
            settings.AutoUpdate = ReadBool(root, "auto_update", settings.AutoUpdate);
            if (root.TryGetProperty("interval", out var interval) && interval.ValueKind == JsonValueKind.Number
                && interval.TryGetInt32(out var seconds))
            {
                settings.Interval = seconds;
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException)
        {
            // Ayar okunamazsa varsayılanlarla devam edilir.
        }
        if (Array.IndexOf(IntervalChoices, settings.Interval) < 0)
        {
            settings.Interval = DefaultInterval;
        }
        return settings;
    }

    /// <summary>Kaydedilemezse sessizce geçilir: uygulama yine de çalışmaya devam etmeli.</summary>
    public void Save(string path)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            var tmp = path + ".tmp";
            using (var stream = File.Create(tmp))
            using (var writer = new Utf8JsonWriter(stream, new JsonWriterOptions { Indented = true }))
            {
                writer.WriteStartObject();
                writer.WriteBoolean("active", Active);
                writer.WriteNumber("interval", Interval);
                writer.WriteBoolean("keep_display_on", KeepDisplayOn);
                writer.WriteBoolean("start_with_windows", StartWithWindows);
                writer.WriteBoolean("auto_update", AutoUpdate);
                writer.WriteEndObject();
            }
            File.Move(tmp, path, overwrite: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
        }
    }

    private static bool ReadBool(JsonElement root, string name, bool fallback) =>
        root.TryGetProperty(name, out var value) && value.ValueKind is JsonValueKind.True or JsonValueKind.False
            ? value.GetBoolean()
            : fallback;

    public static string IntervalLabel(int seconds) =>
        seconds < 60 ? $"{seconds} saniye" : $"{seconds / 60} dakika";
}
