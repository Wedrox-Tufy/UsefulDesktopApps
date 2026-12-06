"""Uçtan uca güncelleme testi (CI): eski sürümü kurar, yerel sahte GitHub'dan yeni sürüme güncellenmesini izler.

    python scripts/e2e_update.py --slug clipboard-manager --app ClipboardManager \\
        --old dist-old --new dist --resident --registration autostart

Adımlar: geçici bir Ed25519 anahtarı üretir, ``make_update_manifest.py`` ile yeni sürümü imzalar ve
``127.0.0.1``'de GitHub Release API'sini taklit eden bir sunucu açar. Eski sürümü kurar (Windows: Inno
kurulumu, macOS: ``.app`` geçici bir "Applications" klasörüne, MouseJiggler: exe geçici klasöre), uygulamayı
``USEFULAPPS_UPDATE_FEED/PUBKEY/SMOKE`` ile başlatır ve kurulu sürümün yenisi olmasını bekler.

``--registration`` (Windows): ``autostart`` (ClipboardManager "Windows ile başlat") ya da ``contextmenu``
(ForceDelete sağ tık menüsü). İki tur çalışır: 1) kayıt varken güncelleme sonrası kayıt korunur; 2) kayıt
silinmişken güncelleme kaydı geri yazmaz.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "Wedrox-Tufy/UsefulDesktopApps"
ENV_FEED = "USEFULAPPS_UPDATE_FEED"
ENV_PUBKEY = "USEFULAPPS_UPDATE_PUBKEY"
ENV_SMOKE = "USEFULAPPS_UPDATE_SMOKE"
ENV_DISABLE = "USEFULAPPS_DISABLE_UPDATE"
SUFFIXES = {
    "windows-installer": "-windows-setup.exe",
    "macos-app": "-macos-app.zip",
    "windows-exe": "-windows.exe",
}
REGISTRATIONS = {
    "autostart": (r"Software\Microsoft\Windows\CurrentVersion\Run", "ClipboardManager"),
    "contextmenu": (r"Software\Classes\*\shell\ForceDelete", None),
}


# --------------------------------------------------------------------------------------------- #
# Saf parçalar (testli)
# --------------------------------------------------------------------------------------------- #

def release_listing(base_url: str, slug: str, version: str, names: list[str]) -> list[dict]:
    return [{
        "tag_name": f"{slug}-v{version}",
        "name": f"{slug} {version}",
        "draft": False,
        "prerelease": False,
        "published_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "html_url": f"{base_url}/release",
        "assets": [{"name": n, "browser_download_url": f"{base_url}/dl/{urllib.parse.quote(n)}"} for n in names],
    }]


def inno_install_command(setup: Path, target: Path, tasks: str) -> list[str]:
    return [str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", f"/DIR={target}",
            f"/TASKS={tasks}"]


def find_asset(folder: Path, kind: str) -> Path:
    matches = sorted(Path(folder).glob(f"*{SUFFIXES[kind]}"))
    if len(matches) != 1:
        raise SystemExit(f"{folder}: tek bir *{SUFFIXES[kind]} bekleniyordu, bulunan: {[m.name for m in matches]}")
    return matches[0]


class Feed:
    """Yeni sürümün imzalı manifestini üretip sahte Release API'si ve indirme sunucusu olarak sunar."""

    def __init__(self, slug: str, version: str, new_dist: Path, work: Path, key_file: Path | None = None) -> None:
        work.mkdir(parents=True, exist_ok=True)
        if key_file is None:
            key_file, self.public_key = _generate_key(work)
        else:
            self.public_key = _public_of(key_file)
        out = work / "release"
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_update_manifest.py"), "--slug", slug,
                        "--version", version, "--dist", str(new_dist), "--out", str(out), "--key-file",
                        str(key_file)], check=True)
        manifest = json.loads((out / "update.json").read_text(encoding="utf-8"))
        self.files = {a["name"]: next(Path(new_dist).rglob(a["name"])) for a in manifest["assets"].values()}
        self.files["update.json"] = out / "update.json"
        self.files["update.json.sig"] = out / "update.json.sig"
        self.requests: list[str] = []
        feed = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                feed.requests.append(self.path)
                if self.path.startswith(f"/repos/{REPO}/releases"):
                    body = json.dumps(release_listing(feed.url, slug, version, list(feed.files))).encode()
                    return self._send(200, body)
                name = urllib.parse.unquote(self.path[len("/dl/"):]) if self.path.startswith("/dl/") else ""
                path = feed.files.get(name)
                if path is None:
                    return self._send(404, b"yok")
                self._send(200, path.read_bytes())

            def _send(self, status, body):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k != ENV_DISABLE}
        env.update({ENV_FEED: self.url, ENV_PUBKEY: base64.b64encode(self.public_key).decode(), ENV_SMOKE: "1"})
        return env

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def _generate_key(work: Path) -> tuple[Path, bytes]:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

    private = Ed25519PrivateKey.generate()
    path = work / "test-seed.txt"
    path.write_text(base64.b64encode(private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())).decode())
    return path, _public_of(path)


def _public_of(key_file: Path) -> bytes:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    seed = base64.b64decode(Path(key_file).read_text().strip())
    return Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


# --------------------------------------------------------------------------------------------- #
# Gerçek işletim sistemi adımları (yalnızca CI'da çalışır)
# --------------------------------------------------------------------------------------------- #

def log(text: str) -> None:
    print(f"[e2e {time.strftime('%H:%M:%S')}] {text}", flush=True)


def wait_until(what: str, predicate, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            log(f"✓ {what}")
            return
        time.sleep(1)
    raise SystemExit(f"Zaman aşımı ({timeout:.0f} sn): {what}")


def wait_only_bundle_left(folder: Path, bundle_name: str, timeout: float) -> None:
    """Değiştirme betiği sürüm dosyası görününce bitmiş olmaz: yedeği ve geçici klasörü ardından siler."""
    wait_until("yalnızca yeni paket kaldı",
               lambda: sorted(p.name for p in folder.iterdir()) == [bundle_name], timeout)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def running_windows(exe: Path) -> bool:
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          f"Get-Process -Name '{exe.stem}' -ErrorAction SilentlyContinue | "
                          "ForEach-Object { $_.Path }"], capture_output=True, text=True).stdout
    return any(line.strip().lower() == str(exe).lower() for line in out.splitlines())


def posix_pids(marker: str) -> list[int]:
    """Komut satırında ``marker`` geçen süreçler (düz metin araması; pgrep -f desen olarak yorumlar ve yoldaki
    parantezler eşleşmez). macOS, "open" ile açılan yolu ayrışık (NFD) Unicode gösterir; iki taraf da NFC'ye
    çevrilerek karşılaştırılır."""
    out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    marker = unicodedata.normalize("NFC", marker)
    pids = []
    for line in out.splitlines():
        pid, _, command = line.strip().partition(" ")
        if marker in unicodedata.normalize("NFC", command) and pid.isdigit() and int(pid) != os.getpid():
            pids.append(int(pid))
    return pids


def running_posix(marker: str) -> bool:
    return bool(posix_pids(marker))


def stop_windows(exe: Path) -> None:
    subprocess.run(["taskkill", "/F", "/IM", exe.name], capture_output=True)
    time.sleep(2)


def registration_exists(kind: str) -> bool:
    import winreg

    key_path, value = REGISTRATIONS[kind]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            if value is not None:
                winreg.QueryValueEx(key, value)
        return True
    except OSError:
        return False


def remove_registration(kind: str) -> None:
    key_path, value = REGISTRATIONS[kind]
    cmd = ["reg", "delete", f"HKCU\\{key_path}", "/f"] + (["/v", value] if value else [])
    subprocess.run(cmd, capture_output=True)
    if kind == "contextmenu":
        for extra in (r"Software\Classes\Directory\shell\ForceDelete",):
            subprocess.run(["reg", "delete", f"HKCU\\{extra}", "/f"], capture_output=True)


def app_env(args, feed: Feed, data_dir: Path) -> dict[str, str]:
    env = feed.env()
    if args.app == "ClipboardManager":
        # Ortam değişkeni (--data-dir değil): Inno'nun /RELAUNCH ile açtığı yeni sürüm de aynı klasörü kullanır.
        # Her turun kendi ayarları olur; 2. turda "Windows ile başlat" ayarı kapalıdır.
        env["CLIPBOARD_MANAGER_DATA_DIR"] = str(data_dir)
    return env


def launch(cmd: list[str], env: dict[str, str]) -> subprocess.Popen:
    log("başlat: " + subprocess.list2cmdline(cmd))
    process = subprocess.Popen(cmd, env=env)
    # Biten süreç hemen toplanır: gerçek hayatta uygulamayı Finder/launchd/Gezgin başlatır ve toplar. Toplanmayan
    # (zombi) süreç "kill -0" ile hâlâ yaşıyor görünür ve macOS takas betiği onu bekleyip vazgeçer.
    threading.Thread(target=process.wait, daemon=True).start()
    return process


def diagnostics(work: Path, feed: Feed | None) -> None:
    """Başarısızlıkta neyin olup bittiğini log'a döker (gizli bilgi içermez)."""
    print("::group::e2e tanılama", flush=True)
    if feed is not None:
        print("Sunucuya gelen istekler:", *feed.requests, sep="\n  ")
    states = list(work.rglob("update-state.json"))
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA"),
                 str(Path.home() / "Library" / "Application Support")):
        if base and Path(base).is_dir():
            states += [p for p in Path(base).glob("*/update-state.json")] + list(Path(base).glob("*/*/update-state.json"))
    for state in states:
        print(f"{state}: {read_text(state)}")
    print("Çalışma klasörü:")
    for path in sorted(work.rglob("*")):
        rel = path.relative_to(work)
        if len(rel.parts) <= 3:
            print("  ", rel)
    if sys.platform == "win32":
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'Jiggler|Clipboard|ImageToPdf|ForceDelete' } "
                        "| Format-Table ProcessId,ParentProcessId,CreationDate,ExecutablePath,CommandLine -AutoSize -Wrap"])
    else:
        out = subprocess.run(["ps", "-axo", "pid,ppid,stat,command"], capture_output=True, text=True).stdout
        print("\n".join(line for line in out.splitlines()
                        if any(k in line for k in ("ClipboardManager", "ImageToPdf", "PID", "/bin/sh -c"))))
    print("::endgroup::", flush=True)


def scenario_inno(args, feed: Feed, new_version: str, work: Path, round_: int) -> None:
    target = work / f"Kurulum {round_} (Gökçe Ş)" / args.app
    setup = find_asset(args.old, "windows-installer")
    tasks = args.registration or ""
    log(f"eski sürüm kuruluyor: {setup.name} → {target}")
    subprocess.run(inno_install_command(setup, target, tasks), check=True, timeout=300)
    exe = target / f"{args.app}.exe"
    old_version = read_text(target / "version.txt")
    assert old_version and old_version != new_version, old_version
    if args.registration:
        wait_until("kayıt kurulumla eklendi", lambda: registration_exists(args.registration), 30)
        if round_ == 2:
            remove_registration(args.registration)
            assert not registration_exists(args.registration)
    launch([str(exe)], app_env(args, feed, work / f"veri {round_}"))
    wait_until(f"kurulu sürüm {new_version}", lambda: read_text(target / "version.txt") == new_version,
               args.timeout)
    if args.resident:
        wait_until("yeni sürüm yeniden başladı", lambda: running_windows(exe), 60)
    else:
        time.sleep(5)
        assert not running_windows(exe), "pencereli uygulama güncelleme sonrası yeniden açılmamalı"
    if args.registration:
        exists = registration_exists(args.registration)
        if round_ == 1:
            assert exists, "güncelleme kullanıcının açık kaydını silmemeli"
            log("✓ kayıt korundu")
        else:
            assert not exists, "güncelleme kullanıcının kapattığı kaydı geri yazmamalı"
            log("✓ silinen kayıt geri gelmedi")
    stop_windows(exe)


def scenario_macos(args, feed: Feed, new_version: str, work: Path) -> None:
    apps = work / "Uygulamalar (Gökçe Ş)"
    apps.mkdir(parents=True)
    archive = find_asset(args.old, "macos-app")
    subprocess.run(["ditto", "-x", "-k", str(archive), str(apps)], check=True)
    bundle = apps / f"{args.app}.app"
    version_file = bundle / "Contents" / "Resources" / "version.txt"
    assert read_text(version_file) not in ("", new_version)
    launch([str(bundle / "Contents" / "MacOS" / args.app)], app_env(args, feed, work / "veri"))
    wait_until(f"kurulu sürüm {new_version}", lambda: read_text(version_file) == new_version, args.timeout)
    wait_only_bundle_left(apps, bundle.name, 60)
    # "open" uygulamayı gerçek yolundan başlatır (/var → /private/var); süreç arama gerçek yolla yapılır.
    real = str(bundle.resolve())
    if args.resident:
        wait_until("yeni sürüm yeniden başladı", lambda: running_posix(real), 60)
    for pid in posix_pids(real):
        os.kill(pid, 15)


def scenario_onefile(args, feed: Feed, new_version: str, work: Path) -> None:
    folder = work / "Araçlar (Gökçe Ş)"
    folder.mkdir(parents=True)
    exe = folder / f"{args.app}.exe"
    shutil.copyfile(find_asset(args.old, "windows-exe"), exe)
    expected = sha256(find_asset(args.new, "windows-exe"))
    launch([str(exe)], feed.env())
    wait_until("exe yeni sürümle değişti", lambda: sha256(exe) == expected, args.timeout)
    wait_until("yeni sürüm çalışıyor", lambda: running_windows(exe), 60)
    wait_until("eski exe temizlendi", lambda: not (folder / f"{exe.name}.old").exists(), 60)
    stop_windows(exe)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--app", required=True, help="uygulama adı (exe/.app adı)")
    parser.add_argument("--old", type=Path, required=True, help="eski sürümün dist klasörü")
    parser.add_argument("--new", type=Path, required=True, help="yeni sürümün dist klasörü")
    parser.add_argument("--new-version", required=True)
    parser.add_argument("--resident", action="store_true", help="güncellemeden sonra yeniden başlamalı")
    parser.add_argument("--onefile", action="store_true", help="tek exe (MouseJiggler)")
    parser.add_argument("--registration", choices=sorted(REGISTRATIONS))
    parser.add_argument("--timeout", type=float, default=180)
    args = parser.parse_args(argv)

    work = Path(tempfile.mkdtemp(prefix="e2e-update-"))
    feed = Feed(args.slug, args.new_version, args.new, work / "feed")
    ok = False
    try:
        if sys.platform == "darwin":
            scenario_macos(args, feed, args.new_version, work)
        elif args.onefile:
            scenario_onefile(args, feed, args.new_version, work)
        else:
            scenario_inno(args, feed, args.new_version, work, 1)
            if args.registration:
                scenario_inno(args, feed, args.new_version, work, 2)
        assert any(p.startswith(f"/repos/{REPO}/releases") for p in feed.requests), feed.requests
        log(f"{args.app}: güncelleme testi başarılı ({len(feed.requests)} istek)")
        ok = True
    finally:
        if not ok:
            diagnostics(work, feed)
        feed.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
