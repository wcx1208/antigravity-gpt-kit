# Contributing to `antigravity-gpt-kit`

Thank you for helping keep `antigravity-gpt-kit` reliable, safe, and accurate across Antigravity Desktop releases.

## Core Principles

1.Fail closed on unknown versions, mismatched hashes, or unexpected bundle structures. Never relax Authenticode verification, installer digest checks, `resolveGatePath` containment, or `x-aicode-account-track` forwarding self-tests.

2.Never commit proprietary binaries (`app.asar`), upstream release archives, local receipts (`owned.json`), config files (`config.json`), logs, tokens, session credentials, or machine-specific paths.

3.Preserve LF line endings (`\n`) on all Python, JavaScript, JSON, YAML, Markdown, and SVG files (`.gitattributes` enforces LF on `*.py` and CRLF only on `*.cmd`). Renderer adapter bytes participate directly in audited SHA-256 verification.

## How to Adapt a New Antigravity Version

When Antigravity Desktop releases a new version (for example `2.44.0`), `agy-patch.py --preview` rejects it with exit code `2` until an exact, audited renderer adapter is added. Do **not** blindly replace a SHA-256 digest and reuse minified identifiers from an older version.

### Step 1: Extract the Redacted Fingerprint in One Command

Run the read-only fingerprint command against the installed Antigravity Desktop binary:

```powershell
.\AntigravityPatch.cmd --fingerprint
$LASTEXITCODE
```

`--fingerprint` (and `--fingerprint --json`) reads the host PE `FileVersion` and extracts the embedded `main.js` SHA-256 from `language_server.exe` without writing any files, reports `adapterStatus` (`matched`, `hash-matches-other-host`, or `unreviewed`), and prints a redacted Issue snippet. If you only want to request support rather than author an adapter PR, paste that redacted snippet into [New Antigravity Version Request](.github/ISSUE_TEMPLATE/new-antigravity-version.yml).

### Step 2: Inspect the Embedded Bundle in an Isolated Workspace

Extract the embedded ZIP from a copy of `language_server.exe` (using the same `PK\x05\x06` / `PK\x03\x04` scan logic in `adapters/renderer_243.py`) inside an isolated temporary workspace outside the repository. Never commit extracted upstream assets to git.

### Step 3: Verify Every Minified Anchor and Symbol

Create `adapters/renderer_<major><minor>.py` (using LF line endings) implementing `ensure_overlay(language_server: Path, target_dir: Path) -> str`. Audit and verify every anchor in `main.js` individually:

| Anchor / Section | What Must Be Verified in the New `main.js` |
| :--- | :--- |
| `HELPER_ANCHOR` | Exact function signature and latest-metadata helper symbol used by `agResumeMetadata` and `agResumeGuard` |
| `RESOLVE_ANCHOR` | Model resolution expression when looking up a saved `codex-*` slug |
| `ANCHOR` & `HOOK` | `isModelSelectorOpen` / `setIsModelSelectorOpen` refresh hook, React namespace (`H` / `I`), selector hooks, Redux model list helper, and `cloudCodeService` accessor |
| `EFFORT_ANCHOR` & `EFFORT_HOOK` | Effort-group builder and family lookup function used to order `codex-*` effort options |
| `LABEL_ANCHOR` | Native model button `createElement` call where `selectedModel` is swapped to `catalogButton` |
| `PICK_ANCHOR` | Conversation picker metadata where `customLabel` records `agResumeSlug(wa.modelId)` |
| `SEND_ANCHOR` | Pre-send guard invocation (`agResumeGuard`) blocking silent fallback when the selected subscription model is unavailable |
| `i18n` Bootstrap | `c.chrome.i18n` anchor, `getMessage` lookup function, and `en` / `zh-CN` / `zh-TW` JSON catalogs (`> 1000` entries each) |

### Step 4: Register the Exact Adapter in `adapters/__init__.py`

Add an `AdapterSpec` entry under `ADAPTER_SPECS` (and its audited installer fingerprint under `BASELINE_INSTALLER_IDS` if applicable) in `adapters/__init__.py`:

| Field | Requirement |
| :--- | :--- |
| `host` | Exact `X.Y.Z` Antigravity Desktop version string |
| `filename` | Module filename inside `adapters/` (LF line endings only) |
| `installer_id` | Audited installer SHA-256 after full manual code review |
| `main_js_sha256` | Exact 64-char lowercase SHA-256 of the unpatched `main.js` |
| `adapter_sha256` | Exact 64-char lowercase SHA-256 of the LF-encoded adapter file |

### Step 5: Validate Generated Output and Run Offline Tests

Verify that the patched `main.js` passes `node --check` cleanly, add unit tests in `tests/test_adapters.py` covering the new adapter's byte digest, wrong-digest rejection, duplicate ZIP entry rejection, and missing `i18n` rejection, then run the full local CI matrix (also provided as a template in [docs/ci.yml.example](docs/ci.yml.example)):

```powershell
python -B -m py_compile agy-patch.py adapters/__init__.py adapters/renderer_242.py adapters/renderer_243.py tests/test_adapters.py tests/test_patch_cli.py
python -B -m unittest discover -s tests -v
node --check antigravity-gpt.cjs
node --test tests/lease.test.cjs
python -B agy-patch.py --help
python -B agy-patch.py --version
python -B agy-patch.py --list-adapters --json
node antigravity-gpt.cjs --help
node antigravity-gpt.cjs --version
```

## Enabling GitHub Actions CI in a Fork

Because default GitHub CLI tokens do not include the `workflow` scope, the CI workflow is shipped as a ready-to-use template at [docs/ci.yml.example](docs/ci.yml.example). To enable GitHub Actions on your repository or fork, copy `docs/ci.yml.example` to `.github/workflows/ci.yml` via the GitHub Web UI or after granting the `workflow` scope (`gh auth refresh -h github.com -s workflow`).

## Privacy & PR Checklist

Before opening a pull request or filing an issue ([Bug Report](.github/ISSUE_TEMPLATE/bug-report.yml) or [New Antigravity Version Request](.github/ISSUE_TEMPLATE/new-antigravity-version.yml)), verify all four checks:

1.No personal usernames, absolute local user paths, hostnames, private IPs, or local backup directories appear anywhere in code, tests, or issue text.

2.No `.log`, `.asar`, `.zip`, `.exe`, `.env`, `owned.json`, `config.json`, tokens, session data, or authorization links are included.

3.All `adapters/renderer_*.py` files use LF (`\n`) line endings and pass `verify_adapter_file`.

4.All Python and Node offline tests pass without touching a live Antigravity installation or Windows Scheduled Task.
