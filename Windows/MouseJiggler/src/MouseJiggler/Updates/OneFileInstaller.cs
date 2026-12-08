using System.Diagnostics;

namespace MouseJiggler.Updates;

/// <summary>
/// Tek exe'nin kendini değiştirmesi (Python: <c>install_kind / swap_onefile / apply_onefile /
/// finish_onefile_update</c>). Windows çalışan bir exe'nin adının değiştirilmesine izin verir: çalışan exe
/// <c>.old</c> yapılır, yenisi yerine konur ve <c>--after-update PID</c> ile başlatılır. Yeni exe eski süreç
/// bitene kadar bekler ve <c>.old</c> dosyasını siler.
/// </summary>
public static class OneFileInstaller
{
    public const string AfterUpdateArg = "--after-update";
    public const string AssetKind = "windows-exe";

    /// <summary>Exe'nin klasörüne yazılabiliyorsa <c>windows-exe</c>; değilse <c>null</c> (yalnızca elle güncelleme).</summary>
    public static string? InstallKind(string executable) =>
        Writable(Path.GetDirectoryName(executable)!) ? AssetKind : null;

    /// <summary>Klasöre gerçekten dosya yazılabiliyor mu (izin denetimi ACL'leri tam yansıtmaz; gerçek dosyayla dener).</summary>
    public static bool Writable(string folder)
    {
        if (!Directory.Exists(folder))
        {
            return false;
        }
        try
        {
            var probe = Path.Combine(folder, $".{Guid.NewGuid():N}.tmp");
            using (new FileStream(probe, FileMode.CreateNew, FileAccess.Write, FileShare.None, 1, FileOptions.DeleteOnClose))
            {
            }
            return true;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    public static string OldPath(string current) => current + ".old";

    /// <summary>Çalışan exe'yi <c>.old</c> yapıp yenisini yerine koyar; yenisi konamazsa eskisini geri koyar.</summary>
    public static void Swap(string newExe, string currentExe)
    {
        var old = OldPath(currentExe);
        try
        {
            File.Delete(old);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
        }
        try
        {
            File.Move(currentExe, old, overwrite: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            throw new UpdateException($"Uygulama dosyası değiştirilemedi: {e.Message}", e);
        }
        try
        {
            File.Move(newExe, currentExe, overwrite: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            try
            {
                File.Move(old, currentExe, overwrite: true);
            }
            catch (Exception restore) when (restore is IOException or UnauthorizedAccessException)
            {
            }
            throw new UpdateException($"Yeni sürüm yerine konamadı: {e.Message}", e);
        }
    }

    /// <summary>
    /// İndirilen exe'yi önce çalışan exe'nin yanına (<c>.new</c>) kopyalar: farklı sürücüler arasında taşıma
    /// atomik değildir. Sonra takas edip yeni exe'yi <c>--after-update PID</c> ile başlatır; ardından çağıran
    /// uygulama kapanmalıdır.
    /// </summary>
    public static void Install(string downloaded, string currentExe, int pid, Action<ProcessStartInfo>? start = null)
    {
        var sibling = currentExe + ".new";
        try
        {
            File.Copy(downloaded, sibling, overwrite: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            throw new UpdateException($"Yeni sürüm kopyalanamadı: {e.Message}", e);
        }
        Swap(sibling, currentExe);
        var info = new ProcessStartInfo(currentExe)
        {
            UseShellExecute = false,
            WorkingDirectory = Path.GetDirectoryName(currentExe)!,
        };
        info.ArgumentList.Add(AfterUpdateArg);
        info.ArgumentList.Add(pid.ToString(System.Globalization.CultureInfo.InvariantCulture));
        CleanChildEnvironment(info.Environment);
        if (start is not null)
        {
            start(info);
        }
        else
        {
            using var _ = Process.Start(info);
        }
    }

    /// <summary>
    /// Başlatılan exe için ortam. Geri almada yeni exe Python (PyInstaller) sürümü olabilir: PyInstaller'ın iç
    /// değişkenleri devralınırsa kendini başka bir sürecin alt süreci sanar; bu yüzden atılır ve sıfırlama istenir.
    /// </summary>
    public static void CleanChildEnvironment(IDictionary<string, string?> environment)
    {
        foreach (var key in environment.Keys.ToList())
        {
            if (key.StartsWith("_PYI_", StringComparison.OrdinalIgnoreCase)
                || key.Equals("_MEIPASS2", StringComparison.OrdinalIgnoreCase))
            {
                environment.Remove(key);
            }
        }
        environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1";
    }

    /// <summary><c>--after-update PID</c> varsa PID; yoksa <c>null</c>.</summary>
    public static int? AfterUpdatePid(IReadOnlyList<string> args)
    {
        for (var i = 0; i < args.Count - 1; i++)
        {
            if (args[i] == AfterUpdateArg && int.TryParse(args[i + 1], System.Globalization.NumberStyles.None,
                    System.Globalization.CultureInfo.InvariantCulture, out var pid))
            {
                return pid;
            }
        }
        return null;
    }

    /// <summary>Yeni exe açılışında: eski süreç bitene kadar bekler, sonra <c>.old</c> dosyasını silmeyi dener.</summary>
    public static void FinishUpdate(string currentExe, int pid, TimeSpan? timeout = null)
    {
        WaitForExit(pid, timeout ?? TimeSpan.FromSeconds(30));
        var old = OldPath(currentExe);
        for (var i = 0; i < 20; i++)
        {
            if (!File.Exists(old))
            {
                return;
            }
            try
            {
                File.Delete(old);
                return;
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            {
                Thread.Sleep(100);
            }
        }
    }

    public static bool WaitForExit(int pid, TimeSpan timeout)
    {
        try
        {
            using var process = Process.GetProcessById(pid);
            return process.WaitForExit(timeout);
        }
        catch (Exception e) when (e is ArgumentException or InvalidOperationException
                                       or System.ComponentModel.Win32Exception)
        {
            return true; // süreç zaten yok (ya da erişilemiyor)
        }
    }
}
