using System.Text.Json;

namespace MouseJiggler.Updates;

/// <summary>
/// <c>%LOCALAPPDATA%\MouseJiggler\update-state.json</c>. Biçim Python sürümüyle aynıdır: Python v1, kendini bu
/// sürüme güncellemeden hemen önce <c>pending_notice</c> yazar; bu sürüm de açılışta onu okuyup "güncellendi"
/// bildirimini gösterir.
/// </summary>
public sealed class UpdateState
{
    public const double CheckInterval = 24 * 3600;
    public const double RetryAfterError = 6 * 3600;

    public double LastCheck { get; set; }
    public string LastError { get; set; } = "";
    public string PendingNotice { get; set; } = "";
    /// <summary>İndirilip doğrulanmış ama henüz kurulmamış sürüm.</summary>
    public string ReadyVersion { get; set; } = "";

    public static UpdateState Load(string path)
    {
        var state = new UpdateState();
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(path)); // ReadAllText başta BOM varsa atlar
            var root = doc.RootElement;
            if (root.ValueKind != JsonValueKind.Object)
            {
                return state;
            }
            if (root.TryGetProperty("last_check", out var check) && check.ValueKind == JsonValueKind.Number)
            {
                state.LastCheck = check.GetDouble();
            }
            state.LastError = ReadString(root, "last_error");
            state.PendingNotice = ReadString(root, "pending_notice");
            state.ReadyVersion = ReadString(root, "ready_version");
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException)
        {
            return new UpdateState();
        }
        return state;
    }

    public void Save(string path)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var tmp = path + ".tmp";
        using (var stream = File.Create(tmp))
        using (var writer = new Utf8JsonWriter(stream))
        {
            writer.WriteStartObject();
            writer.WriteNumber("last_check", LastCheck);
            writer.WriteString("last_error", LastError);
            writer.WriteString("pending_notice", PendingNotice);
            writer.WriteString("ready_version", ReadyVersion);
            writer.WriteEndObject();
        }
        File.Move(tmp, path, overwrite: true);
    }

    public bool Due(double now)
    {
        var interval = LastError.Length > 0 ? RetryAfterError : CheckInterval;
        return LastCheck <= 0 || now < LastCheck || now - LastCheck >= interval;
    }

    private static string ReadString(JsonElement root, string name) =>
        root.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString()! : "";
}
