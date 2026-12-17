"""Offline, read-only diagnosis of one game screenshot.

Usage:
    python tools/diagnose_screenshot.py screenshot.png
    python tools/diagnose_screenshot.py shot.png --mask uid --mask chat \
        --mask 0.0,0.0,0.2,0.1 --out reports/screenshot-diagnosis

It never reads the game, sends input or runs OCR.  Outputs a privacy-masked
preview and a JSON report under ``reports/screenshot-diagnosis/<stem>/``
(``reports/`` is git-ignored); the source screenshot is never modified.
Exit code 0 = frame usable; 2 = frame unusable (report still written).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.screenshot_diagnostic import (DEFAULT_MASKS, diagnose_file,  # noqa: E402
                                       masks_from_args, parse_region)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("screenshot", help="path to one screenshot image")
    parser.add_argument("--out", default=os.path.join("reports", "screenshot-diagnosis"),
                        help="output root (default: reports/screenshot-diagnosis)")
    parser.add_argument("--mask", action="append", default=None, metavar="NAME|X1,Y1,X2,Y2",
                        help="private area to mosaic in the preview: uid, chat, minimap, topbar "
                             "or a relative rectangle. Repeatable. Default: uid")
    parser.add_argument("--no-mask", action="store_true",
                        help="do not mask the preview (only for images without private data)")
    args = parser.parse_args(argv)
    try:
        regions = masks_from_args(args.mask, disable=args.no_mask)
    except ValueError as exc:
        parser.error(str(exc))
    path = os.path.abspath(args.screenshot)
    stem = os.path.splitext(os.path.basename(path))[0]
    out_dir = os.path.join(os.path.abspath(args.out), stem)
    try:
        report, masked_path, json_path = diagnose_file(path, out_dir, regions)
    except (OSError, ValueError) as exc:
        print(f"[FAILED] {exc}", file=sys.stderr)
        return 2
    print(f"result: {'usable' if report['usable'] else 'unusable'}")
    for line in report["findings"]:
        print(f"  {line}")
    if "error" in report:
        print(f"  error: {report['error']}")
    names = ", ".join(region[0] if region[0] != "custom" else
                      f"custom({region[1]},{region[2]},{region[3]},{region[4]})"
                      for region in regions) or "none"
    print(f"masked preview: {masked_path}  [regions: {names}]")
    print(f"report: {json_path}")
    if not report["usable"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
