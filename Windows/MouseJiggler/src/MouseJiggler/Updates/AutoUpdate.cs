using MouseJiggler.Core;

namespace MouseJiggler.Updates;

/// <summary>
/// Tepsi uygulamasının güncelleme mantığı (Python: <c>jiggler.py › AutoUpdate</c>). Güncelleyicinin olayları arka
/// plan iş parçacığından gelir ve <c>post</c> ile arayüz iş parçacığına taşınır; buradaki her şey orada çalışır.
/// </summary>
public sealed class AutoUpdate : IDisposable
{
    public static readonly TimeSpan FirstCheck = TimeSpan.FromMinutes(1);
    /// <summary>Saatte bir bakılır; asıl aralığı (24 saat) güncelleyici belirler.</summary>
    public static readonly TimeSpan TickInterval = TimeSpan.FromHours(1);

    private readonly Settings _settings;
    private readonly Action<string> _notify;
    private readonly Action _quitApp;
    private readonly Action _refreshMenu;
    private readonly Action<Action> _post;
    private readonly Action<string> _installer;
    private readonly Action<string> _openUrl;
    private readonly Func<string, string?> _env;
    private System.Threading.Timer? _timer;
    private bool _manual;

    public AutoUpdate(Settings settings, Action<string> notify, Action quitApp, Action refreshMenu, Action<Action> post,
        Func<Action<UpdateEvent>, Updater> updaterFactory, Action<string> installer, Action<string> openUrl,
        Func<string, string?>? env = null)
    {
        _settings = settings;
        _notify = notify;
        _quitApp = quitApp;
        _refreshMenu = refreshMenu;
        _post = post;
        _installer = installer;
        _openUrl = openUrl;
        _env = env ?? Environment.GetEnvironmentVariable;
        Updater = updaterFactory(e => _post(() => SafeOnEvent(e)));
    }

    public Updater Updater { get; }

    /// <summary>Elle kurulacak sürümün manifesti ("Güncelle (vX)" menüsü).</summary>
    public Manifest? Offer { get; private set; }

    public string? OfferLabel => Offer is null ? null : $"Güncelle (v{Offer.Version})";

    public void Start()
    {
        var notice = Updater.TakeNotice();
        if (notice.Length > 0)
        {
            _notify($"{AppInfo.DisplayName} v{notice} sürümüne güncellendi.");
        }
        if (UpdateFeed.SmokeMode(_env))
        {
            Check(manual: true);
        }
        _timer = new System.Threading.Timer(_ => _post(Tick), null, FirstCheck, TickInterval);
    }

    public void Tick()
    {
        if (_settings.AutoUpdate)
        {
            Check(manual: false);
        }
    }

    public void Check(bool manual)
    {
        _manual = _manual || manual;
        Updater.Check(manual);
    }

    public void ToggleAuto() => _settings.AutoUpdate = !_settings.AutoUpdate;

    public void OpenOffer()
    {
        if (Offer is not null && Uri.TryCreate(Offer.NotesUrl, UriKind.Absolute, out var uri)
            && (uri.Scheme == Uri.UriSchemeHttps || uri.Scheme == Uri.UriSchemeHttp))
        {
            _openUrl(uri.AbsoluteUri);
        }
    }

    /// <summary>Python'daki gibi: olay işlenirken çıkan beklenmeyen bir hata uygulamayı düşürmez.</summary>
    private void SafeOnEvent(UpdateEvent e)
    {
        try
        {
            OnEvent(e);
        }
        catch (Exception)
        {
            // Güncelleme isteğe bağlı bir özellik; bir sonraki denetim yeniden dener.
        }
    }

    /// <summary>Arayüz iş parçacığında çalışır.</summary>
    public void OnEvent(UpdateEvent e)
    {
        var manual = _manual;
        if (e.Kind is "up_to_date" or "error" or "ready" or "manual")
        {
            _manual = false;
        }
        switch (e.Kind)
        {
            case "up_to_date" when manual:
                _notify($"{AppInfo.DisplayName} güncel (v{AppInfo.Version}).");
                break;
            case "error" when manual:
                _notify(e.Message);
                break;
            case "manual":
                ShowOffer(e.Manifest!, $"{AppInfo.DisplayName} v{e.Manifest!.Version} yayınlandı. "
                                       + "Tepsi menüsünden indirebilirsin.");
                break;
            case "ready":
                try
                {
                    Updater.MarkInstalled(e.Manifest!.Version);
                    _installer(e.File!);
                }
                catch (Exception ex) when (ex is UpdateException or IOException or UnauthorizedAccessException
                                               or System.ComponentModel.Win32Exception or InvalidOperationException)
                {
                    ShowOffer(e.Manifest!, $"Güncelleme kurulamadı: {ex.Message}", force: true);
                    return;
                }
                _quitApp(); // yeni sürüm bu süreç kapanınca devam eder
                break;
        }
    }

    private void ShowOffer(Manifest manifest, string message, bool force = false)
    {
        var first = Offer is null || Offer.Version != manifest.Version;
        Offer = manifest;
        if (first || force)
        {
            _notify(message);
        }
        _refreshMenu();
    }

    public void Dispose()
    {
        _timer?.Dispose();
        _timer = null;
    }
}
