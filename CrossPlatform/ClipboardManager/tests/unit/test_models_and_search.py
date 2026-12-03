from clipboard_manager.core.models import (
    ClipboardSnapshot,
    ClipEntry,
    ContentKind,
    SourceApp,
    TextContent,
    decode_content,
)
from clipboard_manager.core.search import filter_entries, fold, parse_query


def entry(text, pinned=False, i=1):
    return ClipEntry(content=TextContent(text), digest=bytes([i]), created_at=0, last_used_at=0, id=i, pinned=pinned)


class TestTextContent:
    def test_roundtrip_through_bytes(self):
        content = TextContent("Merhaba dünya ✓\nikinci satır")
        assert decode_content(ContentKind.TEXT, content.to_bytes()) == content

    def test_preview_collapses_whitespace_and_truncates(self):
        content = TextContent("\n\n  ilk   satır\n\tikinci" + " x" * 300)
        preview = content.preview(40)
        assert preview.startswith("ilk satır ikinci")
        assert len(preview) == 40 and preview.endswith("…")

    def test_empty_detection(self):
        assert TextContent(" \n\t").is_empty()
        assert not TextContent(" a ").is_empty()

    def test_line_count(self):
        assert TextContent("a\nb\nc").line_count == 3


class TestSourceApp:
    def test_matches_executable_with_or_without_extension(self):
        app = SourceApp("KeePass.exe", "KeePass")
        assert app.matches("keepass.exe")
        assert app.matches("KEEPASS")
        assert not app.matches("keepassxc.exe")
        assert not app.matches("  ")

    def test_matches_bundle_identifier(self):
        app = SourceApp("com.1password.1password", "1Password")
        assert app.matches("com.1password.1password")
        assert app.matches("1password")
        assert not app.matches("com.1password")


def test_snapshot_primary_returns_first_supported_content():
    assert ClipboardSnapshot().primary() is None
    snap = ClipboardSnapshot((TextContent("a"), TextContent("b")))
    assert snap.primary() == TextContent("a")


class TestSearch:
    def test_fold_is_turkish_and_accent_insensitive(self):
        assert fold("İSTANBUL") == fold("istanbul") == fold("ıstanbul")
        assert fold("Şeker Çay Gül Öğle") == "seker cay gul ogle"

    def test_all_terms_must_match(self):
        entries = [entry("kırmızı elma", i=1), entry("yeşil elma", i=2), entry("kırmızı araba", i=3)]
        assert [e.id for e in filter_entries(entries, "elma KIRMIZI")] == [1]
        assert [e.id for e in filter_entries(entries, "elma")] == [1, 2]
        assert len(filter_entries(entries, "")) == 3

    def test_pinned_only(self):
        entries = [entry("a", pinned=True, i=1), entry("a", i=2)]
        assert [e.id for e in filter_entries(entries, "", pinned_only=True)] == [1]

    def test_parse_query_ignores_extra_whitespace(self):
        assert parse_query("  Foo   BAR ") == ["foo", "bar"]
