"""Git tools: branch, diff, commit."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

from loguru import logger

from .base import ToolRegistry, ToolSpec


def _git(args: list, cwd: Path, check: bool = False) -> tuple[int, str, str]:
    cmd = ["git"] + args
    logger.debug(f"git {' '.join(args)}")
    result = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr}")
    return result.returncode, result.stdout, result.stderr


def create_branch(repo_path: Path, branch_name: str) -> str:
    rc, out, err = _git(["checkout", "-b", branch_name], repo_path)
    if rc != 0:
        # Branch may already exist
        rc2, _, _ = _git(["checkout", branch_name], repo_path)
        if rc2 != 0:
            return f"ERROR creating branch {branch_name}: {err}"
    return f"OK: on branch {branch_name}"


def get_diff(repo_path: Path) -> str:
    """Get the current diff (staged + unstaged) vs HEAD."""
    rc, out, err = _git(["diff", "HEAD"], repo_path)
    if not out.strip():
        # Try staged only
        rc, out, err = _git(["diff", "--cached"], repo_path)
    return out if out.strip() else "(no changes)"


def get_diff_from_base(repo_path: Path, base_commit: str) -> str:
    """Diff from the original base commit to now."""
    rc, out, err = _git(["diff", base_commit, "HEAD"], repo_path)
    if rc != 0:
        return get_diff(repo_path)
    return out if out.strip() else "(no changes from base)"


def stage_all(repo_path: Path) -> str:
    rc, out, err = _git(["add", "-A"], repo_path)
    return "OK: staged all changes" if rc == 0 else f"ERROR: {err}"


def commit(repo_path: Path, message: str) -> str:
    # Stage first
    _git(["add", "-A"], repo_path)
    rc, out, err = _git(["commit", "-m", message], repo_path)
    if rc != 0:
        if "nothing to commit" in err or "nothing to commit" in out:
            return "OK: nothing to commit"
        return f"ERROR committing: {err}"
    return f"OK: committed — {out.strip()}"


def get_current_branch(repo_path: Path) -> str:
    rc, out, _ = _git(["branch", "--show-current"], repo_path)
    return out.strip()


def get_head_commit(repo_path: Path) -> str:
    rc, out, _ = _git(["rev-parse", "HEAD"], repo_path)
    return out.strip()


def list_changed_files(repo_path: Path, base_commit: Optional[str] = None) -> list[str]:
    if base_commit:
        rc, out, _ = _git(["diff", "--name-only", base_commit, "HEAD"], repo_path)
    else:
        rc, out, _ = _git(["diff", "--name-only", "HEAD"], repo_path)
    return [f.strip() for f in out.splitlines() if f.strip()]


def register_git_tools(registry: ToolRegistry, repo_path: Path) -> None:
    registry.register(ToolSpec(
        name="get_diff",
        description="Get the current unified diff showing all changes made so far.",
        parameters={"type": "object", "properties": {}, "required": []},
        fn=lambda: get_diff(repo_path),
    ))

    registry.register(ToolSpec(
        name="stage_and_commit",
        description="Stage all changes and create a git commit with the given message.",
        parameters={
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "Commit message"},
            },
            "required": ["message"],
        },
        fn=lambda message: commit(repo_path, message),
        mutates=True,
    ))
