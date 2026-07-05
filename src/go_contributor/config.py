"""Configuration models loaded from YAML + environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

import yaml
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------

class LLMConfig(BaseModel):
    provider: str = "gemini"
    model: str = "gemini-2.5-pro"
    fast_model: str = "gemini-2.5-flash"
    temperature: float = 0.0


class BudgetsConfig(BaseModel):
    max_iters: int = 15
    wall_clock_seconds: int = 1200


class RetrievalConfig(BaseModel):
    use_embeddings: bool = False


class SandboxConfig(BaseModel):
    use_docker: bool = False


class ScopeGate(BaseModel):
    max_files: int = 8
    max_changed_lines: int = 250
    forbid_patterns: List[str] = Field(default_factory=list)


class ProjectCommands(BaseModel):
    build: List[str]
    test_all: List[str]
    test_scoped: List[str]
    vet: List[str]
    fmt: List[str]
    lint: Optional[List[str]] = None


class ProjectConventions(BaseModel):
    commit_style: str = "conventional"
    tests: str = "table-driven"
    error_wrapping: str = "fmt.Errorf"
    dependencies: str = "minimal"
    notes_file: str = ""


class ProjectProfile(BaseModel):
    name: str
    repo: str
    default_branch: str = "main"
    commands: ProjectCommands
    conventions: ProjectConventions = Field(default_factory=ProjectConventions)
    scope_gate: ScopeGate = Field(default_factory=ScopeGate)


# ---------------------------------------------------------------------------
# Top-level settings
# ---------------------------------------------------------------------------

class Settings(BaseModel):
    llm: LLMConfig = Field(default_factory=LLMConfig)
    budgets: BudgetsConfig = Field(default_factory=BudgetsConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------

_CONFIG_ROOT = Path(__file__).parent.parent.parent / "config"


def load_settings(path: Optional[Path] = None) -> Settings:
    """Load global settings from YAML, then override with env vars."""
    p = path or (_CONFIG_ROOT / "settings.yaml")
    data: dict = {}
    if p.exists():
        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

    # Env overrides
    if os.getenv("LLM_PROVIDER"):
        data.setdefault("llm", {})["provider"] = os.environ["LLM_PROVIDER"]
    if os.getenv("LLM_MODEL"):
        data.setdefault("llm", {})["model"] = os.environ["LLM_MODEL"]

    return Settings.model_validate(data)


def load_project_profile(name_or_repo: str, path: Optional[Path] = None) -> ProjectProfile:
    """Load a project profile by short name (e.g. 'gin') or 'owner/repo'."""
    projects_dir = path or (_CONFIG_ROOT / "projects")

    # Try short name first
    candidate = projects_dir / f"{name_or_repo}.yaml"
    if not candidate.exists():
        # Try matching by repo field
        for f in projects_dir.glob("*.yaml"):
            data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            if data.get("repo") == name_or_repo:
                candidate = f
                break
        else:
            raise FileNotFoundError(
                f"No project profile found for '{name_or_repo}'. "
                f"Available profiles: {[f.stem for f in projects_dir.glob('*.yaml')]}"
            )

    with open(candidate, encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return ProjectProfile.model_validate(data)


def infer_project_from_url(issue_url: str) -> str:
    """Extract 'owner/repo' from a GitHub issue URL."""
    # https://github.com/owner/repo/issues/123
    parts = issue_url.rstrip("/").split("/")
    try:
        idx = parts.index("github.com")
        return f"{parts[idx+1]}/{parts[idx+2]}"
    except (ValueError, IndexError):
        raise ValueError(f"Cannot parse GitHub issue URL: {issue_url!r}")


def infer_issue_number(issue_url: str) -> int:
    """Extract issue number from a GitHub issue URL."""
    parts = issue_url.rstrip("/").split("/")
    try:
        return int(parts[-1])
    except (ValueError, IndexError):
        raise ValueError(f"Cannot parse issue number from URL: {issue_url!r}")
