"""Phase 5: Agentic edit ⇄ validate loop."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List

from loguru import logger

from go_contributor.config import ProjectProfile, Settings
from go_contributor.llm.base import LLMClient
from go_contributor.state import AgentState, ValidationResult
from go_contributor.tools.base import ToolRegistry
from go_contributor.tools.fs import register_fs_tools
from go_contributor.tools.git_tools import get_diff, list_changed_files
from go_contributor.tools.go_tools import register_go_tools, run_build, run_fmt, run_tests, run_vet
from go_contributor.tools.search import register_search_tools


def run_edit_loop(
    state: AgentState,
    profile: ProjectProfile,
    settings: Settings,
    llm: LLMClient,
) -> AgentState:
    """Agentic edit loop: LLM edits code, we validate, repeat until green or budget hit."""
    logger.info("[edit] Starting agentic edit loop")

    repo_path = state.repo_path
    max_iters = settings.budgets.max_iters
    wall_clock = settings.budgets.wall_clock_seconds

    # Build tool registry
    registry = ToolRegistry()
    register_fs_tools(registry, repo_path)
    register_search_tools(registry)
    register_go_tools(registry, repo_path)

    # Build initial prompt
    system_prompt = _load_prompt("edit")
    initial_msg = _build_initial_message(state, profile)

    logger.info("[edit] Entering tool-use loop …")
    loop_start = time.time()

    # Use the LLM's tool_loop if available (Gemini/Anthropic/OpenAI all have it)
    def tool_executor(name: str, args: Dict[str, Any]) -> str:
        result = registry.execute(name, args)
        # Track which files were edited; normalise to repo-relative paths
        if name in ("edit_file", "create_file") and "path" in args:
            raw = args["path"]
            try:
                rel = str(Path(raw).relative_to(repo_path))
            except ValueError:
                rel = raw  # already relative or unknown root — store as-is
            if rel not in state.edited_files:
                state.edited_files.append(rel)
        return result

    final_text = llm.tool_loop(
        system=system_prompt,
        initial_user_msg=initial_msg,
        tools=registry.schemas(),
        tool_executor=tool_executor,
        max_rounds=max_iters,
    )

    elapsed = time.time() - loop_start
    logger.info(f"[edit] Tool loop finished in {elapsed:.1f}s")

    if not state.edited_files:
        logger.warning(
            "[edit] Tool loop completed but NO files were edited. "
            "The model may have failed to call edit_file/create_file. "
            "Check trace.jsonl for the model's reasoning."
        )
    else:
        logger.info(f"[edit] Edited {len(state.edited_files)} file(s): {state.edited_files}")

    # Auto-format after edits (paths are now repo-relative, so prefix with repo_path)
    edited_go = [f for f in state.edited_files if f.endswith(".go")]
    if edited_go:
        logger.info(f"[edit] Auto-formatting {len(edited_go)} file(s) …")
        abs_files = [str(repo_path / f) for f in edited_go]
        run_fmt(repo_path, abs_files)

    return state


def _build_initial_message(state: AgentState, profile: ProjectProfile) -> str:
    plan = state.plan
    repo_path = state.repo_path

    files_str = "\n".join(
        f"- {f['path']}: {f['description']}"
        for f in plan.get("files", [])
    )

    contributing = ""
    if state.contributing_md:
        contributing = f"\n## CONTRIBUTING.md (excerpt)\n{state.contributing_md[:1000]}"

    # Pre-load the localized file contents so the model doesn't waste rounds reading them
    preloaded_sections = []
    for rel_path in state.localized_files[:5]:
        abs_path = repo_path / rel_path
        if abs_path.exists():
            try:
                content = abs_path.read_text(encoding="utf-8", errors="replace")
                # Cap each file at 3500 chars so we don't blow the context window
                if len(content) > 3500:
                    content = content[:3500] + "\n... (truncated — use read_file for the rest)"
                preloaded_sections.append(f"### {rel_path}\n```go\n{content}\n```")
            except Exception:
                pass
    preloaded = "\n\n".join(preloaded_sections) if preloaded_sections else "(none)"

    # Infer affected package for scoped test runs
    affected_pkg = "."
    plan_files = plan.get("files", [])
    if plan_files:
        from pathlib import Path as _P
        pkg_dirs = {str(_P(f["path"]).parent) for f in plan_files}
        if len(pkg_dirs) == 1:
            d = pkg_dirs.pop()
            affected_pkg = "." if d in ("", ".") else f"./{d}/..."

    return f"""
You are fixing GitHub issue #{state.issue_number} in {profile.repo}.

## Issue: {state.issue_title}
{state.issue_body[:1500]}

## Change Plan
**Root cause:** {plan.get("root_cause", "see files")}
**Approach:** {plan.get("approach", "")}

## Files to Change
{files_str}

## ⚠️  CRITICAL — Repository path
ALL file tool calls MUST use this absolute path as the base:
  {repo_path}

Examples:
  read_file(path="{repo_path}/flag_groups.go")
  edit_file(path="{repo_path}/flag_groups.go", ...)
  search_code(pattern="...", path="{repo_path}")

NEVER pass "." or a relative path — that resolves to the wrong directory.

## File contents (already loaded — do NOT re-read these)
{preloaded}
{contributing}

## Workflow — follow this order exactly
1. The files above are already loaded. Start editing immediately with edit_file or create_file.
2. After making at least one edit, run run_build to check for compile errors.
3. Fix any compile errors with additional edit_file calls, then build again.
4. Run run_tests with the affected package: run_tests(packages="{affected_pkg}")
   ↳ Do NOT run ./... — it is slow and wastes your tool-call budget.
5. Run run_vet once tests pass.
6. Only use search_code or read_file if you need context that is NOT in the pre-loaded files above.
7. Do NOT run any tests before making at least one edit_file call.

## Go conventions
- Error wrapping: fmt.Errorf("context: %w", err)
- New tests: table-driven, add cases to existing TestXxx functions when possible
- No new imports unless absolutely required
""".strip()


def _load_prompt(name: str) -> str:
    from pathlib import Path
    p = Path(__file__).parent.parent / "prompts" / f"{name}.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""
