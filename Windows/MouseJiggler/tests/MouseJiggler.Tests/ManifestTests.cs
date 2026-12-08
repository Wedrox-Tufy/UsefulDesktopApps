using System.Text;
using System.Text.Json;
using MouseJiggler.Updates;

namespace MouseJiggler.Tests;

internal static class Fixtures
{
    public static string Path(params string[] parts) =>
        System.IO.Path.Combine([AppContext.BaseDirectory, "Fixtures", .. parts]);

    public static readonly JsonElement Signed =
        JsonDocument.Parse(File.ReadAllText(Path("signed_manifests.json"))).RootElement;

    public static byte[] TestPublicKey => Convert.FromBase64String(Signed.GetProperty("public_key").GetString()!);

    public static (byte[] Raw, byte[] Signature, string Python) Case(string label)
    {
        var c = Signed.GetProperty("cases").GetProperty(label);
        return (Convert.FromBase64String(c.GetProperty("manifest").GetString()!),
            Convert.FromBase64String(c.GetProperty("signature_file").GetString()!), // update.json.sig içeriği
            c.GetProperty("python").GetString()!);
    }

    public static Dictionary<string, string> Urls => new()
    {
        [Signed.GetProperty("asset_name").GetString()!] = "https://example.invalid/dl",
    };
}

public sealed class Ed25519Tests
{
    // RFC 8032 §7.1 TEST 1, 2, 3: (açık anahtar, mesaj, imza) — Python testleriyle aynı.
    public static TheoryData<string, string, string> Rfc8032 => new()
    {
        { "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
          "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b" },
        { "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
          "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00" },
        { "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
          "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a" },
    };

    [Theory]
    [MemberData(nameof(Rfc8032))]
    public void AcceptsRfc8032Vectors(string pk, string msg, string sig) =>
        Assert.True(Ed25519.Verify(Convert.FromHexString(pk), Convert.FromHexString(msg), Convert.FromHexString(sig)));

    [Fact]
    public void RejectsTamperedMessageSignatureAndBadLengths()
    {
        var pk = Convert.FromHexString("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025");
        var msg = Convert.FromHexString("af82");
        var sig = Convert.FromHexString("6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a");
        Assert.False(Ed25519.Verify(pk, [0xaf, 0x83], sig));
        var bad = (byte[])sig.Clone();
        bad[5] ^= 1;
        Assert.False(Ed25519.Verify(pk, msg, bad));
        Assert.False(Ed25519.Verify(pk, msg, sig[..63]));
        Assert.False(Ed25519.Verify(pk[..31], msg, sig));
    }

    [Fact]
    public void RejectsNonCanonicalS()
    {
        // S >= L olan imza (değiştirilebilirlik) reddedilir: S'ye L eklenmiş aynı imza.
        var pk = Convert.FromHexString("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a");
        var sig = Convert.FromHexString("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b");
        var l = System.Numerics.BigInteger.Pow(2, 252) + System.Numerics.BigInteger.Parse("27742317777372353535851937790883648493");
        var s = new System.Numerics.BigInteger(sig.AsSpan(32), isUnsigned: true) + l;
        var sBytes = s.ToByteArray(isUnsigned: true);
        var malleable = new byte[64];
        sig.AsSpan(0, 32).CopyTo(malleable);
        sBytes.CopyTo(malleable, 32);
        Assert.False(Ed25519.Verify(pk, [], malleable));
    }

    [Fact]
    public void AgreesWithCryptographyLibrarySignatures()
    {
        foreach (var v in Fixtures.Signed.GetProperty("vectors").EnumerateArray())
        {
            Assert.True(Ed25519.Verify(Convert.FromHexString(v.GetProperty("public_key").GetString()!),
                Convert.FromHexString(v.GetProperty("message").GetString()!),
                Convert.FromHexString(v.GetProperty("signature").GetString()!)));
        }
    }

    [Fact]
    public void VerifiesRealReleaseWithProductionKey()
    {
        // mouse-jiggler-v1.0.0 Release'indeki gerçek dosyalar: uygulamaya gömülü anahtar gerçek imzayı doğrulamalı.
        var raw = File.ReadAllBytes(Fixtures.Path("release-1.0.0", "update.json"));
        var sig = File.ReadAllBytes(Fixtures.Path("release-1.0.0", "update.json.sig"));
        var key = Convert.FromBase64String(UpdateFeed.PublicKeyBase64);
        var manifest = ManifestReader.Parse(raw, sig, "mouse-jiggler", "1.0.0", key,
            new Dictionary<string, string> { ["MouseJiggler-1.0.0-windows.exe"] = "https://example.invalid/x" });
        Assert.Equal("1.0.0", manifest.Version);
        Assert.Equal(16656342, manifest.Assets["windows-exe"].Size);
        raw[^3] ^= 1;
        Assert.Throws<UpdateException>(() => ManifestReader.Parse(raw, sig, "mouse-jiggler", "1.0.0", key,
            new Dictionary<string, string>()));
    }
}

public sealed class ManifestTests
{
    public static TheoryData<string> CaseLabels
    {
        get
        {
            var data = new TheoryData<string>();
            foreach (var c in Fixtures.Signed.GetProperty("cases").EnumerateObject())
            {
                data.Add(c.Name);
            }
            return data;
        }
    }

    [Theory]
    [MemberData(nameof(CaseLabels))]
    public void SameVerdictAsPythonUpdater(string label)
    {
        var (raw, sig, python) = Fixtures.Case(label);
        string verdict;
        try
        {
            ManifestReader.Parse(raw, sig, "mouse-jiggler", "2.0.1", Fixtures.TestPublicKey, Fixtures.Urls);
            verdict = "OK";
        }
        catch (UpdateException e)
        {
            verdict = e.Message;
        }
        Assert.Equal(python, verdict);
    }

    [Fact]
    public void OkManifestMapsUrls()
    {
        var (raw, sig, _) = Fixtures.Case("ok");
        var m = ManifestReader.Parse(raw, sig, "mouse-jiggler", "2.0.1", Fixtures.TestPublicKey, Fixtures.Urls);
        Assert.Equal("2.0.1", m.Version);
        Assert.Equal("https://example.invalid/notes", m.NotesUrl);
        var asset = m.Assets["windows-exe"];
        Assert.Equal(("MouseJiggler-2.0.1-windows.exe", "https://example.invalid/dl", 10L),
            (asset.Name, asset.Url, asset.Size));
    }

    [Fact]
    public void RejectsBadSignatureAndMissingAsset()
    {
        var (raw, sig, _) = Fixtures.Case("ok");
        var otherKey = Convert.FromHexString("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a");
        Assert.Equal("Güncelleme imzası geçersiz", Assert.Throws<UpdateException>(() =>
            ManifestReader.Parse(raw, sig, "mouse-jiggler", "2.0.1", otherKey, Fixtures.Urls)).Message);
        Assert.Equal("İmza okunamadı", Assert.Throws<UpdateException>(() =>
            ManifestReader.Parse(raw, "!!!"u8.ToArray(), "mouse-jiggler", "2.0.1", Fixtures.TestPublicKey, Fixtures.Urls)).Message);
        Assert.StartsWith("Paket Release'te yok", Assert.Throws<UpdateException>(() =>
            ManifestReader.Parse(raw, sig, "mouse-jiggler", "2.0.1", Fixtures.TestPublicKey,
                new Dictionary<string, string>())).Message);
    }

    private static JsonElement Releases(string json) => JsonDocument.Parse(json).RootElement;

    [Fact]
    public void SelectsNewestPublishedRelease()
    {
        var releases = Releases("""
            [
              {"tag_name": "mouse-jiggler-v1.0.0", "published_at": "2026-12-06T10:00:00Z", "draft": false, "prerelease": false},
              {"tag_name": "mouse-jiggler-v2.0.0", "published_at": "2026-12-09T10:00:00Z", "draft": false, "prerelease": false},
              {"tag_name": "mouse-jiggler-v1.5.0", "published_at": "2026-12-07T10:00:00Z", "draft": false, "prerelease": false}
            ]
            """);
        Assert.Equal("mouse-jiggler-v2.0.0",
            ManifestReader.SelectRelease(releases, "mouse-jiggler")!.Value.GetProperty("tag_name").GetString());
    }

    [Fact]
    public void IgnoresOtherAppsDraftsAndPrereleases()
    {
        var releases = Releases("""
            [
              {"tag_name": "clipboard-manager-v9.0.0", "published_at": "2026-12-10T00:00:00Z"},
              {"tag_name": "mouse-jiggler-v3.0.0", "published_at": "2026-12-10T00:00:00Z", "draft": true},
              {"tag_name": "mouse-jiggler-v2.9.0", "published_at": "2026-12-10T00:00:00Z", "prerelease": true},
              {"tag_name": "mouse-jiggler-v", "published_at": "2026-12-10T00:00:00Z"},
              {"tag_name": "mouse-jiggler-v2.0.0", "published_at": "2026-12-08T00:00:00Z"},
              "bozuk",
              {"tag_name": 5}
            ]
            """);
        Assert.Equal("mouse-jiggler-v2.0.0",
            ManifestReader.SelectRelease(releases, "mouse-jiggler")!.Value.GetProperty("tag_name").GetString());
        Assert.Null(ManifestReader.SelectRelease(Releases("[]"), "mouse-jiggler"));
    }

    [Fact]
    public void NeedsUpdateUsesInequality()
    {
        var m = new Manifest("mouse-jiggler", "1.0.0", "", new Dictionary<string, Asset>());
        Assert.True(ManifestReader.NeedsUpdate(m, "2.0.0")); // geri alma da bir güncellemedir
        Assert.False(ManifestReader.NeedsUpdate(m, "1.0.0"));
    }
}
