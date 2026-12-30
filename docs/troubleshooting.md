# Troubleshooting Guide

Always start diagnostics with `--doctor` first in Windows PowerShell 5.1, check `$LASTEXITCODE`, and stop immediately if it is non-zero before running `--status`:

```powershell
.\AntigravityPatch.cmd --doctor
if ($LASTEXITCODE -ne 0) { return }
.\AntigravityPatch.cmd --status
$LASTEXITCODE
```

For structured machine-readable diagnostics, append `--json` to `--doctor`, `--status`, `--list-adapters`, or `--fingerprint`, and inspect the companion with `node .\antigravity-gpt.cjs doctor --json` or `node .\antigravity-gpt.cjs status --json`.

## 1.`--status` Returns Exit Code `4` (Connection Unconfirmed)

**What it means:** The patch files match the installed Antigravity version, but runtime connection or model catalog readiness is not yet confirmed.

**What to do:** Do **not** reinstall and do **not** run `--restore`. Confirm that Antigravity Desktop is running, your account is signed in, and the subscription panel shows connected. Run `node .\antigravity-gpt.cjs doctor --json` and `node .\antigravity-gpt.cjs status --json` to check whether the scheduled task is running (`mode: "renew"` or `"monitor-only"`), then wait for the next model catalog refresh cycle and run `.\AntigravityPatch.cmd --status` again.

## 2.Web Login Stalls on "Select plan" Despite HTTP 200

**Root cause:** Older patch baselines dropped the `x-aicode-account-track` request header during sign-in and plan validation. An HTTP `200` status code only means a response arrived; it does not prove eligibility passed.

**What to do:** Inspect the latest `language_server.log` locally for `code_exchanged`, `plans.go`, and `validated` (do not paste raw logs into public issues). Ensure your baseline includes the forwarding fix verified by `--preview`'s synthetic `x-aicode-account-track` self-test. Never forge this header, spoof a plan, or tamper with eligibility checks.

## 3.`WinError 5` (Access Denied) When Renaming the Plugin Directory

Two distinct Windows process locks cause `WinError 5` during upgrade:

| Locking Process | Why Simple `taskkill` Fails | Correct Fix |
| :--- | :--- | :--- |
| VS Code Antigravity extension (`%USERPROFILE%\.gemini\bin\agy.exe`) | Holds a directory handle on `plugins\native-probe-router`; VS Code automatically respawns it within about 2 seconds if killed | Save all work and **fully exit VS Code** before running `--install` |
| Orphan SDK sidecar (`Antigravity.exe --import=...sidecar_sdk...` + `cmd.exe` wrapper) | Remains alive after Antigravity closes with its working directory inside the plugin or router runtime folder | Wait briefly for graceful exit; during authorized `--install`, the helper cleans only verified residual plugin/runtime sidecars and refuses to kill unknown child processes |

If Antigravity was already closed and an install aborted early, inspect your receipt and backup directory before retrying instead of blindly re-running `--install`.

## 4.Antigravity Exits Immediately With Exit Code `9` and Empty Logs

**Root cause:** The launching shell inherited `ELECTRON_RUN_AS_NODE=1` (common inside integrated terminals of Electron-based IDEs) or `NODE_OPTIONS`. Antigravity starts in plain Node mode and exits immediately with code `9`.

**What to do:** This is unrelated to the patch. `agy-patch.py` strips `ELECTRON_RUN_AS_NODE` and `NODE_OPTIONS` (while preserving system proxy variables) before relaunching Antigravity. When launching Antigravity manually from a terminal, clear both variables first:

```powershell
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
Remove-Item Env:NODE_OPTIONS -ErrorAction SilentlyContinue
```

## 5.`--doctor` or `--preview` Returns Exit Code `2`

Check the exact printed reason before taking action:

| Failure Message / Cause | Resolution |
| :--- | :--- |
| Missing Python 3.12/3.13, `psutil`, or Node.js | Install 64-bit Python 3.12/3.13 (`python -m pip install psutil`) and Node.js 22+ |
| Missing baseline package or receipt mismatch | Confirm your retained `<release>\package` exists under `%LOCALAPPDATA%\antigravity-gpt-sub` or point `$env:AGY_GPT_PACKAGES` to the absolute package root |
| `Unsupported Antigravity version` / `Unreviewed renderer` | Run `.\AntigravityPatch.cmd --fingerprint` to extract the redacted host version and `main.js` SHA-256, then follow [CONTRIBUTING.md](../CONTRIBUTING.md) or file a [New Antigravity Version Request](../.github/ISSUE_TEMPLATE/new-antigravity-version.yml) |
| `Adapter integrity check failed` | Run `.\AntigravityPatch.cmd --list-adapters --json` and verify Git checked out `adapters/renderer_*.py` with LF (`\n`) line endings |
| Invalid `--json` flag pairing | `--json` is supported only with `--doctor`, `--status`, `--list-adapters`, and `--fingerprint` |
| Signature failure, tampered hash, reparse point, or pending transaction | Stop immediately and investigate the local filesystem; never bypass signature checks or hand-edit receipts |

## 6.Companion Task Conflicts or Passive-Only Preference

If `node .\antigravity-gpt.cjs status --json` reports `mode: "other-script"` (`Other script (<State>)`), an existing Windows Scheduled Task with the same name belongs to another script path. `antigravity-gpt.cjs` intentionally refuses to overwrite or stop it; set `$env:AGY_LEASE_TASK` to a distinct task name (or remove the legacy task manually first). If you prefer strictly passive read-only status tracking without lease renewal or port checks, register the task with `node .\antigravity-gpt.cjs install --monitor-only`.

## 7.Transient HTTP `502`, `504`, or `403` Errors

Treat `502` / `504` / retry errors as network or upstream service conditions first rather than patch corruption. Handle `403` errors strictly against the specific failing request and account session without inferring status from a different login.

## 8.Clean Uninstall (`--restore`) vs. Reinstall

Run `.\AntigravityPatch.cmd --restore` **only** when you explicitly intend to remove GPT integration on the currently installed Antigravity version. It restores the matching original host archive and deletes the install receipt. Because `antigravity-gpt-kit` does not perform initial installation, reinstalling after `--restore` requires using a verified upstream package's `manage.py install` for the exact matching version after confirming Antigravity is closed, no transactions are pending, and local data is backed up.
