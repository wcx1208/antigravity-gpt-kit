# AI-Agent Maintenance Runbook (`antigravity-gpt-kit` v1.0.0)

This runbook governs automated or AI-assisted maintenance of a local Windows Antigravity Desktop GPT integration using `antigravity-gpt-kit`. Always run commands in Windows PowerShell 5.1 from the repository root and branch strictly on `$LASTEXITCODE` (and structured `--json` fields where supported). Never infer reinstall need solely from whether GPT models are currently visible in the UI menu.

## Decision Protocol

1.Run `.\AntigravityPatch.cmd --doctor --json` first on an unfamiliar or newly configured machine. If `$LASTEXITCODE` is `2`, report the missing dependency or baseline prerequisite from the JSON payload and stop.

2.Run `.\AntigravityPatch.cmd --status --json` and inspect `$LASTEXITCODE` before taking any mutating action.

| Exit Code | State | Required Agent Action |
| :---: | :--- | :--- |
| `0` | Installed and current connection verified (`ready=True`) | Stop patch checks immediately. Do not reinstall. If a specific model reply fails, investigate that individual request instead. |
| `4` | Patch files installed, connection or catalog unconfirmed | Do **not** treat as file corruption and do **not** reinstall. Ask the user to verify Antigravity is running, signed in, and connected in the subscription panel, then wait for the next model catalog refresh and re-run `--status`. |
| `5` | Host Antigravity version changed | Check `.\AntigravityPatch.cmd --list-adapters --json` or `.\AntigravityPatch.cmd --fingerprint --json` if needed, then run `.\AntigravityPatch.cmd --preview`. Do not skip directly to `--install`. |
| `2` | Argument conflict, missing prerequisite, or safety guard failure | Stop immediately, preserve the environment, record the failing stage, and diagnose. If an unregistered host version was encountered, run `.\AntigravityPatch.cmd --fingerprint` to generate a redacted version-request snippet. |
| `3` or other non-zero | Runtime error | Stop immediately, preserve the environment, record the failing stage, and diagnose. |

3.When `--status` returns `5`, run `.\AntigravityPatch.cmd --preview`. Proceed to installation **only** if `--preview` exits with `0` and prints `PREVIEW_ONLY`. Preview runs in an isolated temporary directory and cleans up after itself.

4.Run `.\AntigravityPatch.cmd --install` **once** only when all three conditions hold: preview returned `0` with `PREVIEW_ONLY`, the user explicitly requested the upgrade (including consent to close Antigravity and let the helper clean up verified residual SDK sidecars inside the plugin/runtime folders), and open work is saved (including closing VS Code if its Antigravity extension is active). `--install` skips interactive confirmation, gracefully closes Antigravity, terminates only verified residual plugin/runtime sidecars, creates a pre-install backup, applies the verified upgrade, restarts Antigravity cleanly, and waits for connection. Never run two helper instances concurrently.

5.Reserve `.\AntigravityPatch.cmd --restore` strictly for explicit user requests to uninstall GPT integration on the same host version. It requires separate explicit confirmation and is **never** a repair command.

## Hard Safety Boundaries

1.Never overwrite a newer Antigravity installation with an older `app.asar` archive.

2.Never hand-edit install receipts (`owned.json`), skip Authenticode signature checks, bypass installer digest verification, or weaken header-forwarding checks.

3.Never forge `x-aicode-account-track`, spoof subscription plans, write unauthorized permission states, or bypass authentication checks.

4.Never kill unknown child processes. During `--install`, `agy-patch.py` only terminates verified residual SDK sidecar trees rooted in the plugin/runtime folders after graceful exit; confirm the user consents to that cleanup before invoking `--install`. If directory rename hits `WinError 5`, inspect VS Code's Antigravity extension (`%USERPROFILE%\.gemini\bin\agy.exe`) and ask the user to save work and exit VS Code completely.

5.Never run mutating `antigravity-gpt.cjs` scheduled-task commands (`install`, `install --monitor-only`, `start`, `stop`) unless the user explicitly asks to manage the companion task. Note that `agy-patch.py` automatically invokes read-only `antigravity-gpt.cjs status` internally during `--status` and post-install checks; direct `node .\antigravity-gpt.cjs status --json` and `doctor --json` are read-only, and exit code `0` indicates command completion rather than a runtime health proof.

6.Never send test chat prompts to Gemini or GPT models without explicit user authorization.

## Privacy & Reporting Requirements

When reporting results back to the user, clearly separate these four scopes:

| Report Field | What to State |
| :--- | :--- |
| Installed Version & Integrity | Host Antigravity version, `--status` / `--preview` exit codes, and whether files/signatures passed |
| Login & Subscription State | Sign-in state and subscription panel connection state (only what safe status outputs report) |
| Catalog & Companion State | Whether lease, companion `mode` (`renew` / `monitor-only`), language service, and `catalogContainsGPT` are confirmed |
| Generation Verification Scope | Explicitly state that live Gemini and GPT replies were **not** verified unless the user explicitly ran or authorized a test prompt |

Never print authorization URLs, tokens, session data, authorization payloads, account credentials, full raw logs, local backup paths containing sensitive config, or private user project files.
