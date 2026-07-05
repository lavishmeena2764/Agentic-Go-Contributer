"""Phase 6: Generate PR title and body."""

from __future__ import annotations

from loguru import logger
from pydantic import BaseModel, Field

from go_contributor.config import ProjectProfile
from go_contributor.llm.base import LLMClient, Message
from go_contributor.state import AgentState


class PRSummary(BaseModel):
    title: str = Field(description="PR title (under 72 chars); use conventional-commit prefix if appropriate")
    body: str = Field(description="Full PR body in markdown; include motivation, changes, testing, and Fixes #<n>")


def run_summarize(
    state: AgentState,
    profile: ProjectProfile,
    llm: LLMClient,
) -> AgentState:
    """Generate a PR title and body for the changes."""
    logger.info("[summarize] Generating PR summary …")

    diff = _get_diff(state)
    validation_summary = _format_validation(state)
    plan = state.plan

    system_prompt = _load_prompt("pr_summary")
    user_msg = f"""
## Repository: {profile.repo}
## Issue #{state.issue_number}: {state.issue_title}

### Issue Description
{state.issue_body[:1500]}

### Change Plan Summary
- Root cause: {plan.get('root_cause', '')}
- Approach: {plan.get('approach', '')}
- Suggested commit: {plan.get('commit_message', '')}

### Diff
```diff
{diff[:4000]}
```

### Validation Results
{validation_summary}

### PR Template (follow this structure if provided)
{state.pr_template[:1000] if state.pr_template else "(none)"}

### Conventions
- Commit style: {profile.conventions.commit_style}
- Fixes #: {state.issue_number}

Generate a clear, concise PR title and body.
The body must include a `Fixes #{state.issue_number}` line.
""".strip()

    result: PRSummary = llm.structured(
        messages=[Message(role="user", content=user_msg)],
        schema=PRSummary,
        system=system_prompt,
    )

    state.pr_title = result.title
    state.pr_body = result.body

    logger.success(f"[summarize] PR title: {state.pr_title!r}")

    # Write pr.md artifact
    if state.artifacts_dir:
        pr_md = f"# {state.pr_title}\n\n{state.pr_body}\n"
        (state.artifacts_dir / "pr.md").write_text(pr_md, encoding="utf-8")

    return state


def _get_diff(state: AgentState) -> str:
    if state.diff:
        return state.diff
    # Try reading from artifacts
    if state.artifacts_dir:
        diff_file = state.artifacts_dir / "changes.diff"
        if diff_file.exists():
            return diff_file.read_text(encoding="utf-8")
    return "(diff not available)"


def _format_validation(state: AgentState) -> str:
    if not state.validation_results:
        return "(no validation run)"
    lines = []
    for r in state.validation_results:
        icon = "✅" if r.passed else "❌"
        lines.append(f"{icon} `{r.command}`")
    return "\n".join(lines)


def _load_prompt(name: str) -> str:
    from pathlib import Path
    p = Path(__file__).parent.parent / "prompts" / f"{name}.md"
    return p.read_text(encoding="utf-8") if p.exists() else "You are an expert Go software engineer."
