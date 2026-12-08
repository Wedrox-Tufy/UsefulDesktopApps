using System.Diagnostics;
using MouseJiggler.Core;
using MouseJiggler.Updates;

namespace MouseJiggler;

/// <summary>Sistem tepsisi arayüzü. Her şey arayüz iş parçacığında çalışır (zamanlayıcı dahil).</summary>
internal sealed class TrayApp : ApplicationContext
{
    private readonly Settings _settings;
    private readonly string _settingsPath;
    private readonly NotifyIcon _tray;
    private readonly ContextMenuStrip _menu;
    private readonly ToolStripMenuItem _active;
    private readonly ToolStripMenuItem _interval;
    private readonly ToolStripMenuItem _keepDisplay;
    private readonly ToolStripMenuItem _startup;
    private readonly ToolStripMenuItem? _offer;
    private readonly ToolStripMenuItem? _autoUpdate;
    private readonly System.Windows.Forms.Timer _timer;
    private readonly JiggleLoop _loop;
    private readonly AutoUpdate? _auto;
    private readonly Icon _activeIcon;
    private readonly Icon _pausedIcon;
    private bool _exiting;

    public TrayApp(Settings settings, string settingsPath)
    {
        _settings = settings;
        _settingsPath = settingsPath;
        var iconSize = SystemInformation.SmallIconSize.Width;
        _activeIcon = TrayIcons.Create(active: true, iconSize);
        _pausedIcon = TrayIcons.Create(active: false, iconSize);

        _menu = new ContextMenuStrip();
        _active = new ToolStripMenuItem("Aktif", null, (_, _) => ToggleActive());
        _active.Font = new Font(_active.Font, FontStyle.Bold); // ikona tıklamak da bunu yapar
        _interval = new ToolStripMenuItem("Boşta kalınca oynat");
        foreach (var seconds in Settings.IntervalChoices)
        {
            _interval.DropDownItems.Add(new ToolStripMenuItem(Settings.IntervalLabel(seconds), null, (_, _) =>
            {
                _settings.Interval = seconds;
                Refresh();
            }) { Tag = seconds });
        }
        _keepDisplay = new ToolStripMenuItem("Ekranı açık tut", null, (_, _) =>
        {
            _settings.KeepDisplayOn = !_settings.KeepDisplayOn;
            Refresh();
        });
        _startup = new ToolStripMenuItem("Windows ile başlat", null, (_, _) => ToggleStartup());
        _menu.Items.AddRange([_active, _interval, _keepDisplay, _startup]);

        if (!UpdateFeed.Disabled(Environment.GetEnvironmentVariable, AppInfo.IsPackaged))
        {
            var ui = SynchronizationContext.Current ?? new WindowsFormsSynchronizationContext();
            _auto = new AutoUpdate(
                settings,
                Notify,
                ExitThread,
                RefreshMenu,
                action => ui.Post(_ => { if (!_exiting) action(); }, null),
                onEvent => new Updater(AppInfo.UpdateSlug, AppInfo.Version, UpdateDataDir(),
                    OneFileInstaller.InstallKind(Environment.ProcessPath!), onEvent),
                file => OneFileInstaller.Install(file, Environment.ProcessPath!, Environment.ProcessId),
                OpenUrl);
            _offer = new ToolStripMenuItem("", null, (_, _) => _auto.OpenOffer()) { Visible = false };
            _autoUpdate = new ToolStripMenuItem("Güncellemeleri otomatik denetle", null, (_, _) =>
            {
                _auto.ToggleAuto();
                Refresh();
            });
            _menu.Items.AddRange([
                new ToolStripSeparator(),
                _offer,
                new ToolStripMenuItem("Güncellemeleri denetle…", null, (_, _) => _auto.Check(manual: true)),
                _autoUpdate,
            ]);
        }
        _menu.Items.AddRange([new ToolStripSeparator(), new ToolStripMenuItem("Çıkış", null, (_, _) => ExitThread())]);
        _menu.Opening += (_, _) =>
        {
            _settings.StartWithWindows = StartupRegistration.IsEnabled(); // kullanıcı kısayolu sonradan koymuş olabilir
            RefreshMenu();
        };

        _tray = new NotifyIcon { ContextMenuStrip = _menu, Icon = _activeIcon, Text = AppInfo.DisplayName };
        _tray.MouseClick += (_, e) =>
        {
            if (e.Button == MouseButtons.Left)
            {
                ToggleActive();
            }
        };
        _tray.Visible = true;

        _loop = new JiggleLoop(settings, NativeMethods.IdleSeconds, NativeMethods.Jiggle, NativeMethods.SetKeepAwake);
        _timer = new System.Windows.Forms.Timer { Interval = JiggleLoop.CheckEverySeconds * 1000 };
        _timer.Tick += (_, _) => _loop.Tick();

        Refresh();
        _loop.Tick();
        _timer.Start();
        _auto?.Start();
    }

    private static string UpdateDataDir()
    {
        var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (string.IsNullOrEmpty(local))
        {
            local = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        }
        return Path.Combine(local, AppInfo.Name);
    }

    private void ToggleActive()
    {
        _settings.Active = !_settings.Active;
        Refresh();
    }

    private void ToggleStartup()
    {
        if (StartupRegistration.IsEnabled())
        {
            try
            {
                StartupRegistration.Disable();
                Notify("Windows açılışında artık başlamayacak.");
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException
                                          or System.Security.SecurityException)
            {
                Notify($"Başlangıç ayarı değiştirilemedi: {e.Message}");
            }
        }
        else
        {
            try
            {
                StartupRegistration.OpenFoldersForSetup(Environment.ProcessPath!);
                Notify("İki klasör açıldı. MouseJiggler.exe'yi farenin sağ tuşuyla Başlangıç klasörüne sürükle "
                       + "ve \"Kısayolları burada oluştur\"u seç.");
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException
                                          or System.ComponentModel.Win32Exception)
            {
                Notify($"Başlangıç klasörü açılamadı: {e.Message}");
            }
        }
        _settings.StartWithWindows = StartupRegistration.IsEnabled();
        Refresh();
    }

    /// <summary>İkon, ipucu ve menüyü günceller; ayarları kaydeder.</summary>
    private void Refresh()
    {
        _tray.Icon = _settings.Active ? _activeIcon : _pausedIcon;
        var status = _settings.Active ? $"Aktif - {Settings.IntervalLabel(_settings.Interval)}" : "Duraklatıldı";
        _tray.Text = $"{AppInfo.DisplayName} ({status})";
        RefreshMenu();
        _settings.Save(_settingsPath);
    }

    private void RefreshMenu()
    {
        _active.Checked = _settings.Active;
        foreach (ToolStripMenuItem item in _interval.DropDownItems)
        {
            item.Checked = (int)item.Tag! == _settings.Interval;
        }
        _keepDisplay.Checked = _settings.KeepDisplayOn;
        _startup.Checked = _settings.StartWithWindows;
        if (_auto is not null)
        {
            _offer!.Text = _auto.OfferLabel ?? "";
            _offer.Visible = _auto.Offer is not null;
            _autoUpdate!.Checked = _settings.AutoUpdate;
        }
    }

    private void Notify(string message)
    {
        if (!_exiting)
        {
            _tray.ShowBalloonTip(5000, AppInfo.DisplayName, message, ToolTipIcon.Info);
        }
    }

    private static void OpenUrl(string url)
    {
        using var _ = Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
    }

    protected override void ExitThreadCore()
    {
        if (!_exiting)
        {
            _exiting = true;
            _timer.Stop();
            _loop.Release();
            _auto?.Dispose();
            _tray.Visible = false;
        }
        base.ExitThreadCore();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _timer.Dispose();
            _tray.Dispose();
            _menu.Dispose();
            _activeIcon.Dispose();
            _pausedIcon.Dispose();
        }
        base.Dispose(disposing);
    }
}
