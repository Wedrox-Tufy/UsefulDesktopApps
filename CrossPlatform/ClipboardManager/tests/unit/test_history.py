import pytest

from clipboard_manager.core.history import DAY, HistoryService
from clipboard_manager.core.models import SourceApp, TextContent
from clipboard_manager.storage.sqlite_repository import InMemoryHistoryRepository


@pytest.fixture
def repo():
    return InMemoryHistoryRepository()


@pytest.fixture
def history(repo, cipher, clock):
    h = HistoryService(repo, cipher.digest, max_entries=3, retention_days=0, clock=clock)
    h.load()
    return h


def texts(history):
    return [e.content.text for e in history.entries]


def add(history, clock, text, **kw):
    clock.advance(1)
    return history.add(TextContent(text), **kw)


def test_newest_first(history, clock):
    for t in ("a", "b", "c"):
        add(history, clock, t)
    assert texts(history) == ["c", "b", "a"]


def test_duplicate_moves_existing_entry_to_top(history, clock, repo):
    first = add(history, clock, "a")
    add(history, clock, "b")
    again = add(history, clock, "a", source=SourceApp("x.exe"))
    assert again is first
    assert texts(history) == ["a", "b"]
    assert first.copy_count == 2
    assert first.source == SourceApp("x.exe")
    assert len(repo.rows) == 2
    assert repo.rows[first.id].last_used_at == first.last_used_at


def test_capacity_trims_oldest_unpinned_only(history, clock, repo):
    a = add(history, clock, "a")
    history.set_pinned(a.id, True)
    for t in ("b", "c", "d", "e"):
        add(history, clock, t)
    assert texts(history) == ["e", "d", "c", "a"]  # sabitlenmiş "a" kapasiteye sayılmaz
    assert len(repo.rows) == 4


def test_unpinning_applies_capacity(history, clock):
    a = add(history, clock, "a")
    history.set_pinned(a.id, True)
    for t in ("b", "c", "d"):
        add(history, clock, t)
    history.set_pinned(a.id, False)
    assert texts(history) == ["d", "c", "b"]


def test_retention_removes_expired_unpinned(history, clock):
    history.configure(max_entries=100, retention_days=7)
    old = add(history, clock, "old")
    pinned_old = add(history, clock, "pinned-old")
    history.set_pinned(pinned_old.id, True)
    clock.advance(8 * DAY)
    assert history.enforce_limits() == 1  # saatlik zamanlayıcının yaptığı temizlik
    assert old.id not in [e.id for e in history.entries]
    assert texts(history) == ["pinned-old"]
    add(history, clock, "new")
    assert texts(history) == ["new", "pinned-old"]


def test_touch_moves_to_top(history, clock):
    a = add(history, clock, "a")
    add(history, clock, "b")
    clock.advance(1)
    history.touch(a.id)
    assert texts(history) == ["a", "b"]
    assert history.touch(999) is None


def test_delete_and_clear(history, clock, repo):
    a = add(history, clock, "a")
    b = add(history, clock, "b")
    add(history, clock, "c")
    history.set_pinned(b.id, True)
    history.delete(a.id)
    assert texts(history) == ["c", "b"]
    assert history.clear() == 1
    assert texts(history) == ["b"]
    assert history.clear(include_pinned=True) == 1
    assert texts(history) == [] and repo.rows == {}


def test_readding_after_delete_creates_new_entry(history, clock):
    a = add(history, clock, "a")
    history.delete(a.id)
    b = add(history, clock, "a")
    assert b is not a and texts(history) == ["a"]


def test_listeners_are_notified(history, clock):
    calls = []
    history.subscribe(lambda: calls.append(1))
    e = add(history, clock, "a")
    history.set_pinned(e.id, True)
    history.set_pinned(e.id, True)  # değişiklik yok -> bildirim yok
    history.delete(e.id)
    assert len(calls) == 3


def test_load_sorts_and_enforces_limits(repo, cipher, clock):
    h1 = HistoryService(repo, cipher.digest, max_entries=10, clock=clock)
    for t in ("a", "b", "c", "d", "e"):
        clock.advance(1)
        h1.add(TextContent(t))
    h2 = HistoryService(repo, cipher.digest, max_entries=2, clock=clock)
    h2.load()
    assert texts(h2) == ["e", "d"]
    assert len(repo.rows) == 2


def test_default_limit_keeps_25_newest_unpinned(repo, cipher, clock):
    from clipboard_manager.core.settings import DEFAULT_MAX_ENTRIES

    h = HistoryService(repo, cipher.digest, max_entries=DEFAULT_MAX_ENTRIES, clock=clock)
    pinned = [add(h, clock, f"sabit {i}") for i in range(3)]
    for e in pinned:
        h.set_pinned(e.id, True)
    for i in range(40):
        add(h, clock, f"kayıt {i}")
    unpinned = [e.content.text for e in h.entries if not e.pinned]
    assert unpinned == [f"kayıt {i}" for i in range(39, 14, -1)]  # en yeni 25; en eski 15 silindi
    assert h.unpinned_count == 25
    assert all(e in h.entries for e in pinned)  # sabitlenmişler sayılmaz ve silinmez
    assert len(repo.rows) == 28


def test_load_breaks_timestamp_ties_by_id(repo, cipher, clock):
    # Windows'ta ardışık kopyalar aynı zaman damgasını alabilir; sıra yine korunmalı.
    h1 = HistoryService(repo, cipher.digest, max_entries=10, clock=clock)
    for t in ("a", "b", "c", "d"):
        h1.add(TextContent(t))  # saat ilerlemiyor
    h2 = HistoryService(repo, cipher.digest, max_entries=2, clock=clock)
    h2.load()
    assert texts(h2) == ["d", "c"]
