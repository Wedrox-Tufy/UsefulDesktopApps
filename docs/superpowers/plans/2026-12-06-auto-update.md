# Otomatik Güncelleme — Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Depodaki dört uygulama, kendi yeni sürümlerini GitHub Release'lerinden bulup imzasını doğrulayarak kendiliğinden kursun; CI, sürüm numarası değişince yayınlasın; yeni uygulamalar için README rehberi olsun.

**Architecture:** Tek dosyalık, yalnızca standart kütüphane kullanan `updater.py` (Ed25519 doğrulama, Release seçimi, indirme, platforma göre kurulum, arka plan orkestratörü) dört uygulamaya birebir kopyalanır. Her uygulama kendi arayüz çatısıyla (Qt, Tk, pystray) bu dosyanın olaylarını gösterir. Kökteki `scripts/` depo geneli araçları (anahtar üretimi, manifest imzalama, kopya denetimi, uçtan uca test) tutar; her uygulamanın iş akışına bir `release` işi eklenir.

**Tech Stack:** Python 3.12 stdlib (`urllib`, `hashlib`, `json`, `threading`, `subprocess`), PySide6 (ClipboardManager, ImageToPdf), tkinter (ForceDelete), pystray (MouseJiggler), `cryptography` (yalnızca CI/betikler), PyInstaller, Inno Setup 6, `ditto`/`codesign`/`security` (macOS), GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-06-auto-update-design.md`

## Global Constraints

- Depo: `Wedrox-Tufy/UsefulDesktopApps`; API: `https://api.github.com/repos/Wedrox-Tufy/UsefulDesktopApps/releases?per_page=100`.
- Slug'lar ve etiketler: `clipboard-manager`, `image-to-pdf`, `force-delete`, `mouse-jiggler`; etiket `<slug>-v<sürüm>`.
- Güncelleme kuralı: `manifest.version != current_version` → kur. Yedek tutulmaz.
- Release'ler `make_latest: false`, taslak/ön sürüm değil; yayın yalnızca `refs/heads/main` push'unda ve depo `Wedrox-Tufy/UsefulDesktopApps` iken.
- `update.json` şeması: `schema=1`, `app`, `version`, `published_at`, `notes_url`, `assets{kind:{name,sha256,size}}`; kind'lar `windows-installer`, `windows-portable`, `macos-app`, `windows-exe`.
- İmza: `update.json` ham baytları üzerinde Ed25519, `update.json.sig` = base64 metin. Secret'lar: `UPDATE_SIGNING_KEY` (32 bayt seed, base64), `MACOS_SIGNING_P12` (base64), `MACOS_SIGNING_P12_PASSWORD`.
- Ortam değişkenleri: `USEFULAPPS_UPDATE_FEED` + `USEFULAPPS_UPDATE_PUBKEY` (yalnızca ikisi birlikte geçerli), `USEFULAPPS_DISABLE_UPDATE=1`, `USEFULAPPS_UPDATE_SMOKE=1` (yalnızca feed+pubkey ile birlikte; hemen kontrol et, hazır olunca uygula).
- User-Agent: `UsefulDesktopApps-Updater/<slug>/<version>`. Kullanıcı verisi hiçbir istekte yer almaz.
- Kontrol aralığı 24 saat (`CHECK_INTERVAL = 86400`), hata sonrası yeniden deneme 6 saat (`RETRY_AFTER_ERROR = 21600`), sürekli çalışan uygulamalarda ilk kontrol açılıştan 60 sn sonra.
- Güncelleyici yalnızca `getattr(sys, "frozen", False)` iken çalışır.
- Inno sessiz kurulum argümanları: `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /TASKS=""` (+ yalnızca ClipboardManager için `/RELAUNCH`).
- `updater.py` dört kopyası bayt bayt aynı; kaynak kopya `CrossPlatform/ClipboardManager/src/clipboard_manager/updater.py`.
- `updater.py` hiçbir arayüz çatısını import etmez; uygulamaya bağımlı her şey parametredir.
- Arayüz metinleri Türkçe ve mevcut üslupta; gizli değerler sohbete, günlüğe ya da depoya yazılmaz.
- Veri kuralı: hiçbir sürüm bir önceki sürümün okuyamayacağı veri/şema değişikliği yapmaz.

## Review Focus

1. **İnternet yok / GitHub 403 (oran sınırı) / proxy hatası:** otomatik kontrol sessizce `RETRY_AFTER_ERROR` sonra yeniden dener, uygulama çökmez; elle kontrol okunur bir hata gösterir. → Task 2 `test_network_error_schedules_retry`.
2. **Yarım/bozuk indirme ya da boyutu manifestten büyük yanıt:** dosya silinir, hiçbir şey kurulmaz. → Task 2 `test_download_rejects_size_and_hash_mismatch`.
3. **Başka uygulamanın ya da benzer önekli etiketin Release'i, taslak/ön sürüm:** yok sayılır. → Task 1 `test_select_release_ignores_other_apps_drafts_prereleases`.
4. **Varlık adında yol hilesi (`../`, `\`):** reddedilir. → Task 1 `test_manifest_rejects_unsafe_asset_names`.
5. **Boşluk ve Türkçe karakter içeren kurulum yolu (ör. `/Users/Gökçe Şahin/Uygulamalar`):** macOS yardımcı betiği ve onefile yeniden adlandırma doğru çalışır. → Task 3 `test_macos_helper_handles_spaces_and_unicode`, `test_onefile_swap_unicode_path`.

---

### Task 1: `updater.py` çekirdeği — Ed25519, manifest, Release seçimi, durum

**Files:**
- Create: `CrossPlatform/ClipboardManager/src/clipboard_manager/updater.py`
- Test: `CrossPlatform/ClipboardManager/tests/unit/test_updater_core.py`

**Interfaces:**
- Produces:
  - `REPO = "Wedrox-Tufy/UsefulDesktopApps"`, `DEFAULT_FEED = "https://api.github.com"`, `PUBLIC_KEY_B64 = ""` (Task 4 doldurur), `CHECK_INTERVAL`, `RETRY_AFTER_ERROR`.
  - `class UpdateError(Exception)`
  - `ed25519_verify(public_key: bytes, message: bytes, signature: bytes) -> bool`
  - `@dataclass(frozen=True) Asset(kind: str, name: str, url: str, sha256: str, size: int)`
  - `@dataclass(frozen=True) Manifest(app: str, version: str, notes_url: str, assets: dict[str, Asset])`
  - `select_release(releases: list[dict], slug: str) -> dict | None`
  - `parse_manifest(raw: bytes, signature_b64: bytes, *, slug: str, tag_version: str, public_key: bytes, asset_urls: dict[str, str]) -> Manifest` (`asset_urls`: Release varlık adı → `browser_download_url`)
  - `needs_update(manifest: Manifest, current_version: str) -> bool`
  - `@dataclass UpdateState(last_check: float = 0, last_error: str = "", pending_notice: str = "")` + `load(path: Path) -> UpdateState` (classmethod), `save(path: Path) -> None`, `due(now: float) -> bool` (hata varsa `RETRY_AFTER_ERROR`, yoksa `CHECK_INTERVAL`)
  - `feed_config(env: Mapping[str, str] = os.environ) -> tuple[str, bytes]` (feed URL, açık anahtar)
  - `updates_disabled(env=os.environ, frozen: bool | None = None) -> bool`
  - `smoke_mode(env=os.environ) -> bool`

- [ ] **Step 1: Write the failing tests**

```python
VECTORS = [  # RFC 8032 §7.1 TEST 1, TEST 2, TEST 3 (pk, msg, sig hex)
    ("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]

def test_ed25519_rfc8032_vectors(): ...            # hepsi True
def test_ed25519_rejects_tampered_message_and_signature(): ...  # 1 bit değişince False; 63 baytlık imza False
def test_select_release_picks_newest_published(): ...
def test_select_release_ignores_other_apps_drafts_prereleases():
    # "image-to-pdf-pro-v9", "clipboard-manager-v9", draft=True, prerelease=True olanlar seçilmez
def test_parse_manifest_ok_and_maps_urls(): ...
def test_parse_manifest_rejects_bad_signature_wrong_app_wrong_version(): ...  # UpdateError
def test_manifest_rejects_unsafe_asset_names(): ...  # "../x.exe", "a\\b.exe", "" → UpdateError
def test_needs_update_uses_inequality():
    assert needs_update(m("0.1.0"), "0.2.0") and not needs_update(m("0.2.0"), "0.2.0")
def test_state_roundtrip_and_due(tmp_path): ...  # bozuk json → varsayılan; hata varken 6 sa, yokken 24 sa
def test_feed_override_requires_both_env_vars(): ...
def test_disabled_when_not_frozen_or_env(): ...
def test_smoke_mode_requires_feed_override(): ...
```

- [ ] **Step 2: Run and see them fail**
  Run: `cd CrossPlatform/ClipboardManager && python -m pytest tests/unit/test_updater_core.py -q -p no:cacheprovider` → ImportError.

- [ ] **Step 3: Implement** the Produces list in `updater.py`. Ed25519 doğrulama RFC 8032 §5.1.7'ye göre saf Python (genişletilmiş koordinatlar, `pow(x, p-2, p)` ile ters, SHA-512); kodlanmamış nokta/`S >= L` reddedilir. Varlık adı kuralı: `re.fullmatch(r"[A-Za-z0-9._+-]+", name)` ve `..` içermez. `published_at` ISO metni karşılaştırması yeterli.

- [ ] **Step 4: Run** → PASS. `python -m pyflakes src tests` temiz.

- [ ] **Step 5: Commit** `git commit -m "updater: Ed25519 doğrulama, manifest ve Release seçimi"`

### Task 2: `updater.py` ağ, indirme ve `Updater` orkestratörü

**Files:**
- Modify: `CrossPlatform/ClipboardManager/src/clipboard_manager/updater.py`
- Test: `CrossPlatform/ClipboardManager/tests/integration/test_updater_network.py` (yerel `http.server` iş parçacığında sahte API + varlıklar; test anahtarı `cryptography` ile üretilir — `cryptography` ClipboardManager'ın zaten bağımlılığı)

**Interfaces:**
- Consumes: Task 1'in tamamı.
- Produces:
  - `fetch_latest(slug: str, current_version: str, *, feed: str, public_key: bytes, timeout: float = 30) -> Manifest | None` (uygun Release yoksa `None`)
  - `download(asset: Asset, dest_dir: Path, *, user_agent: str, cancel: threading.Event | None = None, timeout: float = 30) -> Path` (`<dest_dir>/<asset.name>.part` → doğrulanınca yeniden adlandır; uyuşmazlıkta sil ve `UpdateError`)
  - `cleanup(dest_dir: Path, keep: Path | None = None) -> None`
  - `@dataclass(frozen=True) UpdateEvent(kind: str, manifest: Manifest | None = None, file: Path | None = None, message: str = "")`; `kind` ∈ `"checking" "up_to_date" "downloading" "ready" "manual" "error"`
  - `class Updater(slug: str, current_version: str, data_dir: Path, asset_kind: str | None, on_event: Callable[[UpdateEvent], None], *, env=os.environ, clock=time.time)`:
    - `check(manual: bool = False) -> None` — arka plan iş parçacığında: `due()` değilse ve `manual` değilse hiçbir şey yapmaz; `asset_kind is None` (taşınabilir/desteklenmez) → `"manual"` olayı (Release sayfası `notes_url`); aksi halde indirir → `"ready"`. Otomatik kontrolde `"checking"`/`"up_to_date"`/`"error"` da yayınlanır, uygulama otomatik olanları göstermez.
    - `ready: UpdateEvent | None` (son hazır güncelleme)
    - `mark_installed(version: str) -> None` / `take_notice() -> str` (güncellemeden sonraki ilk açılışta bir kez bildirim metni)
  - `on_event` arka plan iş parçacığından çağrılır; UI'ye taşımak uygulamanın işi.

- [ ] **Step 1: Write the failing tests**

```python
def test_fetch_and_download_happy_path(feed): ...           # Manifest + doğrulanmış dosya
def test_no_release_for_slug_returns_none(feed): ...
def test_download_rejects_size_and_hash_mismatch(feed, tmp_path): ...  # .part ve hedef kalmaz
def test_network_error_schedules_retry(tmp_path): ...       # bağlantı reddi → "error", state.last_error dolu, due() 6 sa sonra True
def test_http_403_is_error_not_crash(feed): ...
def test_check_skips_when_not_due_unless_manual(feed): ...
def test_portable_install_emits_manual_with_release_url(feed): ...
def test_same_version_is_up_to_date(feed): ...
def test_cleanup_removes_stale_parts(tmp_path): ...
def test_user_agent_has_no_user_data(feed): ...             # sunucu kaydı: UA tam olarak "UsefulDesktopApps-Updater/clipboard-manager/0.1.0"
```

- [ ] **Step 2: Run** `python -m pytest tests/integration/test_updater_network.py -q` → FAIL.
- [ ] **Step 3: Implement** with `urllib.request` (`Request` + `User-Agent`, `Accept: application/vnd.github+json`), 64 KiB parçalarla okuma, `asset.size` aşılırsa iptal.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "updater: indirme ve arka plan orkestratörü"`

### Task 3: `updater.py` kurulum adımları (Inno, onefile, macOS)

**Files:**
- Modify: `CrossPlatform/ClipboardManager/src/clipboard_manager/updater.py`
- Test: `CrossPlatform/ClipboardManager/tests/unit/test_updater_apply.py`

**Interfaces:**
- Produces:
  - `install_kind(executable: Path, *, onefile: bool = False, platform: str = sys.platform) -> str | None`: `"windows-installer"` (Windows, exe klasöründe `unins000.exe` var), `"windows-exe"` (Windows ve `onefile=True`, exe klasörü yazılabilir), `"macos-app"` (`…/X.app/Contents/MacOS/X` ve `.app`'in üst klasörü yazılabilir); diğer her durumda (taşınabilir zip, yazma izni yok, desteklenmeyen platform) `None` → elle güncelleme.
  - `inno_command(setup: Path, relaunch: bool) -> list[str]` → `[str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", '/TASKS=""'] + (["/RELAUNCH"] if relaunch else [])`
  - `apply_inno(setup: Path, relaunch: bool) -> None` (ayrık süreç: `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`, sonra çağıran çıkar)
  - `swap_onefile(new_exe: Path, current_exe: Path) -> None` (current → `.old`, new → current; hata olursa geri al ve `UpdateError`)
  - `apply_onefile(new_exe: Path, current_exe: Path, pid: int) -> None` (`swap_onefile` + `[current_exe, "--after-update", str(pid)]` başlat)
  - `finish_onefile_update(current_exe: Path, pid: int, timeout: float = 30) -> None` (PID bitene kadar bekle — Windows'ta `OpenProcess`+`WaitForSingleObject`, diğerlerinde `os.kill(pid, 0)` yoklaması —, sonra `.old`'u silmeyi dene)
  - `macos_helper_script() -> str` (`/bin/sh` betiği; argümanlar `$1=pid $2=old_app $3=new_app $4=relaunch(0|1)`; PID bitene kadar bekle → `mv old old.old` → `mv new old` → `rm -rf old.old` → `[ "$4" = 1 ] && open old`; herhangi bir `mv` hatasında eskisini geri koy ve onu `open` et)
  - `apply_macos_app(app_zip: Path, app_bundle: Path, bundle_id: str, relaunch: bool, pid: int) -> None` (`ditto -x -k` ile `app_bundle.parent/.<ad>.update-<rastgele>/` içine aç, `Info.plist` `CFBundleIdentifier` kontrol, betiği `subprocess.Popen(["/bin/sh", "-c", script, "sh", pid, old, new, flag], start_new_session=True)` ile başlat)

- [ ] **Step 1: Write the failing tests**

```python
def test_install_kind_detection(tmp_path): ...    # unins000.exe → windows-installer; yoksa None; onefile → windows-exe; .app yazılabilir → macos-app
def test_inno_command_exact():
    assert inno_command(Path("s.exe"), True)[1:] == ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", '/TASKS=""', "/RELAUNCH"]
def test_swap_onefile_and_rollback(tmp_path): ...  # başarılı takas; hedef kilitliyse (monkeypatch os.replace) geri alınır
def test_onefile_swap_unicode_path(tmp_path): ...  # "Gökçe Şahin/Mouse Jiggler/MouseJiggler.exe"
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX sh")
def test_macos_helper_swaps_and_cleans(tmp_path): ...          # sahte .app klasörleri; bitmiş bir PID ile; open yerine PATH'e sahte "open" koy
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX sh")
def test_macos_helper_handles_spaces_and_unicode(tmp_path): ...
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX sh")
def test_macos_helper_restores_old_on_failure(tmp_path): ...  # yeni paket yok → eski yerinde kalır ve açılır
def test_macos_bundle_id_mismatch_rejected(tmp_path): ...    # apply_macos_app → UpdateError, eski paket dokunulmaz (ditto'yu monkeypatch'le)
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS (Linux'ta POSIX testleri çalışır).
- [ ] **Step 5: Commit** `git commit -m "updater: Inno, tek dosya exe ve macOS kurulum adımları"`

### Task 4: Depo araçları, anahtarlar ve kopya denetimi

**Files:**
- Create: `scripts/generate_signing_keys.py`, `scripts/make_update_manifest.py`, `scripts/check_updater_copies.py`, `scripts/requirements.txt` (`cryptography>=42`), `scripts/tests/test_scripts.py`
- Create (kopya): `CrossPlatform/ImageToPdf/src/image_to_pdf/updater.py`, `Windows/ForceDelete/src/force_delete/updater.py`, `Windows/MouseJiggler/updater.py`
- Modify: dört `updater.py`'de `PUBLIC_KEY_B64`

**Interfaces:**
- Produces:
  - `python scripts/generate_signing_keys.py --out <dosya>`: Ed25519 seed (base64) + açık anahtar (base64) + kendinden imzalı RSA-2048 kod imzalama sertifikası (CN `UsefulDesktopApps Code Signing`, EKU codeSigning, 20 yıl) `.p12` (base64) + rastgele parola. Dosyaya "GitHub secret adı = değer" satırları ve açık anahtar yazılır; stdout'a **yalnızca** açık anahtar ve sertifika SHA-1 parmak izi.
  - `python scripts/make_update_manifest.py --slug S --version V --dist DIR [--dist DIR2] --out DIR` (anahtar `UPDATE_SIGNING_KEY` ortamından; yoksa çıkış kodu 2 ve "UPDATE_SIGNING_KEY secret'ı tanımlı değil" mesajı). Varlık türleri dosya adı deseninden: `*-windows-setup.exe`→`windows-installer`, `*-windows-portable.zip`→`windows-portable`, `*-macos-app.zip`→`macos-app`, `*-windows.exe`→`windows-exe`. `update.json` + `update.json.sig` yazar. `--key-file` test için.
  - `python scripts/check_updater_copies.py` → kopyalar aynı değilse farkı listeleyip 1 ile çıkar. Kopya listesi betiğin içinde sabit (`COPIES = [...]`).

- [ ] **Step 1: Failing tests** in `scripts/tests/test_scripts.py`: `test_manifest_roundtrip_verifies_with_updater` (betikle imzala → ClipboardManager `updater.parse_manifest` doğrular), `test_manifest_missing_key_exits_2`, `test_manifest_kinds_from_filenames`, `test_check_copies_detects_difference(tmp_path)`, `test_generate_keys_writes_secrets_only_to_file(tmp_path, capsys)` (stdout'ta seed/p12/parola yok).
- [ ] **Step 2: Run** `python -m pytest scripts/tests -q` → FAIL. **Step 3: Implement.** **Step 4:** PASS.
- [ ] **Step 5: Gerçek anahtarları üret** (seçenek B): `python scripts/generate_signing_keys.py --out "$SCRATCHPAD/signing-keys-backup.txt"`; açık anahtarı `updater.py`'ye yaz, kopyaları oluştur (`cp`), `python scripts/check_updater_copies.py` → 0. Yedek dosyayı kullanıcıya `SendUserFile` ile gönder (değerleri sohbete yazma); kullanıcıdan üç secret'ı eklemesini iste. Kullanıcı onaylayınca yerel dosyayı sil.
- [ ] **Step 6: Commit** (yedek dosya depoya girmez) `git commit -m "Güncelleme altyapısı: anahtar, manifest ve kopya betikleri"`

### Task 5: ClipboardManager — şifreleme anahtarı güvencesi

**Files:**
- Modify: `CrossPlatform/ClipboardManager/src/clipboard_manager/storage/crypto.py:164-183`, `src/clipboard_manager/app.py` (`start()` içindeki anahtar yükleme)
- Test: `tests/unit/test_crypto.py` (mevcutsa ona ekle), `tests/integration/test_app_controller.py`

**Interfaces:**
- Produces: `load_or_create_master_key(primary: KeyStore, fallback: KeyStore, *, allow_create: bool = True) -> tuple[bytes, str]` — `allow_create=False` iken anahtar yoksa `MissingKeyError` (yeni sınıf, `crypto.py`). `AppController.start()` veritabanı dosyası var ve `repository.count() > 0` olabilecekse (dosya var ve boş değil) `allow_create=False` ile çağırır; `MissingKeyError`'da kullanıcıya `QMessageBox`: "Geçmiş şifreleme anahtarına erişilemedi" + **Tekrar dene** / **Yeni geçmiş başlat** / **Çık**. "Yeni geçmiş başlat" eski dosyayı `history-unreadable-<YYYYMMDD-HHMMSS>.db` olarak yeniden adlandırır, sonra `allow_create=True`.

- [ ] **Step 1: Failing tests:** `test_missing_key_with_existing_db_does_not_create_new_key`, `test_new_history_moves_old_db_aside` (mesaj kutusunu monkeypatch'le), `test_retry_succeeds_when_key_reappears`, `test_fresh_install_still_creates_key`.
- [ ] **Step 2–4:** FAIL → implement → PASS (tüm ClipboardManager suite'i dahil).
- [ ] **Step 5: Commit** `git commit -m "ClipboardManager: anahtar okunamazsa geçmişi silme"`

### Task 6: macOS sabit kod imzası ve güncelleme paketleri (ClipboardManager + ImageToPdf `build.py`)

**Files:**
- Modify: `CrossPlatform/ClipboardManager/build.py`, `CrossPlatform/ImageToPdf/build.py`
- Modify: her iki `packaging/windows/*.iss` (`/RELAUNCH` yalnızca ClipboardManager'a)

**Interfaces:**
- Produces:
  - `build.py` macOS: `MACOS_SIGNING_IDENTITY` ortam değişkeni varsa `codesign --force --deep --sign "$MACOS_SIGNING_IDENTITY" [--keychain "$MACOS_SIGNING_KEYCHAIN"]`, yoksa bugünkü ad-hoc imza. İmzadan **önce** `Contents/Resources/version.txt` yazılır. DMG'ye ek olarak `dist/<App>-<v>-macos-app.zip` (`ditto -c -k --keepParent`).
  - `build.py` Windows: PyInstaller sonrası `dist/<App>/version.txt`.
  - `ClipboardManager.iss`: `[Code]` içinde `function IsRelaunch: Boolean; begin Result := Pos('/RELAUNCH', UpperCase(GetCmdTail)) > 0; end;` ve `[Run]`'a `Filename: "{app}\{#AppExe}"; Flags: nowait; Check: WizardSilent and IsRelaunch`.
- Doğrulama: macOS CI'da `codesign -dr - <App>.app` çıktısında `certificate leaf = H"` geçmeli (secret varken). Kendinden imzalı sertifika `CSSMERR_TP_NOT_TRUSTED` verirse CI adımında `sudo security add-trusted-cert -d -r trustRoot -p codeSign -k /Library/Keychains/System.keychain cert.cer` eklenir (Task 9'daki iş akışı adımı).

- [ ] **Step 1:** `build.py`'lere saf yardımcılar ekle ve test et: `signing_command(app: Path, env: Mapping[str, str]) -> list[str]` — testler `tests/unit/test_build_helpers.py` (her iki uygulamada): `test_adhoc_when_no_identity`, `test_identity_and_keychain_used`.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit** `git commit -m "macOS sabit imza ve güncelleme paketleri"`

### Task 7: ClipboardManager arayüz entegrasyonu

**Files:**
- Modify: `src/clipboard_manager/core/settings.py` (`auto_update: bool = True`), `ui/settings_dialog.py` (Genel sekmesi, `login_check`'in altına `self.update_check = QCheckBox("Güncellemeleri otomatik denetle")` + açıklama "Yalnızca GitHub'a sürüm sorgusu gönderilir; pano verisi asla gönderilmez."), `ui/tray.py` (yeni sinyaller `checkUpdates = Signal()`, `installUpdate = Signal()`; "Ayarlar…"dan önce `self.update_action` ("Güncellemeleri denetle…") ve gizli `self.install_action` ("Güncelle (vX)")), `app.py`
- Test: `tests/integration/test_updates_ui.py`

**Interfaces:**
- Consumes: Task 2 `Updater`, `UpdateEvent`; Task 3 `install_kind`, `apply_inno`, `apply_macos_app`.
- Produces: `AppController` içinde `self.updater: Updater | None` (dondurulmuş değilse ya da `updates_disabled()` ise `None`), `updateEvent = Signal(object)` (iş parçacığından kuyruklu bağlantı), `update_timer` (ilk 60 sn, sonra saatlik `check()` — `due()` 24 saati sınar), `check_for_updates(manual: bool)`, `install_update()`. `"ready"`: geçmiş penceresi kapalıysa hemen `apply_*` + `shutdown()` + `QApplication.quit()`; açıksa `popup.dismissed`'e bir kerelik bağlanıp orada uygula. `"manual"`: `install_action` görünür; tıklanınca `QDesktopServices.openUrl(notes_url)`; bir kez tepsi bildirimi. Elle kontrolde her olay tepsi bildirimiyle söylenir. Başlangıçta `take_notice()` doluysa "Clipboard Manager vX sürümüne güncellendi" bildirimi. `USEFULAPPS_UPDATE_SMOKE=1` → hemen `check(manual=True)`.
- Testlerde `Updater` sahte bir nesneyle değiştirilir (fabrika parametresi: `AppController(..., updater_factory=None)`).

- [ ] **Step 1: Failing tests:** `test_auto_update_setting_roundtrip_and_dialog`, `test_disabled_setting_never_checks`, `test_ready_applies_when_popup_closed`, `test_ready_waits_for_popup_close`, `test_manual_event_shows_install_action_and_opens_release`, `test_notice_after_update_shown_once`, `test_manual_check_reports_up_to_date`.
- [ ] **Step 2–4:** FAIL → implement → PASS; tüm suite + pyflakes.
- [ ] **Step 5: Commit** `git commit -m "ClipboardManager: otomatik güncelleme"`

### Task 8: ImageToPdf, ForceDelete ve MouseJiggler entegrasyonu

**Files:**
- ImageToPdf: `src/image_to_pdf/updater.py` (kopya), `ui/main_window.py` (Yardım menüsüne `act_check_updates` "Güncellemeleri denetle…", işaretlenebilir `act_auto_update` "Güncellemeleri otomatik denetle" → `QSettings` anahtarı `updates/auto`, varsayılan `True`; hazır güncellemede durum çubuğunda kalıcı mesaj "Kapatınca vX kurulacak" + `act_update_now` "Şimdi güncelle"), `app.py` (açılışta `due()` ise `check()`; `--output`/`--smoke-test` modlarında güncelleyici yok). Kapanışta (`closeEvent` sonrası `app.exec()` dönüşünde) `ready` varsa ve başka ImageToPdf süreci yoksa uygula, **relaunch yok**. Başka süreç denetimi: her süreç açılışta `<veri klasörü>/running/<pid>` dosyası yazar, kapanışta siler; kurulum anında PID'i hâlâ yaşayan başka dosya varsa kurulum bir sonraki kapanışa ertelenir (ölü PID dosyaları temizlenir; Windows ve macOS'ta aynı).
- ForceDelete: `src/force_delete/updater.py` (kopya), `ui/main_window.py` (pencerenin alt satırına küçük `ttk.Label` bağlantısı "Güncellemeleri denetle" + `ttk.Checkbutton` "Otomatik"; hazır güncellemede "Kapatınca vX kurulacak"), `app.py` (`run_gui` dışında hiçbir modda güncelleyici yok; ayar `%APPDATA%\ForceDelete\settings.json` `{"auto_update": true}`), `close()` içinde silme sürmüyorsa ve `ready` varsa `apply_inno(relaunch=False)`.
- MouseJiggler: `jiggler.py` (`__version__ = "1.0.0"`, `DEFAULT_SETTINGS["auto_update"] = True`, tepsi menüsüne "Güncellemeleri otomatik denetle" (işaretli), "Güncellemeleri denetle…", görünürlüğü `ready/manual`'a bağlı "Güncelle (vX)"; `main()` argv'de `--after-update PID` varsa tek örnek kilidinden **önce** `finish_onefile_update`; `--version` yazdırma; güncelleme sonrası `icon.notify`), `updater.py` (kopya), `build.bat` ve iş akışında çıktı adı `MouseJiggler-<v>-windows.exe` (PyInstaller `--name MouseJiggler` korunur, sonra kopyalanır; kurulu exe adı `MouseJiggler.exe` kalır).
- Test: ImageToPdf `tests/integration/test_updates.py`, ForceDelete `tests/unit/test_updates.py`, MouseJiggler `test_jiggler.py`'ye `UpdateTests`.

**Interfaces:**
- Consumes: Task 2/3 API'leri (aynı adlar, kopya dosyadan).

- [ ] **Step 1: Failing tests:**
  - ImageToPdf: `test_menu_actions_and_setting`, `test_ready_installs_on_close_without_relaunch`, `test_other_instance_postpones_install`, `test_cli_mode_has_no_updater`.
  - ForceDelete: `test_no_updater_in_cli_register_smoke_modes`, `test_close_installs_when_idle`, `test_close_does_not_install_during_delete`, `test_auto_update_setting_persisted`.
  - MouseJiggler: `test_version_defined`, `test_after_update_waits_before_single_instance` (sıra: `finish_onefile_update` çağrısı `acquire_single_instance`'tan önce), `test_settings_auto_update_default_true`.
- [ ] **Step 2–4:** FAIL → implement → PASS (her uygulamanın kendi test komutuyla); `python scripts/check_updater_copies.py` → 0.
- [ ] **Step 5: Commit** `git commit -m "ImageToPdf, ForceDelete, MouseJiggler: otomatik güncelleme"`

### Task 9: CI — yayın işi ve uçtan uca güncelleme testi

**Files:**
- Modify: `.github/workflows/crossplatform-clipboard-manager.yml`, `crossplatform-image-to-pdf.yml`, `windows-force-delete.yml`, `windows-mouse-jiggler.yml`
- Create: `scripts/e2e_update.py`, `scripts/read_version.py`

**Interfaces:**
- `python scripts/read_version.py <app-dir>` → `__version__`'ı yazdırır; `pyproject.toml` `version` farklıysa 1 ile çıkar.
- `python scripts/e2e_update.py --slug S --old <dist-dir-old> --new <dist-dir-new> [--resident]`: test anahtarı üretir, `make_update_manifest.py --key-file` ile imzalar, `127.0.0.1`'de sahte API/varlık sunucusu açar; eski sürümü kurar (Windows Inno: `/VERYSILENT /DIR=<tmp>` ve ClipboardManager için `/TASKS=autostart`; macOS: `.app`'i geçici bir "Applications" klasörüne kopyala; MouseJiggler: exe'yi geçici klasöre kopyala), uygulamayı `USEFULAPPS_UPDATE_FEED/PUBKEY/SMOKE` ile başlatır (pencereli uygulamalar smoke modunda hazır olunca kendini kapatır), 180 sn içinde kurulu `version.txt` (MouseJiggler'da exe SHA-256) yeni sürüme eşit olmalı; `--resident` ise yeni sürüm süreci çalışıyor olmalı; ClipboardManager'da "Windows ile başlat" kaydı hâlâ var, ikinci turda (önce kayıt silinip) güncelleme sonrası **yok**; ForceDelete'te sağ tık kaydı için aynı iki tur (`--classes-key` test anahtarıyla).
- Her iş akışı: `paths:` listesine kendi `updater.py`'si değil **tüm** `scripts/**` ve dört `updater.py` eklenir; ilk adım `python scripts/check_updater_copies.py` ve `python scripts/read_version.py <app>`.
- E2E işi (matris, her OS): sürümü `+e2e` sonekiyle değiştirilmiş (`scripts/e2e_update.py` öncesi `sed` ya da küçük Python) ikinci bir derleme alır.
- `release` işi: `needs: [build, e2e]`, `if: github.ref == 'refs/heads/main' && github.repository == 'Wedrox-Tufy/UsefulDesktopApps'`, `permissions: contents: write`; etiket varsa (`git ls-remote --tags origin <slug>-v<v>`) atla; artifact'ları indir; `pip install -r scripts/requirements.txt`; `make_update_manifest.py`; `gh api repos/.../releases -f tag_name=... -f target_commitish=$GITHUB_SHA -f name="<Ad> <v>" -F make_latest=false` + varlık yüklemeleri (`uploads.github.com`). `UPDATE_SIGNING_KEY` yoksa manifest adımı 2 ile çıkar → iş başarısız, Release oluşmaz.
- macOS derleme adımı: `MACOS_SIGNING_P12` varsa geçici anahtar zincirine al (`security create-keychain/import/set-key-partition-list`), `MACOS_SIGNING_IDENTITY="UsefulDesktopApps Code Signing"` ve `MACOS_SIGNING_KEYCHAIN` ayarla.

- [ ] **Step 1:** `read_version.py` ve `e2e_update.py`'nin saf parçalarına (komut kurma, sunucu yanıtları) `scripts/tests/test_scripts.py`'ye test ekle → FAIL → implement → PASS.
- [ ] **Step 2:** İş akışlarını düzenle; `git push` (geliştirme dalı) → dört iş akışında build + e2e yeşil (release işi dal `main` olmadığı için atlanır).
- [ ] **Step 3: Commit** `git commit -m "CI: sürüm değişince yayın ve uçtan uca güncelleme testi"`

### Task 10: Belgeler

**Files:**
- Modify: kök `README.md`, `MacOS/README.md`, dört uygulama `README.md`'si, ClipboardManager `docs/ARCHITECTURE.md`

- [ ] **Step 1:** Kök README: "Sürüm yayınlama" bölümü (sürümü artır → `main`'e push → CI yayınlar; etiket biçimi; üç secret; Release silmenin geri alma etkisi; veri uyumluluğu kuralı), "Yeni bir uygulamaya otomatik güncelleme ekleme" kontrol listesi (spec §7'deki 8 madde, dosya yollarıyla), Kurallar listesine "Yeni uygulamalar otomatik güncelleme sistemini kullanır (bkz. …)" maddesi, CI kuralı metninin spec §7'deki yeni hali. `MacOS/README.md`: aynı rehbere bağlantı.
- [ ] **Step 2:** Uygulama README'leri: güncelleme davranışı ve ayar; gizlilik satırları ("Ağ: yalnızca güncelleme kontrolü için GitHub'a bağlanır; ayarlardan kapatılabilir; pano verisi asla gönderilmez"); ClipboardManager giriş paragrafındaki "internet … gerektirmez" ifadesi.
- [ ] **Step 3:** `grep -rn "ağ bağlantısı açmaz\|hiçbir ağ" */*/README.md README.md` → eski ifade kalmamalı.
- [ ] **Step 4: Commit** `git commit -m "Belgeler: otomatik güncelleme ve yeni uygulama rehberi"`

### Task 11: İlk yayın

- [ ] **Step 1:** Kullanıcı üç secret'ı eklediğini onaylayınca: ClipboardManager `0.2.0`, ImageToPdf `0.2.0`, ForceDelete `0.2.0`, MouseJiggler `1.0.0` (zaten) — `__version__` ve `pyproject.toml` güncellenir, `main`'e push.
- [ ] **Step 2:** Dört `release` işi yeşil; `gh api repos/Wedrox-Tufy/UsefulDesktopApps/releases --jq '.[].tag_name'` dört etiketi listeler; her Release'te `update.json` + `.sig` + paketler var; bir `update.json` yerel `updater.parse_manifest` ile doğrulanır.
- [ ] **Step 3:** Kullanıcıya özet; not: bu ilk sürümler elle kurulmalı (eski sürümlerde güncelleyici yok), sonrakiler otomatik gelir.
