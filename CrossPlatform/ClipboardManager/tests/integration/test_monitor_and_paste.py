"""İzleyici + gizlilik politikası + şifreli SQLite + yapıştırma akışının birlikte çalışması."""

import pytest

from clipboard_manager.core.history import HistoryService
from clipboard_manager.core.models import SourceApp, TextContent
from clipboard_manager.core.osinfo import WINDOWS
from clipboard_manager.core.privacy import CapturePolicy
from clipboard_manager.core.settings import Settings
from clipboard_manager.services.monitor import MAX_READ_RETRIES, ClipboardMonitor
from clipboard_manager.services.paste import PASTE_DELAY_MS, PasteController, PasteResult
from clipboard_manager.storage.sqlite_repository import SqliteHistoryRepository

from ..fakes import fake_services


@pytest.fixture
def env(tmp_path, cipher, clock):
    settings = Settings.defaults(WINDOWS)
    services = fake_services()
    repo = SqliteHistoryRepository(tmp_path / "history.db", cipher)
    history = HistoryService(repo, cipher.digest, max_entries=settings.max_entries, clock=clock)
    history.load()
    policy = CapturePolicy(lambda: settings, clock)
    monitor = ClipboardMonitor(services.clipboard, history, policy)
    monitor.prime()
    scheduled = []
    paste = PasteController(
        services, history, lambda: settings, scheduler=lambda ms, fn: scheduled.append((ms, fn)),
        on_own_write=monitor.mark_own_write,
    )

    class Env:
        pass

    e = Env()
    e.settings, e.services, e.clipboard, e.history, e.policy = settings, services, services.clipboard, history, policy
    e.monitor, e.paste, e.scheduled, e.repo, e.clock = monitor, paste, scheduled, repo, clock
    yield e
    repo.close()


def texts(history):
    return [x.content.text for x in history.entries]


def test_initial_clipboard_content_is_not_recorded(tmp_path, cipher, clock):
    services = fake_services()
    services.clipboard.copy("önceden panodaydı")
    history = HistoryService(SqliteHistoryRepository(tmp_path / "h.db", cipher), cipher.digest, clock=clock)
    monitor = ClipboardMonitor(services.clipboard, history, CapturePolicy(lambda: Settings.defaults(WINDOWS), clock))
    monitor.prime()
    assert monitor.tick() is None
    assert len(history) == 0


def test_copies_are_recorded_and_deduplicated(env):
    env.clipboard.copy("bir", SourceApp("chrome.exe", "Chrome"))
    assert env.monitor.tick().record
    assert env.monitor.tick() is None  # değişiklik yok
    env.clock.advance(1)
    env.clipboard.copy("iki")
    env.monitor.tick()
    env.clock.advance(1)
    env.clipboard.copy("bir")
    env.monitor.tick()
    assert texts(env.history) == ["bir", "iki"]
    assert env.repo.count() == 2


def test_privacy_rules(env):
    env.clipboard.copy("parola", sensitive=True)
    assert env.monitor.tick().reason == "sensitive"
    env.clipboard.copy("otp", transient=True)
    assert env.monitor.tick().reason == "transient"
    env.clipboard.copy("kasa", SourceApp("KeePass.exe"))
    assert env.monitor.tick().reason == "excluded_app"
    assert len(env.history) == 0


def test_paused_copies_are_never_recorded(env):
    env.policy.pause_for(60)
    env.clipboard.copy("duraklatılmışken")
    assert env.monitor.tick().reason == "paused"
    env.clock.advance(61)
    assert env.monitor.tick() is None  # devam edince eski kopya kaydedilmez
    env.clipboard.copy("sonra")
    env.monitor.tick()
    assert texts(env.history) == ["sonra"]


def test_busy_clipboard_is_retried(env):
    env.clipboard.copy("meşgul")
    env.clipboard.busy = True
    for _ in range(MAX_READ_RETRIES - 1):
        assert env.monitor.tick() is None
    env.clipboard.busy = False
    assert env.monitor.tick().record
    assert texts(env.history) == ["meşgul"]


def test_busy_clipboard_gives_up_after_retries(env):
    env.clipboard.copy("asla okunamayan")
    env.clipboard.busy = True
    for _ in range(MAX_READ_RETRIES):
        env.monitor.tick()
    env.clipboard.busy = False
    assert env.monitor.tick() is None
    assert len(env.history) == 0


def test_paste_flow(env):
    env.clipboard.copy("eski")
    env.monitor.tick()
    env.clock.advance(1)
    env.clipboard.copy("yeni")
    env.monitor.tick()
    old = env.history.entries[1]

    hidden = []
    env.paste.begin()
    result = env.paste.paste(old.id, lambda: hidden.append(True))

    assert result is PasteResult.PASTED
    assert env.clipboard.writes == [TextContent("eski")]
    assert hidden == [True]
    assert env.services.focus.restored == ["editor-window"]
    assert texts(env.history) == ["eski", "yeni"]  # seçilen kayıt en üste taşındı
    assert env.scheduled and env.scheduled[0][0] == PASTE_DELAY_MS
    assert env.services.paste.count == 0
    env.scheduled[0][1]()
    assert env.services.paste.count == 1
    # Kendi yazdığımız içerik yeni kopya olarak geri sayılmaz.
    assert env.monitor.tick() is None
    assert env.history.entries[0].copy_count == 1


def test_paste_without_permission_only_copies(env):
    env.services.permissions.granted = False
    env.clipboard.copy("x")
    env.monitor.tick()
    env.paste.begin()
    assert env.paste.paste(env.history.entries[0].id, lambda: None) is PasteResult.NEEDS_PERMISSION
    assert env.clipboard.writes and not env.scheduled


def test_copy_only_mode(env):
    env.settings.paste_on_select = False
    env.clipboard.copy("x")
    env.monitor.tick()
    assert env.paste.paste(env.history.entries[0].id, lambda: None) is PasteResult.COPIED
    assert not env.scheduled


def test_cancel_restores_focus_and_missing_entry(env):
    env.paste.begin()
    env.paste.cancel(restore_focus=True)
    assert env.services.focus.restored == ["editor-window"]
    env.paste.begin()
    env.paste.cancel(restore_focus=False)
    assert env.services.focus.restored == ["editor-window"]
    assert env.paste.paste(12345, lambda: None) is PasteResult.MISSING
