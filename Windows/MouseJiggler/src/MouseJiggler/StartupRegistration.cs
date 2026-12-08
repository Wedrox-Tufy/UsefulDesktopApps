using System.Diagnostics;
using Microsoft.Win32;
using MouseJiggler.Core;

namespace MouseJiggler;

/// <summary>
/// "Windows ile başlat". Uygulama kendini Windows açılışına <b>kendisi eklemez</b>: kayıt defterine ya da Başlangıç
/// klasörüne kendiliğinden yazan imzasız programlar antivirüslerin davranış analizinde zararlı yazılım gibi görünür.
/// Bunun yerine Başlangıç klasörü açılır ve kısayolu kullanıcı koyar. Uygulama yalnızca var olan kaydı görür ve
/// istenirse kaldırır (kaldırmak zararsız bir işlemdir).
/// </summary>
internal static class StartupRegistration
{
    private const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";

    public static string StartupFolder => Environment.GetFolderPath(Environment.SpecialFolder.Startup);

    /// <summary>Python sürümünün (v1) yazdığı kayıt; varsa çalışmaya devam eder.</summary>
    public static bool LegacyRunValueExists()
    {
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(RunKey);
            return key?.GetValue(StartupNames.LegacyRunValue) is not null;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.Security.SecurityException)
        {
            return false;
        }
    }

    public static IReadOnlyList<string> Shortcuts()
    {
        try
        {
            return Directory.Exists(StartupFolder)
                ? Directory.EnumerateFiles(StartupFolder, "*.lnk")
                    .Where(f => StartupNames.IsOurShortcut(Path.GetFileName(f)))
                    .ToList()
                : [];
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return [];
        }
    }

    public static bool IsEnabled() => LegacyRunValueExists() || Shortcuts().Count > 0;

    /// <summary>Eski kayıt defteri değerini ve Başlangıç klasöründeki kısayolları kaldırır.</summary>
    public static void Disable()
    {
        using (var key = Registry.CurrentUser.OpenSubKey(RunKey, writable: true))
        {
            key?.DeleteValue(StartupNames.LegacyRunValue, throwOnMissingValue: false);
        }
        foreach (var shortcut in Shortcuts())
        {
            File.Delete(shortcut);
        }
    }

    /// <summary>Başlangıç klasörünü ve exe'nin klasörünü (exe seçili) açar; kısayolu kullanıcı sürükler.</summary>
    public static void OpenFoldersForSetup(string exePath)
    {
        Directory.CreateDirectory(StartupFolder);
        StartExplorer($"\"{StartupFolder}\"");
        StartExplorer($"/select,\"{exePath}\"");
    }

    private static void StartExplorer(string arguments)
    {
        using var _ = Process.Start(new ProcessStartInfo("explorer.exe", arguments) { UseShellExecute = true });
    }
}
