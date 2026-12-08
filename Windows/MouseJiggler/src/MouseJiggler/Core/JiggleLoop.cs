namespace MouseJiggler.Core;

/// <summary>
/// Asıl iş: belirli aralıklarla <see cref="Tick"/> çağrılır.
/// Bilgisayar seçilen süre kadar boştaysa fare oynatılır; fareyi/klavyeyi kullanıcı kullanıyorsa hiçbir şey
/// yapılmaz (boşta kalma süresi zaten kısadır). "Ekranı açık tut" durumu yalnızca değiştiğinde uygulanır.
/// </summary>
/// <remarks>
/// Windows'ta "uyanık tut" isteği onu yapan iş parçacığına bağlıdır; bu yüzden <see cref="Tick"/> ve
/// <see cref="Release"/> hep aynı (arayüz) iş parçacığından çağrılmalıdır.
/// </remarks>
public sealed class JiggleLoop(Settings settings, Func<double> idleSeconds, Action jiggle, Action<bool> setKeepAwake)
{
    /// <summary>Saniye: boşta kalma süresine ne sıklıkla bakılır.</summary>
    public const int CheckEverySeconds = 2;

    private bool? _awake;

    public void Tick()
    {
        var wantAwake = settings.Active && settings.KeepDisplayOn;
        if (_awake != wantAwake)
        {
            setKeepAwake(wantAwake);
            _awake = wantAwake;
        }
        if (settings.Active && idleSeconds() >= settings.Interval)
        {
            jiggle();
        }
    }

    /// <summary>Çıkışta: ekran ve uyku ayarları Windows'a geri bırakılır.</summary>
    public void Release()
    {
        setKeepAwake(false);
        _awake = false;
    }
}
