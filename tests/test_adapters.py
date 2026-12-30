"""Unit tests for the pluggable renderer adapter registry and overlay checks."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import adapters  # noqa: E402


class AdapterRegistryTests(unittest.TestCase):
    def test_exact_registered_adapters(self) -> None:
        listed = [spec.host for spec in adapters.list_adapters()]
        self.assertEqual(listed, ["2.42.0", "2.43.1"])
        self.assertEqual(adapters.get_adapter("2.42.0").filename, "renderer_242.py")
        self.assertEqual(adapters.get_adapter("2.43.1").filename, "renderer_243.py")

    def test_historical_baseline_only(self) -> None:
        self.assertIsNone(adapters.get_adapter("2.41.3"))
        self.assertEqual(
            adapters.trusted_installer_id("2.41.3"),
            adapters.TRUSTED_241_INSTALLER,
        )

    def test_unknown_and_invalid_versions_rejected(self) -> None:
        for bad in ("2.44.0", "2.43.0", "2.42.1", "2.40.0", "invalid", "", "../2.43.1"):
            with self.subTest(version=bad):
                self.assertIsNone(adapters.get_adapter(bad))
                self.assertIsNone(adapters.trusted_installer_id(bad))
                with self.assertRaises(ValueError):
                    adapters.adapter_path(bad)

    def test_adapter_bytes_are_lf_and_match_sha256(self) -> None:
        for spec in adapters.list_adapters():
            with self.subTest(adapter=spec.filename):
                raw = spec.path.read_bytes()
                self.assertNotIn(b"\r\n", raw, f"CRLF found in {spec.filename}")
                self.assertEqual(hashlib.sha256(raw).hexdigest(), spec.adapter_sha256)
                self.assertTrue(adapters.verify_adapter_file(spec))


class AdapterOverlaySafetyTests(unittest.TestCase):
    def test_edit_main_rejects_unreviewed_digest(self) -> None:
        for host in ("2.42.0", "2.43.1"):
            with self.subTest(host=host):
                mod = adapters.load_adapter(host)
                with self.assertRaisesRegex(ValueError, "Unreviewed renderer"):
                    mod.edit_main(b"console.log('unknown bundle');")

    def test_write_overlay_rejects_duplicate_zip_members(self) -> None:
        mod = adapters.load_adapter("2.43.1")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("main.js", b"a")
            zf.writestr("main.js", b"b")
        out = io.BytesIO()
        with self.assertRaisesRegex(ValueError, "Unexpected bundle members"):
            mod.write_overlay(buf.getvalue(), out)

    def test_write_overlay_rejects_missing_i18n_or_unreviewed_main(self) -> None:
        mod = adapters.load_adapter("2.42.0")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("main.js", b"not-a-valid-bundle")
            zf.writestr("i18n/en.json", json.dumps({"hello": "world"}))
        out = io.BytesIO()
        with self.assertRaisesRegex(ValueError, "Unreviewed renderer"):
            mod.write_overlay(buf.getvalue(), out)

    def test_edit_main_rejects_wrong_digest_even_with_patch_marker(self) -> None:
        mod = adapters.load_adapter("2.43.1")
        with self.assertRaisesRegex(ValueError, "Unreviewed renderer"):
            mod.edit_main(b"function agResumeSlug(){}")

    def test_extract_main_js_sha256_from_embedded_zip(self) -> None:
        import tempfile
        payload = b"console.log('synthetic-renderer');"
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("main.js", payload)
            zf.writestr("meta.json", b"{}" * 40)
        blob = b"MZ" + b"\x00" * 128 + zbuf.getvalue() + b"\x00" * 32
        with tempfile.TemporaryDirectory() as td:
            fake_ls = Path(td) / "language_server.exe"
            fake_ls.write_bytes(blob)
            self.assertEqual(
                adapters.extract_main_js_sha256(fake_ls),
                hashlib.sha256(payload).hexdigest(),
            )

            # Ambiguous binary with no embedded ZIP must fail cleanly.
            empty_ls = Path(td) / "empty.exe"
            empty_ls.write_bytes(b"MZ" + b"\x00" * 64)
            with self.assertRaisesRegex(ValueError, "Expected exactly 1"):
                adapters.extract_main_js_sha256(empty_ls)

    def test_registry_report_lists_targets_and_historical_baseline(self) -> None:
        report = adapters.adapter_registry_report()
        self.assertTrue(report["ok"])
        self.assertEqual([item["host"] for item in report["adapters"]], ["2.42.0", "2.43.1"])
        self.assertEqual([item["host"] for item in report["historicalBaselines"]], ["2.41.3"])


if __name__ == "__main__":
    unittest.main()
