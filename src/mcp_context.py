"""Identify work that runs on behalf of the local MCP debugging channel.

MCP probes share the task executor with normal automation.  They may inspect
the target, but preparing a probe must not become a reason to bring the game
forward or restore its window.  Keep the recognition in one place because the
job name is used for screenshot jobs while task jobs also carry an MCP owner.
"""

from __future__ import annotations


MCP_PREFIX = "mcp:"


def _has_mcp_prefix(value) -> bool:
    return isinstance(value, str) and value.startswith(MCP_PREFIX)


def is_mcp_execution(executor) -> bool:
    """Return whether ``executor`` is currently preparing or running MCP work."""
    if executor is None:
        return False
    owner = getattr(executor, "exclusive_owner", None)
    if owner is None:
        owner = getattr(executor, "_exclusive_owner", None)
    if _has_mcp_prefix(owner):
        return True
    job = getattr(executor, "current_job", None)
    if job is None:
        return False
    return _has_mcp_prefix(getattr(job, "owner", None)) or _has_mcp_prefix(
        getattr(job, "name", None)
    )
