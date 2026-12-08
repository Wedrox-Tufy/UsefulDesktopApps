using System.Runtime.InteropServices;
using System.Text.Json;
using MouseJiggler.Core;

namespace MouseJiggler.Tests;

public sealed class JiggleLoopTests
{
    private sealed class FakeSystem
    {
        public double Idle;
        public int Jiggles;
        public List<bool> Awake { get; } = [];

        public JiggleLoop Loop(Settings settings) => new(settings, () => Idle, () =>
        {
            Jiggles++;
            Idle = 0; // gerçekte de oynatma boşta kalma süresini sıfırlar
        }, Awake.Add);
    }

    [Fact]
    public void JigglesOnlyAfterInterval()
    {
        var fake = new FakeSystem { Idle = 59 };
        var loop = fake.Loop(new Settings { Interval = 60 });
        loop.Tick();
        Assert.Equal(0, fake.Jiggles);
        fake.Idle = 60;
        loop.Tick();
        Assert.Equal(1, fake.Jiggles);
    }

    [Fact]
    public void PausedDoesNothingAndReleasesAwake()
    {
        var fake = new FakeSystem { Idle = 999 };
        fake.Loop(new Settings { Active = false }).Tick();
        Assert.Equal(0, fake.Jiggles);
        Assert.Equal([false], fake.Awake);
    }

    [Fact]
    public void KeepAwakeOnlyChangesOnTransition()
    {
        var fake = new FakeSystem();
        var settings = new Settings();
        var loop = fake.Loop(settings);
        loop.Tick();
        loop.Tick();
        Assert.Equal([true], fake.Awake);
        settings.KeepDisplayOn = false;
        loop.Tick();
        Assert.Equal([true, false], fake.Awake);
    }

    [Fact]
    public void ReleaseGivesDisplayBackToWindows()
    {
        var fake = new FakeSystem();
        var loop = fake.Loop(new Settings());
        loop.Tick();
        loop.Release();
        Assert.False(fake.Awake[^1]);
    }
}

public sealed class SettingsTests : IDisposable
{
    private readonly string _dir = Directory.CreateTempSubdirectory("mj-settings-").FullName;

    public void Dispose() => Directory.Delete(_dir, recursive: true);

    [Fact]
    public void MissingFileGivesDefaults()
    {
        var s = Settings.Load(Path.Combine(_dir, "yok", "settings.json"));
        Assert.True(s.Active);
        Assert.Equal(60, s.Interval);
        Assert.True(s.KeepDisplayOn);
        Assert.False(s.StartWithWindows);
        Assert.True(s.AutoUpdate);
    }

    [Fact]
    public void RoundTripCreatesFolder()
    {
        var path = Path.Combine(_dir, "x", "settings.json");
        new Settings { Active = false, Interval = 300, AutoUpdate = false }.Save(path);
        var loaded = Settings.Load(path);
        Assert.False(loaded.Active);
        Assert.Equal(300, loaded.Interval);
        Assert.False(loaded.AutoUpdate);
    }

    [Fact]
    public void ReadsFileWrittenByPythonVersion()
    {
        // Python v1'in json.dump(..., indent=2) çıktısı: güncellemeden sonra ayarlar korunmalı.
        var path = Path.Combine(_dir, "settings.json");
        File.WriteAllText(path, """
            {
              "active": false,
              "interval": 120,
              "keep_display_on": false,
              "start_with_windows": true,
              "auto_update": false
            }
            """);
        var s = Settings.Load(path);
        Assert.False(s.Active);
        Assert.Equal(120, s.Interval);
        Assert.False(s.KeepDisplayOn);
        Assert.True(s.StartWithWindows);
        Assert.False(s.AutoUpdate);
    }

    [Fact]
    public void ToleratesByteOrderMark()
    {
        var path = Path.Combine(_dir, "settings.json");
        File.WriteAllText(path, """{"interval": 300}""", new System.Text.UTF8Encoding(encoderShouldEmitUTF8Identifier: true));
        Assert.Equal(300, Settings.Load(path).Interval);
    }

    [Fact]
    public void WritesSameKeysAsPythonVersion()
    {
        // Geri alma kuralı: bir önceki (Python) sürüm bu dosyayı okuyabilmeli.
        var path = Path.Combine(_dir, "settings.json");
        new Settings { Interval = 30 }.Save(path);
        using var doc = JsonDocument.Parse(File.ReadAllText(path));
        Assert.Equal(["active", "interval", "keep_display_on", "start_with_windows", "auto_update"],
            doc.RootElement.EnumerateObject().Select(p => p.Name));
        Assert.Equal(JsonValueKind.True, doc.RootElement.GetProperty("active").ValueKind);
        Assert.Equal(30, doc.RootElement.GetProperty("interval").GetInt32());
    }

    [Theory]
    [InlineData("""{"interval": 7, "active": "yes"}""")]
    [InlineData("""{"interval": 60.5, "active": 1}""")]
    [InlineData("""{"interval": "60", "active": null}""")]
    [InlineData("{bozuk")]
    [InlineData("[1, 2]")]
    public void InvalidValuesFallBackToDefaults(string json)
    {
        var path = Path.Combine(_dir, "settings.json");
        File.WriteAllText(path, json);
        var s = Settings.Load(path);
        Assert.Equal(60, s.Interval);
        Assert.True(s.Active);
    }

    [Fact]
    public void Labels()
    {
        Assert.Equal("30 saniye", Settings.IntervalLabel(30));
        Assert.Equal("2 dakika", Settings.IntervalLabel(120));
    }
}

public sealed class StartupNamesTests
{
    [Theory]
    [InlineData("MouseJiggler.exe - Kısayol.lnk", true)]
    [InlineData("MouseJiggler.exe - Shortcut.lnk", true)]
    [InlineData("mousejiggler.lnk", true)]
    [InlineData("MouseJiggler.exe", false)]
    [InlineData("Başka Uygulama.lnk", false)]
    public void RecognisesOurShortcut(string name, bool expected) =>
        Assert.Equal(expected, StartupNames.IsOurShortcut(name));
}

public sealed class NativeStructTests
{
    [Fact]
    public void StructSizesMatchWindowsX64()
    {
        // Boyut yanlışsa SendInput sessizce başarısız olur; Windows x64'te sizeof(INPUT) == 40.
        Assert.Equal(8, IntPtr.Size);
        Assert.Equal(32, Marshal.SizeOf<NativeMethods.MOUSEINPUT>());
        Assert.Equal(40, Marshal.SizeOf<NativeMethods.INPUT>());
        Assert.Equal(8, Marshal.SizeOf<NativeMethods.LASTINPUTINFO>());
    }
}
