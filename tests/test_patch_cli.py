"""Offline unit and CLI contract tests for agy-patch.py and AntigravityPatch.cmd."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
import contextlib

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "agy-patch.py"
CMD_WRAPPER = ROOT / "AntigravityPatch.cmd"


def load_agy_patch():
    spec = importlib.util.spec_from_file_location("agy_patch_test_mod", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agy_patch_test_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_fake_package(root: Path, folder_name: str, host: str, build: str, version: str = "1.0.0") -> Path:
    pkg = root / folder_name / "package"
    for sub in ("runtime/catalog", "runtime/restart2351/router/lease", "plugin", "sidecar"):
        (pkg / sub).mkdir(parents=True, exist_ok=True)
    (pkg / "core_manage.py").write_text(f"VERSION='{host}'\n", encoding="utf-8")
    (pkg / "host_fragment.cjs").write_text("// stub\n", encoding="utf-8")
    (pkg / "previous-v33.json").write_text("{}\n", encoding="utf-8")
    (pkg / "runtime/restart2351/router/lease/gate.mjs").write_text(
        f"export const appVersion = '{host}';\n", encoding="utf-8"
    )
    (pkg / "sidecar/gate.mjs").write_text(
        f"export const appVersion = '{host}';\n", encoding="utf-8"
    )
    (pkg / "sidecar/verify-host.ps1").write_text(
        f"if ($v -ne '{host}') {{ exit 1 }}\n", encoding="utf-8"
    )
    contents = {
        kind: {
            p.relative_to(pkg / kind).as_posix(): sha(p.read_bytes())
            for p in (pkg / kind).rglob("*")
            if p.is_file()
        }
        for kind in ("runtime", "plugin", "sidecar")
    }
    (pkg / "contents.json").write_text(json.dumps(contents, indent=2) + "\n", encoding="utf-8")
    (pkg / "release.json").write_text(
        json.dumps({"version": version, "host": host, "build": build}, indent=2) + "\n",
        encoding="utf-8",
    )
    return pkg


class CliContractTests(unittest.TestCase):
    def _empty_env(self, tmp: Path) -> dict[str, str]:
        env = dict(os.environ)
        env["AGY_GPT_PACKAGES"] = str(tmp / "packages")
        env["AGY_APP_DIR"] = str(tmp / "app")
        env["AGY_STATE_DIR"] = str(tmp / "state")
        env["AGY_GEMINI_CONFIG_DIR"] = str(tmp / "gemini")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return env

    def test_help_and_version_exit_zero_without_lock_or_psutil(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = self._empty_env(tmp)
            for flag in ("--help", "--version"):
                proc = subprocess.run(
                    [sys.executable, "-B", str(SCRIPT), flag],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                if flag == "--version":
                    self.assertIn("antigravity-gpt-kit 1.0.0", proc.stdout)
            self.assertFalse((tmp / "packages" / ".helper.lock").exists())

        # Also verify --help works even when psutil import fails.
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = self._empty_env(tmp)
            probe = (
                "import sys; sys.modules['psutil'] = None; "
                "import runpy; sys.argv = [sys.argv[1], '--version']; "
                "runpy.run_path(sys.argv[0], run_name='__main__')"
            )
            proc = subprocess.run(
                [sys.executable, "-B", "-c", probe, str(SCRIPT)],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("1.0.0", proc.stdout)

    def test_conflicting_flags_exit_two(self) -> None:
        for pair in (("--status", "--preview"), ("--install", "--restore")):
            with self.subTest(flags=pair):
                proc = subprocess.run(
                    [sys.executable, "-B", str(SCRIPT), *pair],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 2)

    def test_doctor_empty_env_exits_two_without_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            proc = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "--doctor"],
                env=self._empty_env(tmp),
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("[FAIL] antigravity_app", proc.stdout)
            self.assertIn("[FAIL] install_receipt", proc.stdout)
            self.assertFalse((tmp / "packages" / ".helper.lock").exists())

    def test_doctor_valid_env_exits_zero(self) -> None:
        mod = load_agy_patch()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            pkg_root = tmp / "packages"
            app_dir = tmp / "app"
            state_dir = tmp / "state"
            (app_dir / "resources").mkdir(parents=True)
            (app_dir / "Antigravity.exe").write_bytes(b"exe")
            (app_dir / "resources/app.asar").write_bytes(b"asar")
            state_dir.mkdir(parents=True)
            pkg = make_fake_package(pkg_root, "rel1", "2.43.1", "a" * 32)
            (state_dir / "owned.json").write_text(
                json.dumps({"host": "2.43.1", "build": "a" * 32}), encoding="utf-8"
            )
            fake_id = mod.installer_id(pkg, "2.43.1")
            with mock.patch.object(mod, "PACKAGES", pkg_root), \
                 mock.patch.object(mod, "APP", app_dir), \
                 mock.patch.object(mod, "STATE", state_dir), \
                 mock.patch.object(mod, "psutil", object()), \
                 mock.patch.object(mod, "trusted_id", return_value=fake_id), \
                 mock.patch.object(shutil, "which", return_value="node"):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = mod.run_doctor()
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn("[OK] baseline_package", buf.getvalue())

    def test_doctor_invalid_receipt_array_and_corrupt_baseline_exit_two(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = self._empty_env(tmp)
            state_dir = tmp / "state"
            pkg_root = tmp / "packages"
            state_dir.mkdir(parents=True)
            (state_dir / "owned.json").write_text("[]", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "--doctor"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            self.assertIn("[FAIL] install_receipt", proc.stdout)

            # Corrupt baseline missing host_fragment.cjs must not crash doctor.
            pkg = make_fake_package(pkg_root, "rel-broken", "2.43.1", "a" * 32)
            (pkg / "host_fragment.cjs").unlink()
            (state_dir / "owned.json").write_text(
                json.dumps({"host": "2.43.1", "build": "a" * 32}), encoding="utf-8"
            )
            proc2 = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "--doctor"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc2.returncode, 2, proc2.stderr)
            self.assertNotIn("Traceback", proc2.stderr)
            self.assertIn("[FAIL] baseline_package", proc2.stdout)

    def test_list_adapters_doctor_json_and_invalid_json_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = self._empty_env(tmp)

            # --list-adapters --json works lock-free without psutil
            proc = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "--list-adapters", "--json"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["version"], "1.0.0")
            self.assertEqual(data["mode"], "list-adapters")
            self.assertEqual([a["host"] for a in data["adapters"]], ["2.42.0", "2.43.1"])
            self.assertEqual([b["host"] for b in data["historicalBaselines"]], ["2.41.3"])
            self.assertFalse((tmp / "packages" / ".helper.lock").exists())

            # --doctor --json returns valid JSON with exit code 2 on empty env
            proc_doc = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "--doctor", "--json"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_doc.returncode, 2, proc_doc.stderr)
            doc_json = json.loads(proc_doc.stdout)
            self.assertEqual(doc_json["mode"], "doctor")
            self.assertFalse(doc_json["ok"])
            self.assertIsInstance(doc_json["checks"], list)

            # --json with --preview is rejected with exit code 2
            proc_bad = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "--preview", "--json"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_bad.returncode, 2)
            self.assertFalse(json.loads(proc_bad.stdout)["ok"])

    def test_fingerprint_readonly_json_and_missing_binary(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = self._empty_env(tmp)
            proc_missing = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "--fingerprint", "--json"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_missing.returncode, 2)
            self.assertFalse(json.loads(proc_missing.stdout)["ok"])

            # Create synthetic language_server.exe with embedded ZIP
            ls_dir = tmp / "app" / "resources" / "bin"
            ls_dir.mkdir(parents=True)
            payload = b"console.log('fp-test');"
            zbuf = io.BytesIO()
            with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_STORED) as zf:
                zf.writestr("main.js", payload)
                zf.writestr("meta.json", b"{}" * 40)
            (ls_dir / "language_server.exe").write_bytes(b"MZ" + b"\x00" * 64 + zbuf.getvalue())

            proc_ok = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "--fingerprint", "--json"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)
            fp = json.loads(proc_ok.stdout)
            self.assertTrue(fp["ok"])
            self.assertEqual(fp["mainJsSha256"], sha(payload))
            self.assertEqual(fp["adapterStatus"], "unreviewed")
            self.assertFalse((tmp / "packages" / ".helper.lock").exists())

    def test_status_json_outputs_valid_json_for_0_4_5(self) -> None:
        mod = load_agy_patch()
        for label, host, rhost, asar, csha, status_ok, expected_rc, expected_state in (
            ("ready", "2.43.1", "2.43.1", b"cand", sha(b"cand"), True, 0, "READY"),
            ("offline", "2.43.1", "2.43.1", b"cand", sha(b"cand"), False, 4, "INSTALLED_UNCONFIRMED"),
            ("updated", "2.43.1", "2.42.0", b"new", sha(b"old"), True, 5, "HOST_UPDATED"),
        ):
            with self.subTest(case=label), tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                app = tmp / "app"
                state = tmp / "state"
                pkgs = tmp / "pkgs"
                (app / "resources").mkdir(parents=True)
                (app / "Antigravity.exe").write_bytes(b"exe")
                (app / "resources/app.asar").write_bytes(asar)
                state.mkdir(parents=True)
                pkgs.mkdir(parents=True)
                baseline = pkgs / "rel" / "package"
                baseline.mkdir(parents=True)
                (state / "owned.json").write_text(
                    json.dumps({"host": rhost, "build": "f" * 32, "candidate": csha}),
                    encoding="utf-8",
                )

                class FakeCore:
                    @staticmethod
                    def file_version(_):
                        return host

                    @staticmethod
                    def archive_version(_):
                        return host

                buf = io.StringIO()
                with mock.patch.object(mod, "APP", app), \
                     mock.patch.object(mod, "STATE", state), \
                     mock.patch.object(mod, "PACKAGES", pkgs), \
                     mock.patch.object(mod, "psutil", object()), \
                     mock.patch.object(mod, "find_baseline", return_value=baseline), \
                     mock.patch.object(mod, "use_package", return_value=(FakeCore(), None, None)), \
                     mock.patch.object(mod, "preflight", return_value={"state": "INSTALLED"}), \
                     mock.patch.object(mod, "fetch_status_data", return_value={"leaseValid": status_ok, "mode": "renew"}), \
                     mock.patch.object(mod, "runtime_valid", return_value=status_ok), \
                     mock.patch.object(shutil, "which", return_value="node"), \
                     contextlib.redirect_stdout(buf):
                    rc = mod.main(["--status", "--json"])
                self.assertEqual(rc, expected_rc)
                parsed = json.loads(buf.getvalue())
                self.assertEqual(parsed["exitCode"], expected_rc)
                self.assertEqual(parsed["state"], expected_state)


class CoreLogicTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_agy_patch()

    def test_clean_environment_strips_electron_vars_and_keeps_proxies(self) -> None:
        sample = {
            "ELECTRON_RUN_AS_NODE": "1",
            "electron_run_as_node": "1",
            "NODE_OPTIONS": "--inspect",
            "HTTPS_PROXY": "http://127.0.0.1:7890",
            "HTTP_PROXY": "http://127.0.0.1:7890",
            "ALL_PROXY": "socks5://127.0.0.1:7891",
            "NO_PROXY": "localhost,127.0.0.1",
            "PATH": "C:\\Windows\\System32",
        }
        cleaned = self.mod.clean_environment(sample)
        self.assertNotIn("ELECTRON_RUN_AS_NODE", cleaned)
        self.assertNotIn("electron_run_as_node", cleaned)
        self.assertNotIn("NODE_OPTIONS", cleaned)
        for proxy_key in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY"):
            self.assertEqual(cleaned[proxy_key], sample[proxy_key])

    def test_redact_text_hides_home_and_truncates(self) -> None:
        fake_path = str(Path.home() / "secret" / "file.txt")
        redacted = self.mod.redact_text(f"err at {fake_path}\nsecond line")
        self.assertNotIn(str(Path.home()), redacted)
        self.assertNotIn("\n", redacted)
        self.assertIn("%USERPROFILE%", redacted)
        self.assertTrue(self.mod.redact_text("x" * 300, max_len=50).endswith("..."))

    def test_check_login_accepts_good_filter_and_rejects_bad_filter(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td)
            transport_dir = pkg / "runtime/catalog"
            transport_dir.mkdir(parents=True)
            # Good filter: forwards x-aicode-account-track, drops host/cookie/x-not-google.
            (transport_dir / "transport.mjs").write_text(
                "export function forGoogle(h){ const out={}; "
                "if(h['x-aicode-account-track']) out['x-aicode-account-track']=h['x-aicode-account-track']; "
                "return out; }\n",
                encoding="utf-8",
            )
            self.mod.check_login(pkg)

            # Bad filter: drops the required header.
            (transport_dir / "transport.mjs").write_text(
                "export function forGoogle(){ return {}; }\n",
                encoding="utf-8",
            )
            with self.assertRaises(self.mod.Stop):
                self.mod.check_login(pkg)

            # Bad filter: leaks unrelated header.
            (transport_dir / "transport.mjs").write_text(
                "export function forGoogle(h){ return {...h}; }\n",
                encoding="utf-8",
            )
            with self.assertRaises(self.mod.Stop):
                self.mod.check_login(pkg)

    def test_make_candidate_rejects_traversal_and_unknown_host(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            baseline = make_fake_package(root, "base", "2.42.0", "b" * 32, version="../escape")
            with self.assertRaisesRegex(self.mod.Stop, "Invalid release.version"):
                self.mod.make_candidate(baseline, "2.42.0", "2.43.1", root=root)
            with self.assertRaisesRegex(self.mod.Stop, "No reviewed renderer adapter"):
                self.mod.make_candidate(baseline, "2.42.0", "2.44.0", root=root)

    def test_duplicate_differing_baselines_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pkg1 = make_fake_package(root, "rel1", "2.42.0", "b" * 32)
            pkg2 = make_fake_package(root, "rel2", "2.42.0", "b" * 32)
            (pkg2 / "plugin" / "extra.txt").write_text("diff", encoding="utf-8")
            fake_id = self.mod.installer_id(pkg1, "2.42.0")
            receipt = {"host": "2.42.0", "build": "b" * 32}
            with mock.patch.object(self.mod, "PACKAGES", root), \
                 mock.patch.object(self.mod, "trusted_id", return_value=fake_id):
                with self.assertRaisesRegex(self.mod.Stop, "Expected exactly 1"):
                    self.mod.find_baseline(receipt)

    def test_backup_rejects_symlink_reparse_point(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            app = tmp / "app"
            state = tmp / "state"
            (app / "resources").mkdir(parents=True)
            (app / "resources/app.asar").write_bytes(b"base")
            state.mkdir(parents=True)
            (state / "owned.json").write_text(
                json.dumps({
                    "build": "c" * 32,
                    "web_bundle_sha256": "d" * 32,
                    "original": "e" * 32,
                }),
                encoding="utf-8",
            )
            with mock.patch.object(self.mod, "APP", app), \
                 mock.patch.object(self.mod, "STATE", state), \
                 mock.patch.object(self.mod, "is_reparse_or_symlink", return_value=True):
                with self.assertRaisesRegex(self.mod.Stop, "reparse point"):
                    self.mod.backup(tmp / "trial", sha(b"base"))


class StatusAndFlowExitCodeTests(unittest.TestCase):
    def _setup_mock_env(self, mod, tmp: Path, host: str, receipt_host: str, asar_bytes: bytes, candidate_sha: str):
        app = tmp / "app"
        state = tmp / "state"
        pkgs = tmp / "pkgs"
        (app / "resources").mkdir(parents=True)
        (app / "Antigravity.exe").write_bytes(b"exe")
        (app / "resources/app.asar").write_bytes(asar_bytes)
        state.mkdir(parents=True)
        pkgs.mkdir(parents=True)
        baseline = pkgs / "rel" / "package"
        baseline.mkdir(parents=True)
        (state / "owned.json").write_text(
            json.dumps({
                "host": receipt_host,
                "build": "f" * 32,
                "candidate": candidate_sha,
            }),
            encoding="utf-8",
        )

        class FakeCore:
            @staticmethod
            def file_version(_):
                return host

            @staticmethod
            def archive_version(_):
                return host

        return app, state, pkgs, baseline, FakeCore()

    def test_exit_codes_0_4_5_3_and_preview_safety(self) -> None:
        mod = load_agy_patch()
        cases = (
            ("ready", ["--status"], "2.43.1", "2.43.1", b"cand", sha(b"cand"), True, 0),
            ("offline", ["--status"], "2.43.1", "2.43.1", b"cand", sha(b"cand"), False, 4),
            ("updated", ["--status"], "2.43.1", "2.42.0", b"new", sha(b"old"), True, 5),
        )
        for label, argv, host, rhost, asar, csha, status_ok, expected_rc in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                app, state, pkgs, baseline, fake_core = self._setup_mock_env(mod, tmp, host, rhost, asar, csha)
                with mock.patch.object(mod, "APP", app), \
                     mock.patch.object(mod, "STATE", state), \
                     mock.patch.object(mod, "PACKAGES", pkgs), \
                     mock.patch.object(mod, "psutil", object()), \
                     mock.patch.object(mod, "find_baseline", return_value=baseline), \
                     mock.patch.object(mod, "use_package", return_value=(fake_core, None, None)), \
                     mock.patch.object(mod, "preflight", return_value={"state": "INSTALLED"}), \
                     mock.patch.object(mod, "show_status", return_value=status_ok), \
                     mock.patch.object(shutil, "which", return_value="node"):
                    rc = mod.main(argv)
                self.assertEqual(rc, expected_rc)

        # Unexpected exception -> exit 3
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            pkgs = tmp / "pkgs"
            pkgs.mkdir()
            with mock.patch.object(mod, "PACKAGES", pkgs), \
                 mock.patch.object(mod, "run_with_args", side_effect=RuntimeError("boom")):
                self.assertEqual(mod.main(["--status"]), 3)

        # --preview does not close or install
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            app, state, pkgs, baseline, fake_core = self._setup_mock_env(mod, tmp, "2.43.1", "2.42.0", b"new", sha(b"old"))
            with mock.patch.object(mod, "APP", app), \
                 mock.patch.object(mod, "STATE", state), \
                 mock.patch.object(mod, "PACKAGES", pkgs), \
                 mock.patch.object(mod, "psutil", object()), \
                 mock.patch.object(mod, "find_baseline", return_value=baseline), \
                 mock.patch.object(mod, "use_package", return_value=(fake_core, None, None)), \
                 mock.patch.object(mod, "verify_google_signature"), \
                 mock.patch.object(mod, "make_candidate", return_value=baseline), \
                 mock.patch.object(mod, "preflight", return_value={"state": "PREVIEW_ONLY"}), \
                 mock.patch.object(mod, "install_flow") as install_mock, \
                 mock.patch.object(mod, "graceful_close") as close_mock, \
                 mock.patch.object(shutil, "which", return_value="node"):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = mod.main(["--preview"])
            self.assertEqual(rc, 0)
            self.assertIn("PREVIEW_ONLY", buf.getvalue())
            install_mock.assert_not_called()
            close_mock.assert_not_called()

    def test_downgrade_tamper_unknown_and_pending_rejected(self) -> None:
        mod = load_agy_patch()
        for label, host, rhost, asar, csha, pending, sig_fail in (
            ("downgrade", "2.42.0", "2.43.1", b"old", sha(b"cand"), False, False),
            ("same-tamper", "2.43.1", "2.43.1", b"tampered", sha(b"cand"), False, False),
            ("unknown-host", "2.44.0", "2.43.1", b"new", sha(b"cand"), False, False),
            ("pending-tx", "2.43.1", "2.42.0", b"new", sha(b"cand"), True, False),
            ("sig-fail", "2.43.1", "2.42.0", b"new", sha(b"cand"), False, True),
        ):
            with self.subTest(case=label), tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                app, state, pkgs, baseline, fake_core = self._setup_mock_env(mod, tmp, host, rhost, asar, csha)
                if pending:
                    (state / "pending-transition.json").write_text("{}", encoding="utf-8")
                sig_ctx = mock.patch.object(
                    mod, "verify_google_signature",
                    side_effect=(mod.Stop("sig fail") if sig_fail else None),
                )
                with mock.patch.object(mod, "APP", app), \
                     mock.patch.object(mod, "STATE", state), \
                     mock.patch.object(mod, "PACKAGES", pkgs), \
                     mock.patch.object(mod, "psutil", object()), \
                     mock.patch.object(mod, "find_baseline", return_value=baseline), \
                     mock.patch.object(mod, "use_package", return_value=(fake_core, None, None)), \
                     sig_ctx, \
                     mock.patch.object(shutil, "which", return_value="node"):
                    self.assertEqual(mod.main(["--preview"]), 2)


@unittest.skipUnless(sys.platform == "win32", "CMD wrapper test requires Windows")
class CmdWrapperTests(unittest.TestCase):
    def test_cmd_exits_two_when_script_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            copied = Path(td) / "AntigravityPatch.cmd"
            shutil.copy2(CMD_WRAPPER, copied)
            proc = subprocess.run(
                ["cmd.exe", "/c", str(copied), "--status"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("Missing agy-patch.py", proc.stdout)

    def test_cmd_preserves_python_exit_code_two_for_doctor_and_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = dict(os.environ)
            env["AGY_GPT_PACKAGES"] = str(tmp / "packages")
            env["AGY_APP_DIR"] = str(tmp / "app")
            env["AGY_STATE_DIR"] = str(tmp / "state")
            env["AGY_GEMINI_CONFIG_DIR"] = str(tmp / "gemini")
            proc_doc = subprocess.run(
                ["cmd.exe", "/c", str(CMD_WRAPPER), "--doctor"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_doc.returncode, 2, proc_doc.stdout + proc_doc.stderr)
            self.assertIn("Exit code: 2", proc_doc.stdout)

            proc_conflict = subprocess.run(
                ["cmd.exe", "/c", str(CMD_WRAPPER), "--status", "--preview"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_conflict.returncode, 2, proc_conflict.stdout + proc_conflict.stderr)
            self.assertIn("Exit code: 2", proc_conflict.stdout)

    def test_cmd_json_stdout_is_pure_valid_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = dict(os.environ)
            env["AGY_GPT_PACKAGES"] = str(tmp / "packages")
            env["AGY_APP_DIR"] = str(tmp / "app")
            env["AGY_STATE_DIR"] = str(tmp / "state")
            env["AGY_GEMINI_CONFIG_DIR"] = str(tmp / "gemini")

            proc_list = subprocess.run(
                ["cmd.exe", "/c", str(CMD_WRAPPER), "--list-adapters", "--json"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_list.returncode, 0, proc_list.stdout + proc_list.stderr)
            self.assertNotIn("Exit code:", proc_list.stdout)
            list_data = json.loads(proc_list.stdout)
            self.assertEqual(list_data["version"], "1.0.0")
            self.assertTrue(list_data["ok"])

            proc_doc = subprocess.run(
                ["cmd.exe", "/c", str(CMD_WRAPPER), "--doctor", "--json"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_doc.returncode, 2, proc_doc.stdout + proc_doc.stderr)
            self.assertNotIn("Exit code:", proc_doc.stdout)
            doc_data = json.loads(proc_doc.stdout)
            self.assertEqual(doc_data["mode"], "doctor")
            self.assertFalse(doc_data["ok"])


if __name__ == "__main__":
    unittest.main()
