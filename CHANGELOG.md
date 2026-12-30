# Changelog

All notable changes to `antigravity-gpt-kit` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-30

### Added

**Structured JSON & Adapter Discovery (`agy-patch.py` & `adapters/__init__.py`):** Added `--json` structured stdout output for `--doctor`, `--status`, `--list-adapters`, and `--fingerprint` (valid JSON even on non-zero exits; rejected with exit `2` on unsupported combinations). Added lock-free `--list-adapters` to inspect reviewed exact adapters (`2.42.0`, `2.43.1`), historical baseline (`2.41.3`), and live SHA-256 verification. Added lock-free, read-only `--fingerprint` extracting PE `FileVersion` and embedded `main.js` SHA-256 with a ready-to-paste redacted Issue snippet for reporting new Antigravity releases.

**Hardened Dual-Mode Companion (`antigravity-gpt.cjs`):** Restored sleep-resilient lease renewal reusing the installed plugin's own exported `gate.publishLease(dir, session, process.pid, hostPid)` gated on `pluginDisabled === false`, existing verified `session`, and `127.0.0.1` port ownership by a single matching `Antigravity.exe` + child `language_server.exe` (`--cloud_code_endpoint`), yielding immediately when native renewal is healthy. Added optional strictly passive `--monitor-only` mode (`install --monitor-only` / `worker --monitor-only`), `doctor [--json]`, `status [--json]` (`mode` and `monitorOnly` fields), `resolveGatePath` symlink/containment guard, and strict single-action `Test-OwnedTask` validation.

**Portable CI Template & Expanded Tests:** Shipped `docs/ci.yml.example` for opting into GitHub Actions CI without requiring `workflow` scope on initial clone/push. Expanded offline test coverage to 29 Python `unittest` cases and 9 Node `node --test` cases covering `--json` (including pure JSON piping through `AntigravityPatch.cmd`), `--list-adapters`, `--fingerprint`, active renewal vs. native yield vs. `--monitor-only`, strict task ownership, and CMD exit-code preservation.

### Changed

**Interactive UX (`agy-patch.py` & `AntigravityPatch.cmd`):** Improved zero-argument double-click interactive mode with a numbered planned-actions summary before confirmation. Unified package and CLI versions to `1.0.0`.

## [0.1.0] - 2026-12-30

### Added

**Transactional Update Helper (`agy-patch.py` & `AntigravityPatch.cmd`):** Initial `--doctor`, `--status`, `--preview`, `--install`, `--restore`, `--help`, and `--version` implementation with the deterministic `0 / 2 / 3 / 4 / 5` exit-code contract, `AGY_GPT_PACKAGES` configurable baseline root, Authenticode verification, synthetic `x-aicode-account-track` header-forwarding self-test, reparse-point rejection, and Electron/Node environment sanitization.

**Exact Pluggable Renderer Adapters (`adapters/`):** Initial exact host registry (`adapters/__init__.py`) and LF-normalized `ZIP_STORED` overlay builders (`adapters/renderer_242.py`, `adapters/renderer_243.py`).

**Documentation & Assets:** Initial bilingual READMEs (`README.md`, `README.zh-CN.md`), `AGENTS.md`, `CONTRIBUTING.md`, `docs/architecture.md`, `docs/troubleshooting.md`, and dark/light vector diagrams (`assets/banner.svg`, `assets/workflow.svg`).
