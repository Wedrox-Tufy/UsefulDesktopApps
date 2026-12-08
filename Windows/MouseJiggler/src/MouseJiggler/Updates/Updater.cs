namespace MouseJiggler.Updates;

/// <summary><c>Kind</c>: checking, up_to_date, downloading, ready, manual, error.</summary>
public sealed record UpdateEvent(string Kind, Manifest? Manifest = null, string? File = null, string Message = "");

/// <summary>
/// Kontrol + indirme (Python: <c>updater.Updater</c>). <c>onEvent</c> arka plan iş parçacığından çağrılır; arayüze
/// taşımak uygulamanın işi. <paramref name="assetKind"/> bu kurulumun kendini güncelleyebileceği paket türüdür;
/// <c>null</c> ise güncelleme yalnızca elle yapılabilir ve <c>manual</c> olayı Release sayfasını bildirir.
/// </summary>
public sealed class Updater(
    string slug,
    string currentVersion,
    string dataDir,
    string? assetKind,
    Action<UpdateEvent> onEvent,
    Func<string, string?>? env = null,
    Func<double>? clock = null,
    Func<string, byte[], Manifest?>? fetchLatest = null,
    Func<Asset, string, string>? download = null)
{
    private readonly Func<string, string?> _env = env ?? Environment.GetEnvironmentVariable;
    private readonly Func<double> _clock = clock ?? (() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000.0);
    private readonly Func<string, byte[], Manifest?> _fetch =
        fetchLatest ?? ((feed, key) => UpdateFeed.FetchLatest(slug, currentVersion, feed, key));
    private readonly Func<Asset, string, string> _download =
        download ?? ((asset, dir) => UpdateFeed.Download(asset, dir, UpdateFeed.UserAgent(slug, currentVersion)));
    private readonly object _lock = new();
    private bool _busy;

    public string DownloadDir { get; } = Path.Combine(dataDir, "updates");
    public string StatePath { get; } = Path.Combine(dataDir, "update-state.json");
    public UpdateEvent? Ready { get; private set; }

    /// <summary>Kontrolü arka planda başlatır (zaten sürüyorsa hiçbir şey yapmaz).</summary>
    public void Check(bool manual = false) => Task.Run(() => RunCheck(manual));

    /// <summary>Kontrol + indirme, çağıran iş parçacığında. Son olayı döndürür (atlandıysa <c>null</c>).</summary>
    public UpdateEvent? RunCheck(bool manual = false)
    {
        UpdateState state;
        lock (_lock)
        {
            if (_busy)
            {
                return null;
            }
            state = UpdateState.Load(StatePath);
            // Önceki açılışta indirilip kurulamamış bir sürüm varsa 24 saat beklenmez.
            var pending = state.ReadyVersion.Length > 0 && state.ReadyVersion != currentVersion;
            if (!manual && !pending && !state.Due(_clock()))
            {
                return null;
            }
            if (Ready is not null && !manual)
            {
                return null;
            }
            _busy = true;
        }
        try
        {
            return Run(state);
        }
        finally
        {
            lock (_lock)
            {
                _busy = false;
            }
        }
    }

    private UpdateEvent Run(UpdateState state)
    {
        Emit(new UpdateEvent("checking"));
        Manifest? manifest;
        try
        {
            var (feed, key) = UpdateFeed.Config(_env);
            manifest = _fetch(feed, key);
        }
        catch (Exception e)
        {
            return Fail(state, e);
        }
        state.LastError = "";

        Asset? asset = null;
        if (manifest is not null && ManifestReader.NeedsUpdate(manifest, currentVersion) && assetKind is not null)
        {
            manifest.Assets.TryGetValue(assetKind, out asset);
        }
        if (asset is null)
        {
            // Kurulacak bir şey yok: bekleyen (geri çekilmiş olabilecek) indirme de bırakılır.
            Ready = null;
            state.ReadyVersion = "";
            state.LastCheck = _clock();
            Save(state);
            UpdateFeed.Cleanup(DownloadDir);
            var done = manifest is null || !ManifestReader.NeedsUpdate(manifest, currentVersion)
                ? new UpdateEvent("up_to_date", manifest)
                : new UpdateEvent("manual", manifest, Message: manifest.NotesUrl);
            Emit(done);
            return done;
        }

        // last_check indirme bitince yazılır: süreç indirme sırasında kapanırsa sonraki açılış yeniden dener.
        Emit(new UpdateEvent("downloading", manifest));
        var path = UpdateFeed.VerifiedFile(asset, DownloadDir);
        UpdateFeed.Cleanup(DownloadDir, keep: path);
        if (path is null)
        {
            try
            {
                path = _download(asset, DownloadDir);
            }
            catch (Exception e)
            {
                return Fail(state, e, manifest);
            }
        }
        state.LastCheck = _clock();
        state.ReadyVersion = manifest!.Version;
        Save(state);
        var ready = new UpdateEvent("ready", manifest, path);
        Ready = ready;
        Emit(ready);
        return ready;
    }

    /// <summary>Kurulum başlatılmadan hemen önce çağrılır; yeni sürüm açılınca bir kez bildirim gösterilir.</summary>
    public void MarkInstalled(string version)
    {
        var state = UpdateState.Load(StatePath);
        state.PendingNotice = version;
        state.ReadyVersion = "";
        Save(state);
    }

    /// <summary>Bu açılış bir güncellemenin sonucuysa yeni sürüm numarası (bir kez), değilse boş metin.</summary>
    public string TakeNotice()
    {
        var state = UpdateState.Load(StatePath);
        if (state.PendingNotice.Length == 0)
        {
            return "";
        }
        var version = state.PendingNotice;
        state.PendingNotice = "";
        Save(state);
        return version == currentVersion ? version : "";
    }

    private UpdateEvent Fail(UpdateState state, Exception e, Manifest? manifest = null)
    {
        state.LastError = UpdateFeed.FriendlyError(e);
        state.LastCheck = _clock();
        Save(state);
        var failed = new UpdateEvent("error", manifest, Message: state.LastError);
        Emit(failed);
        return failed;
    }

    private void Save(UpdateState state)
    {
        try
        {
            state.Save(StatePath);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
        }
    }

    private void Emit(UpdateEvent e)
    {
        try
        {
            onEvent(e);
        }
        catch
        {
            // Arayüz hatası güncelleyiciyi durdurmasın.
        }
    }
}
