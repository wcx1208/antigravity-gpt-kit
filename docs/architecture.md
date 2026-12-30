# Architecture Overview

`antigravity-gpt-kit` v1.0.0 separates read-only diagnostics, isolated preflight validation, exact version-gated UI overlay generation, and Windows Scheduled Task lease keeping / monitoring into four small, auditable components.

## Component Map

| Component | Entrypoint / Module | Responsibility |
| :--- | :--- | :--- |
| Windows Launcher | `AntigravityPatch.cmd` | Locates Python 3.12/3.13 (`python` or `py -3`) using label jumps to preserve `%errorlevel%`, sets `PYTHONUTF8=1`, returns exit code `2` if missing, and pauses only on zero-argument double-click |
| Transactional Helper | `agy-patch.py` | Implements `--help`, `--version`, `--doctor`, `--status`, `--list-adapters`, `--fingerprint`, `--preview`, `--install`, `--restore`, `--json`, and interactive mode with strict lock management and safety guards |
| Exact Adapter Registry | `adapters/__init__.py`, `adapters/renderer_242.py`, `adapters/renderer_243.py` | Maps exact `X.Y.Z` host versions to reviewed `AdapterSpec` records, exposes `list_baselines`, `find_adapter_by_main_sha256`, `adapter_registry_report`, and `extract_main_js_sha256`, verifies LF byte-for-byte SHA-256 digests, and builds deterministic `ZIP_STORED` UI overlays |
| Dual-Mode Companion | `antigravity-gpt.cjs` | Hardened Windows Scheduled Task manager providing default sleep-resilient lease renewal (`install`) and optional passive read-only monitoring (`install --monitor-only`), plus `status [--json]`, `doctor [--json]`, `start`, `stop`, `--help`, and `--version` |

## Execution Phases in `agy-patch.py`

### 1.Lock-Free Read-Only Commands (`--help`, `--version`, `--list-adapters`, `--fingerprint`, `--doctor`)

`psutil` is imported optionally at module top-level so its absence never blocks `--help`, `--version`, `--list-adapters`, `--fingerprint`, or `--doctor` from running cleanly without acquiring any file lock (`--doctor` reports missing `psutil` as exit code `2`). `--json` is accepted strictly with `--doctor`, `--status`, `--list-adapters`, and `--fingerprint` (any other pairing exits `2`) and writes valid JSON to stdout even on non-zero exits.

`--list-adapters` reports all registered target adapters (`2.42.0`, `2.43.1`), historical baseline (`2.41.3`), and live SHA-256 verification status. `--fingerprint` reads the host PE `FileVersion` (`ctypes` `GetFileVersionInfoW`) and extracts the embedded `main.js` SHA-256 via `adapters.extract_main_js_sha256` with zero file writes, classifying the host as `matched`, `hash-matches-other-host`, or `unreviewed` and printing a redacted Issue snippet.

### 2.Read-Only Status Classification (`--status`)

`--status` inspects the installed host version, install receipt (`owned.json`), installed file hashes, active language service, lease state, and catalog presence (`catalogContainsGPT`). (Authenticode signature verification is performed during new-version `--preview` / `--install` preflight rather than `--status`.) It returns:

| Exit Code | Classification |
| :---: | :--- |
| `0` | Installed files match the current host and runtime connection/catalog checks pass (`ready=True`) |
| `4` | Installed files match the current host, but connection or catalog confirmation is pending (never triggers reinstall) |
| `5` | Installed host version differs from the receipt; eligible only for `--preview` |
| `2` | Dependency, argument, integrity, signature, or safety guard failure |
| `3` | Unexpected runtime error |

### 3.Isolated Dry-Run (`--preview`)

When `--status` reports `5`, `--preview` constructs a candidate package inside an isolated system temporary directory (`tempfile`) using the retained baseline under `%LOCALAPPDATA%\antigravity-gpt-sub` (or `AGY_GPT_PACKAGES`). It verifies:

1.Exact host match in `adapters/__init__.py` (`get_adapter` and `trusted_installer_id`); unknown hosts and downgrades are rejected fail-closed.

2.Byte-for-byte LF SHA-256 integrity of the adapter file (`verify_adapter_file`).

3.Authenticode signatures (`Google LLC`) on `Antigravity.exe` and `language_server.exe`.

4.Deterministic overlay build via `ensure_overlay(language_server, target_dir) -> sha256`, followed by `node --check` on the patched `main.js`.

5.Synthetic header-forwarding self-test confirming `x-aicode-account-track` passes through verbatim while synthetic unrelated headers are filtered out.

Preview cleans up its temporary workspace and prints `PREVIEW_ONLY` with exit code `0` without closing or mutating the live desktop installation.

### 4.Authorized Single Upgrade (`--install`) and Same-Version Uninstall (`--restore`)

Running `--preview` first and obtaining explicit user authorization is a mandatory workflow step (`agy-patch.py` does not persist a preview ticket file; `--install` executes its own preflight before mutating the host). `--install` acquires a single-instance lock under the package root, gracefully stops Antigravity (terminating only verified residual SDK sidecar trees rooted in the plugin/runtime folders and refusing to kill unknown child processes), snapshots a pre-install backup (`backup-before-install-*`) while rejecting reparse points and symlinks, applies the verified candidate, strips `ELECTRON_RUN_AS_NODE` and `NODE_OPTIONS` (while preserving system proxy variables), relaunches Antigravity, and invokes read-only `antigravity-gpt.cjs status` during post-install verification.

`--restore` is strictly a same-version uninstall path that requires separate confirmation, restores the original host archive, and removes the install receipt.

## Deterministic Renderer Overlay Pipeline

Each module in `adapters/renderer_*.py` extracts the single embedded web-bundle ZIP from `language_server.exe`, verifies `main.js` against its exact reviewed SHA-256, applies 7 audited anchor edits (history resume slug/guard, model resolution, selector refresh hook, effort ordering, button label fallback, conversation pick metadata, and pre-send guard), embeds synchronous `en` / `zh-CN` / `zh-TW` `i18n` message catalogs before the async locale request completes, and writes a normalized `ZIP_STORED` archive with fixed timestamps (`1980-01-01 00:00:00`) so output digests are reproducible across Python and zlib versions.

## Hardened Dual-Mode Companion (`antigravity-gpt.cjs` v1.0.0)

`antigravity-gpt.cjs` manages the current-user Windows Scheduled Task (`AGY_LEASE_TASK` if customized) and supports two explicit modes:

1.Default sleep-resilient renewal (`install`): Calls the installed plugin's own exported `gate.publishLease(dir, session, process.pid, hostPid)` only when `pluginDisabled === false`, an existing verified `session` exists, and the local `127.0.0.1` listener belongs to a single `Antigravity.exe` matching `session.version` plus its single child `language_server.exe` launched with `--cloud_code_endpoint`. Whenever native lease renewal recovers, the worker yields immediately. It never forges sessions, stores credentials, or modifies permissions.

2.Optional passive mode (`install --monitor-only` / `worker --monitor-only`): Strictly read-only monitoring that never calls `publishLease`, never probes ports, and never runs host-identification PowerShell.

3.Path & task-ownership hardening: `resolveGatePath` rejects symlinks and directory-escape paths when loading `gate.mjs`. Before modifying, stopping, or replacing a scheduled task (`install`, `start`, `stop`), `Test-OwnedTask` enforces an exact single-action match (`System32\conhost.exe` + exact `nodePath` + exact `scriptPath` + `worker(?: --monitor-only)?$`), leaving any existing task owned by another script untouched and throwing on non-`ObjectNotFound` query errors. Read-only `status` reports an unrelated same-name task as `Other script (<State>)` without modifying it and reports `mode` (`renew` / `monitor-only` / `other-script` / `none` / `unknown`) and `monitorOnly`.

4.Log and cache hygiene: Runtime logs live outside the repository at `%LOCALAPPDATA%\antigravity-gpt-sub\logs\antigravity-gpt.log` (or `AGY_GPT_LOG`) with redacted paths/errors, and `status` JSON omits historical model-completion fields and epoch telemetry. `lease-catalog-status.json` caches only session-matching metadata and `lastCatalog` (`{added, time}`), invalidating stale records on build, session, or catalog-count changes.

## Portable CI Workflow Template

Because default GitHub tokens omit the `workflow` scope, `.github/workflows/` is intentionally omitted from git history and shipped instead as [docs/ci.yml.example](ci.yml.example). Maintainers can enable GitHub Actions by copying it to `.github/workflows/ci.yml` via the GitHub Web UI or after granting `workflow` scope.

## Environment Variable Overrides

All path overrides require absolute paths; `AGY_LEASE_TASK` must match `^[A-Za-z0-9_-]{1,64}$`. Note that `AGY_LEASE_TASK` and temporary shell-level path overrides apply to the invoking command process only; a registered Windows Scheduled Task does not automatically inherit temporary environment variables from the current shell.

| Environment Variable | Scope | Purpose |
| :--- | :--- | :--- |
| `AGY_GPT_PACKAGES` | `agy-patch.py` | Override baseline package, candidate, and lock root (default `%LOCALAPPDATA%\antigravity-gpt-sub`) |
| `AGY_APP_DIR` | `agy-patch.py` | Override Antigravity Desktop installation directory |
| `AGY_STATE_DIR` | `agy-patch.py`, `antigravity-gpt.cjs` | Override router state directory (default `%USERPROFILE%\.antigravity-native-model-router`) |
| `AGY_GEMINI_CONFIG_DIR` | `agy-patch.py`, `antigravity-gpt.cjs` | Override Gemini configuration directory |
| `AGY_LAUNCHER_SCRIPT` | `agy-patch.py` | Optional custom launcher script path |
| `AGY_GPT_LOG` | `antigravity-gpt.cjs` | Override companion log file path |
| `AGY_LEASE_TASK` | `antigravity-gpt.cjs` | Override Windows Scheduled Task name |
