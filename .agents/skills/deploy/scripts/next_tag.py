#!/usr/bin/env python3
"""Calculate the next stable or appended-beta release tag.

Stable tags are ``vMAJOR.MINOR`` or ``vMAJOR.MINOR.PATCH``.  Test builds keep
the latest stable version number and append ``betaN``: after ``v0.15`` they
are ``v0.15beta1``, ``v0.15beta2`` and so on.  Legacy tags such as
``v0.1.4-beta.1`` are ignored; their base version was never released.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass, field


STABLE_RE = re.compile(r"^v(\d+)\.(\d+)(?:\.(\d+))?$")
BETA_RE = re.compile(r"^v(\d+)\.(\d+)(?:\.(\d+))?beta([1-9]\d*)$")


@dataclass(frozen=True, order=True)
class Version:
    major: int
    minor: int
    patch: int
    # 2 for vMAJOR.MINOR, 3 for vMAJOR.MINOR.PATCH.  Not part of ordering.
    components: int = field(default=3, compare=False)

    def next(self) -> "Version":
        """Increment the last component that this tag format uses."""
        if self.components == 2:
            return Version(self.major, self.minor + 1, 0, 2)
        return Version(self.major, self.minor, self.patch + 1, 3)

    def tag(self) -> str:
        if self.components == 2:
            return f"v{self.major}.{self.minor}"
        return f"v{self.major}.{self.minor}.{self.patch}"


@dataclass(frozen=True)
class Beta:
    version: Version
    number: int


def repository_tags() -> list[str]:
    result = subprocess.run(
        ["git", "tag", "--list", "v*"],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.splitlines()


def remote_tags(remote: str) -> list[str]:
    result = subprocess.run(
        ["git", "ls-remote", "--refs", "--tags", remote, "refs/tags/v*"],
        check=True,
        capture_output=True,
        text=True,
    )
    return [
        ref.removeprefix("refs/tags/")
        for _, ref in (line.split("\t", 1) for line in result.stdout.splitlines())
    ]


def _version(major: str, minor: str, patch: str | None) -> Version:
    if patch is None:
        return Version(int(major), int(minor), 0, 2)
    return Version(int(major), int(minor), int(patch), 3)


def parse_tags(tags: list[str]) -> tuple[list[Version], list[Beta]]:
    stable: list[Version] = []
    betas: list[Beta] = []
    for raw in tags:
        tag = raw.strip()
        if match := STABLE_RE.fullmatch(tag):
            stable.append(_version(*match.groups()))
            continue
        if match := BETA_RE.fullmatch(tag):
            major, minor, patch, number = match.groups()
            betas.append(Beta(_version(major, minor, patch), int(number)))
    return stable, betas


def next_tag(channel: str, tags: list[str]) -> str:
    stable, betas = parse_tags(tags)
    if not stable:
        raise ValueError(
            "Cannot calculate a version tag without an existing stable "
            "vMAJOR.MINOR or vMAJOR.MINOR.PATCH tag."
        )

    latest_stable = max(stable)
    if channel == "release":
        return latest_stable.next().tag()
    if channel == "beta":
        same_base = [beta.number for beta in betas if beta.version == latest_stable]
        number = max(same_base) + 1 if same_base else 1
        return f"{latest_stable.tag()}beta{number}"
    raise ValueError(f"Unsupported channel: {channel}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("channel", choices=("release", "beta"))
    parser.add_argument(
        "--tag",
        action="append",
        dest="tags",
        help="Use an explicit existing tag instead of reading tags from the current git repository. Repeat as needed.",
    )
    parser.add_argument(
        "--remote",
        help="Include tag names published on this git remote, for example origin.",
    )
    args = parser.parse_args()

    try:
        tags = args.tags if args.tags is not None else repository_tags()
        if args.remote:
            tags.extend(remote_tags(args.remote))
        print(next_tag(args.channel, tags))
    except (subprocess.CalledProcessError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
