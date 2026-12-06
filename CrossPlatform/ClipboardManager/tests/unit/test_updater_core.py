"""Güncelleyici çekirdeği: Ed25519 doğrulama, manifest, Release seçimi, durum dosyası."""

import base64
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from clipboard_manager import updater as u

VECTORS = [  # RFC 8032 §7.1 TEST 1, 2, 3: (açık anahtar, mesaj, imza)
    ("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]


class Signer:
    def __init__(self):
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    def sign(self, raw: bytes) -> bytes:
        return base64.b64encode(self.key.sign(raw))


def manifest_bytes(app="clipboard-manager", version="0.2.0", **assets):
    assets = assets or {"windows-installer": {"name": "ClipboardManager-0.2.0-windows-setup.exe",
                                              "sha256": "ab" * 32, "size": 10}}
    return json.dumps({"schema": 1, "app": app, "version": version, "published_at": "2026-12-06T10:00:00Z",
                       "notes_url": "https://example.invalid/notes", "assets": assets}).encode()


URLS = {"ClipboardManager-0.2.0-windows-setup.exe": "https://example.invalid/setup.exe"}


def release(tag, published, draft=False, prerelease=False):
    return {"tag_name": tag, "published_at": published, "draft": draft, "prerelease": prerelease, "assets": []}


# --- Ed25519 ------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("pk, msg, sig", VECTORS)
def test_ed25519_rfc8032_vectors(pk, msg, sig):
    assert u.ed25519_verify(bytes.fromhex(pk), bytes.fromhex(msg), bytes.fromhex(sig))


def test_ed25519_rejects_tampered_message_and_signature():
    pk, msg, sig = (bytes.fromhex(x) for x in VECTORS[2])
    assert not u.ed25519_verify(pk, b"\xaf\x83", sig)
    bad = bytearray(sig)
    bad[5] ^= 1
    assert not u.ed25519_verify(pk, msg, bytes(bad))
    assert not u.ed25519_verify(pk, msg, sig[:63])
    assert not u.ed25519_verify(pk[:31], msg, sig)
    # S >= L olan imza (değiştirilebilirlik) reddedilir
    s = int.from_bytes(sig[32:], "little") + u._L
    assert not u.ed25519_verify(pk, msg, sig[:32] + s.to_bytes(32, "little"))


def test_ed25519_agrees_with_cryptography():
    signer = Signer()
    raw = manifest_bytes()
    assert u.ed25519_verify(signer.public, raw, base64.b64decode(signer.sign(raw)))


# --- Release seçimi ------------------------------------------------------------------------------ #

def test_select_release_picks_newest_published():
    rels = [release("clipboard-manager-v0.1.0", "2026-01-01T00:00:00Z"),
            release("clipboard-manager-v0.3.0", "2026-03-01T00:00:00Z"),
            release("clipboard-manager-v0.2.0", "2026-02-01T00:00:00Z")]
    assert u.select_release(rels, "clipboard-manager")["tag_name"] == "clipboard-manager-v0.3.0"


def test_select_release_ignores_other_apps_drafts_prereleases():
    rels = [release("image-to-pdf-v9.0.0", "2026-09-01T00:00:00Z"),
            release("image-to-pdf-pro-v9.0.0", "2026-09-02T00:00:00Z"),
            release("clipboard-manager-v9.0.0", "2026-09-03T00:00:00Z", draft=True),
            release("clipboard-manager-v8.0.0", "2026-09-04T00:00:00Z", prerelease=True),
            release("image-to-pdf-v1.0.0", "2026-01-01T00:00:00Z")]
    assert u.select_release(rels, "image-to-pdf")["tag_name"] == "image-to-pdf-v9.0.0"
    assert u.select_release(rels, "clipboard-manager") is None
    assert u.select_release([], "force-delete") is None
    assert u.select_release([{"tag_name": None}, "çöp"], "force-delete") is None


# --- Manifest ------------------------------------------------------------------------------------ #

def test_parse_manifest_ok_and_maps_urls():
    s = Signer()
    raw = manifest_bytes()
    m = u.parse_manifest(raw, s.sign(raw), slug="clipboard-manager", tag_version="0.2.0",
                         public_key=s.public, asset_urls=URLS)
    assert m.version == "0.2.0" and m.app == "clipboard-manager"
    asset = m.assets["windows-installer"]
    assert asset == u.Asset("windows-installer", "ClipboardManager-0.2.0-windows-setup.exe",
                            "https://example.invalid/setup.exe", "ab" * 32, 10)


def test_parse_manifest_rejects_bad_signature_wrong_app_wrong_version():
    s, other = Signer(), Signer()
    raw = manifest_bytes()
    kw = dict(slug="clipboard-manager", tag_version="0.2.0", asset_urls=URLS)
    with pytest.raises(u.UpdateError):
        u.parse_manifest(raw, other.sign(raw), public_key=s.public, **kw)
    with pytest.raises(u.UpdateError):
        u.parse_manifest(raw, b"not base64!!", public_key=s.public, **kw)
    wrong_app = manifest_bytes(app="image-to-pdf")
    with pytest.raises(u.UpdateError):
        u.parse_manifest(wrong_app, s.sign(wrong_app), public_key=s.public, **kw)
    with pytest.raises(u.UpdateError):
        u.parse_manifest(raw, s.sign(raw), public_key=s.public, **{**kw, "tag_version": "0.3.0"})
    junk = b"{not json"
    with pytest.raises(u.UpdateError):
        u.parse_manifest(junk, s.sign(junk), public_key=s.public, **kw)


@pytest.mark.parametrize("name", ["../x.exe", "a\\b.exe", "a/b.exe", "", "..", "x..exe/"])
def test_manifest_rejects_unsafe_asset_names(name):
    s = Signer()
    raw = manifest_bytes(**{"windows-installer": {"name": name, "sha256": "ab" * 32, "size": 1}})
    with pytest.raises(u.UpdateError):
        u.parse_manifest(raw, s.sign(raw), slug="clipboard-manager", tag_version="0.2.0",
                         public_key=s.public, asset_urls={name: "https://example.invalid/x"})


def test_manifest_rejects_asset_missing_from_release():
    s = Signer()
    raw = manifest_bytes()
    with pytest.raises(u.UpdateError):
        u.parse_manifest(raw, s.sign(raw), slug="clipboard-manager", tag_version="0.2.0",
                         public_key=s.public, asset_urls={})


def test_needs_update_uses_inequality():
    def m(v):
        return u.Manifest("clipboard-manager", v, "", {})

    assert u.needs_update(m("0.1.0"), "0.2.0")  # geri alma da kurulur
    assert u.needs_update(m("0.3.0"), "0.2.0")
    assert not u.needs_update(m("0.2.0"), "0.2.0")


# --- Durum ve ortam ------------------------------------------------------------------------------ #

def test_state_roundtrip_and_due(tmp_path):
    path = tmp_path / "update-state.json"
    st = u.UpdateState.load(path)
    assert st == u.UpdateState() and st.due(1000.0)
    st.last_check = 1000.0
    st.save(path)
    loaded = u.UpdateState.load(path)
    assert loaded.last_check == 1000.0
    assert not loaded.due(1000.0 + u.CHECK_INTERVAL - 1)
    assert loaded.due(1000.0 + u.CHECK_INTERVAL)
    loaded.last_error = "ağ yok"
    assert loaded.due(1000.0 + u.RETRY_AFTER_ERROR)
    assert not loaded.due(1000.0 + u.RETRY_AFTER_ERROR - 1)
    path.write_text("{bozuk", "utf-8")
    assert u.UpdateState.load(path) == u.UpdateState()


def test_feed_override_requires_both_env_vars():
    default = (u.DEFAULT_FEED, base64.b64decode(u.PUBLIC_KEY_B64))
    assert u.feed_config({}) == default
    assert u.feed_config({"USEFULAPPS_UPDATE_FEED": "http://127.0.0.1:1"}) == default
    key = base64.b64encode(b"k" * 32).decode()
    assert u.feed_config({"USEFULAPPS_UPDATE_PUBKEY": key}) == default
    assert u.feed_config({"USEFULAPPS_UPDATE_FEED": "http://127.0.0.1:1", "USEFULAPPS_UPDATE_PUBKEY": key}) == (
        "http://127.0.0.1:1", b"k" * 32)


def test_disabled_when_not_frozen_or_env():
    assert u.updates_disabled({}, frozen=False)
    assert not u.updates_disabled({}, frozen=True)
    assert u.updates_disabled({"USEFULAPPS_DISABLE_UPDATE": "1"}, frozen=True)


def test_smoke_mode_requires_feed_override():
    key = base64.b64encode(b"k" * 32).decode()
    assert not u.smoke_mode({"USEFULAPPS_UPDATE_SMOKE": "1"})
    assert u.smoke_mode({"USEFULAPPS_UPDATE_SMOKE": "1", "USEFULAPPS_UPDATE_FEED": "http://x",
                         "USEFULAPPS_UPDATE_PUBKEY": key})
