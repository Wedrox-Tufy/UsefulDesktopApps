#!/bin/bash
# CI (macOS): MACOS_SIGNING_P12 secret'ındaki sabit kod imzalama sertifikasını geçici bir anahtar zincirine alır
# ve build.py'nin kullanacağı MACOS_SIGNING_IDENTITY / MACOS_SIGNING_KEYCHAIN değişkenlerini ayarlar.
# Secret yoksa (ör. çatallanmış depodan gelen PR) hiçbir şey yapmaz; paket ad-hoc imzalanır.
# Sabit imza, güncellemeden sonra macOS izinlerinin (Erişilebilirlik) ve anahtar zinciri erişiminin
# korunmasını sağlar. Sertifika ve parola hiçbir zaman log'a yazılmaz.
set -euo pipefail

if [ -z "${MACOS_SIGNING_P12:-}" ]; then
  echo "MACOS_SIGNING_P12 tanımlı değil; ad-hoc imza kullanılacak."
  exit 0
fi

IDENTITY="UsefulDesktopApps Code Signing"
KEYCHAIN="$RUNNER_TEMP/usefulapps-signing.keychain-db"
KEYCHAIN_PASSWORD="$(uuidgen)"
P12="$RUNNER_TEMP/usefulapps-signing.p12"
CERT="$RUNNER_TEMP/usefulapps-signing.pem"
trap 'rm -f "$P12" "$CERT"' EXIT

printf '%s' "$MACOS_SIGNING_P12" | base64 --decode > "$P12"
security create-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN"
security set-keychain-settings -lut 21600 "$KEYCHAIN"
security unlock-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN"
security import "$P12" -k "$KEYCHAIN" -P "$MACOS_SIGNING_P12_PASSWORD" -T /usr/bin/codesign
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$KEYCHAIN_PASSWORD" "$KEYCHAIN" >/dev/null
# Kendinden imzalı sertifika: codesign'ın kimliği geçerli sayması için kod imzalamaya güvenilir yap.
security find-certificate -c "$IDENTITY" -p "$KEYCHAIN" > "$CERT"
sudo security add-trusted-cert -d -r trustRoot -p codeSign -k "$KEYCHAIN" "$CERT" \
  || echo "::warning::Sertifikaya güven eklenemedi; codesign yine de denenecek."
# shellcheck disable=SC2046
security list-keychains -d user -s "$KEYCHAIN" $(security list-keychains -d user | tr -d '"')
security find-identity -p codesigning "$KEYCHAIN"

echo "MACOS_SIGNING_IDENTITY=$IDENTITY" >> "$GITHUB_ENV"
echo "MACOS_SIGNING_KEYCHAIN=$KEYCHAIN" >> "$GITHUB_ENV"
