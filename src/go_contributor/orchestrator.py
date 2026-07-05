"""Main orchestrator: drives all phases in sequence."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from loguru import logger

from go_contributor.config import (
    ProjectProfile,
    Settings,
    infer_issue_number,
    infer_project_from_url,
    load_project_profile,
    load_settings,
)
from go_contributor.llm.base import create_client
from go_contributor.phases.ingest import run_ingest
from go_contributor.phases.localize import run_localize
from go_contributor.phases.plan import run_plan
from go_contributor.phases.edit import run_edit_loop
from go_contributor.phases.validate import run_validate
from go_contributor.phases.summarize import run_summarize
from go_contributor.state import AgentState
from go_contributor.tools.git_tools import create_branch, commit, get_diff_from_base


class Orchestrator:
    """Drives the full pipeline from issue URL to diff + PR summary."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        profile: Optional[ProjectProfile] = None,
    ) -> None:
        self.settings = settings or load_settings()
        self._profile = profile  # can be None; resolved from issue URL during run

    def run(
        self,
        issue_url: str,
        dry_run: bool = False,
        open_pr: bool = False,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        max_iters: Optional[int] = None,
    ) -> AgentState:
        """Execute the full pipeline. Returns final AgentState."""
        settings = self.settings
        if provider:
            settings.llm.provider = provider
        if model:
            settings.llm.model = model
        if max_iters:
            settings.budgets.max_iters = max_iters

        # Parse issue URL
        repo = infer_project_from_url(issue_url)
        issue_number = infer_issue_number(issue_url)

        # Resolve project profile
        profile = self._profile or _load_profile_for_repo(repo)

        # Build LLM clients
        llm = create_client(
            provider=settings.llm.provider,
            model=settings.llm.model,
            temperature=settings.llm.temperature,
        )
        # Use fast model for cheap phases if configured
        fast_llm = llm
        if settings.llm.fast_model and settings.llm.fast_model != settings.llm.model:
            try:
                fast_llm = create_client(
                    provider=settings.llm.provider,
                    model=settings.llm.fast_model,
                    temperature=settings.llm.temperature,
                )
            except Exception:
                fast_llm = llm

        # Init state
        state = AgentState(
            issue_url=issue_url,
            repo=repo,
            issue_number=issue_number,
            dry_run=dry_run,
        )

        # Prepare artifacts directory
        artifacts_dir = Path("runs") / state.run_id
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        state.artifacts_dir = artifacts_dir
        _setup_logging(artifacts_dir)

        logger.info(f"Run {state.run_id} — {repo}#{issue_number} — dry_run={dry_run}")

        try:
            # ── Phase 1: Ingest ──────────────────────────────────────────
            state = run_ingest(state, profile)

            # ── Phase 2: Repo Map ─────────────────────────────────────────
            from go_contributor.tools.repo_map import build_repo_map
            logger.info("[repo_map] Building symbol index …")
            state.repo_map = build_repo_map(state.repo_path)
            logger.success(f"[repo_map] {len(state.repo_map)} packages indexed")

            # ── Phase 3: Localize ─────────────────────────────────────────
            state = run_localize(state, profile, fast_llm)
            if not state.localized_files:
                logger.warning("Localization returned no files — stopping")
                return state

            # ── Phase 4: Plan ─────────────────────────────────────────────
            state = run_plan(state, profile, llm)
            if not state.scope_gate_passed:
                logger.warning(f"Scope gate rejected plan: {state.scope_gate_reason}")
                logger.warning("Stopping — issue may require human review.")
                return state

            if dry_run:
                logger.info("[dry-run] Skipping edit/validate phases")
                return state

            # ── Branch ────────────────────────────────────────────────────
            branch_name = f"fix/issue-{issue_number}"
            state.branch_name = branch_name
            create_branch(state.repo_path, branch_name)

            # ── Phase 5: Edit ⇄ Validate ───────────────────────────────────
            wall_clock_budget = settings.budgets.wall_clock_seconds
            t0 = time.time()
            state = run_edit_loop(state, profile, settings, llm)

            if time.time() - t0 > wall_clock_budget:
                logger.warning("[orchestrator] Wall-clock budget exceeded")

            # ── Final Validation ──────────────────────────────────────────
            state = run_validate(state, profile, full=True)

            # ── Capture diff ────────────────────────────────────────
            state.diff = get_diff_from_base(state.repo_path, state.base_commit)
            diff_file = artifacts_dir / "changes.diff"
            diff_file.write_text(state.diff, encoding="utf-8")

            # Guard: fail loudly if no code was actually changed
            if not state.diff.strip() or state.diff.strip() == "(no changes from base)":
                msg = (
                    f"Edit loop produced no code changes. "
                    f"edited_files={state.edited_files}. "
                    f"Check {artifacts_dir}/trace.jsonl for model behaviour."
                )
                logger.error(f"[orchestrator] {msg}")
                state.record_error(msg)
                return state

            logger.info(
                f"[orchestrator] Diff: {len(state.diff.splitlines())} lines "
                f"across {len(state.edited_files)} file(s)"
            )

            # ── Commit ────────────────────────────────────────────
            commit_msg = state.plan.get("commit_message", f"fix: address issue #{issue_number}")
            commit(state.repo_path, commit_msg)

            # ── Phase 6: Summarize ────────────────────────────────────────
            state = run_summarize(state, profile, llm)

            # ── Phase 7: Deliver ──────────────────────────────────────────
            if open_pr:
                _open_pr(state, profile)

            _print_summary(state, artifacts_dir)

        except KeyboardInterrupt:
            logger.warning("Interrupted by user")
        except Exception as exc:
            logger.exception(f"Pipeline failed: {exc}")
            state.record_error(str(exc))

        return state


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_profile_for_repo(repo: str) -> ProjectProfile:
    try:
        return load_project_profile(repo)
    except FileNotFoundError:
        # Create a minimal default profile
        from go_contributor.config import (
            ProjectCommands, ProjectConventions, ProjectProfile, ScopeGate
        )
        name = repo.split("/")[-1]
        return ProjectProfile(
            name=name,
            repo=repo,
            default_branch="main",
            commands=ProjectCommands(
                build=["go", "build", "./..."],
                test_all=["go", "test", "./..."],
                test_scoped=["go", "test", "{packages}"],
                vet=["go", "vet", "./..."],
                fmt=["gofmt", "-w", "{files}"],
            ),
            conventions=ProjectConventions(),
            scope_gate=ScopeGate(),
        )


def _setup_logging(artifacts_dir: Path) -> None:
    """Add a per-run JSONL trace log."""
    trace_path = artifacts_dir / "trace.jsonl"
    logger.add(
        str(trace_path),
        format="{time:ISO8601} | {level} | {message}",
        level="DEBUG",
        serialize=True,
        rotation=None,
    )


def _open_pr(state: AgentState, profile: ProjectProfile) -> None:
    try:
        from go_contributor.github.pr import PRCreator
        creator = PRCreator()
        creator.create_pr(
            repo=profile.repo,
            title=state.pr_title,
            body=state.pr_body,
            head=state.branch_name,
            base=profile.default_branch,
            draft=True,
        )
    except Exception as e:
        logger.error(f"Failed to open PR: {e}")


def _print_summary(state: AgentState, artifacts_dir: Path) -> None:
    from rich.console import Console
    from rich.table import Table

    console = Console()
    console.print(f"\n[bold green]✅ Run {state.run_id} complete[/bold green]")
    console.print(f"[bold]Issue:[/bold] {state.repo}#{state.issue_number} — {state.issue_title}")
    console.print(f"[bold]Branch:[/bold] {state.branch_name}")
    console.print(f"[bold]Elapsed:[/bold] {state.elapsed():.1f}s")

    table = Table(title="Validation Results")
    table.add_column("Check")
    table.add_column("Result")
    for r in state.validation_results:
        icon = "✅" if r.passed else "❌"
        table.add_row(r.command, f"{icon} {'PASS' if r.passed else 'FAIL'}")
    console.print(table)

    console.print(f"\n[bold]Artifacts:[/bold] {artifacts_dir}/")
    console.print(f"  changes.diff  — the patch")
    console.print(f"  pr.md         — PR title + body")
    console.print(f"  plan.md       — change plan")
    console.print(f"  localization.md — file selection rationale")
    console.print(f"  trace.jsonl   — full execution trace")
    if state.pr_title:
        console.print(f"\n[bold]PR Title:[/bold] {state.pr_title}")
