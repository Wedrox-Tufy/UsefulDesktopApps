using System.Net;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text.Json;

namespace MouseJiggler.Updates;

/// <summary>Güncelleme kaynağı (GitHub Release API'si), ortam değişkenleri ve indirme.</summary>
public static class UpdateFeed
{
    public const string Repo = "Wedrox-Tufy/UsefulDesktopApps";
    public const string DefaultFeed = "https://api.github.com";
    /// <summary>Release'leri imzalayan anahtarın açık yarısı (Ed25519, ham 32 bayt, base64). Python ile aynı.</summary>
    public const string PublicKeyBase64 = "2npkLmgjwiYvCN5GPdlyLTx135bg1F9J4Yn3kHjDcMs=";

    public const string EnvFeed = "USEFULAPPS_UPDATE_FEED";
    public const string EnvPubKey = "USEFULAPPS_UPDATE_PUBKEY";
    public const string EnvDisable = "USEFULAPPS_DISABLE_UPDATE";
    public const string EnvSmoke = "USEFULAPPS_UPDATE_SMOKE";

    private const int MaxMetadata = 4 * 1024 * 1024;
    private static readonly TimeSpan Timeout = TimeSpan.FromSeconds(30);

    private static (string Feed, byte[] Key)? Override(Func<string, string?> env)
    {
        var feed = env(EnvFeed);
        var key = env(EnvPubKey);
        if (string.IsNullOrEmpty(feed) || string.IsNullOrEmpty(key))
        {
            return null;
        }
        try
        {
            var raw = Convert.FromBase64String(key);
            return raw.Length == 32 ? (feed.TrimEnd('/'), raw) : null;
        }
        catch (FormatException)
        {
            return null;
        }
    }

    /// <summary>(API taban adresi, açık anahtar). Test beslemesi yalnızca iki değişken birlikte verilirse geçerli.</summary>
    public static (string Feed, byte[] Key) Config(Func<string, string?> env) =>
        Override(env) ?? (DefaultFeed, Convert.FromBase64String(PublicKeyBase64));

    /// <summary>Kaynaktan çalışırken (paketlenmemişken) ya da <c>USEFULAPPS_DISABLE_UPDATE=1</c> ise kapalı.</summary>
    public static bool Disabled(Func<string, string?> env, bool packaged) => !packaged || env(EnvDisable) == "1";

    /// <summary>Uçtan uca test: açılır açılmaz (1 dk beklemeden) denetle.</summary>
    public static bool SmokeMode(Func<string, string?> env) => env(EnvSmoke) == "1" && Override(env) is not null;

    public static string UserAgent(string slug, string version) => $"UsefulDesktopApps-Updater/{slug}/{version}";

    private static HttpClient CreateClient(string agent, TimeSpan timeout)
    {
        var client = new HttpClient { Timeout = timeout };
        // "Ad/slug/sürüm" biçimi .NET'in katı ürün belirteci kuralına uymaz; Python'daki gibi olduğu gibi gönderilir.
        client.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", agent);
        return client;
    }

    private static async Task<byte[]> ReadSmallAsync(HttpClient client, string url, string accept)
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, url);
        request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue(accept));
        using var response = await client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead).ConfigureAwait(false);
        response.EnsureSuccessStatusCode();
        await using var stream = await response.Content.ReadAsStreamAsync().ConfigureAwait(false);
        var buffer = new MemoryStream();
        var chunk = new byte[64 * 1024];
        int read;
        while ((read = await stream.ReadAsync(chunk).ConfigureAwait(false)) > 0)
        {
            buffer.Write(chunk, 0, read);
            if (buffer.Length > MaxMetadata)
            {
                throw new UpdateException("Beklenmeyen büyüklükte yanıt");
            }
        }
        return buffer.ToArray();
    }

    /// <summary>Uygulamanın en son yayınlanan sürümünün doğrulanmış manifesti; Release yoksa <c>null</c>.</summary>
    public static Manifest? FetchLatest(string slug, string currentVersion, string feed, byte[] publicKey)
    {
        using var client = CreateClient(UserAgent(slug, currentVersion), Timeout);
        var url = $"{feed.TrimEnd('/')}/repos/{Repo}/releases?per_page=100";
        var listing = ReadSmallAsync(client, url, "application/vnd.github+json").GetAwaiter().GetResult();
        JsonDocument doc;
        try
        {
            doc = JsonDocument.Parse(listing);
        }
        catch (JsonException e)
        {
            throw new UpdateException("Sürüm listesi okunamadı", e);
        }
        using (doc)
        {
            if (doc.RootElement.ValueKind != JsonValueKind.Array)
            {
                throw new UpdateException("Sürüm listesi okunamadı");
            }
            var release = ManifestReader.SelectRelease(doc.RootElement, slug);
            if (release is null)
            {
                return null;
            }
            var urls = ManifestReader.AssetUrls(release.Value);
            if (!urls.TryGetValue(ManifestReader.ManifestName, out var manifestUrl)
                || !urls.TryGetValue(ManifestReader.SignatureName, out var signatureUrl))
            {
                throw new UpdateException("Sürümde güncelleme bilgisi yok");
            }
            var raw = ReadSmallAsync(client, manifestUrl, "application/octet-stream").GetAwaiter().GetResult();
            var signature = ReadSmallAsync(client, signatureUrl, "application/octet-stream").GetAwaiter().GetResult();
            var tag = release.Value.GetProperty("tag_name").GetString()!;
            return ManifestReader.Parse(raw, signature, slug, ManifestReader.TagVersion(tag, slug), publicKey, urls);
        }
    }

    /// <summary>Paketi indirir; boyut ve SHA-256 tutmazsa dosyayı silip <see cref="UpdateException"/> verir.</summary>
    public static string Download(Asset asset, string destDir, string userAgent, CancellationToken cancel = default)
    {
        Directory.CreateDirectory(destDir);
        var target = Path.Combine(destDir, asset.Name);
        var part = target + ".part";
        try
        {
            using var client = CreateClient(userAgent, System.Threading.Timeout.InfiniteTimeSpan);
            using var request = new HttpRequestMessage(HttpMethod.Get, asset.Url);
            request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/octet-stream"));
            using var response = client.Send(request, HttpCompletionOption.ResponseHeadersRead, cancel);
            response.EnsureSuccessStatusCode();
            using var input = response.Content.ReadAsStream(cancel);
            using var sha = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
            long total = 0;
            using (var output = File.Create(part))
            {
                var chunk = new byte[64 * 1024];
                int read;
                while ((read = ReadWithTimeout(input, chunk, cancel)) > 0)
                {
                    total += read;
                    if (total > asset.Size)
                    {
                        throw new UpdateException("İndirilen paket beklenenden büyük");
                    }
                    sha.AppendData(chunk, 0, read);
                    output.Write(chunk, 0, read);
                }
            }
            if (total != asset.Size || Convert.ToHexStringLower(sha.GetHashAndReset()) != asset.Sha256)
            {
                throw new UpdateException("İndirilen paket doğrulanamadı");
            }
            File.Move(part, target, overwrite: true);
            return target;
        }
        catch
        {
            TryDelete(part);
            TryDelete(target);
            throw;
        }
    }

    /// <summary>Tek bir okuma 30 sn'den uzun sürerse bağlantı kopmuş sayılır (toplam süre sınırsız).</summary>
    private static int ReadWithTimeout(Stream input, byte[] buffer, CancellationToken cancel)
    {
        using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancel);
        cts.CancelAfter(Timeout);
        try
        {
            return input.ReadAsync(buffer, cts.Token).AsTask().GetAwaiter().GetResult();
        }
        catch (OperationCanceledException e) when (!cancel.IsCancellationRequested)
        {
            throw new TimeoutException("İndirme zaman aşımına uğradı", e);
        }
    }

    /// <summary>Daha önce indirilmiş paket boyut ve SHA-256 ile tutuyorsa yolu; yoksa <c>null</c>.</summary>
    public static string? VerifiedFile(Asset asset, string destDir)
    {
        var target = Path.Combine(destDir, asset.Name);
        try
        {
            if (new FileInfo(target).Length != asset.Size)
            {
                return null;
            }
            using var stream = File.OpenRead(target);
            return Convert.ToHexStringLower(SHA256.HashData(stream)) == asset.Sha256 ? target : null;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    /// <summary>İndirme klasöründe <paramref name="keep"/> dışındaki her şeyi siler (yarım indirmeler dahil).</summary>
    public static void Cleanup(string destDir, string? keep = null)
    {
        string[] entries;
        try
        {
            entries = Directory.GetFileSystemEntries(destDir);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return;
        }
        foreach (var entry in entries)
        {
            if (keep is not null && string.Equals(Path.GetFullPath(entry), Path.GetFullPath(keep), StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }
            try
            {
                if (Directory.Exists(entry))
                {
                    Directory.Delete(entry, recursive: true);
                }
                else
                {
                    File.Delete(entry);
                }
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            {
            }
        }
    }

    public static string FriendlyError(Exception e) => e switch
    {
        UpdateException => e.Message,
        HttpRequestException { StatusCode: HttpStatusCode.Forbidden or HttpStatusCode.TooManyRequests } =>
            "GitHub şu an isteği kabul etmiyor (çok fazla istek). Daha sonra yeniden denenecek.",
        HttpRequestException { StatusCode: { } code } => $"Güncelleme sunucusu hata verdi (HTTP {(int)code}).",
        HttpRequestException or IOException or SocketException or TimeoutException or TaskCanceledException
            or UnauthorizedAccessException =>
            "Güncelleme sunucusuna ulaşılamadı. İnternet bağlantını kontrol et.",
        _ => $"Güncelleme denetlenemedi: {e.Message}",
    };

    private static void TryDelete(string path)
    {
        try
        {
            File.Delete(path);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
        }
    }
}
