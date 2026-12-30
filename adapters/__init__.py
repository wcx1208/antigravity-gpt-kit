"""Pluggable renderer adapter registry for exact Antigravity Desktop host versions.

Each adapter file is matched by exact host version and participates byte-for-byte
in the verified installer fingerprint. Never reuse minified identifiers on an
unreviewed Antigravity version.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import importlib.util
import io
from pathlib import Path
import re
import struct
from types import ModuleType
import zipfile

ADAPTER_DIR = Path(__file__).resolve().parent
VERSION_PATTERN = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")

# Reviewed installer fingerprints (normalizing core_manage.py VERSION='<HOST>').
TRUSTED_241_INSTALLER = "cf93ddd6ab6c5250aa233a9fdee42030ca397daf9c608be295ff12db8a833ab4"
RENDERER_242_INSTALLER = "7d5840c0e419b6ee662ff7efab29efdc2f52f3194ecb3debfdb8351d434ddbba"
RENDERER_243_INSTALLER = "0288223b899ecb71cac601fe4bee0d069324e48519f23751d9ad947cdb0736fd"


@dataclass(frozen=True)
class AdapterSpec:
    """Metadata for a reviewed renderer overlay adapter."""

    host: str
    filename: str
    installer_id: str
    main_js_sha256: str
    adapter_sha256: str

    @property
    def path(self) -> Path:
        return ADAPTER_DIR / self.filename


# Exact historical baseline receipts accepted as upgrade sources.
# 2.41.3 is kept as a historical baseline only; no overlay adapter is generated for it.
BASELINE_INSTALLER_IDS: dict[str, str] = {
    "2.41.3": TRUSTED_241_INSTALLER,
    "2.42.0": RENDERER_242_INSTALLER,
    "2.43.1": RENDERER_243_INSTALLER,
}

# Exact registered renderer overlay adapters for supported target host versions.
ADAPTER_SPECS: dict[str, AdapterSpec] = {
    "2.42.0": AdapterSpec(
        host="2.42.0",
        filename="renderer_242.py",
        installer_id=RENDERER_242_INSTALLER,
        main_js_sha256="99440909c1456a2bfd01f9c5afd20f7df7e9cef1efe98c496e40aa7a5e3990d2",
        adapter_sha256="4514429ee171e0bf5356aacd6bec1dbda65589c48a22953ce0b5183ce7a9a0e9",
    ),
    "2.43.1": AdapterSpec(
        host="2.43.1",
        filename="renderer_243.py",
        installer_id=RENDERER_243_INSTALLER,
        main_js_sha256="ab5ba7914f0df9f9b6ebbb4e85154c623f3ede8466c0f22f22c6d2c70644e55d",
        adapter_sha256="06ca2201456ffa28a7f5f888aaa48a734bf0b0127dc98c06514ee5dc2639de80",
    ),
}


def is_valid_version(version: object) -> bool:
    return isinstance(version, str) and bool(VERSION_PATTERN.fullmatch(version))


def list_adapters() -> tuple[AdapterSpec, ...]:
    """Return all registered renderer overlay adapters in deterministic version order."""
    return tuple(ADAPTER_SPECS[key] for key in sorted(ADAPTER_SPECS, key=lambda v: tuple(map(int, v.split(".")))))


def list_baselines() -> dict[str, str]:
    """Return historical baseline host-to-installer-fingerprint mappings."""
    return dict(BASELINE_INSTALLER_IDS)


def get_adapter(host: str) -> AdapterSpec | None:
    """Return the exact AdapterSpec for a host version, or None if unreviewed."""
    if not is_valid_version(host):
        return None
    return ADAPTER_SPECS.get(host)


def find_adapter_by_main_sha256(digest: str) -> AdapterSpec | None:
    """Return the AdapterSpec matching an embedded renderer main.js SHA-256."""
    for spec in list_adapters():
        if spec.main_js_sha256 == digest:
            return spec
    return None


def trusted_installer_id(host: str) -> str | None:
    """Return the exact trusted installer fingerprint for a baseline or target host version."""
    if not is_valid_version(host):
        return None
    if host in ADAPTER_SPECS:
        return ADAPTER_SPECS[host].installer_id
    return BASELINE_INSTALLER_IDS.get(host)


def verify_adapter_file(spec: AdapterSpec) -> bool:
    """Verify the adapter file exists and matches its reviewed SHA-256 byte-for-byte."""
    path = spec.path
    if not path.is_file() or path.is_symlink():
        return False
    return hashlib.sha256(path.read_bytes()).hexdigest() == spec.adapter_sha256


def adapter_registry_report() -> dict:
    """Return a structured summary of target adapters and historical baselines."""
    target_rows = []
    for spec in list_adapters():
        target_rows.append({
            "host": spec.host,
            "filename": spec.filename,
            "installerId": spec.installer_id,
            "mainJsSha256": spec.main_js_sha256,
            "adapterSha256": spec.adapter_sha256,
            "verified": verify_adapter_file(spec),
        })
    historical = [
        {"host": host, "installerId": installer_id}
        for host, installer_id in sorted(BASELINE_INSTALLER_IDS.items(), key=lambda item: tuple(map(int, item[0].split("."))))
        if host not in ADAPTER_SPECS
    ]
    return {
        "ok": all(row["verified"] for row in target_rows),
        "adapters": target_rows,
        "historicalBaselines": historical,
    }


def extract_main_js_sha256(language_server: Path) -> str:
    """Locate the unique embedded web bundle in language_server.exe and return main.js SHA-256."""
    data = Path(language_server).read_bytes()
    pos = len(data)
    found: list[bytes] = []
    while True:
        idx = data.rfind(b"PK\x05\x06", 0, pos)
        if idx < 0:
            break
        pos = idx
        if idx + 22 > len(data):
            continue
        disk, cd_disk, _, entries_tot, cd_size, cd_off, com_len = struct.unpack("<HHHHIIH", data[idx + 4 : idx + 22])
        if disk != 0 or cd_disk != 0 or entries_tot < 1 or cd_size < 64 or idx + 22 + com_len > len(data):
            continue
        zip_start = idx - cd_size - cd_off
        zip_end = idx + 22 + com_len
        if zip_start < 0 or data[zip_start : zip_start + 4] != b"PK\x03\x04":
            continue
        chunk = data[zip_start:zip_end]
        try:
            with zipfile.ZipFile(io.BytesIO(chunk)) as zf:
                names = zf.namelist()
                if "main.js" in names:
                    if len(names) != len(set(names)):
                        raise ValueError("Embedded web bundle contains duplicate members.")
                    found.append(zf.read("main.js"))
                    if len(found) > 1:
                        break
        except zipfile.BadZipFile:
            continue
    if len(found) != 1:
        raise ValueError(f"Expected exactly 1 embedded web bundle in {Path(language_server).name}, found {len(found)}.")
    return hashlib.sha256(found[0]).hexdigest()


def adapter_path(host: str) -> Path:
    """Return the verified path to the exact adapter module for a supported host version."""
    spec = get_adapter(host)
    if spec is None:
        supported = ", ".join(item.host for item in list_adapters())
        raise ValueError(
            f"Unsupported Antigravity version '{host}'. Reviewed adapters: {supported}."
        )
    if not verify_adapter_file(spec):
        raise ValueError(
            f"Adapter integrity check failed for {spec.filename} (expected LF bytes matching reviewed SHA-256)."
        )
    return spec.path


def load_adapter(host: str) -> ModuleType:
    """Dynamically load and return the verified adapter module for a host version."""
    path = adapter_path(host)
    module_name = f"antigravity_adapter_{host.replace('.', '_')}"
    loader_spec = importlib.util.spec_from_file_location(module_name, path)
    if loader_spec is None or loader_spec.loader is None:
        raise ValueError(f"Could not create module loader for {path.name}.")
    module = importlib.util.module_from_spec(loader_spec)
    loader_spec.loader.exec_module(module)
    if not hasattr(module, "ensure_overlay"):
        raise ValueError(f"Adapter {path.name} is missing required ensure_overlay(language_server, target_dir).")
    return module
