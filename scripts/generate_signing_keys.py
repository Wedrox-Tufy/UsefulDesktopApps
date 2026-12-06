"""Güncelleme imza anahtarını ve macOS kod imzalama sertifikasını üretir.

    python scripts/generate_signing_keys.py --out signing-keys-backup.txt

Gizli değerler **yalnızca** ``--out`` dosyasına (izinler 600) yazılır; ekrana yalnızca açık anahtar ve
sertifika parmak izi basılır. Dosyadaki üç değeri GitHub › Settings › Secrets and variables › Actions'a
ekle, dosyayı parola yöneticinde sakla ve depoya **ekleme**. Açık anahtar ``updater.py``'deki
``PUBLIC_KEY_B64`` olur.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import os
import secrets
import sys
from pathlib import Path

CERT_NAME = "UsefulDesktopApps Code Signing"


def make_certificate(password: bytes) -> tuple[bytes, str]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import PrivateFormat, pkcs12
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, CERT_NAME)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365 * 20))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                     crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CODE_SIGNING]), critical=True)
        .sign(key, hashes.SHA256())
    )
    # macOS `security import` eski (3DES/SHA1) PKCS#12 biçimini bekler.
    encryption = (
        PrivateFormat.PKCS12.encryption_builder()
        .kdf_rounds(50000)
        .key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC)
        .hmac_hash(hashes.SHA1())
        .build(password)
    )
    p12 = pkcs12.serialize_key_and_certificates(CERT_NAME.encode(), key, cert, None, encryption)
    fingerprint = cert.fingerprint(hashes.SHA1()).hex().upper()
    return p12, fingerprint


def main(argv: list[str] | None = None) -> int:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.exists():
        print(f"{args.out} zaten var; üzerine yazılmadı.", file=sys.stderr)
        return 1

    signing = Ed25519PrivateKey.generate()
    seed = base64.b64encode(signing.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())).decode()
    public = base64.b64encode(signing.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    password = secrets.token_urlsafe(24)
    p12, fingerprint = make_certificate(password.encode())

    text = "\n".join([
        "# UsefulDesktopApps imza anahtarları — GİZLİ. Parola yöneticinde sakla; depoya EKLEME.",
        "# Aşağıdaki üç değeri GitHub › Settings › Secrets and variables › Actions › New repository secret",
        "# ile ayrı ayrı ekle (ad = eşittirin solu, değer = sağı).",
        f"UPDATE_SIGNING_KEY={seed}",
        f"MACOS_SIGNING_P12={base64.b64encode(p12).decode()}",
        f"MACOS_SIGNING_P12_PASSWORD={password}",
        "",
        "# Açık bilgiler (gizli değil):",
        f"UPDATE_PUBLIC_KEY={public}",
        f"MACOS_CERT_SHA1={fingerprint}",
        "",
    ])
    fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"Açık anahtar (updater.py PUBLIC_KEY_B64): {public}")
    print(f"Sertifika SHA-1: {fingerprint}")
    print(f"Gizli değerler: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
