using System.Numerics;
using System.Security.Cryptography;

namespace MouseJiggler.Updates;

/// <summary>
/// Ed25519 imza doğrulama (RFC 8032 §5.1.7). .NET'te yerleşik Ed25519 olmadığı için, Python güncelleyicisindeki
/// (<c>updater.py › ed25519_verify</c>) saf uygulamanın birebir karşılığıdır. Yalnızca doğrulama yapar; gizli
/// anahtar hiçbir zaman uygulamada bulunmaz. Tek bir küçük manifest doğrulandığı için hız önemli değildir.
/// </summary>
public static class Ed25519
{
    private static readonly BigInteger P = BigInteger.Pow(2, 255) - 19;
    private static readonly BigInteger L =
        BigInteger.Pow(2, 252) + BigInteger.Parse("27742317777372353535851937790883648493");
    private static readonly BigInteger D = Mod(-121665 * Inverse(121666));
    private static readonly BigInteger SqrtM1 = BigInteger.ModPow(2, (P - 1) / 4, P);
    private static readonly BigInteger Mask255 = (BigInteger.One << 255) - 1;
    private static readonly Point BasePoint = MakeBasePoint();

    private readonly record struct Point(BigInteger X, BigInteger Y, BigInteger Z, BigInteger T);

    public static bool Verify(ReadOnlySpan<byte> publicKey, ReadOnlySpan<byte> message, ReadOnlySpan<byte> signature)
    {
        if (publicKey.Length != 32 || signature.Length != 64)
        {
            return false;
        }
        var a = DecodePoint(publicKey);
        var r = DecodePoint(signature[..32]);
        if (a is null || r is null)
        {
            return false;
        }
        var s = new BigInteger(signature[32..], isUnsigned: true, isBigEndian: false);
        if (s >= L)
        {
            return false;
        }
        var buffer = new byte[64 + message.Length];
        signature[..32].CopyTo(buffer);
        publicKey.CopyTo(buffer.AsSpan(32));
        message.CopyTo(buffer.AsSpan(64));
        var h = new BigInteger(SHA512.HashData(buffer), isUnsigned: true, isBigEndian: false) % L;
        return PointEqual(Multiply(s, BasePoint), Add(r.Value, Multiply(h, a.Value)));
    }

    private static BigInteger Mod(BigInteger x)
    {
        var r = x % P;
        return r.Sign < 0 ? r + P : r;
    }

    private static BigInteger Inverse(BigInteger x) => BigInteger.ModPow(Mod(x), P - 2, P);

    private static BigInteger? RecoverX(BigInteger y, int sign)
    {
        if (y >= P)
        {
            return null;
        }
        var x2 = Mod((y * y - 1) * Inverse(D * y * y + 1));
        if (x2.IsZero)
        {
            return sign != 0 ? null : BigInteger.Zero;
        }
        var x = BigInteger.ModPow(x2, (P + 3) / 8, P);
        if (!Mod(x * x - x2).IsZero)
        {
            x = Mod(x * SqrtM1);
        }
        if (!Mod(x * x - x2).IsZero)
        {
            return null;
        }
        if ((int)(x & 1) != sign)
        {
            x = P - x;
        }
        return x;
    }

    private static Point MakeBasePoint()
    {
        var y = Mod(4 * Inverse(5));
        var x = RecoverX(y, 0)!.Value;
        return new Point(x, y, 1, Mod(x * y));
    }

    private static Point? DecodePoint(ReadOnlySpan<byte> data)
    {
        if (data.Length != 32)
        {
            return null;
        }
        var y = new BigInteger(data, isUnsigned: true, isBigEndian: false);
        var sign = (int)(y >> 255);
        y &= Mask255;
        var x = RecoverX(y, sign);
        return x is null ? null : new Point(x.Value, y, 1, Mod(x.Value * y));
    }

    private static Point Add(Point a, Point b)
    {
        var ea = Mod((a.Y - a.X) * (b.Y - b.X));
        var eb = Mod((a.Y + a.X) * (b.Y + b.X));
        var c = Mod(2 * a.T * b.T * D);
        var d = Mod(2 * a.Z * b.Z);
        BigInteger e = eb - ea, f = d - c, g = d + c, h = eb + ea;
        return new Point(Mod(e * f), Mod(g * h), Mod(f * g), Mod(e * h));
    }

    private static Point Multiply(BigInteger s, Point point)
    {
        var q = new Point(0, 1, 1, 0);
        while (!s.IsZero)
        {
            if (!s.IsEven)
            {
                q = Add(q, point);
            }
            point = Add(point, point);
            s >>= 1;
        }
        return q;
    }

    private static bool PointEqual(Point a, Point b) =>
        Mod(a.X * b.Z - b.X * a.Z).IsZero && Mod(a.Y * b.Z - b.Y * a.Z).IsZero;
}
