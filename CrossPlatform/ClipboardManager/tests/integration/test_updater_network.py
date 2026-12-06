"""Güncelleyicinin ağ, indirme ve orkestratör davranışı; yerel sahte GitHub API sunucusuyla."""

import base64
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from clipboard_manager import updater as u

SLUG = "clipboard-manager"


class FakeFeed:
    """GitHub'ın Release API'sini ve varlık indirmelerini taklit eden yerel sunucu."""

    def __init__(self):
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self.routes: dict[str, tuple[int, bytes]] = {}
        self.requests: list[tuple[str, dict]] = []
        self.releases: list[dict] = []
        feed = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                feed.requests.append((self.path, dict(self.headers)))
                if self.path.startswith(f"/repos/{u.REPO}/releases"):
                    status, body = 200, json.dumps(feed.releases).encode()
                else:
                    status, body = feed.routes.get(self.path, (404, b"yok"))
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    @property
    def env(self):
        return {u.ENV_FEED: self.url, u.ENV_PUBKEY: base64.b64encode(self.public).decode()}

    def publish(self, version, payload=b"setup-binary", kind="windows-installer", published="2026-12-06T10:00:00Z",
                manifest_size=None, manifest_sha=None, slug=SLUG):
        name = f"ClipboardManager-{version}-setup.exe"
        manifest = json.dumps({
            "schema": 1, "app": slug, "version": version, "published_at": published,
            "notes_url": f"https://example.invalid/{version}",
            "assets": {kind: {"name": name, "sha256": manifest_sha or hashlib.sha256(payload).hexdigest(),
                              "size": manifest_size or len(payload)}},
        }).encode()
        sig = base64.b64encode(self.key.sign(manifest))
        base = f"/dl/{slug}-v{version}"
        self.routes[f"{base}/{name}"] = (200, payload)
        self.routes[f"{base}/update.json"] = (200, manifest)
        self.routes[f"{base}/update.json.sig"] = (200, sig)
        self.releases.append({
            "tag_name": f"{slug}-v{version}", "published_at": published, "draft": False, "prerelease": False,
            "html_url": f"https://example.invalid/{version}",
            "assets": [{"name": n, "browser_download_url": f"{self.url}{base}/{n}"}
                       for n in (name, "update.json", "update.json.sig")],
        })
        return name

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def feed():
    f = FakeFeed()
    yield f
    f.close()


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def make_updater(tmp_path, feed_env, kind="windows-installer", version="0.1.0"):
    events = []
    clock = Clock()
    up = u.Updater(SLUG, version, tmp_path, kind, events.append, env=feed_env, clock=clock)
    return up, events, clock


def kinds(events):
    return [e.kind for e in events]


def test_fetch_and_download_happy_path(feed, tmp_path):
    name = feed.publish("0.2.0")
    m = u.fetch_latest(SLUG, "0.1.0", feed=feed.url, public_key=feed.public)
    assert m.version == "0.2.0" and m.assets["windows-installer"].name == name
    path = u.download(m.assets["windows-installer"], tmp_path, user_agent="t")
    assert path == tmp_path / name and path.read_bytes() == b"setup-binary"


def test_orchestrator_happy_path(feed, tmp_path):
    feed.publish("0.2.0")
    up, events, _ = make_updater(tmp_path, feed.env)
    up.run_check()
    assert kinds(events) == ["checking", "downloading", "ready"]
    assert up.ready.file.read_bytes() == b"setup-binary" and up.ready.manifest.version == "0.2.0"
    assert u.UpdateState.load(tmp_path / "update-state.json").last_error == ""


def test_no_release_for_slug_returns_none(feed):
    feed.publish("9.0.0", slug="image-to-pdf")
    assert u.fetch_latest(SLUG, "0.1.0", feed=feed.url, public_key=feed.public) is None


def test_download_rejects_size_and_hash_mismatch(feed, tmp_path):
    feed.publish("0.2.0", payload=b"x" * 100, manifest_size=10)
    m = u.fetch_latest(SLUG, "0.1.0", feed=feed.url, public_key=feed.public)
    with pytest.raises(u.UpdateError):
        u.download(m.assets["windows-installer"], tmp_path, user_agent="t")
    assert list(tmp_path.iterdir()) == []

    feed.publish("0.3.0", manifest_sha="0" * 64, published="2026-12-07T00:00:00Z")
    m = u.fetch_latest(SLUG, "0.1.0", feed=feed.url, public_key=feed.public)
    with pytest.raises(u.UpdateError):
        u.download(m.assets["windows-installer"], tmp_path, user_agent="t")
    assert list(tmp_path.iterdir()) == []


def test_tampered_manifest_is_rejected(feed, tmp_path):
    feed.publish("0.2.0")
    base = f"/dl/{SLUG}-v0.2.0"
    status, body = feed.routes[f"{base}/update.json"]
    feed.routes[f"{base}/update.json"] = (status, body.replace(b'"size": 12', b'"size": 13'))
    up, events, _ = make_updater(tmp_path, feed.env)
    up.run_check(manual=True)
    assert kinds(events) == ["checking", "error"] and up.ready is None


def test_network_error_schedules_retry(tmp_path):
    env = {u.ENV_FEED: "http://127.0.0.1:9", u.ENV_PUBKEY: base64.b64encode(b"k" * 32).decode()}
    up, events, clock = make_updater(tmp_path, env)
    up.run_check()
    assert kinds(events) == ["checking", "error"]
    assert "ulaşılamadı" in events[-1].message
    state = u.UpdateState.load(tmp_path / "update-state.json")
    assert state.last_error and state.last_check == clock.now
    assert not state.due(clock.now + u.RETRY_AFTER_ERROR - 1) and state.due(clock.now + u.RETRY_AFTER_ERROR)


def test_http_403_is_error_not_crash(feed, tmp_path):
    feed.publish("0.2.0")
    for path in list(feed.routes):
        feed.routes[path] = (403, b"rate limited")
    up, events, _ = make_updater(tmp_path, feed.env)
    up.run_check(manual=True)
    assert kinds(events) == ["checking", "error"]


def test_check_skips_when_not_due_unless_manual(feed, tmp_path):
    feed.publish("0.1.0")
    up, events, clock = make_updater(tmp_path, feed.env)
    up.run_check()
    assert kinds(events) == ["checking", "up_to_date"]
    clock.now += 60
    up.run_check()
    assert len(events) == 2  # 24 saat dolmadı
    up.run_check(manual=True)
    assert kinds(events)[-1] == "up_to_date" and len(events) == 4


def test_portable_install_emits_manual_with_release_url(feed, tmp_path):
    feed.publish("0.2.0")
    up, events, _ = make_updater(tmp_path, feed.env, kind=None)
    up.run_check()
    assert kinds(events) == ["checking", "manual"]
    assert events[-1].manifest.notes_url == "https://example.invalid/0.2.0"
    assert not (tmp_path / "updates").exists() or not any((tmp_path / "updates").iterdir())


def test_missing_asset_kind_emits_manual(feed, tmp_path):
    feed.publish("0.2.0", kind="windows-portable")
    up, events, _ = make_updater(tmp_path, feed.env, kind="windows-installer")
    up.run_check()
    assert kinds(events) == ["checking", "manual"]


def test_same_version_is_up_to_date(feed, tmp_path):
    feed.publish("0.1.0")
    up, events, _ = make_updater(tmp_path, feed.env)
    up.run_check()
    assert kinds(events) == ["checking", "up_to_date"]


def test_cleanup_removes_stale_parts(tmp_path):
    (tmp_path / "old.exe.part").write_bytes(b"x")
    (tmp_path / "old.exe").write_bytes(b"x")
    keep = tmp_path / "keep.exe"
    keep.write_bytes(b"x")
    u.cleanup(tmp_path, keep=keep)
    assert [p.name for p in tmp_path.iterdir()] == ["keep.exe"]
    u.cleanup(tmp_path / "yok")  # olmayan klasör hata vermez


def test_user_agent_has_no_user_data(feed, tmp_path):
    feed.publish("0.2.0")
    up, _, _ = make_updater(tmp_path, feed.env)
    up.run_check()
    agents = {headers.get("User-Agent") for _, headers in feed.requests}
    assert agents == {"UsefulDesktopApps-Updater/clipboard-manager/0.1.0"}
    assert all("?" not in p or p.endswith("per_page=100") for p, _ in feed.requests)


def test_notice_only_after_successful_update(tmp_path):
    up, _, _ = make_updater(tmp_path, {}, version="0.1.0")
    up.mark_installed("0.2.0")
    assert up.take_notice() == ""  # hâlâ eski sürüm çalışıyor: kurulum olmamış
    up.mark_installed("0.2.0")
    new, _, _ = make_updater(tmp_path, {}, version="0.2.0")
    assert new.take_notice() == "0.2.0"
    assert new.take_notice() == ""  # yalnızca bir kez


def test_check_runs_in_background_thread(feed, tmp_path):
    feed.publish("0.2.0")
    done = threading.Event()
    seen = []

    def on_event(e):
        seen.append((e.kind, threading.current_thread() is threading.main_thread()))
        if e.kind in ("ready", "error"):
            done.set()

    up = u.Updater(SLUG, "0.1.0", tmp_path, "windows-installer", on_event, env=feed.env)
    up.check(manual=True)
    assert done.wait(10)
    assert seen[-1] == ("ready", False)
    assert Path(up.ready.file).exists()


def test_interrupted_download_retries_at_next_launch(feed, tmp_path, monkeypatch):
    # Pencere indirme bitmeden kapanırsa (süreç ölür) bir sonraki açılış 24 saat beklemeden yeniden dener.
    feed.publish("0.2.0")
    up, events, clock = make_updater(tmp_path, feed.env)

    def killed(*a, **k):
        assert u.UpdateState.load(tmp_path / "update-state.json").last_check == 0.0
        raise KeyboardInterrupt  # süreç indirme sırasında sonlandı

    monkeypatch.setattr(u, "download", killed)
    with pytest.raises(KeyboardInterrupt):
        up.run_check()
    monkeypatch.undo()
    up2, events2, clock2 = make_updater(tmp_path, feed.env)
    clock2.now = clock.now + 60
    up2.run_check()
    assert kinds(events2) == ["checking", "downloading", "ready"]


def test_finished_download_is_reused_and_due_at_next_launch(feed, tmp_path):
    # Başka pencere açık olduğu için kurulamayan indirme sonraki açılışta beklemeden ve yeniden indirmeden hazır.
    name = feed.publish("0.2.0")
    up, _, clock = make_updater(tmp_path, feed.env)
    up.run_check()
    assert up.ready is not None
    up2, events2, clock2 = make_updater(tmp_path, feed.env)
    clock2.now = clock.now + 60  # 24 saat dolmadı
    downloads_before = sum(1 for path, _ in feed.requests if path.endswith(name))
    up2.run_check()
    assert kinds(events2) == ["checking", "downloading", "ready"]
    assert sum(1 for path, _ in feed.requests if path.endswith(name)) == downloads_before
    assert up2.ready.file.read_bytes() == b"setup-binary"


def test_corrupt_existing_download_is_replaced(feed, tmp_path):
    name = feed.publish("0.2.0")
    (tmp_path / "updates").mkdir()
    (tmp_path / "updates" / name).write_bytes(b"bozuk")
    up, events, _ = make_updater(tmp_path, feed.env)
    up.run_check()
    assert up.ready.file.read_bytes() == b"setup-binary"


def test_up_to_date_clears_stale_ready(feed, tmp_path):
    # Hazır sürüm geri çekilirse (en güncel yayın artık çalışan sürüm) bekleyen indirme kurulmaz.
    feed.publish("0.2.0", published="2026-12-06T10:00:00Z")
    up, events, clock = make_updater(tmp_path, feed.env)
    up.run_check()
    assert up.ready is not None
    feed.releases.clear()
    feed.publish("0.1.0", published="2026-12-06T11:00:00Z")
    up.run_check(manual=True)
    assert events[-1].kind == "up_to_date" and up.ready is None
    assert list((tmp_path / "updates").iterdir()) == []
    up2, events2, clock2 = make_updater(tmp_path, feed.env)
    clock2.now = clock.now + 60
    assert up2.run_check() is None  # bekleyen indirme kalmadı; 24 saat kuralı geçerli


def test_mark_installed_clears_pending_download(feed, tmp_path):
    feed.publish("0.2.0")
    up, _, clock = make_updater(tmp_path, feed.env)
    up.run_check()
    up.mark_installed("0.2.0")
    up2, _, clock2 = make_updater(tmp_path, feed.env, version="0.2.0")
    clock2.now = clock.now + 60
    assert up2.run_check() is None
