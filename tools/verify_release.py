"""Verify built release artifacts before they are uploaded.

Usage:
    python tools/verify_release.py --dist pyappify_dist \
        --index pyappify_dist/ok-spa-win32-Global-update.json [--expect-version v1.2.3]

Checks, without network access:
  * update index version (and, when given, that it equals --expect-version);
  * the full package exists, its size and SHA-256 match the index;
  * the full package is a readable zip whose embedded pyappify manifest has the
    index version, whose file table agrees with the archive (size + SHA-256 of
    every listed file) and contains no development/runtime artefacts
    (configs/, logs/, reports/, screenshots/, cache/, site/, .venv/, .git/,
    __pycache__/, *.pyc ...);
  * every incremental delta exists, matches its size/SHA-256, is a smaller
    readable zip holding changes.json for the target version and the target
    manifest.

Exit code 0 = all checks passed; 1 = at least one problem (listed on stdout).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.build_incremental_updates import (CHANGE_KEYS, PACKAGE_FILE, PatchBuildError,  # noqa: E402
                                             _validate_manifest, manifest_member)

FORBIDDEN_DIRS = frozenset({
    "configs", "logs", "reports", "screenshots", "cache", "site", "updates",
    ".venv", ".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
})
APP_OUTPUT_DIRS = frozenset({
    "configs", "logs", "reports", "screenshots", "cache", "site", "updates",
})
VENDORED_PACKAGES_PREFIX = "python/Lib/site-packages/"
FORBIDDEN_SUFFIXES = (".pyc", ".pyo")
_HEX64 = re.compile(r"[0-9a-fA-F]{64}")
_DRIVE = re.compile(r"^[A-Za-z]:")


@dataclass
class VerificationResult:
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    summary: list[str] = field(default_factory=list)

    @property
    def ok(self):
        return not self.problems


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def relative_path_problem(rel):
    """Return why ``rel`` is not a safe relative archive path, or None."""
    if not isinstance(rel, str) or not rel:
        return "path is empty or not a string"
    if "\\" in rel or rel.startswith("/") or _DRIVE.match(rel) or "\x00" in rel:
        return "path is not a clean relative posix path"
    parts = rel.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return "path contains an empty, '.' or '..' segment"
    return None


def forbidden_path(rel):
    """Return the offending part when ``rel`` names a development artefact."""
    parts = rel.split("/")
    vendored_package = rel.startswith(VENDORED_PACKAGES_PREFIX)
    for part in parts:
        if part in FORBIDDEN_DIRS:
            # Installed dependencies may legitimately ship modules named after
            # runtime output directories (for example opentelemetry/logs).
            # Keep rejecting tool caches and bytecode inside those packages.
            if vendored_package and part in APP_OUTPUT_DIRS:
                continue
            return part
    if parts[-1].lower().endswith(FORBIDDEN_SUFFIXES):
        return parts[-1]
    return None


def _safe_asset_name(name):
    return (isinstance(name, str) and name not in ("", ".", "..")
            and Path(name).name == name and "/" not in name and "\\" not in name)


def _check_file_entry(dist, entry, label, result, expected_version=None):
    """Check one index entry that names a zip in ``dist``; return (path, size) or None."""
    name = entry.get("file")
    if not _safe_asset_name(name):
        result.problems.append(f"{label}: invalid filename {name!r}")
        return None
    path = Path(dist) / name
    if not path.is_file():
        result.problems.append(f"{label}: {name} is missing from {dist}")
        return None
    size = path.stat().st_size
    if entry.get("size") != size:
        result.problems.append(
            f"{label}: {name} is {size} bytes but the update index says {entry.get('size')!r}")
    digest = sha256_file(path)
    if str(entry.get("sha256", "")).lower() != digest:
        result.problems.append(f"{label}: {name} SHA-256 {digest} does not match the update index")
    return path, size


def _verify_full_archive(archive, index_version, result):
    try:
        with zipfile.ZipFile(archive) as package:
            bad = package.testzip()
            if bad is not None:
                result.problems.append(f"full package: CRC check failed at {bad}")
            names = package.namelist()
            try:
                manifest_name = manifest_member(names)
            except PatchBuildError as exc:
                result.problems.append(f"full package: {exc}")
                return
            try:
                manifest = _validate_manifest(json.loads(package.read(manifest_name).decode("utf-8-sig")))
            except (ValueError, UnicodeError, PatchBuildError) as exc:
                result.problems.append(f"full package: invalid embedded manifest ({exc})")
                return
            if index_version and manifest["version"] != index_version:
                result.problems.append(
                    f"full package: embedded manifest version {manifest['version']!r} does not "
                    f"match the update index version {index_version!r}")
            files = manifest["files"]
            prefix = manifest_name[:-len(PACKAGE_FILE)]
            result.summary.append(f"full package: {archive.name}, {len(files)} listed files")
            name_set = set(names)
            for rel, info in files.items():
                bad_path = relative_path_problem(rel)
                if bad_path:
                    result.problems.append(f"full package: file table entry {rel!r}: {bad_path}")
                    continue
                offending = forbidden_path(rel)
                if offending:
                    result.problems.append(
                        f"full package: file table lists development artefact {rel!r} ({offending})")
                if not isinstance(info, dict):
                    result.problems.append(f"full package: file table entry {rel!r} is not an object")
                    continue
                size, sha = info.get("size"), info.get("sha256")
                if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                    result.problems.append(f"full package: {rel!r} has an invalid size {size!r}")
                    size = None
                if not isinstance(sha, str) or not _HEX64.fullmatch(sha):
                    result.problems.append(f"full package: {rel!r} has an invalid sha256 {sha!r}")
                    sha = None
                member = prefix + rel
                if member not in name_set:
                    result.problems.append(f"full package: listed file {rel!r} is missing from the archive")
                    continue
                data = package.read(member)
                if size is not None and len(data) != size:
                    result.problems.append(
                        f"full package: {rel!r} is {len(data)} bytes but the manifest says {size}")
                if sha is not None and sha256_bytes(data).lower() != sha.lower():
                    result.problems.append(f"full package: {rel!r} size/sha256 does not match its content")
            for name in names:
                if not name.startswith(prefix) or name == manifest_name:
                    continue
                rel = name[len(prefix):]
                bad_path = relative_path_problem(rel)
                if bad_path:
                    result.problems.append(f"full package: archive member {name!r}: {bad_path}")
                    continue
                offending = forbidden_path(rel)
                if offending:
                    result.problems.append(f"full package: archive contains development artefact {rel!r}")
                if rel not in files:
                    result.warnings.append(
                        f"full package: archive file {rel!r} is not listed in the embedded manifest")
    except zipfile.BadZipFile as exc:
        result.problems.append(f"full package: not a valid zip ({exc})")
    except (OSError, ValueError) as exc:
        result.problems.append(f"full package: cannot be verified ({exc})")


def _verify_delta(dist, delta, label, result, index_version, full_size):
    if not isinstance(delta, dict):
        result.problems.append(f"{label}: entry is not an object")
        return None
    from_version = delta.get("from")
    if not isinstance(from_version, str) or not from_version:
        result.problems.append(f"{label}: missing 'from' version")
    elif index_version and from_version == index_version:
        result.problems.append(f"{label}: 'from' version equals the target version")
    checked = _check_file_entry(dist, delta, label, result)
    if checked is None:
        return None
    path, size = checked
    if full_size is not None and size >= full_size:
        result.problems.append(
            f"{label}: patch ({size} bytes) is not smaller than the full package ({full_size} bytes)")
    try:
        with zipfile.ZipFile(path) as patch:
            bad = patch.testzip()
            if bad is not None:
                result.problems.append(f"{label}: CRC check failed at {bad}")
            names = patch.namelist()
            if "changes.json" not in names:
                result.problems.append(f"{label}: changes.json is missing")
            else:
                try:
                    changes = json.loads(patch.read("changes.json").decode("utf-8-sig"))
                except (ValueError, UnicodeError) as exc:
                    result.problems.append(f"{label}: changes.json is invalid ({exc})")
                else:
                    if not isinstance(changes, dict):
                        result.problems.append(f"{label}: changes.json is not an object")
                    else:
                        for key in CHANGE_KEYS:
                            value = changes.get(key, [])
                            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                                result.problems.append(
                                    f"{label}: changes.json[{key!r}] is not a list of paths")
            try:
                pmanifest_name = manifest_member(names)
            except PatchBuildError as exc:
                result.problems.append(f"{label}: {exc}")
                pmanifest_name = None
            if pmanifest_name is not None:
                try:
                    pmanifest = _validate_manifest(
                        json.loads(patch.read(pmanifest_name).decode("utf-8-sig")))
                except (ValueError, UnicodeError, PatchBuildError) as exc:
                    result.problems.append(f"{label}: invalid embedded manifest ({exc})")
                else:
                    if index_version and pmanifest["version"] != index_version:
                        result.problems.append(
                            f"{label}: patch manifest version {pmanifest['version']!r} does not "
                            f"match the update index version {index_version!r}")
    except zipfile.BadZipFile as exc:
        result.problems.append(f"{label}: not a valid zip ({exc})")
    except (OSError, ValueError) as exc:
        result.problems.append(f"{label}: cannot be verified ({exc})")
    return path.name


def verify_release(dist, index_path, expect_version=None):
    """Run every offline check and return a :class:`VerificationResult`."""
    result = VerificationResult()
    dist = Path(dist)
    index_path = Path(index_path)
    try:
        index = json.loads(index_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        result.problems.append(f"update index {index_path} is unreadable: {exc}")
        return result
    if not isinstance(index, dict):
        result.problems.append("update index is not a JSON object")
        return result
    version = index.get("version")
    if not isinstance(version, str) or not version:
        result.problems.append("update index has no version")
        version = None
    else:
        result.summary.append(f"update index version: {version}")
        if expect_version is not None and version != str(expect_version):
            result.problems.append(
                f"update index version {version!r} does not match the expected version "
                f"{str(expect_version)!r}")
    full_size = None
    full_name = None
    full_entry = index.get("full")
    if not isinstance(full_entry, dict):
        result.problems.append("update index has no full package entry")
    else:
        checked = _check_file_entry(dist, full_entry, "full package", result)
        if checked is not None:
            archive, full_size = checked
            full_name = archive.name
            _verify_full_archive(archive, version, result)
    deltas = index.get("deltas", [])
    if deltas is None:
        deltas = []
    if not isinstance(deltas, list):
        result.problems.append("update index 'deltas' is not a list")
        deltas = []
    seen_names = {full_name} if full_name else set()
    for position, delta in enumerate(deltas):
        label = f"delta[{position}]"
        name = _verify_delta(dist, delta, label, result, version, full_size)
        if name is None:
            continue
        if name in seen_names:
            result.problems.append(f"{label}: filename {name!r} is used more than once")
            continue
        seen_names.add(name)
        result.summary.append(f"delta: {name} ({delta.get('from')} -> {version})")
    result.summary.append(f"deltas checked: {len(deltas)}")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist", type=Path, required=True,
                        help="directory containing the built release artifacts")
    parser.add_argument("--index", type=Path, required=True, help="update index JSON")
    parser.add_argument("--expect-version", default=None,
                        help="exact version the index must declare (e.g. the release tag)")
    args = parser.parse_args(argv)
    result = verify_release(args.dist, args.index, expect_version=args.expect_version)
    for line in result.summary:
        print(f"  {line}")
    for warning in result.warnings:
        print(f"[WARN] {warning}")
    for problem in result.problems:
        print(f"[FAIL] {problem}")
    if result.ok:
        print(f"release artifacts verified: {len(result.summary)} item(s), "
              f"{len(result.warnings)} warning(s)")
        return 0
    print(f"release artifacts FAILED verification: {len(result.problems)} problem(s)")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
