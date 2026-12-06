"""Bir uygulama sürümünü GitHub Release olarak yayınlar (CI ``release`` işi, ``gh`` CLI ile).

    GH_TOKEN=... python scripts/publish_release.py --slug image-to-pdf --name "Image to PDF" --version 0.2.0 \\
        --sha $GITHUB_SHA --dir artifacts --dir release

Release önce **taslak** olarak oluşturulur, tüm dosyalar yüklenir, sonra yayınlanır: yükleme yarıda kalırsa
güncelleyiciler (taslakları görmez) eksik bir Release'e yönelmez ve etiket oluşmadığı için iş yeniden
çalıştırılabilir. ``make_latest=false``: bir uygulamanın sürümü diğerlerinin "Latest" etiketini almaz.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

REPO = os.environ.get("GITHUB_REPOSITORY", "Wedrox-Tufy/UsefulDesktopApps")


def release_files(dirs: list[Path], version: str) -> list[Path]:
    """Bu sürümün paketleri (adında ``-<sürüm>-`` geçen dosyalar) ile ``update.json`` ve ``.sig``, ada göre."""
    found: dict[str, Path] = {}
    for folder in dirs:
        for path in Path(folder).rglob("*"):
            if path.is_file() and (f"-{version}-" in path.name or path.name in ("update.json", "update.json.sig")):
                if path.name in found:
                    raise SystemExit(f"Aynı adlı iki dosya: {path.name}")
                found[path.name] = path
    for required in ("update.json", "update.json.sig"):
        if required not in found:
            raise SystemExit(f"{required} bulunamadı; önce make_update_manifest.py çalışmalı")
    if len(found) == 2:
        raise SystemExit("Yüklenecek paket yok")
    return [found[name] for name in sorted(found)]


def create_payload(slug: str, name: str, version: str, sha: str) -> dict:
    return {
        "tag_name": f"{slug}-v{version}",
        "target_commitish": sha,
        "name": f"{name} {version}",
        "body": f"{name} {version}. Kurulu uygulamalar bu sürüme kendiliğinden güncellenir; "
                "ilk kurulum için aşağıdaki paketleri kullanın.",
        "draft": True,
        "make_latest": "false",
    }


def upload_url(repo: str, release_id: int, name: str) -> str:
    return f"https://uploads.github.com/repos/{repo}/releases/{release_id}/assets?name={urllib.parse.quote(name, safe='')}"


def gh(*args: str, payload: dict | None = None) -> dict | list | None:
    cmd = ["gh", "api", *args]
    if payload is not None:
        cmd += ["--input", "-"]
    out = subprocess.run(cmd, input=json.dumps(payload) if payload is not None else None, capture_output=True,
                         text=True)
    if out.returncode != 0:
        raise SystemExit(f"gh api {' '.join(args[:3])} başarısız: {out.stderr.strip()}")
    return json.loads(out.stdout) if out.stdout.strip() else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--dir", type=Path, action="append", required=True)
    args = parser.parse_args(argv)

    files = release_files(args.dir, args.version)
    tag = f"{args.slug}-v{args.version}"
    # Önceki yarım kalmış denemenin taslaklarını temizle (yayınlanmışlar etiket kontrolüyle zaten atlanır).
    for release in gh(f"repos/{REPO}/releases?per_page=100") or []:
        if release.get("draft") and release.get("tag_name") == tag:
            gh("-X", "DELETE", f"repos/{REPO}/releases/{release['id']}")
    release = gh("-X", "POST", f"repos/{REPO}/releases",
                 payload=create_payload(args.slug, args.name, args.version, args.sha))
    for path in files:
        print(f"yükleniyor: {path.name}", flush=True)
        gh("-X", "POST", "-H", "Content-Type: application/octet-stream", upload_url(REPO, release["id"], path.name),
           "--input", str(path))
    gh("-X", "PATCH", f"repos/{REPO}/releases/{release['id']}", payload={"draft": False, "make_latest": "false"})
    print(f"Yayınlandı: {tag} ({len(files)} dosya)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
