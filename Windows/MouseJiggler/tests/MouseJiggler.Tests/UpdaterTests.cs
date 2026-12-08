using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using MouseJiggler.Core;
using MouseJiggler.Updates;

namespace MouseJiggler.Tests;

public sealed class TempDir : IDisposable
{
    public string Path { get; } = Directory.CreateTempSubdirectory("mj-test-").FullName;

    public string this[string name] => System.IO.Path.Combine(Path, name);

    public void Dispose()
    {
        try
        {
            Directory.Delete(Path, recursive: true);
        }
        catch (IOException)
        {
        }
    }
}

public sealed class UpdateStateTests
{
    [Fact]
    public void RoundTripAndDue()
    {
        using var dir = new TempDir();
        var path = System.IO.Path.Combine(dir.Path, "a", "update-state.json");
        Assert.True(UpdateState.Load(path).Due(1000)); // hiç denetlenmemiş
        new UpdateState { LastCheck = 1000, ReadyVersion = "2.0.1" }.Save(path);
        var state = UpdateState.Load(path);
        Assert.Equal(1000, state.LastCheck);
        Assert.Equal("2.0.1", state.ReadyVersion);
        Assert.False(state.Due(1000 + 23 * 3600));
        Assert.True(state.Due(1000 + 24 * 3600));
        Assert.True(state.Due(999)); // saat geri alınmış
        state.LastError = "ağ yok";
        Assert.True(state.Due(1000 + 6 * 3600)); // hatadan sonra 6 saat
    }

    [Fact]
    public void ReadsFileWrittenByPythonVersion()
    {
        // Python v1 kendini bu sürüme güncellemeden hemen önce pending_notice yazar.
        using var dir = new TempDir();
        var path = dir["update-state.json"];
        File.WriteAllText(path,
            """{"last_check": 1765190000, "last_error": "", "pending_notice": "2.0.0", "ready_version": ""}""");
        var state = UpdateState.Load(path);
        Assert.Equal(1765190000, state.LastCheck);
        Assert.Equal("2.0.0", state.PendingNotice);
        File.WriteAllText(path, """{"last_check": true, "pending_notice": 5}""");
        Assert.Equal(0, UpdateState.Load(path).LastCheck);
        Assert.Equal("", UpdateState.Load(path).PendingNotice);
    }
}

public sealed class FeedConfigTests
{
    private static Func<string, string?> Env(params (string Key, string Value)[] values)
    {
        var map = values.ToDictionary(v => v.Key, v => v.Value);
        return key => map.GetValueOrDefault(key);
    }

    private const string Key32 = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=";

    [Fact]
    public void OverrideRequiresBothVariables()
    {
        Assert.Equal(UpdateFeed.DefaultFeed, UpdateFeed.Config(Env((UpdateFeed.EnvFeed, "http://127.0.0.1:1"))).Feed);
        Assert.Equal(UpdateFeed.DefaultFeed, UpdateFeed.Config(Env((UpdateFeed.EnvPubKey, Key32))).Feed);
        Assert.Equal(UpdateFeed.DefaultFeed,
            UpdateFeed.Config(Env((UpdateFeed.EnvFeed, "http://x"), (UpdateFeed.EnvPubKey, "QUJD"))).Feed); // 3 bayt
        var (feed, key) = UpdateFeed.Config(Env((UpdateFeed.EnvFeed, "http://127.0.0.1:1/"), (UpdateFeed.EnvPubKey, Key32)));
        Assert.Equal("http://127.0.0.1:1", feed);
        Assert.Equal(32, key.Length);
        Assert.Equal(32, UpdateFeed.Config(Env()).Key.Length);
    }

    [Fact]
    public void DisabledWhenNotPackagedOrByEnvironment()
    {
        Assert.True(UpdateFeed.Disabled(Env(), packaged: false));
        Assert.False(UpdateFeed.Disabled(Env(), packaged: true));
        Assert.True(UpdateFeed.Disabled(Env((UpdateFeed.EnvDisable, "1")), packaged: true));
    }

    [Fact]
    public void SmokeModeRequiresFeedOverride()
    {
        Assert.False(UpdateFeed.SmokeMode(Env((UpdateFeed.EnvSmoke, "1"))));
        Assert.True(UpdateFeed.SmokeMode(Env((UpdateFeed.EnvSmoke, "1"), (UpdateFeed.EnvFeed, "http://x"),
            (UpdateFeed.EnvPubKey, Key32))));
    }

    [Fact]
    public void FriendlyErrors()
    {
        Assert.Equal("x", UpdateFeed.FriendlyError(new UpdateException("x")));
        Assert.StartsWith("GitHub şu an", UpdateFeed.FriendlyError(new HttpRequestException("", null, HttpStatusCode.Forbidden)));
        Assert.StartsWith("GitHub şu an", UpdateFeed.FriendlyError(new HttpRequestException("", null, HttpStatusCode.TooManyRequests)));
        Assert.Equal("Güncelleme sunucusu hata verdi (HTTP 500).",
            UpdateFeed.FriendlyError(new HttpRequestException("", null, HttpStatusCode.InternalServerError)));
        Assert.StartsWith("Güncelleme sunucusuna ulaşılamadı", UpdateFeed.FriendlyError(new HttpRequestException("dns")));
        Assert.StartsWith("Güncelleme sunucusuna ulaşılamadı", UpdateFeed.FriendlyError(new TaskCanceledException()));
        Assert.StartsWith("Güncelleme denetlenemedi", UpdateFeed.FriendlyError(new InvalidOperationException("?")));
    }
}

/// <summary>GitHub Release API'sini taklit eden yerel sunucu (Python e2e testindeki gibi).</summary>
public sealed class FakeGitHub : IDisposable
{
    private readonly HttpListener _listener = new();
    private readonly Dictionary<string, byte[]> _files = new();
    public List<string> Requests { get; } = [];
    public List<string> Agents { get; } = [];
    public string Url { get; }
    public string ReleasesJson { get; set; } = "[]";
    public int StatusOverride { get; set; }
    /// <summary>Başlıkları ve ilk baytı gönderip sonra susan sunucu (takılan bağlantı).</summary>
    public bool Stall { get; set; }
    private readonly CancellationTokenSource _closing = new();

    public FakeGitHub()
    {
        var probe = new TcpListener(IPAddress.Loopback, 0);
        probe.Start();
        var port = ((IPEndPoint)probe.LocalEndpoint).Port;
        probe.Stop();
        Url = $"http://127.0.0.1:{port}";
        _listener.Prefixes.Add(Url + "/");
        _listener.Start();
        _ = Task.Run(Serve);
    }

    public string AddFile(string name, byte[] content)
    {
        _files[name] = content;
        return $"{Url}/dl/{name}";
    }

    private async Task Serve()
    {
        while (_listener.IsListening)
        {
            HttpListenerContext context;
            try
            {
                context = await _listener.GetContextAsync();
            }
            catch (Exception)
            {
                return;
            }
            var path = context.Request.Url!.PathAndQuery;
            lock (Requests)
            {
                Requests.Add(path);
                Agents.Add(context.Request.UserAgent ?? "");
            }
            byte[] body;
            var status = 200;
            if (StatusOverride != 0)
            {
                status = StatusOverride;
                body = "hata"u8.ToArray();
            }
            else if (path.StartsWith($"/repos/{UpdateFeed.Repo}/releases", StringComparison.Ordinal))
            {
                body = Encoding.UTF8.GetBytes(ReleasesJson);
            }
            else if (path.StartsWith("/dl/", StringComparison.Ordinal) && _files.TryGetValue(path[4..], out var file))
            {
                body = file;
            }
            else
            {
                status = 404;
                body = "yok"u8.ToArray();
            }
            context.Response.StatusCode = status;
            context.Response.ContentLength64 = body.Length;
            if (Stall)
            {
                var stalled = context;
                _ = Task.Run(async () =>
                {
                    try
                    {
                        await stalled.Response.OutputStream.WriteAsync(body.AsMemory(0, 1));
                        await stalled.Response.OutputStream.FlushAsync();
                        await Task.Delay(Timeout.Infinite, _closing.Token);
                    }
                    catch (Exception)
                    {
                    }
                });
                continue;
            }
            await context.Response.OutputStream.WriteAsync(body);
            context.Response.Close();
        }
    }

    public void Dispose()
    {
        _closing.Cancel();
        _listener.Close();
    }
}

public sealed class NetworkTests
{
    private static string Release(FakeGitHub gh, string tag, params string[] names) =>
        System.Text.Json.JsonSerializer.Serialize(new[]
        {
            new
            {
                tag_name = tag,
                published_at = "2026-12-08T10:00:00Z",
                draft = false,
                prerelease = false,
                assets = names.Select(n => new { name = n, browser_download_url = $"{gh.Url}/dl/{n}" }).ToArray(),
            },
        });

    [Fact]
    public void FetchLatestVerifiesSignedManifest()
    {
        using var gh = new FakeGitHub();
        var (raw, sig, _) = Fixtures.Case("ok");
        gh.AddFile("update.json", raw);
        gh.AddFile("update.json.sig", sig);
        gh.ReleasesJson = Release(gh, "mouse-jiggler-v2.0.1", "update.json", "update.json.sig",
            "MouseJiggler-2.0.1-windows.exe");
        var m = UpdateFeed.FetchLatest("mouse-jiggler", "2.0.0", gh.Url, Fixtures.TestPublicKey)!;
        Assert.Equal("2.0.1", m.Version);
        Assert.Equal($"{gh.Url}/dl/MouseJiggler-2.0.1-windows.exe", m.Assets["windows-exe"].Url);
        Assert.Equal($"/repos/{UpdateFeed.Repo}/releases?per_page=100", gh.Requests[0]);
        Assert.All(gh.Agents, a => Assert.Equal("UsefulDesktopApps-Updater/mouse-jiggler/2.0.0", a));
    }

    [Fact]
    public void FetchLatestErrors()
    {
        using var gh = new FakeGitHub();
        Assert.Null(UpdateFeed.FetchLatest("mouse-jiggler", "2.0.0", gh.Url, Fixtures.TestPublicKey)); // Release yok
        gh.ReleasesJson = Release(gh, "mouse-jiggler-v2.0.1", "MouseJiggler-2.0.1-windows.exe");
        Assert.Equal("Sürümde güncelleme bilgisi yok", Assert.Throws<UpdateException>(() =>
            UpdateFeed.FetchLatest("mouse-jiggler", "2.0.0", gh.Url, Fixtures.TestPublicKey)).Message);
        gh.ReleasesJson = "{\"message\": \"x\"}";
        Assert.Equal("Sürüm listesi okunamadı", Assert.Throws<UpdateException>(() =>
            UpdateFeed.FetchLatest("mouse-jiggler", "2.0.0", gh.Url, Fixtures.TestPublicKey)).Message);
        gh.StatusOverride = 403;
        var e = Assert.Throws<HttpRequestException>(() =>
            UpdateFeed.FetchLatest("mouse-jiggler", "2.0.0", gh.Url, Fixtures.TestPublicKey));
        Assert.StartsWith("GitHub şu an", UpdateFeed.FriendlyError(e));
    }

    [Fact]
    public void DownloadChecksSizeAndHash()
    {
        using var gh = new FakeGitHub();
        using var dir = new TempDir();
        var content = Encoding.UTF8.GetBytes("yeni exe");
        var url = gh.AddFile("MouseJiggler-2.0.1-windows.exe", content);
        var sha = Convert.ToHexStringLower(SHA256.HashData(content));
        var good = new Asset("windows-exe", "MouseJiggler-2.0.1-windows.exe", url, sha, content.Length);

        var path = UpdateFeed.Download(good, dir.Path, "test");
        Assert.Equal(content, File.ReadAllBytes(path));
        Assert.Equal(path, UpdateFeed.VerifiedFile(good, dir.Path));

        Assert.Throws<UpdateException>(() => UpdateFeed.Download(good with { Sha256 = new string('0', 64) }, dir.Path, "test"));
        Assert.Throws<UpdateException>(() => UpdateFeed.Download(good with { Size = 3 }, dir.Path, "test"));
        Assert.Throws<UpdateException>(() => UpdateFeed.Download(good with { Size = 100 }, dir.Path, "test"));
        Assert.Empty(Directory.GetFiles(dir.Path)); // başarısız indirme hiçbir şey bırakmaz
        Assert.Null(UpdateFeed.VerifiedFile(good, dir.Path));
    }

    [Fact]
    public void StalledServerTimesOut()
    {
        using var gh = new FakeGitHub { ReleasesJson = "[" + new string(' ', 1000) + "]", Stall = true };
        var watch = System.Diagnostics.Stopwatch.StartNew();
        var e = Assert.Throws<TimeoutException>(() =>
            UpdateFeed.FetchLatest("mouse-jiggler", "2.0.0", gh.Url, Fixtures.TestPublicKey, TimeSpan.FromSeconds(1)));
        Assert.InRange(watch.Elapsed, TimeSpan.Zero, TimeSpan.FromSeconds(15));
        Assert.StartsWith("Güncelleme sunucusuna ulaşılamadı", UpdateFeed.FriendlyError(e));

        using var dir = new TempDir();
        var content = new byte[4096];
        var url = gh.AddFile("MouseJiggler-2.0.1-windows.exe", content);
        var asset = new Asset("windows-exe", "MouseJiggler-2.0.1-windows.exe", url,
            Convert.ToHexStringLower(SHA256.HashData(content)), content.Length);
        watch.Restart();
        Assert.Throws<TimeoutException>(() => UpdateFeed.Download(asset, dir.Path, "test", timeout: TimeSpan.FromSeconds(1)));
        Assert.InRange(watch.Elapsed, TimeSpan.Zero, TimeSpan.FromSeconds(15));
        Assert.Empty(Directory.GetFiles(dir.Path));
    }

    [Fact]
    public void StrictBase64RejectsWhitespace()
    {
        Assert.Equal(new byte[] { 1, 2, 3 }, UpdateFeed.StrictBase64("AQID"));
        Assert.Throws<FormatException>(() => UpdateFeed.StrictBase64("AQ ID"));
        Assert.Throws<FormatException>(() => UpdateFeed.StrictBase64("AQID\n"));
        Assert.Throws<FormatException>(() => UpdateFeed.StrictBase64("AQI*"));
    }

    [Fact]
    public void CleanupKeepsOnlyRequestedFile()
    {
        using var dir = new TempDir();
        File.WriteAllText(dir["a.part"], "");
        File.WriteAllText(dir["keep.exe"], "");
        Directory.CreateDirectory(dir["eski"]);
        UpdateFeed.Cleanup(dir.Path, keep: dir["keep.exe"]);
        Assert.Equal(["keep.exe"], Directory.GetFileSystemEntries(dir.Path).Select(System.IO.Path.GetFileName));
        UpdateFeed.Cleanup(System.IO.Path.Combine(dir.Path, "yok")); // klasör yoksa sorun değil
    }
}

public sealed class UpdaterTests
{
    private static Manifest Manifest(string version, string kind = "windows-exe") => new(
        "mouse-jiggler", version, "https://example.invalid/notes",
        new Dictionary<string, Asset>
        {
            [kind] = new(kind, $"MouseJiggler-{version}-windows.exe", "https://example.invalid/x", new string('a', 64), 5),
        });

    private sealed class Harness : IDisposable
    {
        public readonly TempDir Dir = new();
        public readonly List<UpdateEvent> Events = [];
        public Manifest? Latest;
        public Exception? FetchError;
        public int Fetches;
        public int Downloads;
        public double Now = 1_000_000;

        public Updater Create(string current = "2.0.0", string? kind = "windows-exe") => new(
            "mouse-jiggler", current, Dir.Path, kind, Events.Add,
            env: _ => null,
            clock: () => Now,
            fetchLatest: (_, _) =>
            {
                Fetches++;
                return FetchError is null ? Latest : throw FetchError;
            },
            download: (asset, dir) =>
            {
                Downloads++;
                Directory.CreateDirectory(dir);
                var path = System.IO.Path.Combine(dir, asset.Name);
                File.WriteAllText(path, "exe");
                return path;
            });

        public void Dispose() => Dir.Dispose();
    }

    [Fact]
    public void UpToDateRecordsCheck()
    {
        using var h = new Harness { Latest = Manifest("2.0.0") };
        var e = h.Create().RunCheck()!;
        Assert.Equal("up_to_date", e.Kind);
        Assert.Equal(["checking", "up_to_date"], h.Events.Select(x => x.Kind));
        Assert.Equal(h.Now, UpdateState.Load(h.Dir["update-state.json"]).LastCheck);
        Assert.Null(h.Create().RunCheck()); // 24 saat dolmadı
        Assert.Equal("up_to_date", h.Create().RunCheck(manual: true)!.Kind);
        Assert.Equal(2, h.Fetches);
    }

    [Fact]
    public void NoReleaseIsUpToDate()
    {
        using var h = new Harness();
        Assert.Equal("up_to_date", h.Create().RunCheck()!.Kind);
    }

    [Fact]
    public void NewVersionIsDownloadedAndReady()
    {
        using var h = new Harness { Latest = Manifest("2.0.1") };
        var updater = h.Create();
        var e = updater.RunCheck()!;
        Assert.Equal("ready", e.Kind);
        Assert.Equal(["checking", "downloading", "ready"], h.Events.Select(x => x.Kind));
        Assert.True(File.Exists(e.File));
        Assert.Equal("2.0.1", UpdateState.Load(h.Dir["update-state.json"]).ReadyVersion);
        Assert.Null(updater.RunCheck()); // hazır olan varken otomatik denetim tekrar etmez
    }

    [Fact]
    public void PendingReadyVersionIsRetriedWithoutWaiting()
    {
        using var h = new Harness { Latest = Manifest("2.0.1") };
        h.Create().RunCheck();
        // Önceki açılış indirdi ama kuramadı: yeni açılış 24 saat beklemez.
        var e = h.Create().RunCheck()!;
        Assert.Equal("ready", e.Kind);
        Assert.Equal(2, h.Fetches);
    }

    [Fact]
    public void RollbackIsAnUpdate()
    {
        using var h = new Harness { Latest = Manifest("1.0.0") };
        Assert.Equal("ready", h.Create(current: "2.0.0").RunCheck()!.Kind);
    }

    [Fact]
    public void ManualWhenThisInstallCannotUpdateItself()
    {
        using var h = new Harness { Latest = Manifest("2.0.1") };
        var e = h.Create(kind: null).RunCheck()!;
        Assert.Equal("manual", e.Kind);
        Assert.Equal("https://example.invalid/notes", e.Message);
        Assert.Equal(0, h.Downloads);
    }

    [Fact]
    public void ErrorIsRecordedAndRetriedAfterSixHours()
    {
        using var h = new Harness { FetchError = new HttpRequestException("ağ yok") };
        var e = h.Create().RunCheck()!;
        Assert.Equal("error", e.Kind);
        Assert.StartsWith("Güncelleme sunucusuna ulaşılamadı", e.Message);
        Assert.Equal(e.Message, UpdateState.Load(h.Dir["update-state.json"]).LastError);
        h.Now += 5 * 3600;
        Assert.Null(h.Create().RunCheck());
        h.Now += 3600;
        h.FetchError = null;
        h.Latest = Manifest("2.0.0");
        Assert.Equal("up_to_date", h.Create().RunCheck()!.Kind);
        Assert.Equal("", UpdateState.Load(h.Dir["update-state.json"]).LastError);
    }

    [Fact]
    public void WithdrawnReadyDownloadIsDropped()
    {
        using var h = new Harness { Latest = Manifest("2.0.1") };
        h.Create().RunCheck();
        Assert.NotEmpty(Directory.GetFiles(h.Dir["updates"]));
        h.Latest = Manifest("2.0.0"); // 2.0.1 geri çekildi
        Assert.Equal("up_to_date", h.Create().RunCheck(manual: true)!.Kind);
        Assert.Empty(Directory.GetFiles(h.Dir["updates"]));
        Assert.Equal("", UpdateState.Load(h.Dir["update-state.json"]).ReadyVersion);
    }

    [Fact]
    public void NoticeIsShownOnceForTheRunningVersion()
    {
        using var h = new Harness();
        h.Create(current: "2.0.0").MarkInstalled("2.0.1");
        Assert.Equal("", h.Create(current: "2.0.0").TakeNotice()); // kurulum olmadıysa gösterilmez
        h.Create(current: "2.0.0").MarkInstalled("2.0.1");
        Assert.Equal("2.0.1", h.Create(current: "2.0.1").TakeNotice());
        Assert.Equal("", h.Create(current: "2.0.1").TakeNotice());
    }

    [Fact]
    public void BrokenEventHandlerDoesNotStopUpdater()
    {
        using var h = new Harness { Latest = Manifest("2.0.0") };
        var updater = new Updater("mouse-jiggler", "2.0.0", h.Dir.Path, "windows-exe",
            _ => throw new InvalidOperationException("arayüz"), env: _ => null, fetchLatest: (_, _) => h.Latest);
        Assert.Equal("up_to_date", updater.RunCheck()!.Kind);
    }
}

public sealed class OneFileInstallerTests
{
    [Fact]
    public void SwapAndRollback()
    {
        using var dir = new TempDir();
        var current = dir["MouseJiggler.exe"];
        File.WriteAllText(current, "v1");
        File.WriteAllText(dir["MouseJiggler.exe.new"], "v2");
        OneFileInstaller.Swap(dir["MouseJiggler.exe.new"], current);
        Assert.Equal("v2", File.ReadAllText(current));
        Assert.Equal("v1", File.ReadAllText(dir["MouseJiggler.exe.old"]));

        // Yeni dosya yoksa (taşınamazsa) eskisi geri konur.
        var e = Assert.Throws<UpdateException>(() => OneFileInstaller.Swap(dir["yok.exe"], current));
        Assert.StartsWith("Yeni sürüm yerine konamadı", e.Message);
        Assert.Equal("v2", File.ReadAllText(current));
    }

    [Fact]
    public void SwapWorksInUnicodePathWithSpaces()
    {
        using var dir = new TempDir();
        var folder = System.IO.Path.Combine(dir.Path, "Araçlar (Gökçe Ş)");
        Directory.CreateDirectory(folder);
        var current = System.IO.Path.Combine(folder, "MouseJiggler.exe");
        File.WriteAllText(current, "v1");
        File.WriteAllText(current + ".new", "v2");
        OneFileInstaller.Swap(current + ".new", current);
        Assert.Equal("v2", File.ReadAllText(current));
    }

    [Fact]
    public void InstallCopiesSwapsAndStartsNewExeWithPid()
    {
        using var dir = new TempDir();
        var current = dir["MouseJiggler.exe"];
        File.WriteAllText(current, "v1");
        var downloads = System.IO.Path.Combine(dir.Path, "updates");
        Directory.CreateDirectory(downloads);
        var downloaded = System.IO.Path.Combine(downloads, "MouseJiggler-2.0.1-windows.exe");
        File.WriteAllText(downloaded, "v2");
        ProcessStartInfo? started = null;
        OneFileInstaller.Install(downloaded, current, 4242, info => started = info);
        Assert.Equal("v2", File.ReadAllText(current));
        Assert.True(File.Exists(downloaded)); // indirme klasöründeki kopya yerinde kalır
        Assert.False(File.Exists(current + ".new"));
        Assert.NotNull(started);
        Assert.Equal(current, started!.FileName);
        Assert.Equal(["--after-update", "4242"], started.ArgumentList);
        Assert.Equal("1", started.Environment["PYINSTALLER_RESET_ENVIRONMENT"]);
    }

    [Fact]
    public void ChildEnvironmentDropsPyInstallerState()
    {
        var env = new Dictionary<string, string?>
        {
            ["_PYI_APPLICATION_HOME_DIR"] = "x",
            ["_MEIPASS2"] = "y",
            ["PATH"] = "p",
        };
        OneFileInstaller.CleanChildEnvironment(env);
        Assert.Equal(["PATH", "PYINSTALLER_RESET_ENVIRONMENT"], env.Keys.Order());
    }

    [Theory]
    [InlineData(new[] { "--after-update", "123" }, 123)]
    [InlineData(new[] { "x", "--after-update", "7" }, 7)]
    [InlineData(new[] { "--after-update" }, null)]
    [InlineData(new[] { "--after-update", "-5" }, null)]
    [InlineData(new[] { "--after-update", "abc" }, null)]
    [InlineData(new string[0], null)]
    public void ParsesAfterUpdatePid(string[] args, int? expected) =>
        Assert.Equal(expected, OneFileInstaller.AfterUpdatePid(args));

    [Fact]
    public void InstallKindDependsOnWritableFolder()
    {
        using var dir = new TempDir();
        Assert.Equal("windows-exe", OneFileInstaller.InstallKind(dir["MouseJiggler.exe"]));
        Assert.Null(OneFileInstaller.InstallKind(System.IO.Path.Combine(dir.Path, "yok", "MouseJiggler.exe")));
        Assert.Empty(Directory.GetFiles(dir.Path)); // deneme dosyası kalmaz
    }

    [Fact]
    public void FinishUpdateWaitsForOldProcessAndRemovesOldExe()
    {
        using var dir = new TempDir();
        var current = dir["MouseJiggler.exe"];
        File.WriteAllText(current, "v2");
        File.WriteAllText(current + ".old", "v1");
        using var sleeper = OperatingSystem.IsWindows()
            ? Process.Start(new ProcessStartInfo("powershell", "-NoProfile -Command Start-Sleep -Milliseconds 1500") { CreateNoWindow = true })!
            : Process.Start("sleep", "1.5");
        var watch = Stopwatch.StartNew();
        OneFileInstaller.FinishUpdate(current, sleeper.Id);
        Assert.True(sleeper.HasExited);
        Assert.True(watch.Elapsed > TimeSpan.FromMilliseconds(500));
        Assert.False(File.Exists(current + ".old"));

        // Süreç zaten yoksa beklemeden temizler.
        File.WriteAllText(current + ".old", "v1");
        OneFileInstaller.FinishUpdate(current, sleeper.Id);
        Assert.False(File.Exists(current + ".old"));
    }
}

public sealed class AutoUpdateTests
{
    private sealed class Harness : IDisposable
    {
        public readonly TempDir Dir = new();
        public readonly Settings Settings = new();
        public readonly List<string> Notes = [];
        public readonly List<string> Installed = [];
        public readonly List<string> Opened = [];
        public int Quits;
        public int Refreshes;
        public Manifest? Latest;
        public Exception? InstallError;
        public readonly AutoUpdate Auto;

        public Harness(string current = "2.0.0")
        {
            Auto = new AutoUpdate(Settings, Notes.Add, () => Quits++, () => Refreshes++,
                post: action => { lock (this) { action(); } },
                updaterFactory: onEvent => new Updater("mouse-jiggler", current, Dir.Path, "windows-exe", onEvent,
                    env: _ => null, fetchLatest: (_, _) => Latest, download: (asset, dir) =>
                    {
                        Directory.CreateDirectory(dir);
                        var path = System.IO.Path.Combine(dir, asset.Name);
                        File.WriteAllText(path, "exe");
                        return path;
                    }),
                installer: file =>
                {
                    if (InstallError is not null)
                    {
                        throw InstallError;
                    }
                    Installed.Add(file);
                },
                openUrl: Opened.Add,
                env: _ => null);
        }

        /// <summary>Elle denetimi başlatır ve arka plandaki denetimin bitmesini bekler.</summary>
        public void CheckAndWait(bool manual)
        {
            var before = Notes.Count + Installed.Count + Refreshes;
            Auto.Check(manual);
            SpinWait.SpinUntil(() => { lock (this) { return Notes.Count + Installed.Count + Refreshes > before; } },
                TimeSpan.FromSeconds(10));
        }

        public void Dispose()
        {
            Auto.Dispose();
            Dir.Dispose();
        }
    }

    private static Manifest Manifest(string version) => new("mouse-jiggler", version, "https://example.invalid/notes",
        new Dictionary<string, Asset>
        {
            ["windows-exe"] = new("windows-exe", $"MouseJiggler-{version}-windows.exe", "u", new string('a', 64), 3),
        });

    [Fact]
    public void ManualCheckReportsUpToDate()
    {
        using var h = new Harness { Latest = Manifest("2.0.0") };
        h.CheckAndWait(manual: true);
        Assert.Single(h.Notes);
        Assert.StartsWith("Mouse Jiggler güncel (v", h.Notes[0]);
    }

    [Fact]
    public void ReadyUpdateIsInstalledAndAppQuits()
    {
        using var h = new Harness { Latest = Manifest("2.0.1") };
        h.CheckAndWait(manual: false);
        Assert.Single(h.Installed);
        Assert.Equal(1, h.Quits);
        Assert.Equal("2.0.1", UpdateState.Load(System.IO.Path.Combine(h.Dir.Path, "update-state.json")).PendingNotice);
    }

    [Fact]
    public void FailedInstallOffersReleasePage()
    {
        using var h = new Harness { Latest = Manifest("2.0.1"), InstallError = new UpdateException("kilitli") };
        h.CheckAndWait(manual: false);
        Assert.Equal(0, h.Quits);
        Assert.Equal("Güncelleme kurulamadı: kilitli", h.Notes.Single());
        Assert.Equal("Güncelle (v2.0.1)", h.Auto.OfferLabel);
        h.Auto.OpenOffer();
        Assert.Equal(["https://example.invalid/notes"], h.Opened);
    }

    [Fact]
    public void EventsFollowPythonRules()
    {
        using var h = new Harness();
        h.Auto.OnEvent(new UpdateEvent("error", Message: "ağ yok")); // otomatik denetim hatası sessiz
        h.Auto.OnEvent(new UpdateEvent("up_to_date"));
        Assert.Empty(h.Notes);
        h.Auto.OnEvent(new UpdateEvent("manual", Manifest("2.0.1")));
        h.Auto.OnEvent(new UpdateEvent("manual", Manifest("2.0.1"))); // aynı sürüm bir kez bildirilir
        Assert.Single(h.Notes);
        Assert.Equal("Mouse Jiggler v2.0.1 yayınlandı. Tepsi menüsünden indirebilirsin.", h.Notes[0]);
    }

    [Fact]
    public void OfferOnlyOpensWebAddresses()
    {
        using var h = new Harness();
        h.Auto.OnEvent(new UpdateEvent("manual", Manifest("2.0.1") with { NotesUrl = "file:///C:/Windows/notepad.exe" }));
        h.Auto.OpenOffer();
        Assert.Empty(h.Opened);
    }

    [Fact]
    public void StartShowsNoticeAfterUpdateAndTickRespectsSetting()
    {
        using var h = new Harness(current: AppInfo.Version);
        h.Auto.Updater.MarkInstalled(AppInfo.Version);
        h.Auto.Start();
        Assert.Equal($"Mouse Jiggler v{AppInfo.Version} sürümüne güncellendi.", h.Notes.Single());
        h.Auto.ToggleAuto();
        Assert.False(h.Settings.AutoUpdate);
    }
}
