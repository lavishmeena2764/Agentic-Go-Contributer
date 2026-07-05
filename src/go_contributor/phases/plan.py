"""Phase 4: Produce a structured change plan and run the scope gate."""

from __future__ import annotations

from typing import List, Optional

from loguru import logger
from pydantic import BaseModel, Field

from go_contributor.config import ProjectProfile, ScopeGate
from go_contributor.llm.base import LLMClient, Message
from go_contributor.state import AgentState


# ---------------------------------------------------------------------------
# Structured plan schema
# ---------------------------------------------------------------------------

class FileChange(BaseModel):
    path: str
    description: str = Field(description="What changes in this file and why")
    estimated_lines: int = Field(default=20, description="Rough lines changed")


class ChangePlan(BaseModel):
    approach: str = Field(description="High-level explanation of the fix approach")
    root_cause: str = Field(description="Root cause of the issue as understood from the code")
    files: List[FileChange] = Field(description="Files to change and what changes")
    new_test_description: Optional[str] = Field(
        default=None,
        description="Description of new/updated tests to add"
    )
    risks: List[str] = Field(default_factory=list, description="Potential risks or gotchas")
    commit_message: str = Field(description="Proposed commit message following project conventions")


# ---------------------------------------------------------------------------
# Scope gate
# ---------------------------------------------------------------------------

def check_scope_gate(plan: ChangePlan, gate: ScopeGate) -> tuple[bool, str]:
    """Return (passed, reason)."""
    # Too many files
    if len(plan.files) > gate.max_files:
        return False, f"Plan changes {len(plan.files)} files (max {gate.max_files})"

    # Too many estimated lines
    total_lines = sum(f.estimated_lines for f in plan.files)
    if total_lines > gate.max_changed_lines:
        return False, f"Plan estimates ~{total_lines} changed lines (max {gate.max_changed_lines})"

    # Forbidden patterns
    all_text = " ".join([
        plan.approach, plan.root_cause,
        " ".join(f.path for f in plan.files),
    ]).lower()
    for pat in gate.forbid_patterns:
        if pat.lower() in all_text:
            return False, f"Plan involves forbidden pattern: {pat!r}"

    return True, "OK"


# ---------------------------------------------------------------------------
# Phase
# ---------------------------------------------------------------------------

def run_plan(
    state: AgentState,
    profile: ProjectProfile,
    llm: LLMClient,
) -> AgentState:
    """Ask the LLM for a structured change plan, then apply the scope gate."""
    logger.info("[plan] Generating change plan …")

    # Read localized file contents for context
    file_contexts = []
    for rel_path in state.localized_files[:8]:  # cap context
        abs_path = state.repo_path / rel_path
        if abs_path.exists():
            content = abs_path.read_text(encoding="utf-8", errors="replace")
            file_contexts.append(f"\n### {rel_path}\n```go\n{content[:3000]}\n```")

    system_prompt = _load_prompt("plan")
    user_msg = f"""
## Issue #{state.issue_number}: {state.issue_title}

{state.issue_body[:2000]}

## Repository: {profile.repo}
- Commit style: {profile.conventions.commit_style}
- Test style: {profile.conventions.tests}
- Dependency policy: {profile.conventions.dependencies}

## Relevant Files
{"".join(file_contexts)}

## Localization Summary
{state.localization_rationale}

Produce a MINIMAL, focused change plan. Prefer the simplest fix.
Do NOT add features beyond what the issue requests.
If the issue requires a test, describe it; if existing tests suffice, say so.
""".strip()

    plan: ChangePlan = llm.structured(
        messages=[Message(role="user", content=user_msg)],
        schema=ChangePlan,
        system=system_prompt,
    )

    # Scope gate
    passed, reason = check_scope_gate(plan, profile.scope_gate)
    state.scope_gate_passed = passed
    state.scope_gate_reason = reason
    state.plan = plan.model_dump()

    if not passed:
        logger.warning(f"[plan] Scope gate REJECTED: {reason}")
    else:
        logger.success(f"[plan] Scope gate passed. Approach: {plan.approach[:80]}")

    # Write plan.md artifact
    if state.artifacts_dir:
        _write_plan_md(state, plan, passed, reason)

    return state


def _write_plan_md(state, plan: ChangePlan, passed: bool, reason: str) -> None:
    gate_icon = "✅" if passed else "❌"
    lines = [
        f"# Change Plan — Issue #{state.issue_number}\n",
        f"## Scope Gate: {gate_icon} {reason}\n",
        f"## Root Cause\n{plan.root_cause}\n",
        f"## Approach\n{plan.approach}\n",
        f"## Files to Change\n",
    ]
    for f in plan.files:
        lines.append(f"- **{f.path}** (~{f.estimated_lines} lines): {f.description}")
    if plan.new_test_description:
        lines.append(f"\n## Tests\n{plan.new_test_description}")
    if plan.risks:
        lines.append(f"\n## Risks")
        for r in plan.risks:
            lines.append(f"- {r}")
    lines.append(f"\n## Commit Message\n```\n{plan.commit_message}\n```")
    (state.artifacts_dir / "plan.md").write_text("\n".join(lines), encoding="utf-8")


def _load_prompt(name: str) -> str:
    from pathlib import Path
    p = Path(__file__).parent.parent / "prompts" / f"{name}.md"
    return p.read_text(encoding="utf-8") if p.exists() else "You are an expert Go software engineer."
