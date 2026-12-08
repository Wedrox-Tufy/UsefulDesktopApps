using System.Drawing.Drawing2D;

namespace MouseJiggler;

/// <summary>Tepsi ikonu: fare silüeti; yeşil = aktif, gri = duraklatıldı. Ekran ölçeğine göre çizilir.</summary>
internal static class TrayIcons
{
    private static readonly Color ActiveColor = Color.FromArgb(46, 182, 125);
    private static readonly Color PausedColor = Color.FromArgb(150, 150, 150);

    public static Icon Create(bool active, int size)
    {
        using var bitmap = new Bitmap(size, size);
        using (var g = Graphics.FromImage(bitmap))
        {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.ScaleTransform(size / 64f, size / 64f);
            using var body = RoundedRect(new RectangleF(16, 4, 32, 56), 16);
            using var fill = new SolidBrush(active ? ActiveColor : PausedColor);
            g.FillPath(fill, body);
            using var pen = new Pen(Color.White, 4);
            g.DrawLine(pen, 32, 6, 32, 26);
        }
        var handle = bitmap.GetHicon();
        try
        {
            using var temporary = Icon.FromHandle(handle);
            return (Icon)temporary.Clone();
        }
        finally
        {
            NativeMethods.DestroyIcon(handle);
        }
    }

    private static GraphicsPath RoundedRect(RectangleF r, float radius)
    {
        var d = radius * 2;
        var path = new GraphicsPath();
        path.AddArc(r.X, r.Y, d, d, 180, 90);
        path.AddArc(r.Right - d, r.Y, d, d, 270, 90);
        path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
        path.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
        path.CloseFigure();
        return path;
    }
}
