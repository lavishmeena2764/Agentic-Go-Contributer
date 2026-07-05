"""Phase 1: Ingest issue + clone/checkout repository."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional

from loguru import logger

from go_contributor.config import ProjectProfile, infer_issue_number
from go_contributor.github.issues import GitHubClient, format_issue_context
from go_contributor.state import AgentState


def run_ingest(
    state: AgentState,
    profile: ProjectProfile,
    repo_cache_dir: Optional[Path] = None,
) -> AgentState:
    """Fetch the GitHub issue and clone/update the repo."""
    logger.info(f"[ingest] Fetching issue #{state.issue_number} from {state.repo}")

    # 1. Fetch issue
    gh = GitHubClient()
    try:
        issue = gh.get_issue(state.repo, state.issue_number)
        comments_raw = gh.get_issue_comments(state.repo, state.issue_number)
    except Exception as e:
        state.record_error(f"Failed to fetch issue: {e}")
        logger.error(f"[ingest] GitHub fetch failed: {e}")
        raise

    state.issue_title = issue.get("title", "")
    state.issue_body = issue.get("body", "") or ""
    state.issue_labels = [l["name"] for l in issue.get("labels", [])]
    state.issue_comments = [c.get("body", "") for c in comments_raw]

    logger.info(f"[ingest] Issue: {state.issue_title!r}  labels={state.issue_labels}")

    # 2. Clone or update the repository
    cache_dir = repo_cache_dir or Path(os.environ.get("REPO_CACHE_DIR", "/tmp/go-contributor-repos"))
    cache_dir.mkdir(parents=True, exist_ok=True)

    repo_dir = cache_dir / profile.name
    if not repo_dir.exists():
        logger.info(f"[ingest] Cloning https://github.com/{state.repo} …")
        _git(["clone", f"https://github.com/{state.repo}.git", str(repo_dir)], cwd=cache_dir)
    else:
        logger.info(f"[ingest] Repo exists at {repo_dir}, fetching origin …")
        _git(["fetch", "origin"], cwd=repo_dir)

    # Checkout default branch
    _git(["checkout", profile.default_branch], cwd=repo_dir)
    _git(["reset", "--hard", f"origin/{profile.default_branch}"], cwd=repo_dir)

    state.repo_path = repo_dir
    rc, out, _ = _git_out(["rev-parse", "HEAD"], cwd=repo_dir)
    state.base_commit = out.strip()
    logger.info(f"[ingest] Base commit: {state.base_commit[:12]}")

    # 3. Read project meta-files
    for meta_file in ["CONTRIBUTING.md", "CONTRIBUTING.rst"]:
        p = repo_dir / meta_file
        if p.exists():
            state.contributing_md = p.read_text(encoding="utf-8", errors="replace")[:5000]
            break

    for tmpl in [".github/PULL_REQUEST_TEMPLATE.md", ".github/pull_request_template.md"]:
        p = repo_dir / tmpl
        if p.exists():
            state.pr_template = p.read_text(encoding="utf-8", errors="replace")[:3000]
            break

    go_mod = repo_dir / "go.mod"
    if go_mod.exists():
        state.go_mod = go_mod.read_text(encoding="utf-8", errors="replace")[:2000]

    logger.success(f"[ingest] Done — repo at {repo_dir}, commit {state.base_commit[:12]}")
    return state


def _git(args: list, cwd: Path) -> None:
    cmd = ["git"] + args
    result = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    if result.returncode != 0:
        logger.warning(f"git {' '.join(args)}: {result.stderr.strip()}")


def _git_out(args: list, cwd: Path):
    cmd = ["git"] + args
    result = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    return result.returncode, result.stdout, result.stderr
