"""Antigravity Desktop GPT upgrade-recovery helper (Windows x64).

Workflow: read-only diagnosis -> isolated candidate build -> read-only preflight
-> graceful exit -> verified straggler cleanup -> handle occupancy check ->
re-preflight -> backup -> single upgrade transaction -> post-verify -> launch ->
read-only connection verification.

This tool never performs first-time installation, never bundles proprietary
binaries, never stores credentials, and never sends test chat messages.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
from ctypes import wintypes
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile

sys.dont_write_bytecode = True

VERSION = "1.0.0"
PACKAGE_MODULES = (
    "core_manage",
    "manage",
    "renderer_overlay",
    "launcher",
    "sidecar_config",
    "asar_tools",
    "overlay_install",
    "skill_sync",
    "project_owner",
    "orphan_recovery",
)
RELEASE_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
SEMVER_PATTERN = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
ASSUME_YES = False
JSON_MODE = False
_previous_package: str | None = None

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, OSError):
    pass

try:
    import psutil  # type: ignore[import-not-found]
except ImportError:
    psutil = None  # Delayed check so --help, --version, --doctor, --list-adapters, --fingerprint remain usable.


def _env_abs_path(name: str, default: Path) -> tuple[Path | None, str | None]:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default, None
    candidate = Path(raw)
    if not candidate.is_absolute():
        return None, f"{name} must be an absolute path."
    return candidate, None


def _default_paths() -> tuple[dict[str, Path | None], list[str]]:
    errors: list[str] = []
    local_app_data = os.environ.get("LOCALAPPDATA") or ""
    home = Path.home()

    packages, err = _env_abs_path("AGY_GPT_PACKAGES", Path(local_app_data) / "antigravity-gpt-sub")
    if err:
        errors.append(err)
    app, err = _env_abs_path("AGY_APP_DIR", Path(local_app_data) / "Programs" / "Antigravity")
    if err:
        errors.append(err)
    state, err = _env_abs_path("AGY_STATE_DIR", home / ".antigravity-native-model-router")
    if err:
        errors.append(err)
    gemini, err = _env_abs_path("AGY_GEMINI_CONFIG_DIR", home / ".gemini" / "config")
    if err:
        errors.append(err)

    launcher_raw = os.environ.get("AGY_LAUNCHER_SCRIPT")
    launcher: Path | None = None
    if launcher_raw:
        lp = Path(launcher_raw)
        if not lp.is_absolute():
            errors.append("AGY_LAUNCHER_SCRIPT must be an absolute path.")
        else:
            launcher = lp

    return {
        "PACKAGES": packages,
        "APP": app,
        "STATE": state,
        "GEMINI": gemini,
        "LAUNCHER": launcher,
    }, errors


_INIT_PATHS, _INIT_PATH_ERRORS = _default_paths()
PACKAGES: Path = _INIT_PATHS["PACKAGES"] or Path(os.environ.get("LOCALAPPDATA", "")) / "antigravity-gpt-sub"
APP: Path = _INIT_PATHS["APP"] or Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Antigravity"
STATE: Path = _INIT_PATHS["STATE"] or Path.home() / ".antigravity-native-model-router"
GEMINI: Path = _INIT_PATHS["GEMINI"] or Path.home() / ".gemini" / "config"
PLUGIN_DIR: Path = GEMINI / "plugins" / "native-probe-router"
SIDECAR_DIR: Path = GEMINI / "sidecars" / "native-model-router-switch"
TARGET_DIRS: tuple[Path, Path] = (PLUGIN_DIR, SIDECAR_DIR)
LAUNCHER: Path | None = _INIT_PATHS["LAUNCHER"]

import adapters  # noqa: E402


class Stop(Exception):
    """A handbook or safety condition failed. Execution stops without further writes."""


def redact_text(text: str, max_len: int = 240) -> str:
    """Redact personal home/local paths, collapse newlines, and truncate long output."""
    cleaned = str(text)
    replacements = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        replacements.append((local_app_data, "%LOCALAPPDATA%"))
    try:
        home_str = str(Path.home())
        if home_str:
            replacements.append((home_str, "%USERPROFILE%"))
    except (RuntimeError, OSError):
        pass
    for needle, token in sorted(replacements, key=lambda pair: len(pair[0]), reverse=True):
        if needle:
            pattern = re.compile(re.escape(needle), re.IGNORECASE)
            cleaned = pattern.sub(token, cleaned)
            slash_needle = needle.replace("\\", "/")
            if slash_needle != needle:
                cleaned = re.compile(re.escape(slash_needle), re.IGNORECASE).sub(token, cleaned)
    cleaned = re.sub(r"[\r\n\t]+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len] + "..."
    return cleaned


def emit_json(payload: dict) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False), flush=True)


def say(stage: str, message: str, **fields: object) -> None:
    if JSON_MODE:
        return
    stamp = datetime.datetime.now().strftime("%H:%M:%S")
    extra = " ".join(f"{key}={redact_text(str(value))}" for key, value in fields.items())
    body = f"[{stamp}] {stage}: {redact_text(message, 400)}" if message else f"[{stamp}] {stage}"
    if extra:
        body += f" ({extra})"
    print(body, flush=True)


def stop(stage: str, message: str) -> None:
    say(stage, f"Stopped. {message}")
    raise Stop(message)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def confirm(question: str) -> bool:
    if ASSUME_YES:
        return True
    try:
        answer = input(question + " [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in ("y", "yes")


def require_psutil() -> None:
    if psutil is None:
        stop("deps", "Missing psutil. Install it with: python -m pip install psutil")


def read_pe_file_version(exe_path: Path) -> str | None:
    """Read Windows PE FileVersion strictly read-only without importing third-party code."""
    if os.name != "nt" or not exe_path.is_file():
        return None
    try:
        version_dll = ctypes.WinDLL("version")
        get_size = version_dll.GetFileVersionInfoSizeW
        get_size.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        get_size.restype = wintypes.DWORD
        get_info = version_dll.GetFileVersionInfoW
        get_info.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        get_info.restype = wintypes.BOOL
        query = version_dll.VerQueryValueW
        query.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]
        query.restype = wintypes.BOOL

        dummy = wintypes.DWORD(0)
        size = get_size(str(exe_path), ctypes.byref(dummy))
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not get_info(str(exe_path), 0, size, buf):
            return None

        class VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ("dwSignature", wintypes.DWORD),
                ("dwStrucVersion", wintypes.DWORD),
                ("dwFileVersionMS", wintypes.DWORD),
                ("dwFileVersionLS", wintypes.DWORD),
                ("dwProductVersionMS", wintypes.DWORD),
                ("dwProductVersionLS", wintypes.DWORD),
                ("dwFileFlagsMask", wintypes.DWORD),
                ("dwFileFlags", wintypes.DWORD),
                ("dwFileOS", wintypes.DWORD),
                ("dwFileType", wintypes.DWORD),
                ("dwFileSubtype", wintypes.DWORD),
                ("dwFileDateMS", wintypes.DWORD),
                ("dwFileDateLS", wintypes.DWORD),
            ]

        ptr = ctypes.c_void_p()
        length = wintypes.UINT(0)
        if not query(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)) or length.value < ctypes.sizeof(VS_FIXEDFILEINFO):
            return None
        fixed = VS_FIXEDFILEINFO.from_address(ptr.value)
        if fixed.dwSignature != 0xFEEF04BD:
            return None
        major = (fixed.dwFileVersionMS >> 16) & 0xFFFF
        minor = fixed.dwFileVersionMS & 0xFFFF
        patch = (fixed.dwFileVersionLS >> 16) & 0xFFFF
        return f"{major}.{minor}.{patch}"
    except (OSError, ValueError, AttributeError):
        return None


def is_reparse_or_symlink(path: Path) -> bool:
    """Return True if path is a symlink, Windows junction, or reparse point."""
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(os.path, "isjunction", None)
        if callable(is_junction) and is_junction(path):
            return True
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
            return True
        if stat.S_ISLNK(st.st_mode):
            return True
    except OSError:
        return False
    return False


def assert_no_reparse_points(root: Path, stage: str) -> None:
    if is_reparse_or_symlink(root):
        stop(stage, f"Refusing reparse point or symlink: {root.name}")
    if root.is_dir():
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            base = Path(dirpath)
            for name in list(dirnames) + list(filenames):
                item = base / name
                if is_reparse_or_symlink(item):
                    stop(stage, f"Refusing reparse point or symlink inside {root.name}: {item.name}")


def use_package(pkg: Path):
    """Import the reviewed modules of exactly one package directory."""
    global _previous_package
    for name in PACKAGE_MODULES:
        sys.modules.pop(name, None)
    if _previous_package and _previous_package in sys.path:
        sys.path.remove(_previous_package)
    _previous_package = str(pkg)
    sys.path.insert(0, str(pkg))
    import core_manage  # type: ignore[import-not-found]
    import launcher  # type: ignore[import-not-found]
    import renderer_overlay  # type: ignore[import-not-found]
    return core_manage, launcher, renderer_overlay


# ---------------------------------------------------------------- diagnosis and candidate


def package_fingerprint(folder: Path) -> str:
    """Hash all regular files in folder, rejecting symlinks and junctions."""
    assert_no_reparse_points(folder, "baseline")
    files: dict[str, str] = {}
    for file in folder.rglob("*"):
        if "__pycache__" in file.parts:
            continue
        if is_reparse_or_symlink(file):
            stop("baseline", f"Redirected entry found in package: {file.name}")
        if file.is_file():
            files[file.relative_to(folder).as_posix()] = sha(file.read_bytes())
    return sha(json.dumps(files, sort_keys=True).encode())


def check_login(pkg: Path) -> None:
    """Run the real transport header filter offline with synthetic headers only."""
    module = pkg / "runtime/catalog/transport.mjs"
    probe = """import {forGoogle} from %s;
    for(const catalog of [false,true]){
      const key='x-aicode-account-track';
      const headers=forGoogle({[key]:'offline-probe',host:'localhost',cookie:'none',
        'x-not-google':'not-forwarded'},catalog);
      if(headers[key]!=='offline-probe'||headers.host||headers.cookie||headers['x-not-google'])process.exit(9);
    }""" % json.dumps(module.resolve().as_uri())
    if subprocess.run(["node", "--input-type=module", "-e", probe], timeout=20).returncode:
        stop("login-filter", "Header forwarding self-test failed. Verify runtime/catalog/transport.mjs.")


def installer_id(folder: Path, host: str) -> str:
    required = sorted([*folder.glob("*.py"), folder / "host_fragment.cjs", folder / "previous-v33.json"])
    digest_map: dict[str, str] = {}
    for file in required:
        if not file.is_file() or is_reparse_or_symlink(file):
            raise OSError(f"Missing or invalid installer file: {file.name}")
        data = file.read_bytes()
        if file.name == "core_manage.py":
            data = data.replace(("VERSION='" + host + "'").encode(), b"VERSION='<HOST>'")
        digest_map[file.name] = hashlib.sha256(data).hexdigest()
    return hashlib.sha256(json.dumps(digest_map, sort_keys=True).encode()).hexdigest()


def trusted_id(host: str) -> str | None:
    return adapters.trusted_installer_id(host)


def validate_source(pkg: Path, receipt: dict) -> None:
    package_fingerprint(pkg)
    host = receipt.get("host")
    expected_installer = trusted_id(host) if isinstance(host, str) else None
    if expected_installer is None:
        stop("baseline", f"Host version '{host}' is not in the reviewed adapter/baseline registry.")
    if installer_id(pkg, host) != expected_installer:
        stop("baseline", "Installer scripts or templates changed. Audit the source before trusting it.")
    manifest = read(pkg / "contents.json")
    if manifest != receipt.get("component_hashes") or set(manifest) != {"runtime", "plugin", "sidecar"}:
        stop("baseline", "Receipt component hashes do not match package contents.json.")
    for kind, expected in manifest.items():
        actual = {
            p.relative_to(pkg / kind).as_posix(): sha(p.read_bytes())
            for p in (pkg / kind).rglob("*")
            if p.is_file()
        }
        if expected != actual:
            stop("baseline", f"Local modifications detected in '{kind}'. Refusing to carry changes forward.")
    if read(pkg / "release.json").get("host") != host:
        stop("baseline", "Package release.json host version does not match receipt.")


def find_baseline_candidates(receipt: dict, packages_root: Path | None = None) -> list[Path]:
    root = PACKAGES if packages_root is None else packages_root
    if not root.is_dir():
        return []
    root_resolved = root.resolve()
    found: list[Path] = []
    for release in root.glob("*/package/release.json"):
        try:
            if not release.resolve().is_relative_to(root_resolved):
                continue
            data = json.loads(release.read_bytes())
        except (ValueError, OSError):
            continue
        host = data.get("host")
        expected_installer = trusted_id(host) if isinstance(host, str) else None
        if expected_installer is None:
            continue
        if data.get("build") == receipt.get("build") and host == receipt.get("host"):
            try:
                if installer_id(release.parent, host) == expected_installer:
                    found.append(release.parent)
            except (OSError, ValueError):
                continue
    if len(found) > 1 and len({package_fingerprint(f) for f in found}) == 1:
        found = [sorted(found)[0]]
    return found


def find_baseline(receipt: dict) -> Path:
    found = find_baseline_candidates(receipt)
    if len(found) != 1:
        stop(
            "baseline",
            f"Expected exactly 1 verified package for {receipt.get('host')} (build {receipt.get('build')}), "
            f"found {len(found)}. Inspect manually before continuing.",
        )
    validate_source(found[0], receipt)
    return found[0]


def make_candidate(baseline: Path, old_host: str, new_host: str, root: Path | None = None) -> Path:
    """Copy the verified package into an isolated directory and update version pins + adapter."""
    target_root = PACKAGES if root is None else root
    if not all(SEMVER_PATTERN.fullmatch(v) for v in (old_host, new_host)):
        stop("candidate", "Unexpected host version format.")
    if old_host == new_host:
        stop("candidate", "Old and new host versions are identical; no candidate is needed.")
    spec = adapters.get_adapter(new_host)
    if spec is None:
        supported = ", ".join(item.host for item in adapters.list_adapters())
        stop("candidate", f"No reviewed renderer adapter registered for {new_host}. Supported targets: {supported}.")
    adapter_file = adapters.adapter_path(new_host)

    release = read(baseline / "release.json")
    rel_version = str(release.get("version", "0"))
    if not RELEASE_VERSION_PATTERN.fullmatch(rel_version):
        stop("candidate", "Invalid release.version in baseline release.json.")

    trial = target_root / f"v{rel_version}-host{new_host}-trial{time.strftime('%Y%m%d-%H%M%S')}"
    root_resolved = target_root.resolve()
    if not trial.resolve().is_relative_to(root_resolved):
        stop("candidate", "Resolved candidate path escaped packages root.")
    pkg = trial / "package"
    if trial.exists():
        stop("candidate", f"Target directory already exists: {trial.name}")

    shutil.copytree(baseline, pkg, ignore=shutil.ignore_patterns("__pycache__"))
    old, new = old_host.encode(), new_host.encode()
    edits = {
        "core_manage.py": [(b"VERSION='" + old + b"'", b"VERSION='" + new + b"'")],
        "release.json": [(b'"host": "' + old + b'"', b'"host": "' + new + b'"')],
        "runtime/restart2351/router/lease/gate.mjs": [
            (b"export const appVersion = '" + old + b"';", b"export const appVersion = '" + new + b"';")
        ],
        "sidecar/gate.mjs": [
            (b"export const appVersion = '" + old + b"';", b"export const appVersion = '" + new + b"';")
        ],
        "sidecar/verify-host.ps1": [(b"-ne '" + old + b"'", b"-ne '" + new + b"'")],
    }
    for relative, pairs in edits.items():
        target = pkg / relative
        data = target.read_bytes()
        for before, after in pairs:
            if data.count(before) != 1:
                stop("candidate", f"Expected exactly 1 version anchor in {relative}, found {data.count(before)}.")
            data = data.replace(before, after)
        target.write_bytes(data)

    shutil.copyfile(adapter_file, pkg / "renderer_overlay.py")
    if installer_id(pkg, new_host) != spec.installer_id:
        stop("candidate", "Candidate installer fingerprint does not match reviewed adapter ID.")

    core, _, _ = use_package(pkg)
    items = {name: core.manifest_files(pkg / name) for name in ("runtime", "plugin", "sidecar")}
    (pkg / "contents.json").write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
    release["host"] = new_host
    release["build"] = core.build_id(items)
    (pkg / "release.json").write_text(json.dumps(release, indent=2) + "\n", encoding="utf-8")
    if core.checked_contents() != items:
        stop("candidate", "Regenerated contents.json does not match package files.")
    say("candidate", f"Built isolated candidate for {new_host}.", dir=trial.name, build=release["build"])
    return pkg


def preflight(pkg: Path) -> dict:
    """Read-only verification of version pins, hashes, login filter, overlay, and JS syntax."""
    rel = read(pkg / "release.json")
    expected_installer = trusted_id(rel["host"])
    if expected_installer is None or installer_id(pkg, rel["host"]) != expected_installer:
        stop("preflight", "Installer files changed or host version is unreviewed.")
    core, _, ui = use_package(pkg)
    host = core.file_version(APP / "Antigravity.exe")
    image = (APP / "resources" / "app.asar").read_bytes()
    owned = read(STATE / "owned.json")
    say("preflight", "Running read-only preflight.", exe=host, asar=core.archive_version(image), receipt=f"{owned['host']} {owned['build']}")
    if (STATE / "pending-transition.json").exists():
        stop("preflight", "An unfinished transition receipt exists. Resolve it manually first.")
    if host != core.archive_version(image) or host != core.VERSION or host != rel["host"]:
        stop("preflight", "Version mismatch across Antigravity.exe, app.asar, and package.")
    for relative in ("sidecar/gate.mjs", "sidecar/verify-host.ps1", "runtime/restart2351/router/lease/gate.mjs"):
        if (pkg / relative).read_text(encoding="utf-8-sig").count("'" + host + "'") != 1:
            stop("preflight", f"Host version check in {relative} does not match {host}.")
    items = core.checked_contents()
    if core.build_id(items) != rel["build"]:
        stop("preflight", "Package files do not match release build ID.")
    check_login(pkg)
    if Path(owned["root"]) != APP / "resources/app.asar" or Path(owned["plugin"]) != PLUGIN_DIR:
        stop("preflight", "Install paths do not match receipt.")
    installed = sha(image) == owned["candidate"]
    if installed:
        if owned["host"] != host or owned["build"] != rel["build"] or items != owned["component_hashes"]:
            stop("preflight", "Installed receipt does not match candidate package.")
        import manage  # type: ignore[import-not-found]
        for kind, path in manage.Deployment(APP, STATE, GEMINI).targets(owned["build"]).items():
            if not path.is_dir() or core.manifest_files(path) != items[kind]:
                stop("preflight", f"Deployed '{kind}' directory has missing or modified files.")
        base = (STATE / ("original-" + owned["original"] + ".asar")).read_bytes()
        if sha(base) != owned["original"]:
            stop("preflight", "Saved original app.asar does not match receipt hash.")
    else:
        if host == owned["host"]:
            stop("preflight", "Same version but app.asar does not match receipt. Source is unknown.")
        import manage  # type: ignore[import-not-found]
        manage.Deployment(APP, STATE, GEMINI).verify_host_replaced(owned)
        base = image
    if b"acquireNativeModelRoute" in core.read_member(base):
        stop("preflight", "Baseline app.asar is already patched. Refusing to patch twice.")
    candidate = core.patched_archive(base, items)
    entry = core.read_member(candidate)
    if core.archive_version(candidate) != host:
        stop("preflight", "Generated app.asar version mismatch.")
    if ("app.getVersion() !== " + json.dumps(host)).encode() not in entry:
        stop("preflight", "Desktop entry version check does not match host version.")
    if b"electron_1.net.request" not in entry or b"electron_1.net.fetch" not in entry:
        stop("preflight", "Expected Electron net request/fetch hooks were not found.")
    with tempfile.TemporaryDirectory(prefix="agy-check-") as temp:
        folder = Path(temp)
        try:
            digest = ui.ensure_overlay(APP / "resources/bin/language_server.exe", folder)
        except ValueError as exc:
            stop("renderer", f"UI assets for {host} do not match the selected adapter: {exc}")
        bundle = folder / (digest + ".zip")
        if sha(bundle.read_bytes()) != digest:
            stop("preflight", "Generated renderer overlay ZIP digest mismatch.")
        with zipfile.ZipFile(bundle) as archive:
            if archive.testzip() is not None:
                stop("preflight", "Generated renderer overlay ZIP is corrupted.")
            main = archive.read("main.js")
            if not all(marker in main for marker in (b"agResumeGuard(", b"agMessages.en", b"agResumeSlug(")):
                stop("preflight", "Renderer overlay is missing required guards or i18n bootstrap.")
        for name, data in (("main.js", main), ("languageServer.js", entry)):
            (folder / name).write_bytes(data)
            subprocess.run(["node", "--check", str(folder / name)], check=True, stderr=subprocess.PIPE)
        for relative in ("catalog/transport.mjs", "catalog/serve.mjs", "restart2351/desktop.mjs", "restart2351/vendor.mjs"):
            subprocess.run(["node", "--check", str(pkg / "runtime" / relative)], check=True)
    if installed:
        if candidate != image:
            stop("preflight", "Installed app.asar differs from freshly generated candidate.")
        archive_path = STATE / "overlays" / (digest + ".zip")
        if not archive_path.is_file() or sha(archive_path.read_bytes()) != digest:
            stop("preflight", "Active renderer overlay ZIP is missing or corrupted.")
        active = read(STATE / "overlays/active.json")
        if active["host"] != host or active["sha256"] != digest or digest != owned["web_bundle_sha256"]:
            stop("preflight", "Active renderer overlay does not match receipt.")
    if (APP / "resources" / "app.asar").read_bytes() != image:
        stop("preflight", "Antigravity app.asar changed during preflight.")
    result = {
        "state": "INSTALLED" if installed else "PREVIEW_ONLY",
        "host": host,
        "build": rel["build"],
        "base": sha(base),
        "candidate": sha(candidate),
        "overlay": digest,
    }
    say("preflight", "Passed.", **result)
    return result


def same_values(result: dict, expected: dict, stage: str) -> None:
    for key in ("host", "build", "base", "candidate", "overlay"):
        if result[key] != expected[key]:
            stop(stage, f"Checksum '{key}' changed since preflight.")


# ---------------------------------------------------------------- processes that block the installer


def under(path: str, folder: Path) -> bool:
    try:
        norm_path = os.path.normcase(os.path.abspath(path))
        norm_folder = os.path.normcase(os.path.abspath(folder))
    except (TypeError, ValueError):
        return False
    return norm_path == norm_folder or norm_path.startswith(norm_folder + os.sep)


def occupants() -> list[dict]:
    require_psutil()
    rows: list[dict] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            cwd = proc.cwd()
            if not any(under(cwd, folder) for folder in TARGET_DIRS):
                continue
            rows.append({
                "pid": proc.pid,
                "name": proc.info["name"] or "?",
                "exe": proc.exe(),
                "cmd": " ".join(proc.cmdline()),
                "proc": proc,
                "folder": "plugin" if under(cwd, PLUGIN_DIR) else "sidecar",
            })
        except (psutil.Error, OSError):
            continue
    return rows


def straggler_plan():
    """Return verified orphaned SDK sidecars and their cmd.exe wrappers only."""
    rows = occupants()
    app_exe = os.path.normcase(str(APP / "Antigravity.exe"))
    cmd_exe = os.path.normcase(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe"))
    roots = [
        row for row in rows
        if os.path.normcase(row["exe"]) == app_exe
        and "--import=" in row["cmd"]
        and "sidecar_sdk" in row["cmd"]
        and "--type=" not in row["cmd"]
    ]
    wrappers = [row for row in rows if os.path.normcase(row["exe"]) == cmd_exe and "sidecar_sdk" in row["cmd"]]
    known = {row["pid"] for row in roots} | {row["pid"] for row in wrappers}
    order = []
    for row in roots:
        try:
            children = row["proc"].children(recursive=True)
        except psutil.Error:
            children = []
        if any(proc.pid not in known for proc in children):
            return None, row
        order.append(row["proc"])
    for row in rows:
        if row["pid"] not in known:
            return None, row
    order.extend(row["proc"] for row in wrappers)
    return order, None


def handle_holders() -> list[dict]:
    """Read-only Windows handle scan for processes locking plugin or sidecar directories."""
    require_psutil()
    ntdll = ctypes.WinDLL("ntdll")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT), ("Buffer", wintypes.LPWSTR)]

    class HANDLE_ENTRY(ctypes.Structure):
        _fields_ = [
            ("Object", ctypes.c_void_p),
            ("UniqueProcessId", ctypes.c_size_t),
            ("HandleValue", ctypes.c_size_t),
            ("GrantedAccess", wintypes.ULONG),
            ("CreatorBackTraceIndex", wintypes.USHORT),
            ("ObjectTypeIndex", wintypes.USHORT),
            ("HandleAttributes", wintypes.ULONG),
            ("Reserved", wintypes.ULONG),
        ]

    ntdll.NtQuerySystemInformation.argtypes = [wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
    ntdll.NtQuerySystemInformation.restype = wintypes.ULONG
    ntdll.NtQueryObject.argtypes = [wintypes.HANDLE, wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
    ntdll.NtQueryObject.restype = wintypes.ULONG
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.DuplicateHandle.argtypes = [
        wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
        ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
    ]
    kernel.DuplicateHandle.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.GetFileType.argtypes = [wintypes.HANDLE]
    kernel.GetFileType.restype = wintypes.DWORD
    kernel.QueryDosDeviceW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    kernel.QueryDosDeviceW.restype = wintypes.DWORD

    def device_prefix(path: str) -> str:
        buf = ctypes.create_unicode_buffer(1024)
        if not kernel.QueryDosDeviceW(path[0] + ":", buf, 1024):
            return ""
        return buf.value.lower() + path[2:].lower()

    prefixes = []
    for folder in TARGET_DIRS:
        prefix = device_prefix(str(folder))
        if prefix:
            prefixes.append((prefix, str(folder)))
    size = 1 << 22
    while True:
        buf = ctypes.create_string_buffer(size)
        needed = wintypes.ULONG(0)
        status = ntdll.NtQuerySystemInformation(64, buf, size, ctypes.byref(needed)) & 0xFFFFFFFF
        if status == 0xC0000004:
            size *= 2
            continue
        if status != 0:
            stop("handles", f"Unable to query system handle table ({hex(status)}).")
        break
    count = ctypes.c_size_t.from_buffer(buf, 0).value
    entry_size = ctypes.sizeof(HANDLE_ENTRY)
    mine = kernel.GetCurrentProcess()
    found: dict[int, set[str]] = {}
    opened: dict[int, int] = {}
    for index in range(count):
        entry = HANDLE_ENTRY.from_buffer(buf, 16 + index * entry_size)
        pid = entry.UniqueProcessId
        if pid == os.getpid():
            continue
        if pid not in opened:
            opened[pid] = kernel.OpenProcess(0x40, False, pid)
        if not opened[pid]:
            continue
        dup = wintypes.HANDLE()
        if not kernel.DuplicateHandle(opened[pid], wintypes.HANDLE(entry.HandleValue), mine, ctypes.byref(dup), 0, False, 0x2):
            continue
        try:
            if kernel.GetFileType(dup) != 0x1:
                continue
            obj = ctypes.create_string_buffer(4096)
            returned = wintypes.ULONG(0)
            if ntdll.NtQueryObject(dup, 1, obj, 4096, ctypes.byref(returned)) & 0xFFFFFFFF != 0:
                continue
            name = UNICODE_STRING.from_buffer(obj).Buffer
            if not name:
                continue
            low = name.lower()
            for prefix, folder in prefixes:
                if low == prefix or low.startswith(prefix + "\\"):
                    shown = folder + ("" if low == prefix else low[len(prefix):].replace("\\", os.sep))
                    found.setdefault(pid, set()).add(shown)
        finally:
            kernel.CloseHandle(dup)
    for handle in opened.values():
        if handle:
            kernel.CloseHandle(handle)
    rows: list[dict] = []
    for pid, paths in found.items():
        try:
            proc = psutil.Process(pid)
            name, exe = proc.name(), proc.exe()
        except psutil.Error:
            name, exe = "?", ""
        rows.append({"pid": pid, "name": name, "exe": exe, "paths": sorted(paths)})
    return rows


def extension_processes():
    """Detect VS Code Antigravity extension backend (agy.exe)."""
    require_psutil()
    target = os.path.normcase(str(Path.home() / ".gemini" / "bin" / "agy.exe"))
    rows = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if os.path.normcase(proc.exe()) == target:
                rows.append(proc)
        except psutil.Error:
            continue
    return rows


def require_free_directories(stage: str) -> None:
    say(stage, "Checking for handles locking plugin and sidecar directories (may take up to a minute).")
    try:
        probe = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "import runpy,json,sys;print(json.dumps(runpy.run_path(sys.argv[1])['handle_holders']()))",
                str(Path(__file__).resolve()),
            ],
            capture_output=True,
            timeout=120,
            check=True,
        )
        holders = json.loads(probe.stdout)
    except (subprocess.SubprocessError, ValueError):
        stop(stage, "Directory occupancy check failed or timed out before any write.")
    if holders:
        names = ", ".join(f"{row['name']} (pid {row['pid']})" for row in holders)
        stop(stage, f"Directories are locked by: {names}. Close them (including VS Code if using the Antigravity extension) and retry.")
    if extension_processes():
        stop(stage, "VS Code Antigravity extension backend (agy.exe) is running and will re-lock plugin files. Close VS Code completely first.")
    say(stage, "No locking handles found.")


def graceful_close(pkg: Path) -> None:
    _, launcher, _ = use_package(pkg)
    roots = [item["pid"] for item in launcher.list_target_processes(APP) if item.get("kind") == "root"]
    say("close", "Requesting graceful Antigravity exit.", main_pids=roots)
    if roots:
        launcher.request_graceful_close(roots)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and launcher.list_target_processes(APP):
        time.sleep(0.5)
    if launcher.list_target_processes(APP):
        stop("close", "Antigravity or its language server did not exit cleanly. Close it manually; this script never force-kills.")
    say("close", "Antigravity exited cleanly.")


def clear_stragglers(pkg: Path) -> None:
    require_psutil()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and occupants():
        time.sleep(1)
    rows = occupants()
    if not rows:
        say("stragglers", "No leftover background processes.")
        return
    order, unexpected = straggler_plan()
    until = time.monotonic() + 35
    while unexpected and time.monotonic() < until:
        time.sleep(0.25)
        order, unexpected = straggler_plan()
    if unexpected:
        stop(
            "stragglers",
            f"Unrecognized process {unexpected['name']} (pid {unexpected['pid']}) holds {unexpected['folder']}. "
            "Close it manually; this script will not terminate it.",
        )
    if use_package(pkg)[1].list_target_processes(APP):
        stop("stragglers", "Antigravity restarted during cleanup. Stopping.")
    for proc in order:
        try:
            if not proc.is_running():
                continue
            if not any(under(proc.cwd(), path) for path in TARGET_DIRS):
                stop("stragglers", "Process working directory changed. Stopping cleanup.")
            say("stragglers", f"Terminating verified orphaned sidecar process {proc.pid}.")
            proc.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(order, timeout=10)
    if alive:
        stop("stragglers", "Some orphaned components did not exit. No forced kill attempted.")
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and occupants():
        time.sleep(1)
    if occupants():
        stop("stragglers", "Directories are still occupied after cleanup.")
    time.sleep(3)
    if use_package(pkg)[1].list_target_processes(APP) or occupants():
        stop("stragglers", "Antigravity restarted automatically during cleanup.")
    say("stragglers", "Directories are clear.")


# ---------------------------------------------------------------- backup, installer, start, verify


def backup(trial: Path, base: str) -> Path:
    owned = read(STATE / "owned.json")
    folder = trial / ("backup-before-install-" + uuid.uuid4().hex[:10])
    if folder.exists():
        stop("backup", f"Backup directory already exists: {folder.name}")
    folder.mkdir(parents=True)
    items = (
        ("app.asar", APP / "resources/app.asar", False),
        ("owned.json", STATE / "owned.json", False),
        ("active.json", STATE / "overlays/active.json", False),
        ("runtime", STATE / "runtime" / owned["build"], True),
        ("previous-overlay.zip", STATE / "overlays" / (owned["web_bundle_sha256"] + ".zip"), False),
        ("previous-original.asar", STATE / ("original-" + owned["original"] + ".asar"), False),
        ("plugin", PLUGIN_DIR, True),
        ("sidecar", SIDECAR_DIR, True),
        ("config.json", GEMINI / "config.json", False),
    )
    report = []
    for name, source, is_dir in items:
        entry = {"name": name, "existed": source.exists(), "files": 0, "sha256": None}
        if source.exists():
            assert_no_reparse_points(source, "backup")
            if is_dir:
                shutil.copytree(source, folder / name, symlinks=False)
                before = package_fingerprint(source)
                if before != package_fingerprint(folder / name):
                    stop("backup", f"Directory backup verification failed for {name}.")
                entry["sha256"] = before
                entry["files"] = sum(1 for item in (folder / name).rglob("*") if item.is_file())
            else:
                shutil.copy2(source, folder / name)
                entry["files"] = 1
                entry["sha256"] = sha((folder / name).read_bytes())
                if entry["sha256"] != sha(source.read_bytes()):
                    stop("backup", f"File backup verification failed for {name}.")
        report.append(entry)
    (folder / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    missing = [item["name"] for item in report if not item["existed"]]
    if missing:
        say("backup", "Recorded absent optional items.", items=",".join(missing))
    if sha((folder / "app.asar").read_bytes()) != base:
        stop("backup", "Backed-up app.asar does not match preflight base hash.")
    say("backup", "Snapshot verified.", dir=folder.name)
    return folder


def run_installer(pkg: Path, action: str) -> tuple[int, str | None, str]:
    image_root = Path(read(STATE / "owned.json")["root"]).parent.parent
    if image_root.resolve() != APP.resolve():
        stop("install", "Receipt root does not match preflight Antigravity directory.")
    driver = (
        "import sys,json,manage; from pathlib import Path; "
        "dep=manage.Deployment(*(Path(x) for x in sys.argv[1:4])); "
        "print(json.dumps(dep.action(sys.argv[4])))"
    )
    proc = subprocess.run(
        [sys.executable, "-B", "-c", driver, str(image_root), str(STATE), str(GEMINI), action],
        cwd=str(pkg),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(os.environ, PYTHONUTF8="1"),
    )
    state = None
    if proc.returncode == 0:
        try:
            state = json.loads(proc.stdout.strip().splitlines()[-1]).get("state")
        except (ValueError, IndexError):
            state = None
    raw_tail = (proc.stderr or "").strip().splitlines()[-1:] or ["no error output"]
    return proc.returncode, state, redact_text(raw_tail[0], 240)


def clean_environment(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Strip Electron/Node injection vars while preserving system proxy settings."""
    source = os.environ if base_env is None else base_env
    blocked = {"ELECTRON_RUN_AS_NODE", "NODE_OPTIONS"}
    return {key: value for key, value in source.items() if key.upper() not in blocked}


def start_desktop() -> None:
    env = clean_environment()
    if LAUNCHER is not None and LAUNCHER.is_file() and not is_reparse_or_symlink(LAUNCHER):
        say("launch", "Starting Antigravity using configured launcher script.")
        subprocess.run(["node", str(LAUNCHER)], env=env, timeout=90, check=True)
        return
    say("launch", "Starting Antigravity Desktop.")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        [str(APP / "Antigravity.exe")],
        cwd=str(APP),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )


def status_script() -> Path | None:
    script = Path(__file__).with_name("antigravity-gpt.cjs")
    return script if script.is_file() else None


def panel_connected() -> bool:
    try:
        return read(STATE / "run/plan-panel.json").get("connected") is True
    except (ValueError, OSError):
        return False


def runtime_valid(data: dict) -> bool:
    require_psutil()
    try:
        proc = psutil.Process(int(data.get("languageServicePid") or -1))
        expected_ls = os.path.normcase(os.path.abspath(APP / "resources/bin/language_server.exe"))
        actual_ls = os.path.normcase(os.path.abspath(proc.exe()))
        checked_at = datetime.datetime.fromisoformat(data["catalogCheckedAt"].replace("Z", "+00:00")).timestamp()
        return bool(
            data.get("languageServiceAlive")
            and data.get("leaseValid")
            and data.get("catalogContainsGPT")
            and panel_connected()
            and actual_ls == expected_ls
            and checked_at >= proc.create_time() - 2
        )
    except (psutil.Error, ValueError, TypeError, OSError, KeyError, AttributeError):
        return False


def fetch_status_data() -> dict | None:
    script = status_script()
    if script is None:
        return None
    proc = subprocess.run(
        ["node", str(script), "status"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    try:
        parsed = json.loads(proc.stdout)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def show_status() -> bool:
    script = status_script()
    if script is None:
        say("status", "Lease status script antigravity-gpt.cjs not found; skipping live check.")
        return False
    data = fetch_status_data()
    if data is None:
        say("status", "Lease status script returned unreadable output.")
        return False
    ready = runtime_valid(data)
    say(
        "status",
        "",
        panelConnected=panel_connected(),
        ready=ready,
        **{key: data.get(key) for key in ("leaseValid", "languageServiceAlive", "catalogContainsGPT", "catalogCheckedAt", "mode")},
    )
    return ready


def wait_ready(started: datetime.datetime, seconds: int = 420) -> bool:
    script = status_script()
    if script is None:
        say("verify", "Lease status script not found; cannot confirm live connection automatically.")
        return False
    say("verify", "Waiting for lease and GPT catalog recovery (typically 1-6 minutes).")
    last: dict = {}
    deadline = time.monotonic() + seconds
    next_note = time.monotonic() + 30
    while time.monotonic() < deadline:
        last = fetch_status_data() or {}
        checked = last.get("catalogCheckedAt") or ""
        fresh = False
        if checked.endswith("Z"):
            try:
                fresh = datetime.datetime.fromisoformat(checked.replace("Z", "+00:00")) >= started
            except ValueError:
                fresh = False
        if fresh and runtime_valid(last):
            say(
                "verify",
                "Connection layer passed: lease valid, language server alive, catalog contains GPT.",
                leaseAgeSeconds=last.get("leaseAgeSeconds"),
                catalogCheckedAt=last.get("catalogCheckedAt"),
            )
            return True
        if time.monotonic() >= next_note:
            next_note = time.monotonic() + 30
            say(
                "verify",
                "Still waiting...",
                leaseValid=last.get("leaseValid"),
                languageServiceAlive=last.get("languageServiceAlive"),
                catalogFreshGPT=bool(last.get("catalogContainsGPT") and fresh),
            )
        time.sleep(5)
    say(
        "verify",
        "Timed out before connection recovery was confirmed. Patch files are installed; run --status before retrying.",
        leaseValid=last.get("leaseValid"),
        languageServiceAlive=last.get("languageServiceAlive"),
        catalogContainsGPT=last.get("catalogContainsGPT"),
    )
    return False


def host_state() -> dict:
    owned = STATE / "owned.json"
    asar = sha((APP / "resources" / "app.asar").read_bytes())
    receipt = read(owned) if owned.exists() else None
    return {
        "asar": asar,
        "receipt_host": (receipt or {}).get("host"),
        "pending": (STATE / "pending-transition.json").exists(),
    }


def verify_google_signature() -> None:
    signature_check = r"""$ErrorActionPreference='Stop'
$env:PSModulePath = Join-Path $PSHOME Modules
Import-Module Microsoft.PowerShell.Security -ErrorAction Stop
foreach($file in @($env:AGY_EXE,$env:AGY_LS)) {
  $sig=Get-AuthenticodeSignature -LiteralPath $file
  if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch '^CN=Google LLC,') { exit 1 }
}"""
    if subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", signature_check],
        env=dict(
            os.environ,
            AGY_EXE=str(APP / "Antigravity.exe"),
            AGY_LS=str(APP / "resources/bin/language_server.exe"),
        ),
        timeout=50,
    ).returncode:
        stop("signature", "Authenticode Google LLC signature check failed for Antigravity.exe or language_server.exe.")


# ---------------------------------------------------------------- flows


def run_list_adapters(as_json: bool = False) -> int:
    """List exact registered renderer adapters and historical baselines (lock-free)."""
    report = adapters.adapter_registry_report()
    payload = {
        "tool": "antigravity-gpt-kit",
        "version": VERSION,
        "mode": "list-adapters",
        **report,
    }
    if as_json:
        emit_json(payload)
    else:
        print(f"antigravity-gpt-kit {VERSION} adapter registry")
        print("Target renderer adapters:")
        for row in report["adapters"]:
            mark = "OK" if row["verified"] else "FAIL"
            print(f"[{mark}] {row['host']} -> adapters/{row['filename']} (main.js sha256={row['mainJsSha256'][:16]}...)")
        print("Historical baselines (upgrade source only):")
        for row in report["historicalBaselines"]:
            print(f"[BASE] {row['host']} (installerId={row['installerId'][:16]}...)")
    return 0 if report["ok"] else 2


def run_fingerprint(as_json: bool = False) -> int:
    """Read-only fingerprint of local Antigravity.exe version and embedded main.js SHA-256."""
    if _INIT_PATH_ERRORS:
        msg = "; ".join(_INIT_PATH_ERRORS)
        if as_json:
            emit_json({"tool": "antigravity-gpt-kit", "version": VERSION, "mode": "fingerprint", "ok": False, "error": redact_text(msg)})
        else:
            print(f"antigravity-gpt-kit {VERSION} fingerprint: FAIL ({redact_text(msg)})")
        return 2

    exe_path = APP / "Antigravity.exe"
    ls_path = APP / "resources/bin/language_server.exe"
    if not ls_path.is_file() or is_reparse_or_symlink(ls_path):
        msg = "resources/bin/language_server.exe not found or invalid."
        if as_json:
            emit_json({"tool": "antigravity-gpt-kit", "version": VERSION, "mode": "fingerprint", "ok": False, "error": msg})
        else:
            print(f"antigravity-gpt-kit {VERSION} fingerprint: FAIL ({msg})")
        return 2

    host_version = read_pe_file_version(exe_path) if exe_path.is_file() else None
    try:
        main_sha = adapters.extract_main_js_sha256(ls_path)
    except (OSError, ValueError) as exc:
        msg = redact_text(str(exc), 200)
        if as_json:
            emit_json({"tool": "antigravity-gpt-kit", "version": VERSION, "mode": "fingerprint", "ok": False, "hostVersion": host_version, "error": msg})
        else:
            print(f"antigravity-gpt-kit {VERSION} fingerprint: FAIL ({msg})")
        return 2

    spec_by_host = adapters.get_adapter(host_version) if host_version else None
    spec_by_sha = adapters.find_adapter_by_main_sha256(main_sha)
    if spec_by_host and spec_by_host.main_js_sha256 == main_sha:
        status = "matched"
        matched_adapter = spec_by_host.filename
    elif spec_by_sha:
        status = "hash-matches-other-host"
        matched_adapter = spec_by_sha.filename
    else:
        status = "unreviewed"
        matched_adapter = None

    payload = {
        "tool": "antigravity-gpt-kit",
        "version": VERSION,
        "mode": "fingerprint",
        "ok": True,
        "hostVersion": host_version,
        "mainJsSha256": main_sha,
        "adapterStatus": status,
        "matchedAdapter": matched_adapter,
        "supportedTargets": [spec.host for spec in adapters.list_adapters()],
    }
    if as_json:
        emit_json(payload)
    else:
        print(f"antigravity-gpt-kit {VERSION} fingerprint (read-only)")
        print(f"hostVersion: {host_version or 'unknown'}")
        print(f"mainJsSha256: {main_sha}")
        print(f"adapterStatus: {status}" + (f" ({matched_adapter})" if matched_adapter else ""))
        if status == "unreviewed":
            print("Issue snippet (safe to paste, no personal data):")
            print(f"  Host version: {host_version or 'unknown'}")
            print(f"  Embedded main.js SHA-256: {main_sha}")
    return 0


def run_doctor(as_json: bool = False) -> int:
    """Read-only prerequisite check without reading logs or importing third-party package code."""
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": redact_text(detail)})

    add("env_overrides", not _INIT_PATH_ERRORS, "ok" if not _INIT_PATH_ERRORS else "; ".join(_INIT_PATH_ERRORS))
    add("python_64bit", sys.maxsize >= 2**32, f"Python {sys.version.split()[0]}")
    add("psutil", psutil is not None, "installed" if psutil is not None else "missing (pip install psutil)")
    add("node", bool(shutil.which("node")), "found" if shutil.which("node") else "missing from PATH")

    adapter_names = [f"{spec.host}:{spec.filename}" for spec in adapters.list_adapters()]
    adapters_ok = all(adapters.verify_adapter_file(spec) for spec in adapters.list_adapters())
    add("adapters", adapters_ok, ", ".join(adapter_names) if adapters_ok else "adapter hash mismatch")

    exe_ok = (APP / "Antigravity.exe").is_file() and (APP / "resources/app.asar").is_file()
    add("antigravity_app", exe_ok, "found" if exe_ok else "Antigravity.exe or app.asar not found")

    owned_path = STATE / "owned.json"
    receipt: dict | None = None
    owned_ok = False
    owned_detail = "missing owned.json (initial upstream install required)"
    if owned_path.is_file():
        try:
            receipt = read(owned_path)
            owned_ok = isinstance(receipt, dict) and isinstance(receipt.get("host"), str) and isinstance(receipt.get("build"), str)
            owned_detail = f"host={receipt.get('host')} build={receipt.get('build')}" if owned_ok else "invalid receipt fields"
        except (ValueError, OSError, TypeError):
            receipt = None
            owned_detail = "unreadable owned.json"
    add("install_receipt", owned_ok, owned_detail)

    pending_clear = not (STATE / "pending-transition.json").exists()
    add("no_pending_transition", pending_clear, "clear" if pending_clear else "pending-transition.json exists")

    baseline_ok = False
    baseline_detail = "skipped (receipt missing)"
    if isinstance(receipt, dict) and owned_ok:
        try:
            found = find_baseline_candidates(receipt)
            baseline_ok = len(found) == 1
            baseline_detail = f"found={len(found)}"
        except (OSError, ValueError, Stop) as exc:
            baseline_ok = False
            baseline_detail = f"lookup failed: {redact_text(str(exc), 120)}"
    add("baseline_package", baseline_ok, baseline_detail)

    all_ok = all(item["ok"] for item in checks)
    if as_json:
        emit_json({
            "tool": "antigravity-gpt-kit",
            "version": VERSION,
            "mode": "doctor",
            "ok": all_ok,
            "checks": checks,
        })
    else:
        print(f"antigravity-gpt-kit {VERSION} doctor")
        for item in checks:
            mark = "OK" if item["ok"] else "FAIL"
            print(f"[{mark}] {item['name']}: {item['detail']}")
    return 0 if all_ok else 2


def install_flow(pkg: Path, expected: dict) -> None:
    trial = pkg.parent
    if extension_processes():
        stop("handles", "VS Code Antigravity extension (agy.exe) is running. Save work and close VS Code first.")
    graceful_close(pkg)
    clear_stragglers(pkg)
    require_free_directories("handles")
    same_values(preflight(pkg), expected, "pre-install-verify")
    snapshot = backup(trial, expected["base"])
    require_free_directories("handles-recheck")
    same_values(preflight(pkg), expected, "final-verify")
    say("install", "Applying upgrade transaction (single attempt).")
    before = read(STATE / "owned.json")
    if before != read(snapshot / "owned.json"):
        stop("install", "Receipt changed after backup.")
    code, state, tail = run_installer(pkg, "upgrade")
    if code != 0 or state != "migrated_host":
        current = host_state()
        say("install", f"Upgrade did not complete (rc={code}, state={state or 'none'}): {tail}")
        if (
            current["asar"] == expected["base"]
            and not current["pending"]
            and (STATE / "owned.json").exists()
            and read(STATE / "owned.json") == before
            and all(p.exists() for p in TARGET_DIRS)
        ):
            start_desktop()
            stop("install", "No host files were modified; restarted original Antigravity. Preserve backup and logs.")
        stop("install", "Host may be in an intermediate state; did not auto-restart. Do not retry repeatedly.")
    final = preflight(pkg)
    same_values(final, expected, "post-install-verify")
    if final["state"] != "INSTALLED":
        stop("install", "Post-install preflight did not report INSTALLED.")
    say("install", f"Patch installed for Antigravity {final['host']} (build {final['build']}).")
    started = datetime.datetime.now(datetime.timezone.utc)
    start_desktop()
    if not wait_ready(started):
        say("verify", "Files installed, connection not confirmed yet. Run --status; do not reinstall.")
        sys.exit(4)
    print()
    say(
        "done",
        "Verify two items manually: 1) UI, input box, and model menu show both GPT and Gemini; "
        "2) In a new chat, confirm both models respond. No test messages were sent by this tool.",
    )


def restore_flow(baseline: Path) -> None:
    result = preflight(baseline)
    if result["state"] != "INSTALLED":
        stop("restore", "Current installation does not match receipt. Refusing restore.")
    original = read(STATE / "owned.json")["original"]
    say("restore", f"This removes GPT integration and restores stock Antigravity {result['host']}. Login and preferences remain.")
    if not confirm("Restore stock Antigravity? This will gracefully exit Antigravity"):
        say("restore", "Cancelled.")
        return
    graceful_close(baseline)
    clear_stragglers(baseline)
    require_free_directories("handles")
    same_values(preflight(baseline), result, "pre-restore-verify")
    backup(baseline.parent, result["candidate"])
    code, state, tail = run_installer(baseline, "uninstall")
    current = host_state()
    if code != 0 or state != "uninstalled" or current["asar"] != original or current["pending"] or current["receipt_host"]:
        stop("restore", f"Restore did not complete as expected (rc={code}, state={state or 'none'}): {tail}")
    say("restore", "Restored stock Antigravity for this version.")
    start_desktop()


@contextlib.contextmanager
def single_instance():
    lock_dir = PACKAGES
    if not lock_dir.is_dir():
        stop("startup", "Packages root directory not found. Run --doctor to inspect prerequisites.")
    lock = lock_dir / ".helper.lock"
    if os.name == "nt":
        import msvcrt

        with lock.open("a+b") as handle:
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                stop("startup", "Another instance of the patch helper is already running.")
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        yield


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agy-patch.py",
        description="Transactional upgrade-recovery helper for Antigravity Desktop GPT subscriptions.",
    )
    parser.add_argument("--version", action="version", version=f"antigravity-gpt-kit {VERSION}")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON output (supported with --doctor, --status, --list-adapters, --fingerprint)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--doctor", action="store_true", help="Read-only prerequisite check (no logs read, no package code run)")
    mode.add_argument("--status", action="store_true", help="Read-only status check (0=ready, 4=unconfirmed, 5=host updated)")
    mode.add_argument("--list-adapters", action="store_true", help="List reviewed exact renderer adapters and historical baselines")
    mode.add_argument("--fingerprint", action="store_true", help="Read-only host version and embedded main.js SHA-256 fingerprint")
    mode.add_argument("--preview", action="store_true", help="Build isolated candidate and run preflight without changing installation")
    mode.add_argument("--install", action="store_true", help="Apply a single upgrade transaction without prompting after preflight")
    mode.add_argument("--restore", action="store_true", help="Uninstall patch and restore stock Antigravity for the current version")
    return parser


def _status_payload(
    exit_code: int,
    state: str,
    message: str,
    **extra: object,
) -> dict:
    payload: dict[str, object] = {
        "tool": "antigravity-gpt-kit",
        "version": VERSION,
        "mode": "status",
        "exitCode": exit_code,
        "state": state,
        "message": redact_text(message, 240),
    }
    payload.update(extra)
    return payload


def run_with_args(args: argparse.Namespace) -> int:
    global ASSUME_YES
    if _INIT_PATH_ERRORS:
        stop("env", "; ".join(_INIT_PATH_ERRORS))
    require_psutil()
    if not shutil.which("node"):
        stop("deps", "Node.js was not found in PATH.")
    ASSUME_YES = bool(args.install)
    if not JSON_MODE:
        print("=" * 64)
        print(f"  Antigravity GPT Upgrade Recovery Helper v{VERSION}")
        print("=" * 64)
    if sys.maxsize < 2**32:
        stop("env", "64-bit Python is required.")
    if not (APP / "Antigravity.exe").is_file() or not (APP / "resources" / "app.asar").is_file():
        stop("diagnosis", "Antigravity Desktop installation not found.")
    if not (STATE / "owned.json").is_file():
        stop("diagnosis", "Missing owned.json receipt. This helper recovers updates only; perform initial upstream setup first.")
    if (STATE / "pending-transition.json").exists():
        stop("diagnosis", "An unfinished installation transition exists. Resolve it manually first.")

    receipt = read(STATE / "owned.json")
    baseline = find_baseline(receipt)
    core, _, _ = use_package(baseline)
    host = core.file_version(APP / "Antigravity.exe")
    image = (APP / "resources" / "app.asar").read_bytes()
    asar_version = core.archive_version(image)
    asar_sha = sha(image)
    diag_fields = {
        "hostVersion": host,
        "asarVersion": asar_version,
        "receiptHost": receipt["host"],
        "receiptBuild": receipt["build"],
        "baselineDir": baseline.parent.name,
    }
    say("diagnosis", "", **diag_fields)

    if args.restore:
        ASSUME_YES = False
        restore_flow(baseline)
        return 0

    if host == asar_version == receipt["host"] and asar_sha == receipt["candidate"]:
        result = preflight(baseline)
        if result["state"] != "INSTALLED":
            stop("diagnosis", "Version matches, but installed files differ from receipt.")
        say("diagnosis", "Installed patch matches current Antigravity version; no reinstall needed.")
        if args.status and JSON_MODE:
            data = fetch_status_data() or {}
            ready = runtime_valid(data) if data else False
            rc = 0 if ready else 4
            emit_json(_status_payload(
                rc,
                "READY" if ready else "INSTALLED_UNCONFIRMED",
                "Files verified and connection healthy." if ready else "Files verified, live connection not confirmed.",
                **diag_fields,
                panelConnected=panel_connected(),
                ready=ready,
                leaseValid=data.get("leaseValid"),
                languageServiceAlive=data.get("languageServiceAlive"),
                catalogContainsGPT=data.get("catalogContainsGPT"),
                catalogCheckedAt=data.get("catalogCheckedAt"),
                task=data.get("task"),
                companionMode=data.get("mode"),
            ))
            return rc
        if not show_status():
            say("status", "Files verified, live connection not confirmed. Check running app, login, and subscription panel.")
            if args.status or args.install or args.preview:
                return 4
        return 0

    if host != asar_version:
        stop("diagnosis", "Antigravity.exe and app.asar versions differ (an update may be in progress). Retry later.")
    if host == receipt["host"]:
        stop("diagnosis", "Version unchanged but app.asar does not match receipt. Origin is unknown; refusing to modify.")

    say("diagnosis", f"Antigravity updated from {receipt['host']} to {host}.")
    if args.status:
        msg = "Host version changed. Run --preview to check adapter compatibility."
        say("status", msg)
        if JSON_MODE:
            emit_json(_status_payload(5, "HOST_UPDATED", msg, **diag_fields))
        return 5

    if not all(SEMVER_PATTERN.fullmatch(v) for v in (host, receipt["host"])) or tuple(map(int, host.split("."))) <= tuple(map(int, receipt["host"].split("."))):
        stop("diagnosis", "Downgrade or unknown version format detected. Refusing automatic upgrade.")

    if adapters.get_adapter(host) is None:
        supported = ", ".join(item.host for item in adapters.list_adapters())
        stop("adapter", f"No reviewed renderer adapter for Antigravity {host}. Supported targets: {supported}. Run --fingerprint to collect details.")

    verify_google_signature()

    if args.preview:
        with tempfile.TemporaryDirectory(prefix="agy-preview-") as tmp:
            trial = make_candidate(baseline, receipt["host"], host, Path(tmp))
            preflight(trial)
        say("preview", "PREVIEW_ONLY passed. Temporary candidate removed; installation untouched.")
        return 0

    pkg = make_candidate(baseline, receipt["host"], host)
    try:
        expected = preflight(pkg)
    except Stop:
        say("adapter", "New version failed preflight; Antigravity was not modified. Inspect the candidate directory manually.")
        raise

    print()
    print("Planned upgrade actions (one-shot transaction):")
    print("  1) Gracefully exit Antigravity (never force-killed)")
    print("  2) Stop verified orphaned plugin/sidecar processes only")
    print("  3) Verify zero directory locks (save work & close VS Code first)")
    print("  4) Create verified backup, then apply patch once & verify connection")
    print("  Note: This helper never sends test chat messages.")
    if not confirm(f"Install patch for Antigravity {host} now"):
        say("install", "Cancelled. Candidate preserved for review.")
        return 0
    install_flow(pkg, expected)
    return 0


def main(argv: list[str] | None = None) -> int:
    global JSON_MODE
    parser = build_parser()
    args = parser.parse_args(argv)
    JSON_MODE = bool(args.json)
    try:
        if JSON_MODE and not (args.doctor or args.status or args.list_adapters or args.fingerprint):
            emit_json({
                "tool": "antigravity-gpt-kit",
                "version": VERSION,
                "ok": False,
                "exitCode": 2,
                "error": "--json is only supported with --doctor, --status, --list-adapters, or --fingerprint.",
            })
            return 2
        if args.list_adapters:
            return run_list_adapters(as_json=JSON_MODE)
        if args.fingerprint:
            return run_fingerprint(as_json=JSON_MODE)
        if args.doctor:
            return run_doctor(as_json=JSON_MODE)
        with single_instance():
            return run_with_args(args)
    except Stop as error:
        if JSON_MODE and args.status:
            emit_json(_status_payload(2, "STOPPED", str(error)))
        return 2
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    except Exception as error:
        safe_msg = f"{type(error).__name__}: {redact_text(str(error), 200)}"
        if JSON_MODE and args.status:
            emit_json(_status_payload(3, "ERROR", safe_msg))
        else:
            say("unexpected-error", safe_msg)
            say("unexpected-error", "Stopped. Share only redacted details; do not retry repeatedly.")
        return 3
    finally:
        JSON_MODE = False


if __name__ == "__main__":
    sys.exit(main())
