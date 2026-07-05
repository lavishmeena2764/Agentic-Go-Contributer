"""Phase 3: Localize the issue to relevant files using retrieval + LLM ranking."""

from __future__ import annotations

from pathlib import Path
from typing import List

from loguru import logger
from pydantic import BaseModel, Field

from go_contributor.config import ProjectProfile
from go_contributor.llm.base import LLMClient, Message
from go_contributor.retrieval.lexical import retrieve_candidate_files
from go_contributor.state import AgentState


# ---------------------------------------------------------------------------
# Structured output schema
# ---------------------------------------------------------------------------

class FileRanking(BaseModel):
    path: str = Field(description="Repo-relative file path")
    relevance: str = Field(description="high | medium | low")
    rationale: str = Field(description="1-2 sentence explanation of why this file is relevant")


class LocalizationResult(BaseModel):
    selected_files: List[FileRanking] = Field(
        description="Files most relevant to the issue, ordered by relevance"
    )
    summary: str = Field(description="Brief summary of what needs to change and where")


# ---------------------------------------------------------------------------
# Phase
# ---------------------------------------------------------------------------

def run_localize(
    state: AgentState,
    profile: ProjectProfile,
    llm: LLMClient,
    top_k: int = 20,
) -> AgentState:
    """Use lexical retrieval + LLM to find the files most relevant to the issue."""
    logger.info("[localize] Retrieving candidate files …")

    candidates = retrieve_candidate_files(
        repo_path=state.repo_path,
        issue_title=state.issue_title,
        issue_body=state.issue_body,
        issue_comments=state.issue_comments,
        top_k=top_k,
    )

    if not candidates:
        logger.warning("[localize] No candidate files found via retrieval")
        state.record_error("Localization: no candidate files retrieved")
        return state

    logger.info(f"[localize] {len(candidates)} candidate files retrieved")

    # Build context for LLM
    candidates_text = _format_candidates(candidates)
    issue_text = _format_issue(state)

    system_prompt = _load_prompt("localize")
    user_msg = f"""
## Issue
{issue_text}

## Repository
{profile.repo} — {profile.conventions.tests} tests, commit style: {profile.conventions.commit_style}

## Candidate Files (ranked by keyword match score)
{candidates_text}

Select the MINIMAL set of files that need to change to fix this issue.
Focus on implementation files; include test files only if tests need updating.
Exclude files that are merely background context.
""".strip()

    logger.info("[localize] Asking LLM to rank files …")
    result: LocalizationResult = llm.structured(
        messages=[Message(role="user", content=user_msg)],
        schema=LocalizationResult,
        system=system_prompt,
    )

    # Filter to high/medium relevance
    relevant = [f for f in result.selected_files if f.relevance in ("high", "medium")]
    if not relevant:
        relevant = result.selected_files[:5]

    state.localized_files = [f.path for f in relevant]
    state.localization_rationale = {f.path: f.rationale for f in relevant}

    logger.success(f"[localize] Selected {len(state.localized_files)} files: {state.localized_files}")

    # Write localization.md artifact
    if state.artifacts_dir:
        _write_localization_md(state, result)

    return state


def _format_candidates(candidates) -> str:
    lines = []
    for rel_path, score, snippet in candidates:
        lines.append(f"\n### {rel_path}  (score: {score})")
        if snippet:
            lines.append(f"```go\n{snippet[:1500]}\n```")
    return "\n".join(lines)


def _format_issue(state: AgentState) -> str:
    parts = [
        f"**Title:** {state.issue_title}",
        f"**Labels:** {', '.join(state.issue_labels)}",
        "",
        state.issue_body[:3000],
    ]
    if state.issue_comments:
        parts.append("\n**Top comment:**")
        parts.append(state.issue_comments[0][:1000])
    return "\n".join(parts)


def _write_localization_md(state: AgentState, result: LocalizationResult) -> None:
    lines = [
        f"# Localization — Issue #{state.issue_number}\n",
        f"**Summary:** {result.summary}\n",
        "## Selected Files\n",
    ]
    for f in result.selected_files:
        lines.append(f"### `{f.path}`")
        lines.append(f"- **Relevance:** {f.relevance}")
        lines.append(f"- **Rationale:** {f.rationale}\n")
    (state.artifacts_dir / "localization.md").write_text("\n".join(lines), encoding="utf-8")


def _load_prompt(name: str) -> str:
    from pathlib import Path as P
    prompt_path = P(__file__).parent.parent / "prompts" / f"{name}.md"
    if prompt_path.exists():
        return prompt_path.read_text(encoding="utf-8")
    return "You are an expert Go software engineer helping to fix a GitHub issue."
