"""Small, fail-closed reporting layer for the one-click daily task.

The game-specific work stays in the individual task modules.  This module only
records what happened, decides the aggregate status, and writes bounded,
machine-readable reports.  It intentionally has no device or task imports.
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
import uuid

REPORT_SCHEMA = 1
REPORT_RETENTION = 30
REPORT_NAME = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{8}\.json$")


@dataclass
class ModuleResult:
    """One enabled daily module, including whether it left the game safe."""

    module: str
    status: str
    success: bool
    outcome: str | None = None
    returned_home: bool | None = None
    claim_confirmed: bool = False
    notes: list[str] = field(default_factory=list)
    report: str = ""
    # Per-step final states for a module that runs several steps (rewards,
    # extras).  Empty for single-step modules; readers fall back to ``status``.
    steps: dict[str, str] = field(default_factory=dict)
    # Per-step explanations for failed/partial/skipped outcomes; surfaced as
    # hover text beside the step title.  Successful steps need no explanation.
    reasons: dict[str, str] = field(default_factory=dict)

    def as_dict(self):
        return asdict(self)


def aggregate_status(results, *, cancelled=False):
    """A daily run succeeds only when every module finished and returned home."""
    if cancelled:
        return "stopped"
    if not results:
        return "failed"
    if any(result.status == "stopped" for result in results):
        return "stopped"
    if any(result.status == "blocked" for result in results):
        return "blocked"
    if any(result.status == "failed" for result in results):
        return "failed"
    if any(result.status == "partial" for result in results):
        return "partial"
    if all(result.status == "completed" and result.success for result in results):
        return "completed"
    return "failed"


def build_report(*, run_id, started_at, finished_at, duration_seconds, results, message="",
                 task_name="AutoDailyTask", cancelled=False):
    """Build a JSON-safe report; never include raw frames, OCR boxes, or UIDs."""
    status = aggregate_status(results, cancelled=cancelled)
    return {
        "schema": REPORT_SCHEMA,
        "task": task_name,
        "run_id": run_id,
        "started_at": started_at.isoformat(timespec="seconds"),
        "finished_at": finished_at.isoformat(timespec="seconds"),
        "duration_seconds": round(max(0.0, float(duration_seconds)), 3),
        "status": status,
        "success": status == "completed",
        "message": message,
        "modules": [result.as_dict() for result in results],
    }


def report_filename(started_at, run_id):
    """Return a collision-resistant, sortable filename for one run."""
    if not re.fullmatch(r"[0-9a-f]{8}", run_id):
        raise ValueError("run_id must be eight lowercase hexadecimal characters")
    return f"{started_at.strftime('%Y%m%d-%H%M%S')}-{run_id}.json"


def write_report(report, directory, *, filename=None, keep=REPORT_RETENTION):
    """Atomically write a report, then prune only files created by this task."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    filename = filename or report_filename(
        datetime.fromisoformat(report["started_at"]), report["run_id"],
    )
    target = directory / filename
    temporary = directory / f".{filename}.{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()
    if keep > 0:
        reports = sorted(
            (path for path in directory.iterdir()
             if path.is_file() and REPORT_NAME.fullmatch(path.name)),
            key=lambda path: path.name, reverse=True,
        )
        for old in reports[keep:]:
            old.unlink()
    return target
