"""Paketlenmiş uygulamayı gerçek senaryolarla çalıştırıp doğrular (CI).

Kullanım: python scripts/smoke_test.py <ForceDelete.exe yolu>
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import uuid
import winreg
from pathlib import Path

HOLDER = "import sys, time\nf = open(sys.argv[1], 'a')\nprint('hazir', flush=True)\ntime.sleep(120)\n"


def run(cmd: list[str], expect: int = 0) -> None:
    print("+", subprocess.list2cmdline(cmd), flush=True)
    completed = subprocess.run(cmd, timeout=120)
    if completed.returncode != expect:
        raise SystemExit(f"Uygulama {completed.returncode} koduyla çıktı (beklenen {expect})")


def report(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return data


def check_registration(exe: str) -> None:
    root = f"Software\\ForceDeleteSmoke{uuid.uuid4().hex[:6]}"
    classes = root + "\\Classes"
    run([exe, "--register", "--classes-key", classes])
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, classes + r"\*\shell\ForceDelete\command") as key:
        command = winreg.QueryValueEx(key, None)[0]
    assert command.lower() == f'"{exe}" "%1"'.lower(), command
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, classes + r"\Directory\shell\ForceDelete") as key:
        icon = winreg.QueryValueEx(key, "Icon")[0]
        assert icon.lower() == f"{exe},0".lower(), icon
    run([exe, "--unregister", "--classes-key", classes])
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, classes + r"\*\shell\ForceDelete")
        raise SystemExit("Kayıt silinmedi")
    except FileNotFoundError:
        pass
    subprocess.run(["reg", "delete", f"HKCU\\{root}", "/f"], capture_output=True)
    print("✓ sağ tık menüsü kaydı")


def check_locked_file(exe: str, folder: Path) -> None:
    target = folder / "kilitli rapor.docx"
    target.write_text("x")
    holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(target)], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "hazir"
        try:
            os.remove(target)
            raise SystemExit("Dosya kilitli olmalıydı")
        except PermissionError:
            pass
        out = folder / "kilit.json"
        run([exe, "--cli", "--permanent", "--close-lockers", str(target), "--report", str(out)])
        data = report(out)
        assert data[0]["status"] == "deleted", data
        assert not target.exists()
        holder.wait(10)
        print("✓ kilitli dosya: kilitleyen süreç bulundu, kapatıldı ve dosya silindi")
    finally:
        holder.kill()


def check_weird_names(exe: str, folder: Path) -> None:
    base = "\\\\?\\" + str(folder) + "\\tuhaf. "
    os.mkdir(base)
    current = base
    while len(current) < 380:
        current += "\\" + "uzun_klasör_adı" * 4
        os.mkdir(current)
    for name in ("con", "nul.txt", "sonu nokta."):
        with open(current + "\\" + name, "w") as fh:
            fh.write("x")
    os.chmod(current + "\\nul.txt", 0o444)
    out = folder / "tuhaf.json"
    run([exe, "--cli", "--permanent", base[4:], "--report", str(out)])
    assert report(out)[0]["status"] == "deleted"
    assert not os.path.lexists(base)
    print("✓ uzun yol, ayrılmış adlar, sonu nokta/boşlukla biten adlar, salt okunur dosya")


def check_recycle_cli(exe: str, folder: Path) -> None:
    target = folder / "çöpe.txt"
    target.write_text("x")
    out = folder / "cop.json"
    run([exe, "--cli", str(target), "--report", str(out)])
    assert report(out)[0]["status"] == "recycled"
    assert not target.exists()
    print("✓ Geri Dönüşüm Kutusu")


def check_gui(exe: str, folder: Path) -> None:
    target = folder / "arayüz klasörü"
    (target / "iç").mkdir(parents=True)
    (target / "iç" / "a.txt").write_text("x")
    out = folder / "arayuz.json"
    run([exe, "--smoke-test", "--report", str(out), str(target)])
    assert report(out)[0]["status"] == "recycled"
    assert not target.exists()
    print("✓ arayüz (tkinter) açıldı, inceledi ve sildi")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # CI konsolu cp1252; Türkçe karakterler ve ✓ için
    exe = str(Path(sys.argv[1]).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        check_registration(exe)
        check_locked_file(exe, folder)
        check_weird_names(exe, folder)
        check_recycle_cli(exe, folder)
        check_gui(exe, folder)
    print("Duman testi başarılı")
    return 0


if __name__ == "__main__":
    sys.exit(main())
