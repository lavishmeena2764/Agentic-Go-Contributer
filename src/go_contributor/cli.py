"""CLI entrypoint using Typer."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import typer
from loguru import logger
from rich.console import Console

app = typer.Typer(
    name="go-contributor",
    help="Agentic AI contributor for open-source Go projects.",
    add_completion=False,
)
console = Console()


def _configure_logging(verbose: bool = False) -> None:
    logger.remove()
    level = "DEBUG" if verbose else "INFO"
    logger.add(
        sys.stderr,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}",
        level=level,
        colorize=True,
    )


@app.command()
def run(
    issue: str = typer.Option(..., "--issue", "-i", help="GitHub issue URL or number (requires --repo)"),
    repo: Optional[str] = typer.Option(None, "--repo", "-r", help="Override repo (owner/repo)"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Ingest + localize + plan only; no edits"),
    open_pr: bool = typer.Option(False, "--open-pr", help="Open a draft PR after completing (needs GITHUB_TOKEN)"),
    provider: Optional[str] = typer.Option(None, "--provider", help="LLM provider: gemini|anthropic|openai|local"),
    model: Optional[str] = typer.Option(None, "--model", help="LLM model ID"),
    max_iters: Optional[int] = typer.Option(None, "--max-iters", help="Override max edit iterations"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Debug logging"),
    config_path: Optional[Path] = typer.Option(None, "--config", help="Path to settings.yaml"),
) -> None:
    """Run the agentic contributor on a GitHub issue."""
    _configure_logging(verbose)

    # Load .env if present
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    # Normalise issue URL
    issue_url = issue
    if issue.isdigit():
        if not repo:
            console.print("[red]--repo is required when --issue is a number[/red]")
            raise typer.Exit(1)
        issue_url = f"https://github.com/{repo}/issues/{issue}"
    elif repo and "github.com" not in issue:
        issue_url = f"https://github.com/{repo}/issues/{issue}"

    from go_contributor.config import load_settings
    from go_contributor.orchestrator import Orchestrator

    settings = load_settings(config_path)
    orch = Orchestrator(settings=settings)

    state = orch.run(
        issue_url=issue_url,
        dry_run=dry_run,
        open_pr=open_pr,
        provider=provider,
        model=model,
        max_iters=max_iters,
    )

    if state.errors:
        console.print(f"[yellow]Errors encountered:[/yellow]")
        for e in state.errors:
            console.print(f"  - {e}")
        raise typer.Exit(1)


@app.command()
def list_projects() -> None:
    """List available project profiles."""
    _configure_logging()
    from pathlib import Path as P
    import yaml

    projects_dir = P("config/projects")
    if not projects_dir.exists():
        console.print("[red]config/projects/ not found. Run from the repo root.[/red]")
        raise typer.Exit(1)

    console.print("[bold]Available project profiles:[/bold]")
    for f in sorted(projects_dir.glob("*.yaml")):
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        console.print(f"  [green]{f.stem}[/green]  →  {data.get('repo', '?')}  (branch: {data.get('default_branch', 'main')})")


@app.command()
def show_run(
    run_id: str = typer.Argument(..., help="Run ID (directory name under runs/)"),
) -> None:
    """Display artifacts from a previous run."""
    _configure_logging()
    run_dir = Path("runs") / run_id
    if not run_dir.exists():
        console.print(f"[red]Run not found: {run_dir}[/red]")
        raise typer.Exit(1)

    for fname in ["pr.md", "plan.md", "localization.md"]:
        p = run_dir / fname
        if p.exists():
            console.rule(fname)
            console.print(p.read_text(encoding="utf-8"))


if __name__ == "__main__":
    app()
