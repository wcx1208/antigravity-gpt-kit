<div align="center">

<img src="assets/banner.svg" alt="antigravity-gpt-kit banner" width="100%" />

<br />
<br />

[![Release](https://img.shields.io/badge/Version-1.0.0-6366F1.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-38BDF8.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20x64-0EA5E9.svg)](#prerequisites)
[![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB.svg)](#prerequisites)
[![Node.js](https://img.shields.io/badge/Node.js-22%2B-339933.svg)](#prerequisites)
[![Adapters](https://img.shields.io/badge/Adapters-2.42.0%20%7C%202.43.1-10B981.svg)](#version-compatibility-matrix)
[![CI](https://github.com/wcx1208/antigravity-gpt-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/wcx1208/antigravity-gpt-kit/actions/workflows/ci.yml)

**English** · [简体中文](README.zh-CN.md)

*Safe cross-version update recovery, exact renderer adapters, a hardened sleep-resilient lease keeper (with optional `--monitor-only` mode), and a deterministic AI-agent maintenance protocol for Antigravity Desktop GPT subscription integrations on Windows.*

</div>

---

Every Antigravity Desktop update rewrites embedded web bundles and rotates minified renderer identifiers. Reapplying an outdated patch blindly risks breaking login eligibility headers, leaving orphaned sidecar locks, or corrupting the desktop install. **`antigravity-gpt-kit` v1.0.0** turns post-update recovery into a fail-closed, dry-run-first workflow backed by exact per-version renderer adapters (`2.42.0` and `2.43.1`), structured `--json` diagnostics, one-command `--fingerprint` extraction for new releases, a strict exit-code contract (`0 / 2 / 3 / 4 / 5`), a hardened Windows Scheduled Task companion (`antigravity-gpt.cjs`), and a self-contained [AGENTS.md](AGENTS.md) runbook.

> [!IMPORTANT]
> **Upgrade-Recovery Companion (No First-Time Installer):** `antigravity-gpt-kit` does **not** perform initial installation and does **not** bundle proprietary binaries or upstream releases. You must already have an authorized upstream integration (such as [Ashisork009/antigravity-gpt-sub](https://github.com/Ashisork009/antigravity-gpt-sub)) installed locally with its retained baseline package under `%LOCALAPPDATA%\antigravity-gpt-sub\<release>\package` (or override the root via `AGY_GPT_PACKAGES`). Stock upstream packages are not guaranteed to match every audited installer digest automatically. Start with the safe, read-only `.\AntigravityPatch.cmd --doctor` check before making any changes.

## Why `antigravity-gpt-kit` Exists

| Challenge After an Antigravity Update | Manual Re-Patch / Blind Overwrite | `antigravity-gpt-kit` v1.0.0 |
| :--- | :--- | :--- |
| Detecting whether files broke vs. connection dropped | Guess from UI model menu and reinstall unnecessarily | Deterministic `--status` (`--json`) contract distinguishes healthy (`0`), connection pending (`4`), and host changed (`5`) |
| Minified renderer changes (`2.42.0`, `2.43.1`) | Silent UI failure or broken history resume | Exact SHA-256 gated adapters (`adapters/renderer_242.py`, `adapters/renderer_243.py`) with `--list-adapters` and `node --check` |
| Reporting a newly released version (`2.44+`) | Manually unpack binaries to find bundle hashes | Read-only `--fingerprint` prints host PE version, embedded `main.js` SHA-256, and a redacted Issue snippet in one command |
| Testing a new release safely | Mutates the live desktop app immediately | Isolated `--preview` dry-run verifies build, Authenticode signatures, and headers with zero live writes |
| Sleep / wake lease expiration | GPT models vanish until manual restart | Hardened `antigravity-gpt.cjs` renews via the installed plugin's own `gate.publishLease` (yielding to native renewal) or runs passively via `--monitor-only` |
| Login stuck on "Select plan" & `WinError 5` locks | Missing `x-aicode-account-track` or cryptic `agy.exe` locks | Synthetic header-forwarding self-test, VS Code `agy.exe` + SDK sidecar diagnostics, and `ELECTRON_RUN_AS_NODE` stripping |
| Letting AI coding agents maintain updates | Agents guess flags or destructively run `--restore` | Self-contained [AGENTS.md](AGENTS.md) state machine keyed strictly on `$LASTEXITCODE` and `--json` output |

## Lifecycle Architecture

<div align="center">
  <img src="assets/workflow.svg" alt="Deterministic upgrade and verification lifecycle" width="100%" />
</div>

See [docs/architecture.md](docs/architecture.md) for the internal pipeline, overlay determinism, dual-mode companion hardening, and security guards.

## Prerequisites

| Requirement | Specification | Notes |
| :--- | :--- | :--- |
| Operating System | Windows 10 / 11 x64 | Uses Windows PowerShell 5.1, Authenticode verification, and Task Scheduler |
| Python | 64-bit Python 3.12 or 3.13 + `psutil` | Install with `python -m pip install psutil` |
| Node.js | Node.js 22+ (`>=20` engine) | Required for `node --check` overlay validation and `antigravity-gpt.cjs` |
| Baseline Package | Retained `<release>\package` directory | Default `%LOCALAPPDATA%\antigravity-gpt-sub`, or set `AGY_GPT_PACKAGES` to an absolute root path |

## Quick Start (3 Steps)

Open Windows PowerShell 5.1 inside the cloned repository directory and run the read-only gates first.

### Step 1: Verify Dependencies and Baseline (`--doctor`)

```powershell
.\AntigravityPatch.cmd --doctor
$LASTEXITCODE
```

`--doctor` (and `--doctor --json`) checks Python, `psutil`, Node.js, Antigravity host presence, and your baseline package root without reading personal logs or executing third-party code. A missing prerequisite exits with `2`.

### Step 2: Inspect Installation State (`--status`)

```powershell
.\AntigravityPatch.cmd --status
$LASTEXITCODE
```

Act strictly on `$LASTEXITCODE`. If it returns `0`, everything is installed and connected and you are done. If it returns `4`, files are intact and you should check login, subscription panel, and catalog refresh without reinstalling. Only proceed to Step 3 when `--status` returns `5` (host version changed). You can also run `.\AntigravityPatch.cmd --list-adapters --json` or `.\AntigravityPatch.cmd --fingerprint --json` at any time without acquiring a lock.

### Step 3: Isolated Dry-Run (`--preview`) Then Authorized Upgrade (`--install`)

```powershell
.\AntigravityPatch.cmd --preview
$LASTEXITCODE
```

Only when `--preview` exits with `0` and prints `PREVIEW_ONLY` is the detected Antigravity version cleared for upgrade. Save all open work (and close VS Code if the Antigravity extension is active), then run one authorized upgrade pass:

```powershell
.\AntigravityPatch.cmd --install
$LASTEXITCODE
```

You can also double-click `AntigravityPatch.cmd` with no arguments for interactive mode, which checks status, displays a numbered summary of planned actions, runs candidate preflight when a host update is detected, and asks for confirmation before installing.

> [!TIP]
> **Custom Paths & Task Name:** Set `$env:AGY_GPT_PACKAGES = "D:\path\to\packages"` (absolute path) to override `%LOCALAPPDATA%\antigravity-gpt-sub`. All 7 optional overrides (`AGY_GPT_PACKAGES`, `AGY_APP_DIR`, `AGY_STATE_DIR`, `AGY_GEMINI_CONFIG_DIR`, `AGY_LAUNCHER_SCRIPT`, `AGY_GPT_LOG`, `AGY_LEASE_TASK`) are documented in [docs/architecture.md](docs/architecture.md#environment-variable-overrides).

## Exit Code & CLI Contract

### Patch Helper (`AntigravityPatch.cmd` / `agy-patch.py` v1.0.0)

`--help`, `--version`, `--list-adapters`, `--fingerprint`, and `--doctor` run lock-free (and work even without `psutil` installed; `--doctor` reports missing `psutil` as exit `2`). `--json` is valid strictly with `--doctor`, `--status`, `--list-adapters`, and `--fingerprint` (any other combination returns `2`) and emits valid JSON on stdout even on non-zero exits.

| Exit Code | Meaning | Required Action |
| :---: | :--- | :--- |
| `0` | Success (`--help`, `--version`, `--doctor`, `--list-adapters`, `--fingerprint`, `--status` with `ready=True`, `--preview` with `PREVIEW_ONLY` or already-installed no-op without `PREVIEW_ONLY`, `--install` completed or already-installed no-op, or `--restore` completed/cancelled at prompt) | For `--status`: stop, no reinstall needed. For `--preview`: proceed to authorized `--install` only when `PREVIEW_ONLY` is printed. |
| `2` | Argument conflict (including invalid `--json` pairing), missing prerequisite, or fail-closed safety guard tripped (unknown target host in `--preview`, downgrade, tampered hash, bad signature, reparse point, pending transaction, or missing host in `--fingerprint`) | Stop immediately and diagnose. Never edit receipts or bypass verification. |
| `3` | Unexpected runtime error during execution | Preserve state, record the failing stage, and inspect [docs/troubleshooting.md](docs/troubleshooting.md). |
| `4` | Patch files installed, but runtime connection or model catalog is unconfirmed | Do **not** reinstall. Verify Antigravity is running, signed in, subscription connected, and wait for the next catalog refresh. |
| `5` | Returned by `--status` when the host Antigravity version changed relative to the installed receipt (unknown targets are rejected later during `--preview`) | Run `.\AntigravityPatch.cmd --preview` to validate compatibility before considering `--install`. |

> [!NOTE]
> `--status` returning `0` confirms file integrity, active lease/language-service signals, and GPT presence in the local model catalog (`catalogContainsGPT`). It does **not** send a test prompt or prove live model generation.

### Sleep-Resilient Lease Keeper & Monitor (`antigravity-gpt.cjs` v1.0.0)

`antigravity-gpt.cjs` manages a current-user Windows Scheduled Task with two modes:

**Default Sleep-Resilient Lease Keeper (`install`):** Survives Windows sleep/wake cycles by calling the installed plugin's own exported `gate.publishLease(dir, session, process.pid, hostPid)` only when `pluginDisabled === false`, an existing verified `session` is present, and the local `127.0.0.1` listener belongs to a single `Antigravity.exe` matching `session.version` plus its child `language_server.exe` with `--cloud_code_endpoint`. It yields immediately whenever native renewal is healthy, validates `gate.mjs` containment against symlinks (`resolveGatePath`), and never forges sessions, writes credentials, or alters permissions.

**Optional Passive Mode (`install --monitor-only`):** Strictly read-only health and catalog monitoring that never calls `publishLease`, never probes local ports, and never invokes host-identification PowerShell.

Exit code `0` means the CLI command completed (not a proof of runtime health for `status`), and `1` indicates command failure or unknown flags.

| Command | Purpose |
| :--- | :--- |
| `node .\antigravity-gpt.cjs status [--json]` | Inspect scheduled task, active `mode` (`renew` / `monitor-only` / `other-script` / `none` / `unknown`), `monitorOnly` flag, lease state, and catalog cache (`Other script (<State>)` read-only if another script owns the task name) |
| `node .\antigravity-gpt.cjs doctor [--json]` | Read-only check of Node.js, state directory, `gate.mjs` containment, plugin state, and scheduled task ownership |
| `node .\antigravity-gpt.cjs install [--monitor-only]` | Register and start the current-user scheduled task (verifies exact single-action task ownership before replacing; refuses if owned by another script or query fails) |
| `node .\antigravity-gpt.cjs start` | Enable and start an existing scheduled task owned by this exact script |
| `node .\antigravity-gpt.cjs stop` | Stop and disable an existing scheduled task owned by this exact script |
| `node .\antigravity-gpt.cjs --help` / `--version` | Print CLI usage or `1.0.0` without mutating tasks or files |

## Version Compatibility Matrix

Unknown host versions, downgrades, and mismatched renderer digests are rejected fail-closed so an untested update never silently corrupts your installation. Run `.\AntigravityPatch.cmd --list-adapters` to inspect the live registry and SHA-256 verification status.

| Antigravity Host Version | Support Tier | Renderer Adapter | Notes |
| :---: | :--- | :--- | :--- |
| `2.43.1` | Exact Adapter | `adapters/renderer_243.py` | Audited minified identifiers, effort ordering, history-resume guard, and `i18n` bootstrap |
| `2.42.0` | Exact Adapter | `adapters/renderer_242.py` | Audited minified identifiers, effort ordering, history-resume guard, and `i18n` bootstrap |
| `2.41.3` | Historical Baseline Only | None (legacy baseline) | Pre-obfuscation baseline where `x-aicode-account-track` forwarding self-test was introduced |
| `2.39` to `2.41` | Not Guaranteed | None | Not covered by the exact adapter registry; verify via `--preview` only if a matching baseline exists |
| `2.44+` / Unknown | Fail-Closed Rejected (`Exit 2`) | Contribution required | Run `.\AntigravityPatch.cmd --fingerprint`, then open a [New Antigravity Version Request](.github/ISSUE_TEMPLATE/new-antigravity-version.yml) or follow [CONTRIBUTING.md](CONTRIBUTING.md) |

## Battle-Tested Pitfalls Solved

| Symptom | Root Cause | Built-In Guard / Resolution |
| :--- | :--- | :--- |
| Web login stalls on **Select plan** despite HTTP 200 | Older patches dropped the `x-aicode-account-track` header | Synthetic header-forwarding self-test verifies the official track header passes verbatim while unrelated headers are filtered |
| `WinError 5` renaming plugin folder during upgrade | VS Code Antigravity extension (`%USERPROFILE%\.gemini\bin\agy.exe`) holds a directory lock and respawns in about 2 seconds if killed | Save work and fully close VS Code before running `--install` |
| Upgrade waits on lingering processes after app exit | SDK sidecar (`Antigravity.exe --import=...sidecar_sdk...`) keeps working directory inside plugin/runtime folders | Helper waits cleanly, terminates only verified residual plugin/runtime sidecars during authorized `--install`, and never kills unknown child processes |
| Antigravity exits immediately with code `9` and empty logs | Inherited `ELECTRON_RUN_AS_NODE=1` or `NODE_OPTIONS` from an Electron parent shell | Helper strips Electron/Node injection variables (while preserving system proxies) before relaunching Antigravity |
| Broken labels or missing models after `2.42.0` / `2.43.1` update | Minified renderer symbols renamed and async `i18n` load race | Exact per-version adapters patch all 7 anchors plus synchronous `en` / `zh-CN` / `zh-TW` `i18n` bootstrap |
| GPT disappears after Windows sleep/wake | Native lease expires during suspend | `antigravity-gpt.cjs` renews via the installed plugin's verified `gate.publishLease` once host & `language_server.exe` match, yielding to native renewal |

Full diagnostic steps live in [docs/troubleshooting.md](docs/troubleshooting.md).

## AI-Agent Maintenance Protocol

If you use an AI coding assistant to maintain your local Antigravity installation after updates, point it directly to [AGENTS.md](AGENTS.md). It defines a strict, deterministic checklist built around `--doctor --json`, `--status --json`, `--fingerprint`, `--preview`, authorized `--install`, explicit `--restore` boundaries, and strict privacy redaction rules.

## Repository Layout, Offline Tests & CI Template

| Path | Role |
| :--- | :--- |
| `AntigravityPatch.cmd` | Windows PowerShell / double-click launcher preserving exact exit codes |
| `agy-patch.py` | Core CLI (`--doctor`, `--status`, `--list-adapters`, `--fingerprint`, `--preview`, `--install`, `--restore`, `--json`, `--help`, `--version`) |
| `adapters/__init__.py` | Exact host-to-adapter registry, SHA-256 verification, and `extract_main_js_sha256` helper |
| `adapters/renderer_242.py`, `adapters/renderer_243.py` | Deterministic `ZIP_STORED` UI overlay builders (LF-enforced via `.gitattributes`) |
| `antigravity-gpt.cjs` | Hardened sleep-resilient lease keeper & `--monitor-only` Windows Scheduled Task CLI |
| `tests/` | Offline Python `unittest` (29 tests) and Node `node --test` (9 tests) suites (never touch live installations or tasks) |
| `docs/ci.yml.example` | Ready-to-enable GitHub Actions CI template (copy to `.github/workflows/ci.yml` via GitHub Web UI or after granting `workflow` scope) |
| `AGENTS.md`, `CONTRIBUTING.md`, `docs/` | AI-agent runbook, adapter contribution guide, architecture, and troubleshooting |

Run the entire offline test suite locally (Windows PowerShell 5.1):

```powershell
python -B -m py_compile agy-patch.py adapters/__init__.py adapters/renderer_242.py adapters/renderer_243.py tests/test_adapters.py tests/test_patch_cli.py
python -B -m unittest discover -s tests -v
node --check antigravity-gpt.cjs
node --test tests/lease.test.cjs
```

## Security, Integrity & Credits

**Zero proprietary binaries or credentials:** This repository contains zero Google binaries (`app.asar`), zero upstream release archives, zero tokens, zero session credentials, and zero account data. Companion logs are stored outside the repository (`%LOCALAPPDATA%\antigravity-gpt-sub\logs\antigravity-gpt.log` or `AGY_GPT_LOG`) with paths redacted, and status output omits historical model telemetry.

**No auth bypass or plan spoofing:** Safety checks verify Authenticode signatures on Google executables (`Antigravity.exe` and `language_server.exe`), validate the `x-aicode-account-track` forwarding filter using synthetic test data, reject reparse points and symlinks during backup copies and `gate.mjs` resolution, verify strict single-action scheduled task ownership, and never forge eligibility headers, spoof plans, or write unauthorized permission states.

**Local backup privacy & uninstall honesty:** Pre-install backups (`backup-before-install-*`) snapshot the prior host archive, receipts, configuration, plugins, runtime files, and UI overlay packs (excluding chat history). Because backups contain local configuration and runtime state, keep them strictly local and never upload them. Automatic rollback is not promised; explicit same-version removal uses `.\AntigravityPatch.cmd --restore` (never as a repair command).

**Upstream credit & license scope:** Built as an independent Windows maintenance and cross-version recovery companion for the [Ashisork009/antigravity-gpt-sub](https://github.com/Ashisork009/antigravity-gpt-sub) ecosystem. Original code in this repository is licensed under the [MIT License](LICENSE); this license does not supersede or cover third-party upstream components or proprietary desktop binaries.
