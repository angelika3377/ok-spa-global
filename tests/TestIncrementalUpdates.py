"""Tests for pre-built pyappify incremental update packages."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import unittest
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pyappify import package_apply, package_update

from tools import build_incremental_updates as updates

LOGGER = logging.getLogger("test.incremental-updates")
LOGGER.addHandler(logging.NullHandler())
LOGGER.propagate = False


def _file_table(files: dict[str, bytes]) -> dict[str, dict[str, object]]:
    return {
        rel: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        for rel, data in sorted(files.items())
    }


def _write_full(
    path: Path,
    version: str,
    files: dict[str, bytes],
    *,
    top: str = "ok-spa",
) -> dict[str, object]:
    manifest = {
        "format": 1,
        "app": "ok-spa",
        "profile": "Global",
        "platform": "win32",
        "name": "ok-spa",
        "version": version,
        "files": _file_table(files),
    }
    prefix = "{}/data/apps/ok-spa/".format(top)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for rel, data in sorted(files.items()):
            archive.writestr(prefix + rel, data)
        archive.writestr(prefix + "pyappify-package.json", json.dumps(manifest, indent=2))
    return manifest


def _install(app_dir: Path, manifest: dict[str, object], files: dict[str, bytes]) -> None:
    app_dir.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        target = app_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (app_dir / "pyappify-package.json").write_text(json.dumps(manifest), encoding="utf-8")


class IncrementalUpdateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="ok-spa-update-test-")
        self.root = Path(self.temporary.name)
        self.dist = self.root / "dist"
        self.dist.mkdir()
        self.shared_blob = os.urandom(200_000)
        self.baseline_files = {
            "src/app.py": b"print('old')\n",
            "src/remove.py": b"print('removed')\n",
            "assets/old_only.txt": b"old\n",
            "assets/keep.bin": b"unchanged\n",
            "assets/large_unchanged.bin": self.shared_blob,
            "legacy/old.py": b"legacy\n",
        }
        self.current_files = {
            "src/app.py": b"print('new')\n",
            "src/new.py": b"print('added')\n",
            "assets/keep.bin": b"unchanged\n",
            "assets/large_unchanged.bin": self.shared_blob,
            "assets/newdir/new.txt": b"new\n",
        }
        baseline_archive = self.dist / "ok-spa-win32-Global-full-v1.0.0.zip"
        self.baseline_manifest = _write_full(baseline_archive, "v1.0.0", self.baseline_files)
        self.full = self.dist / "ok-spa-win32-Global-full-v2.0.0.zip"
        self.current_manifest = _write_full(self.full, "v2.0.0", self.current_files)
        self.index_path = self.dist / "ok-spa-win32-Global-update.json"
        self.index = {
            "format": 1,
            "app": "ok-spa",
            "profile": "Global",
            "platform": "win32",
            "version": "v2.0.0",
            "notes": "测试更新说明",
            "full": {
                "file": self.full.name,
                "size": self.full.stat().st_size,
                "sha256": updates.sha256_file(self.full),
            },
        }
        self.index_path.write_text(json.dumps(self.index, ensure_ascii=False), encoding="utf-8")
        self.baseline = updates.Baseline("v1.0.0", "v1.0.0", self.baseline_manifest["files"])

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _generate(self) -> list[dict[str, object]]:
        return updates.generate_incremental_updates(
            self.dist,
            self.index_path,
            [self.baseline],
            log=LOGGER,
        )

    def test_patch_contains_only_changed_files_and_is_indexed(self) -> None:
        deltas = self._generate()

        self.assertEqual(1, len(deltas))
        delta = deltas[0]
        self.assertEqual("v1.0.0", delta["from"])
        self.assertEqual(
            "ok-spa-win32-Global-patch-v2.0.0-from-v1.0.0.zip",
            delta["file"],
        )
        patch_path = self.dist / delta["file"]
        self.assertEqual(patch_path.stat().st_size, delta["size"])
        self.assertEqual(updates.sha256_file(patch_path), delta["sha256"])
        self.assertLess(delta["size"], self.full.stat().st_size)

        prefix = "ok-spa/data/apps/ok-spa/"
        with zipfile.ZipFile(patch_path) as patch:
            names = set(patch.namelist())
            self.assertIn("changes.json", names)
            self.assertIn(prefix + "pyappify-package.json", names)
            self.assertIn(prefix + "src/app.py", names)
            self.assertIn(prefix + "src/new.py", names)
            self.assertIn(prefix + "assets/newdir/new.txt", names)
            self.assertNotIn(prefix + "src/remove.py", names)
            self.assertNotIn(prefix + "assets/old_only.txt", names)
            self.assertNotIn(prefix + "assets/keep.bin", names)
            changes = json.loads(patch.read("changes.json"))

        self.assertEqual([prefix + "assets/newdir/new.txt", prefix + "src/new.py"], changes["added"])
        self.assertEqual([prefix + "src/app.py"], changes["modified"])
        self.assertEqual(
            [prefix + "assets/old_only.txt", prefix + "legacy/old.py", prefix + "src/remove.py"],
            changes["deleted"],
        )
        self.assertEqual([prefix + "assets/newdir"], changes["added_dir"])
        self.assertEqual([prefix + "legacy"], changes["deleted_dir"])

        index = json.loads(self.index_path.read_text(encoding="utf-8"))
        self.assertEqual(deltas, index["deltas"])
        self.assertEqual(self.index["notes"], index["notes"])
        self.assertEqual(self.index["full"], index["full"])

    def test_pyappify_applies_patch_and_preserves_user_files(self) -> None:
        deltas = self._generate()
        patch_path = self.dist / deltas[0]["file"]
        app_dir = self.root / "installed"
        _install(app_dir, self.baseline_manifest, self.baseline_files)
        user_file = app_dir / "configs" / "user.json"
        user_file.parent.mkdir(parents=True)
        user_file.write_text('{"keep": true}', encoding="utf-8")

        self.assertTrue(
            package_update._fits_installed(
                app_dir, self.baseline_manifest, str(patch_path), "v2.0.0"
            )
        )
        package_apply.apply_package(str(app_dir), str(patch_path), LOGGER)

        for rel, data in self.current_files.items():
            self.assertEqual(data, (app_dir / rel).read_bytes(), rel)
        self.assertFalse((app_dir / "src" / "remove.py").exists())
        self.assertFalse((app_dir / "assets" / "old_only.txt").exists())
        self.assertEqual('{"keep": true}', user_file.read_text(encoding="utf-8"))
        installed = json.loads((app_dir / "pyappify-package.json").read_text(encoding="utf-8"))
        self.assertEqual("v2.0.0", installed["version"])
        self.assertEqual(self.current_manifest["files"], installed["files"])

        broken = self.root / "broken"
        shutil.copytree(app_dir, broken)
        (broken / "src" / "new.py").write_bytes(b"tampered")
        self.assertFalse(
            package_update._fits_installed(
                broken, self.baseline_manifest, str(patch_path), "v2.0.0"
            )
        )

    def test_updater_plans_matching_incremental_package_first(self) -> None:
        deltas = self._generate()
        app_dir = self.root / "planned"
        _install(app_dir, self.baseline_manifest, self.baseline_files)
        package = dict(self.baseline_manifest)
        package.update(
            {
                "index_name": self.index_path.name,
                "update": {"sources": [{"type": "http", "url": "http://127.0.0.1:9/"}]},
            }
        )

        class QuietHandler(SimpleHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                pass

        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            partial(QuietHandler, directory=str(self.dist)),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base_url = "http://127.0.0.1:{}/".format(server.server_address[1])
            package["update"] = {"sources": [{"type": "http", "url": base_url}]}
            plan, notes = package_update._package_plan(str(app_dir), package, "v2.0.0", 10)
            self.assertEqual(["测试更新说明"], notes)
            self.assertEqual("incremental", plan[0][2])
            self.assertTrue(plan[0][0].endswith(deltas[0]["file"]))
            self.assertEqual(deltas[0]["sha256"], plan[0][1])
            self.assertEqual(deltas[0]["size"], plan[0][4])
            self.assertEqual(["ranged", "full"], [item[2] for item in plan[1:]])

            downloaded = self.root / "downloaded-patch.zip"
            package_update._download(plan[0][0], str(downloaded), plan[0][1], 10, None, LOGGER)
            self.assertEqual(deltas[0]["sha256"], updates.sha256_file(downloaded))
            self.assertTrue(
                package_update._fits_installed(
                    app_dir, self.baseline_manifest, str(downloaded), "v2.0.0"
                )
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_patch_larger_than_full_is_skipped(self) -> None:
        directory = self.root / "large-change"
        directory.mkdir()
        old_files = {"payload.bin": os.urandom(200_000)}
        new_files = {"payload.bin": os.urandom(200_000)}
        old_manifest = _write_full(directory / "old-full.zip", "v1.0.0", old_files)
        full = directory / "full.zip"
        _write_full(full, "v2.0.0", new_files)
        index_path = directory / "update.json"
        index_path.write_text(
            json.dumps(
                {
                    "version": "v2.0.0",
                    "full": {
                        "file": full.name,
                        "size": full.stat().st_size,
                        "sha256": updates.sha256_file(full),
                    },
                }
            ),
            encoding="utf-8",
        )

        deltas = updates.generate_incremental_updates(
            directory,
            index_path,
            [updates.Baseline("v1.0.0", "v1.0.0", old_manifest["files"])],
            log=LOGGER,
        )

        self.assertEqual([], deltas)
        self.assertEqual([], list(directory.glob("*-patch-*.zip")))
        self.assertEqual([], json.loads(index_path.read_text(encoding="utf-8"))["deltas"])

    def test_remote_manifest_is_read_from_zip_range(self) -> None:
        class RangeHandler(SimpleHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                pass

            def do_GET(self) -> None:  # noqa: N802
                range_header = self.headers.get("Range")
                if not range_header:
                    super().do_GET()
                    return
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", range_header)
                path = Path(self.translate_path(self.path))
                if not match or not path.is_file():
                    self.send_error(400)
                    return
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else path.stat().st_size - 1
                end = min(end, path.stat().st_size - 1)
                length = end - start + 1
                self.send_response(206)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", "bytes {}-{}/{}".format(start, end, path.stat().st_size))
                self.send_header("Content-Length", str(length))
                self.end_headers()
                with path.open("rb") as source:
                    source.seek(start)
                    remaining = length
                    while remaining:
                        chunk = source.read(min(65536, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)

        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            partial(RangeHandler, directory=str(self.dist)),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = "http://127.0.0.1:{}/{}".format(server.server_address[1], self.full.name)
            manifest = updates.read_remote_manifest(
                url,
                self.full.stat().st_size,
                timeout=10,
                log=LOGGER,
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        self.assertEqual("v2.0.0", manifest["version"])
        self.assertEqual(self.current_manifest["files"], manifest["files"])

    def test_remote_baselines_skip_drafts_bad_indexes_and_obey_limit(self) -> None:
        index_name = "ok-spa-win32-Global-update.json"
        release_url = "https://api.test/repos/owner/app/releases?per_page=100&page=1"
        releases = [
            {"tag_name": "v3.0.0", "draft": True, "assets": []},
            {
                "tag_name": "v2.0.0",
                "assets": [
                    {"name": index_name, "browser_download_url": "https://assets.test/v2-index"},
                    {"name": "v2-full.zip", "browser_download_url": "https://assets.test/v2-full"},
                ],
            },
            {
                "tag_name": "v1.0.0",
                "assets": [
                    {"name": index_name, "browser_download_url": "https://assets.test/v1-index"},
                    {"name": "v1-full.zip", "browser_download_url": "https://assets.test/v1-full"},
                ],
            },
        ]
        indexes = {
            "https://assets.test/v2-index": {"version": "v2.0.0", "full": {"file": "v2-full.zip", "size": 20}},
            "https://assets.test/v1-index": {"version": "v1.0.0", "full": {"file": "v1-full.zip", "size": 10}},
        }
        manifests = {
            "https://assets.test/v2-full": {"version": "wrong", "files": {}},
            "https://assets.test/v1-full": {"version": "v1.0.0", "files": {"src/app.py": {"sha256": "abc"}}},
        }
        requested: list[str] = []

        def get_json(url: str) -> object:
            requested.append(url)
            return releases if url == release_url else indexes[url]

        result = updates.collect_remote_baselines(
            "owner/app",
            index_name,
            history_limit=1,
            api_url="https://api.test",
            get_json=get_json,
            read_manifest=lambda url, size: manifests[url],
        )

        self.assertEqual(1, len(result))
        self.assertEqual("v1.0.0", result[0].version)
        self.assertEqual({"src/app.py": {"sha256": "abc"}}, result[0].files)
        self.assertEqual(
            [release_url, "https://assets.test/v2-index", "https://assets.test/v1-index"],
            requested,
        )


if __name__ == "__main__":
    unittest.main()
