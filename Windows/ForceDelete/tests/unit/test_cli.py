import json

from force_delete import app


def test_cli_permanent_delete_writes_report(tmp_path, capsys):
    a = tmp_path / "a.txt"
    a.write_text("a")
    folder = tmp_path / "klasör"
    (folder / "iç").mkdir(parents=True)
    (folder / "iç" / "b.txt").write_text("b")
    report = tmp_path / "rapor.json"
    code = app.main(["--cli", "--permanent", str(a), str(folder), str(tmp_path / "yok"), "--report", str(report)])
    assert code == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert [r["status"] for r in data] == ["deleted", "deleted", "not_found"]
    assert json.loads(capsys.readouterr().out) == data
    assert not a.exists() and not folder.exists()


def test_cli_failure_exit_code(tmp_path, monkeypatch):
    from force_delete.core import paths

    target = tmp_path / "x"
    target.write_text("x")
    monkeypatch.setattr(paths, "protection_reason", lambda *a, **k: "test")
    assert app.main(["--cli", "--permanent", str(target)]) == 1
    assert target.exists()
