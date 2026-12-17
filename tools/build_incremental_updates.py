"""Build pyappify incremental update packages for a GitHub release.

The PyAppify Action creates the full Windows archive and its update index.
This post-processing step compares that archive with older releases and adds
pre-built incremental packages to the index.  The existing PyAppify updater
then downloads the patch matching the installed version before trying a
full package, so the desktop client needs no separate update implementation.

Usage:
    python tools/build_incremental_updates.py \
        --dist pyappify_dist \
        --index pyappify_dist/ok-spa-win32-Global-update.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import posixpath
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

LOGGER = logging.getLogger("incremental-updates")

PACKAGE_FILE = "pyappify-package.json"
CHANGES_FILE = "changes.json"
CHANGE_KEYS = ("added", "modified", "deleted", "added_dir", "deleted_dir")
USER_AGENT = "ok-spa-incremental-updates"
DEFAULT_HISTORY_LIMIT = 10
DEFAULT_API_URL = "https://api.github.com"
COPY_CHUNK = 1024 * 1024


class PatchBuildError(RuntimeError):
    """Raised when the release archives cannot produce a valid patch."""


@dataclass(frozen=True)
class Baseline:
    """Manifest of an older release that can be updated incrementally."""

    release: str
    version: str
    files: Mapping[str, Mapping[str, Any]]


@dataclass(frozen=True)
class FullPackage:
    """The current full archive and the manifest stored inside it."""

    archive_name: str
    manifest_name: str
    manifest: Mapping[str, Any]
    prefix: str


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(COPY_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_manifest(manifest: Any) -> Mapping[str, Any]:
    if not isinstance(manifest, dict):
        raise PatchBuildError("pyappify manifest is not a JSON object")
    files = manifest.get("files")
    if not isinstance(files, dict) or not all(isinstance(item, dict) for item in files.values()):
        raise PatchBuildError("pyappify manifest has no valid file table")
    if not isinstance(manifest.get("version"), str) or not manifest["version"]:
        raise PatchBuildError("pyappify manifest has no version")
    return manifest


def manifest_member(names: Iterable[str]) -> str:
    """Return the archive path of ``pyappify-package.json``."""

    candidates = []
    for name in names:
        parts = name.split("/")
        if (
            parts[-1] == PACKAGE_FILE
            and len(parts) in (4, 5)
            and parts[-4:-2] == ["data", "apps"]
        ):
            candidates.append(name)
    if len(candidates) != 1:
        raise PatchBuildError(
            "expected one pyappify manifest in data/apps/<app>/, found {}".format(len(candidates))
        )
    return candidates[0]


def read_full_package(archive: Path) -> FullPackage:
    """Read the current full archive and validate its embedded manifest."""

    if not archive.is_file():
        raise PatchBuildError("full package not found: {}".format(archive))
    try:
        with zipfile.ZipFile(archive) as package:
            name = manifest_member(package.namelist())
            manifest = _validate_manifest(json.loads(package.read(name).decode("utf-8-sig")))
    except (OSError, zipfile.BadZipFile, UnicodeError, ValueError) as error:
        raise PatchBuildError("cannot read full package {}: {}".format(archive, error)) from error
    return FullPackage(archive.name, name, manifest, name[: -len(PACKAGE_FILE)])


def diff_files(
    old_files: Mapping[str, Mapping[str, Any]],
    new_files: Mapping[str, Mapping[str, Any]],
) -> dict[str, list[str]]:
    """Describe the files and directories changed between two manifests."""

    added = sorted(rel for rel in new_files if rel not in old_files)
    modified = sorted(
        rel
        for rel, info in new_files.items()
        if rel in old_files and old_files[rel].get("sha256") != info.get("sha256")
    )
    deleted = sorted(rel for rel in old_files if rel not in new_files)

    def parents(rels: Iterable[str]) -> set[str]:
        result: set[str] = set()
        for rel in rels:
            parent = posixpath.dirname(rel)
            while parent:
                result.add(parent)
                parent = posixpath.dirname(parent)
        return result

    old_dirs, new_dirs = parents(old_files), parents(new_files)
    return {
        "added": added,
        "modified": modified,
        "deleted": deleted,
        "added_dir": sorted(new_dirs - old_dirs),
        "deleted_dir": sorted(old_dirs - new_dirs),
    }


def _safe_asset_part(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._") or "version"


def _patch_filename(index: Mapping[str, Any], baseline: Baseline) -> str:
    stem = "{app}-{platform}-{profile}".format(
        app=_safe_asset_part(str(index.get("app", "app"))),
        platform=_safe_asset_part(str(index.get("platform", "platform"))),
        profile=_safe_asset_part(str(index.get("profile", "default"))),
    )
    return "{}-patch-{}-from-{}.zip".format(
        stem,
        _safe_asset_part(str(index["version"])),
        _safe_asset_part(baseline.version),
    )


def _clone_zip_info(source: zipfile.ZipInfo) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(source.filename, source.date_time)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = source.create_system
    info.external_attr = source.external_attr
    info.comment = source.comment
    return info


def _build_patch(
    package: zipfile.ZipFile,
    full: FullPackage,
    baseline: Baseline,
    target: Path,
) -> dict[str, Any] | None:
    """Write one incremental zip; return its index entry, or None if not smaller."""

    changes = diff_files(baseline.files, full.manifest["files"])
    writes = changes["added"] + changes["modified"]
    archive_changes = {
        key: [full.prefix + rel for rel in changes[key]]
        for key in CHANGE_KEYS
    }
    entries = [full.manifest_name] + [full.prefix + rel for rel in writes]
    names = set(package.namelist())
    missing = [name for name in entries if name not in names]
    if missing:
        raise PatchBuildError("full package lacks manifest file {}".format(missing[0]))

    partial = target.with_name(target.name + ".tmp")
    try:
        with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as patch:
            patch.writestr(
                CHANGES_FILE,
                json.dumps(archive_changes, indent=2, ensure_ascii=False),
                compress_type=zipfile.ZIP_DEFLATED,
            )
            for name in entries:
                patch.writestr(_clone_zip_info(package.getinfo(name)), package.read(name))
        if partial.stat().st_size >= target.parent.joinpath(full.archive_name).stat().st_size:
            partial.unlink(missing_ok=True)
            return None
        os.replace(partial, target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise

    return {
        "from": baseline.version,
        "file": target.name,
        "size": target.stat().st_size,
        "sha256": sha256_file(target),
    }


def generate_incremental_updates(
    dist: Path,
    index_path: Path,
    baselines: Sequence[Baseline],
    *,
    log: logging.Logger = LOGGER,
) -> list[dict[str, Any]]:
    """Create patches for ``baselines`` and inject them into the update index."""

    index_path = index_path.resolve()
    dist = dist.resolve()
    try:
        index = json.loads(index_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise PatchBuildError("cannot read update index {}: {}".format(index_path, error)) from error
    if not isinstance(index, dict) or not isinstance(index.get("full"), dict):
        raise PatchBuildError("update index has no full package entry")
    if not isinstance(index.get("version"), str) or not index["version"]:
        raise PatchBuildError("update index has no version")

    full_entry = index["full"]
    archive_name = full_entry.get("file")
    if not isinstance(archive_name, str) or Path(archive_name).name != archive_name:
        raise PatchBuildError("update index has an invalid full package filename")
    archive = dist / archive_name
    full = read_full_package(archive)
    if full.manifest["version"] != index["version"]:
        raise PatchBuildError(
            "full package holds version {!r}, but update index declares {!r}".format(
                full.manifest["version"], index["version"]
            )
        )
    if full_entry.get("size") != archive.stat().st_size:
        raise PatchBuildError("full package size does not match the update index")
    if full_entry.get("sha256") != sha256_file(archive):
        raise PatchBuildError("full package SHA-256 does not match the update index")

    for old_patch in dist.glob(
        "{}-{}-{}-patch-*.zip".format(
            _safe_asset_part(str(index.get("app", "app"))),
            _safe_asset_part(str(index.get("platform", "platform"))),
            _safe_asset_part(str(index.get("profile", "default"))),
        )
    ):
        if old_patch.is_file():
            old_patch.unlink()

    deltas: list[dict[str, Any]] = []
    seen: set[str] = set()
    with zipfile.ZipFile(archive) as package:
        for baseline in baselines:
            if baseline.version in seen or baseline.version == index["version"]:
                continue
            seen.add(baseline.version)
            target = dist / _patch_filename(index, baseline)
            log.info("building %s (%s -> %s)", target.name, baseline.version, index["version"])
            delta = _build_patch(package, full, baseline, target)
            if delta is None:
                log.warning(
                    "skipping %s -> %s: the patch would not be smaller than the full package",
                    baseline.version,
                    index["version"],
                )
                continue
            deltas.append(delta)
            log.info("  %d bytes, sha256 %s", delta["size"], delta["sha256"])

    index["deltas"] = deltas
    temporary = index_path.with_name(index_path.name + ".tmp")
    try:
        temporary.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temporary, index_path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return deltas


def _http_get(url: str, token: str | None, timeout: float, accept: str) -> Any:
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    if token:
        headers["Authorization"] = "Bearer {}".format(token)
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=timeout)


def _http_json(url: str, token: str | None, timeout: float) -> Any:
    with _http_get(url, token, timeout, "application/json") as response:
        return json.load(response)


def _download_file(
    url: str,
    target: Path,
    token: str | None,
    timeout: float,
) -> None:
    with _http_get(url, token, timeout, "application/octet-stream") as response, target.open("wb") as sink:
        while chunk := response.read(COPY_CHUNK):
            sink.write(chunk)


def read_remote_manifest(
    url: str,
    size: int,
    *,
    timeout: float = 60,
    token: str | None = None,
    log: logging.Logger = LOGGER,
) -> Mapping[str, Any]:
    """Read only the manifest from a release full archive using range requests.

    GitHub release assets support ranges, so old baselines do not have to be
    downloaded in full.  Servers without range support fall back to a temporary
    full download.
    """

    try:
        from pyappify import package_range

        remote = package_range.RemoteFile(url, size, timeout, USER_AGENT)
        try:
            remote.prefetch([(max(0, size - package_range.TAIL_BYTES), size)])
            with zipfile.ZipFile(remote) as package:
                name = manifest_member(package.namelist())
                remote.prefetch(package_range.entry_spans(package, [name]))
                return _validate_manifest(json.loads(package.read(name).decode("utf-8-sig")))
        finally:
            remote.close()
    except Exception as error:  # noqa: BLE001 - any range failure falls back to a full download
        log.warning("range read of baseline manifest failed (%s); downloading the full archive", error)

    with tempfile.TemporaryDirectory(prefix="ok-spa-baseline-") as directory:
        archive = Path(directory) / "baseline.zip"
        try:
            _download_file(url, archive, token, timeout)
            return read_full_package(archive).manifest
        except (OSError, urllib.error.URLError, zipfile.BadZipFile, PatchBuildError) as fallback_error:
            raise PatchBuildError("cannot read baseline manifest from {}: {}".format(url, fallback_error)) from fallback_error


def collect_remote_baselines(
    repo: str,
    index_name: str,
    *,
    exclude_versions: Iterable[str] = (),
    history_limit: int = DEFAULT_HISTORY_LIMIT,
    token: str | None = None,
    api_url: str = DEFAULT_API_URL,
    timeout: float = 60,
    log: logging.Logger = LOGGER,
    get_json: Callable[[str], Any] | None = None,
    read_manifest: Callable[[str, int], Mapping[str, Any]] | None = None,
) -> list[Baseline]:
    """Collect manifests of recent releases that have a usable full package."""

    if history_limit <= 0:
        return []
    excluded = set(exclude_versions)
    get_json = get_json or (lambda url: _http_json(url, token, timeout))
    read_manifest = read_manifest or (
        lambda url, size: read_remote_manifest(url, size, timeout=timeout, token=token, log=log)
    )
    baselines: list[Baseline] = []
    seen: set[str] = set(excluded)
    api = api_url.rstrip("/")
    for page in range(1, 21):
        releases = get_json(
            "{}/repos/{}/releases?per_page=100&page={}".format(api, repo, page)
        )
        if not isinstance(releases, list) or not releases:
            break
        for release in releases:
            if not isinstance(release, dict) or release.get("draft"):
                continue
            tag = release.get("tag_name")
            if not isinstance(tag, str) or not tag or tag in seen:
                continue
            assets = {
                asset.get("name"): asset
                for asset in release.get("assets") or []
                if isinstance(asset, dict) and isinstance(asset.get("name"), str)
            }
            index_asset = assets.get(index_name)
            if not index_asset or not index_asset.get("browser_download_url"):
                continue
            try:
                index = get_json(index_asset["browser_download_url"])
                if not isinstance(index, dict) or index.get("version") != tag:
                    log.warning("skipping release %s: update index version does not match its tag", tag)
                    continue
                full = index.get("full") or {}
                full_asset = assets.get(full.get("file"))
                if not isinstance(full, dict) or not full_asset or not full_asset.get("browser_download_url"):
                    log.warning("skipping release %s: full package asset is missing", tag)
                    continue
                manifest = read_manifest(full_asset["browser_download_url"], int(full.get("size") or 0))
                manifest = _validate_manifest(manifest)
                if manifest["version"] != tag:
                    log.warning(
                        "skipping release %s: embedded package version is %s",
                        tag,
                        manifest["version"],
                    )
                    continue
            except (OSError, urllib.error.URLError, ValueError, KeyError, TypeError, PatchBuildError) as error:
                log.warning("skipping release %s: cannot read its update metadata (%s)", tag, error)
                continue
            seen.add(tag)
            baselines.append(Baseline(tag, manifest["version"], manifest["files"]))
            if len(baselines) >= history_limit:
                return baselines
        if len(releases) < 100:
            break
    return baselines


def _load_local_baseline(path: Path) -> Baseline:
    try:
        manifest = _validate_manifest(json.loads(path.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError) as error:
        raise PatchBuildError("cannot read baseline manifest {}: {}".format(path, error)) from error
    return Baseline(path.stem, manifest["version"], manifest["files"])


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True, help="directory containing PyAppify Action outputs")
    parser.add_argument("--index", type=Path, required=True, help="update index JSON inside --dist")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "yiboTvT/ok-spa"))
    parser.add_argument("--api-url", default=os.environ.get("GITHUB_API_URL", DEFAULT_API_URL))
    parser.add_argument("--token", default=os.environ.get("GITHUB_TOKEN"))
    parser.add_argument("--history-limit", type=int, default=DEFAULT_HISTORY_LIMIT)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument(
        "--baseline-manifest",
        type=Path,
        action="append",
        default=[],
        help="offline pyappify-package.json to use as a baseline instead of querying releases",
    )
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )
    try:
        dist = args.dist.resolve()
        index_path = args.index.resolve()
        index = json.loads(index_path.read_text(encoding="utf-8-sig"))
        archive = dist / index["full"]["file"]
        current = read_full_package(archive)
        if args.baseline_manifest:
            baselines = [_load_local_baseline(path.resolve()) for path in args.baseline_manifest]
        else:
            baselines = collect_remote_baselines(
                args.repo,
                index_path.name,
                exclude_versions={index["version"], current.manifest["version"]},
                history_limit=args.history_limit,
                token=args.token,
                api_url=args.api_url,
                timeout=args.timeout,
                log=LOGGER,
            )
        deltas = generate_incremental_updates(dist, index_path, baselines, log=LOGGER)
    except (OSError, ValueError, KeyError, PatchBuildError) as error:
        LOGGER.error("%s", error)
        return 1
    LOGGER.info("update index now contains %d incremental package(s)", len(deltas))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
