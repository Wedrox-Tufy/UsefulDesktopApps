using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace MouseJiggler.Updates;

/// <summary>Güncelleme bulunamadı, doğrulanamadı ya da uygulanamadı (Python: <c>UpdateError</c>).</summary>
public sealed class UpdateException(string message, Exception? inner = null) : Exception(message, inner);

public sealed record Asset(string Kind, string Name, string Url, string Sha256, long Size);

public sealed record Manifest(string App, string Version, string NotesUrl, IReadOnlyDictionary<string, Asset> Assets);

/// <summary>
/// Release seçimi ve imzalı <c>update.json</c> doğrulaması. Kurallar Python güncelleyicisiyle
/// (<c>updater.py › select_release / parse_manifest</c>) birebir aynıdır; biri değişirse diğeri de değişmeli.
/// </summary>
public static partial class ManifestReader
{
    public const string ManifestName = "update.json";
    public const string SignatureName = "update.json.sig";

    [GeneratedRegex(@"\A[A-Za-z0-9._+-]+\z")]
    private static partial Regex SafeName();

    [GeneratedRegex(@"\A[0-9a-f]{64}\z")]
    private static partial Regex Sha256Hex();

    public static string TagPrefix(string slug) => $"{slug}-v";

    public static string TagVersion(string tag, string slug) => tag[TagPrefix(slug).Length..];

    /// <summary>Uygulamanın (taslak/ön sürüm olmayan) en son yayınlanan Release'i; yoksa <c>null</c>.</summary>
    public static JsonElement? SelectRelease(JsonElement releases, string slug)
    {
        var prefix = TagPrefix(slug);
        JsonElement? best = null;
        string bestPublished = "";
        foreach (var release in releases.EnumerateArray())
        {
            if (release.ValueKind != JsonValueKind.Object
                || !release.TryGetProperty("tag_name", out var tag) || tag.ValueKind != JsonValueKind.String)
            {
                continue;
            }
            var name = tag.GetString()!;
            if (!name.StartsWith(prefix, StringComparison.Ordinal) || name.Length <= prefix.Length
                || Truthy(release, "draft") || Truthy(release, "prerelease"))
            {
                continue;
            }
            var published = release.TryGetProperty("published_at", out var p) && p.ValueKind == JsonValueKind.String
                ? p.GetString()!
                : "";
            // En büyük published_at; eşitlikte ilk gelen kalır (Python max() ile aynı).
            if (best is null || string.CompareOrdinal(published, bestPublished) > 0)
            {
                best = release;
                bestPublished = published;
            }
        }
        return best;
    }

    /// <summary>Release'teki dosya adı → indirme adresi.</summary>
    public static Dictionary<string, string> AssetUrls(JsonElement release)
    {
        var urls = new Dictionary<string, string>(StringComparer.Ordinal);
        if (release.TryGetProperty("assets", out var assets) && assets.ValueKind == JsonValueKind.Array)
        {
            foreach (var asset in assets.EnumerateArray())
            {
                if (asset.ValueKind == JsonValueKind.Object
                    && asset.TryGetProperty("name", out var n) && n.ValueKind == JsonValueKind.String
                    && asset.TryGetProperty("browser_download_url", out var u) && u.ValueKind == JsonValueKind.String)
                {
                    urls[n.GetString()!] = u.GetString()!;
                }
            }
        }
        return urls;
    }

    /// <summary>İmzayı ve içeriği doğrulayıp manifesti döndürür; herhangi bir sorun <see cref="UpdateException"/>.</summary>
    public static Manifest Parse(byte[] raw, byte[] signatureBase64, string slug, string tagVersion,
        byte[] publicKey, IReadOnlyDictionary<string, string> assetUrls)
    {
        byte[] signature;
        try
        {
            signature = UpdateFeed.StrictBase64(Encoding.ASCII.GetString(signatureBase64).Trim());
        }
        catch (FormatException e)
        {
            throw new UpdateException("İmza okunamadı", e);
        }
        if (!Ed25519.Verify(publicKey, raw, signature))
        {
            throw new UpdateException("Güncelleme imzası geçersiz");
        }

        JsonDocument doc;
        try
        {
            doc = JsonDocument.Parse(raw);
        }
        catch (JsonException e)
        {
            throw new UpdateException("Güncelleme bilgisi okunamadı", e);
        }
        using (doc)
        {
            var data = doc.RootElement;
            // Python: data.get("schema") != 1 → 1, 1.0 ve true kabul edilir.
            if (data.ValueKind != JsonValueKind.Object || !data.TryGetProperty("schema", out var schema)
                || !(schema.ValueKind == JsonValueKind.True
                     || (schema.ValueKind == JsonValueKind.Number && schema.GetDouble() == 1)))
            {
                throw new UpdateException("Desteklenmeyen güncelleme biçimi");
            }
            if (GetString(data, "app") != slug)
            {
                throw new UpdateException("Güncelleme başka bir uygulamaya ait");
            }
            var version = GetString(data, "version");
            if (version is null || version != tagVersion)
            {
                throw new UpdateException("Güncelleme sürümü etiketle uyuşmuyor");
            }
            if (!data.TryGetProperty("assets", out var rawAssets) || rawAssets.ValueKind != JsonValueKind.Object)
            {
                throw new UpdateException("Güncelleme paketleri eksik");
            }
            var assets = new Dictionary<string, Asset>(StringComparer.Ordinal);
            foreach (var entry in rawAssets.EnumerateObject())
            {
                if (entry.Value.ValueKind != JsonValueKind.Object)
                {
                    throw new UpdateException("Bozuk paket bilgisi");
                }
                var name = GetString(entry.Value, "name");
                var sha = GetString(entry.Value, "sha256");
                if (name is null || !SafeName().IsMatch(name) || name.Contains("..", StringComparison.Ordinal))
                {
                    throw new UpdateException("Güvensiz paket adı");
                }
                if (sha is null || !Sha256Hex().IsMatch(sha))
                {
                    throw new UpdateException("Bozuk paket özeti");
                }
                if (!entry.Value.TryGetProperty("size", out var sizeElement) || sizeElement.ValueKind != JsonValueKind.Number
                    || !sizeElement.TryGetInt64(out var size) || size <= 0)
                {
                    throw new UpdateException("Bozuk paket boyutu");
                }
                if (!assetUrls.TryGetValue(name, out var url) || string.IsNullOrEmpty(url))
                {
                    throw new UpdateException($"Paket Release'te yok: {name}");
                }
                assets[entry.Name] = new Asset(entry.Name, name, url, sha, size);
            }
            return new Manifest(slug, version, GetString(data, "notes_url") ?? "", assets);
        }
    }

    /// <summary>En son yayınlanan sürüm çalışandan farklıysa kurulur (geri alma dahil).</summary>
    public static bool NeedsUpdate(Manifest manifest, string currentVersion) => manifest.Version != currentVersion;

    private static string? GetString(JsonElement obj, string name) =>
        obj.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString() : null;

    /// <summary>Python'daki doğruluk değeri (<c>not r.get("draft")</c>) ile aynı.</summary>
    private static bool Truthy(JsonElement obj, string name)
    {
        if (!obj.TryGetProperty(name, out var value))
        {
            return false;
        }
        return value.ValueKind switch
        {
            JsonValueKind.True => true,
            JsonValueKind.String => value.GetString()!.Length > 0,
            JsonValueKind.Number => value.GetDouble() != 0,
            JsonValueKind.Array => value.GetArrayLength() > 0,
            JsonValueKind.Object => value.EnumerateObject().Any(),
            _ => false,
        };
    }
}
