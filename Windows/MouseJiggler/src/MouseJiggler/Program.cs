using MouseJiggler.Core;
using MouseJiggler.Updates;

namespace MouseJiggler;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Contains("--version"))
        {
            // Çıktı yalnızca yönlendirilmişse görünür (WinExe); build betiği ve testler böyle okur.
            Console.Out.WriteLine($"{AppInfo.Name} {AppInfo.Version}");
            return 0;
        }

        // Güncelleme sonrası: eski süreç kapanmadan tek örnek kilidi alınamaz; önce onun çıkmasını bekle.
        if (OneFileInstaller.AfterUpdatePid(args) is int pid)
        {
            OneFileInstaller.FinishUpdate(Environment.ProcessPath!, pid);
        }

        using var mutex = new Mutex(initiallyOwned: false, AppInfo.SingleInstanceMutex, out var createdNew);
        if (!createdNew)
        {
            MessageBox.Show("Mouse Jiggler zaten çalışıyor. Sistem tepsisine (saat yanındaki ^ okuna) bak.",
                AppInfo.DisplayName, MessageBoxButtons.OK, MessageBoxIcon.Information);
            return 0;
        }

        ApplicationConfiguration.Initialize();
        SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());

        var settingsPath = Settings.DefaultPath();
        var settings = Settings.Load(settingsPath);
        settings.StartWithWindows = StartupRegistration.IsEnabled(); // gerçek durum kayıt defteri/Başlangıç klasöründe
        using var app = new TrayApp(settings, settingsPath);
        Application.Run(app);
        GC.KeepAlive(mutex);
        return 0;
    }
}
