"""Tests for the offline release-artifact verifier (tools/verify_release.py)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools import verify_release as vr

PREFIX = "ok-spa/data/apps/ok-spa/"
FULL_NAME = "ok-spa-win32-Global-full.zip"
PATCH_NAME = "ok-spa-win32-Global-patch-2.0.0-from-1.0.0.zip"
INDEX_NAME = "ok-spa-win32-Global-update.json"
VERSION = "v2.0.0"


def file_table(files):
    return {rel: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for rel, data in sorted(files.items())}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_zip(path, members):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)


def manifest_bytes(version, files):
    return json.dumps({"name": "ok-spa", "version": version, "files": file_table(files)})


class ReleaseFixture:
    """A tiny but structurally real release: full archive + one smaller delta."""

    def __init__(self, root: Path):
        self.root = root
        self.dist = root / "dist"
        self.dist.mkdir(parents=True, exist_ok=True)
        self.files = {
            "src/app.py": b"print('new')\n",
            "assets/blob.bin": os.urandom(120_000),
            "src/remove.py": b"old module\n",
        }
        self.manifest = manifest_bytes(VERSION, self.files)
        self.full = self.dist / FULL_NAME
        members = {PREFIX + rel: data for rel, data in self.files.items()}
        members[PREFIX + "pyappify-package.json"] = self.manifest
        write_zip(self.full, members)
        self.patch = self.dist / PATCH_NAME
        changes = {"added": [], "modified": [PREFIX + "src/app.py"],
                   "deleted": [PREFIX + "src/remove.py"], "added_dir": [], "deleted_dir": []}
        write_zip(self.patch, {
            "changes.json": json.dumps(changes),
            PREFIX + "src/app.py": self.files["src/app.py"],
            PREFIX + "pyappify-package.json": self.manifest,
        })
        self.index = {
            "app": "ok-spa", "platform": "win32", "profile": "Global", "version": VERSION,
            "full": {"file": FULL_NAME, "size": self.full.stat().st_size, "sha256": sha256(self.full)},
            "deltas": [{"from": "v1.0.0", "file": PATCH_NAME,
                        "size": self.patch.stat().st_size, "sha256": sha256(self.patch)}],
        }
        self.index_path = self.dist / INDEX_NAME
        self.save_index()

    def save_index(self):
        self.index_path.write_text(json.dumps(self.index, indent=2), encoding="utf-8")

    def rebuild_full(self, *, members=None, manifest=None):
        """Rewrite the full archive from the fixture and refresh its index checksums."""
        if members is None:
            members = {PREFIX + rel: data for rel, data in self.files.items()}
            members[PREFIX + "pyappify-package.json"] = manifest or self.manifest
        write_zip(self.full, members)
        self.index["full"]["size"] = self.full.stat().st_size
        self.index["full"]["sha256"] = sha256(self.full)
        self.save_index()

    def verify(self, expect_version=None):
        return vr.verify_release(self.dist, self.index_path, expect_version=expect_version)


class VerifyReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ok-spa-verify-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.fx = ReleaseFixture(self.root)

    def assertProblem(self, result, fragment):
        self.assertFalse(result.ok, "expected verification to fail")
        joined = "\n".join(result.problems)
        self.assertIn(fragment, joined, f"problems were:\n{joined}")

    # ---- happy path ---------------------------------------------------

    def test_valid_release_passes(self):
        result = self.fx.verify(expect_version=VERSION)
        self.assertEqual(result.problems, [])
        joined = "\n".join(result.summary)
        self.assertIn("update index version: v2.0.0", joined)
        self.assertIn("full package: ok-spa-win32-Global-full.zip, 3 listed files", joined)
        self.assertIn("deltas checked: 1", joined)

    def test_release_without_deltas_passes(self):
        del self.fx.index["deltas"]
        self.fx.save_index()
        result = self.fx.verify()
        self.assertTrue(result.ok, result.problems)
        self.assertIn("deltas checked: 0", "\n".join(result.summary))

    def test_patch_smaller_than_full(self):
        self.assertLess(self.fx.patch.stat().st_size, self.fx.full.stat().st_size)

    # ---- index / version ---------------------------------------------

    def test_missing_or_unreadable_index(self):
        result = vr.verify_release(self.fx.dist, self.fx.dist / "nope.json")
        self.assertProblem(result, "is unreadable")
        self.fx.index_path.write_text("{not json", encoding="utf-8")
        self.assertProblem(self.fx.verify(), "is unreadable")
        self.fx.index_path.write_text("[]", encoding="utf-8")
        self.assertProblem(self.fx.verify(), "not a JSON object")

    def test_index_version_must_match_expected_tag(self):
        self.assertProblem(self.fx.verify(expect_version="v2.0.1"), "does not match the expected version")
        del self.fx.index["version"]
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "has no version")

    # ---- full package -------------------------------------------------

    def test_full_package_missing(self):
        self.fx.full.unlink()
        self.assertProblem(self.fx.verify(), "is missing from")

    def test_full_package_size_and_sha_must_match_index(self):
        self.fx.index["full"]["size"] += 1
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "bytes but the update index says")
        self.fx.index["full"]["size"] = self.fx.full.stat().st_size
        self.fx.index["full"]["sha256"] = "0" * 64
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "does not match the update index")
        self.fx.index["full"]["file"] = "../escape.zip"
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "invalid filename")

    def test_full_package_garbage_zip(self):
        self.fx.full.write_bytes(b"not a zip at all")
        self.fx.index["full"]["size"] = self.fx.full.stat().st_size
        self.fx.index["full"]["sha256"] = sha256(self.fx.full)
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "not a valid zip")

    def test_manifest_version_must_match_index(self):
        manifest = manifest_bytes("v9.9.9", self.fx.files)
        members = {PREFIX + rel: data for rel, data in self.fx.files.items()}
        members[PREFIX + "pyappify-package.json"] = manifest
        self.fx.rebuild_full(members=members)
        self.assertProblem(self.fx.verify(), "embedded manifest version 'v9.9.9' does not match")

    def test_manifest_missing_or_invalid(self):
        members = {PREFIX + rel: data for rel, data in self.fx.files.items()}
        self.fx.rebuild_full(members=members)
        self.assertProblem(self.fx.verify(), "expected one pyappify manifest")
        members[PREFIX + "pyappify-package.json"] = "not json"
        self.fx.rebuild_full(members=members)
        self.assertProblem(self.fx.verify(), "invalid embedded manifest")

    def test_listed_file_content_must_match_manifest(self):
        members = {PREFIX + rel: data for rel, data in self.fx.files.items()}
        members[PREFIX + "src/app.py"] = b"print('tampered')\n"
        members[PREFIX + "pyappify-package.json"] = self.fx.manifest
        self.fx.rebuild_full(members=members)
        result = self.fx.verify()
        self.assertProblem(result, "does not match its content")

    def test_listed_file_size_must_match_manifest(self):
        table = json.loads(self.fx.manifest)
        table["files"]["src/app.py"]["size"] += 5
        members = {PREFIX + rel: data for rel, data in self.fx.files.items()}
        members[PREFIX + "pyappify-package.json"] = json.dumps(table)
        self.fx.rebuild_full(members=members)
        self.assertProblem(self.fx.verify(), "bytes but the manifest says")

    def test_listed_file_missing_from_archive(self):
        members = {PREFIX + rel: data for rel, data in self.fx.files.items() if rel != "src/remove.py"}
        members[PREFIX + "pyappify-package.json"] = self.fx.manifest
        self.fx.rebuild_full(members=members)
        self.assertProblem(self.fx.verify(), "listed file 'src/remove.py' is missing")

    def test_unsafe_paths_in_manifest_are_rejected(self):
        for bad in ("../outside.txt", "src/../../x", "/abs/path", "src\\win.py", "C:/drive.py",
                    "src//double.py", ""):
            with self.subTest(bad=bad):
                files = dict(self.fx.files)
                files[bad] = b"x"
                table = {"name": "ok-spa", "version": VERSION, "files": file_table(files)}
                members = {PREFIX + rel: data for rel, data in self.fx.files.items()}
                members[PREFIX + "pyappify-package.json"] = json.dumps(table)
                self.fx.rebuild_full(members=members)
                self.assertProblem(self.fx.verify(), "file table entry")

    def test_development_artefacts_in_manifest_or_archive_are_rejected(self):
        for rel in ("logs/run.log", "src/logs/run.log", "configs/settings.json", "reports/daily/a.json",
                    "screenshots/a.png", "cache/x.bin", "site/index.html", ".venv/pyvenv.cfg",
                    "src/__pycache__/app.cpython-312.pyc", "src/app.pyc", ".git/config",
                    "python/Lib/site-packages/pkg/__pycache__/mod.cpython-312.pyc",
                    "python/Lib/site-packages/pkg/mod.pyc",
                    "python/Lib/site-packages/pkg/.git/config"):
            with self.subTest(rel=rel):
                files = dict(self.fx.files)
                files[rel] = b"artifact"
                manifest = manifest_bytes(VERSION, files)
                members = {PREFIX + r: data for r, data in files.items()}
                members[PREFIX + "pyappify-package.json"] = manifest
                self.fx.rebuild_full(members=members)
                self.assertProblem(self.fx.verify(), "development artefact")

    def test_vendored_package_dirs_named_like_runtime_output_are_allowed(self):
        for rel in ("python/Lib/site-packages/opentelemetry/logs/__init__.py",
                    "python/Lib/site-packages/opentelemetry/logs/py.typed",
                    "python/Lib/site-packages/pkg/cache/__init__.py",
                    "python/Lib/site-packages/pkg/reports/__init__.py"):
            with self.subTest(rel=rel):
                files = dict(self.fx.files)
                files[rel] = b"dependency"
                manifest = manifest_bytes(VERSION, files)
                members = {PREFIX + r: data for r, data in files.items()}
                members[PREFIX + "pyappify-package.json"] = manifest
                self.fx.rebuild_full(members=members)
                result = self.fx.verify()
                self.assertTrue(result.ok, result.problems)

    def test_unlisted_artefact_in_archive_is_rejected(self):
        members = {PREFIX + rel: data for rel, data in self.fx.files.items()}
        members[PREFIX + "pyappify-package.json"] = self.fx.manifest
        members[PREFIX + "logs/run.log"] = b"secret log"
        self.fx.rebuild_full(members=members)
        self.assertProblem(self.fx.verify(), "development artefact 'logs/run.log'")

    def test_unlisted_regular_file_is_only_a_warning(self):
        members = {PREFIX + rel: data for rel, data in self.fx.files.items()}
        members[PREFIX + "pyappify-package.json"] = self.fx.manifest
        members[PREFIX + "src/extra.py"] = b"extra\n"
        self.fx.rebuild_full(members=members)
        result = self.fx.verify()
        self.assertTrue(result.ok, result.problems)
        self.assertIn("src/extra.py", "\n".join(result.warnings))

    def test_members_outside_the_app_prefix_are_ignored(self):
        members = {PREFIX + rel: data for rel, data in self.fx.files.items()}
        members[PREFIX + "pyappify-package.json"] = self.fx.manifest
        members["runtime/python/Lib/__pycache__/os.pyc"] = b"runtime bytecode"
        self.fx.rebuild_full(members=members)
        result = self.fx.verify()
        self.assertTrue(result.ok, result.problems)

    # ---- incremental deltas -------------------------------------------

    def test_delta_missing_and_checksum_mismatch(self):
        self.fx.index["deltas"][0]["sha256"] = "1" * 64
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "does not match the update index")
        self.fx.patch.unlink()
        self.assertProblem(self.fx.verify(), "is missing from")

    def test_delta_garbage_and_missing_changes(self):
        self.fx.patch.write_bytes(b"broken")
        self.fx.index["deltas"][0]["size"] = self.fx.patch.stat().st_size
        self.fx.index["deltas"][0]["sha256"] = sha256(self.fx.patch)
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "not a valid zip")
        write_zip(self.fx.patch, {PREFIX + "pyappify-package.json": self.fx.manifest})
        self.fx.index["deltas"][0]["size"] = self.fx.patch.stat().st_size
        self.fx.index["deltas"][0]["sha256"] = sha256(self.fx.patch)
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "changes.json is missing")

    def test_delta_changes_json_must_have_path_lists(self):
        write_zip(self.fx.patch, {
            "changes.json": json.dumps({"added": "not-a-list"}),
            PREFIX + "pyappify-package.json": self.fx.manifest,
        })
        self.fx.index["deltas"][0]["size"] = self.fx.patch.stat().st_size
        self.fx.index["deltas"][0]["sha256"] = sha256(self.fx.patch)
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "is not a list of paths")

    def test_delta_manifest_version_must_match(self):
        write_zip(self.fx.patch, {
            "changes.json": json.dumps({}),
            PREFIX + "pyappify-package.json": manifest_bytes("v1.9.9", self.fx.files),
        })
        self.fx.index["deltas"][0]["size"] = self.fx.patch.stat().st_size
        self.fx.index["deltas"][0]["sha256"] = sha256(self.fx.patch)
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "patch manifest version 'v1.9.9'")

    def test_delta_must_be_smaller_than_full_and_from_other_version(self):
        pad = os.urandom(self.fx.full.stat().st_size + 1024)
        write_zip(self.fx.patch, {"changes.json": b"{}", "pad.bin": pad})
        self.fx.index["deltas"][0]["size"] = self.fx.patch.stat().st_size
        self.fx.index["deltas"][0]["sha256"] = sha256(self.fx.patch)
        self.fx.index["deltas"][0]["from"] = VERSION
        self.fx.save_index()
        result = self.fx.verify()
        self.assertProblem(result, "not smaller than the full package")
        self.assertProblem(result, "equals the target version")

    def test_delta_filename_bad_or_duplicated(self):
        self.fx.index["deltas"].append(dict(self.fx.index["deltas"][0]))
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "used more than once")
        self.fx.index["deltas"] = [{"from": "v1", "file": "sub/dir.zip", "size": 1, "sha256": "x"}]
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "invalid filename")
        self.fx.index["deltas"] = "nope"
        self.fx.save_index()
        self.assertProblem(self.fx.verify(), "'deltas' is not a list")

    # ---- CLI ------------------------------------------------------------

    def test_cli_exit_codes_and_output(self):
        script = Path(vr.__file__)
        proc = subprocess.run([sys.executable, str(script), "--dist", str(self.fx.dist),
                               "--index", str(self.fx.index_path), "--expect-version", VERSION],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("release artifacts verified", proc.stdout)
        proc = subprocess.run([sys.executable, str(script), "--dist", str(self.fx.dist),
                               "--index", str(self.fx.index_path), "--expect-version", "v9"],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("[FAIL]", proc.stdout)
        self.assertIn("FAILED verification", proc.stdout)

    def test_cli_main_reports_problems_on_stdout(self):
        import contextlib
        import io
        self.fx.full.unlink()
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = vr.main(["--dist", str(self.fx.dist), "--index", str(self.fx.index_path)])
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] full package: ok-spa-win32-Global-full.zip is missing", stdout.getvalue())

    def test_path_helpers(self):
        self.assertIsNone(vr.relative_path_problem("src/app.py"))
        self.assertIsNotNone(vr.relative_path_problem("..\\x"))
        self.assertIsNotNone(vr.relative_path_problem("a/./b"))
        self.assertIsNone(vr.forbidden_path("src/app.py"))
        self.assertEqual(vr.forbidden_path("logs/mcp/a.json"), "logs")
        self.assertEqual(vr.forbidden_path("src/mod.pyc"), "mod.pyc")
        self.assertIsNone(vr.forbidden_path(".gitignore"))
        self.assertIsNone(vr.forbidden_path("python/Lib/site-packages/opentelemetry/logs/__init__.py"))
        self.assertEqual(vr.forbidden_path("src/logs/run.log"), "logs")
        self.assertEqual(
            vr.forbidden_path("python/Lib/site-packages/pkg/__pycache__/mod.pyc"), "__pycache__")


if __name__ == "__main__":
    unittest.main()
