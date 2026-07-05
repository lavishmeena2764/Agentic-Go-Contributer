"""Phase 5b: Final validation run (scoped then full)."""

from __future__ import annotations

from pathlib import Path
from typing import List

from loguru import logger

from go_contributor.config import ProjectProfile
from go_contributor.state import AgentState, ValidationResult
from go_contributor.tools.go_tools import run_build, run_fmt, run_lint, run_tests, run_vet


def run_validate(
    state: AgentState,
    profile: ProjectProfile,
    full: bool = True,
) -> AgentState:
    """Run build + vet + tests (scoped, then full) and record results."""
    repo_path = state.repo_path
    results: List[ValidationResult] = []

    # Build
    logger.info("[validate] go build ./...")
    out = run_build(repo_path)
    results.append(ValidationResult(
        phase="build",
        command="go build ./...",
        returncode=0 if out.startswith("BUILD OK") else 1,
        stdout=out, stderr="",
        passed=out.startswith("BUILD OK"),
    ))

    # Vet
    logger.info("[validate] go vet ./...")
    out = run_vet(repo_path)
    results.append(ValidationResult(
        phase="vet",
        command="go vet ./...",
        returncode=0 if out.startswith("VET OK") else 1,
        stdout=out, stderr="",
        passed=out.startswith("VET OK"),
    ))

    if not full:
        state.validation_results.extend(results)
        return state

    # Tests (scoped first, then full)
    if state.edited_files:
        pkgs = _infer_packages(state.repo_path, state.edited_files)
        if pkgs and pkgs != "./...":
            logger.info(f"[validate] Scoped tests: {pkgs}")
            out = run_tests(repo_path, pkgs)
            results.append(ValidationResult(
                phase="test_scoped",
                command=f"go test {pkgs}",
                returncode=0 if out.startswith("TESTS OK") else 1,
                stdout=out, stderr="",
                passed=out.startswith("TESTS OK"),
            ))

    # Full test suite
    logger.info("[validate] Full test suite …")
    out = run_tests(repo_path, "./...")
    results.append(ValidationResult(
        phase="test_full",
        command="go test ./...",
        returncode=0 if out.startswith("TESTS OK") else 1,
        stdout=out, stderr="",
        passed=out.startswith("TESTS OK"),
    ))

    state.validation_results.extend(results)

    # Write validation log
    if state.artifacts_dir:
        log_lines = []
        for r in results:
            status = "PASS" if r.passed else "FAIL"
            log_lines.append(f"## {r.command}  [{status}]\n{r.stdout}\n")
        (state.artifacts_dir / "validation.log").write_text("\n".join(log_lines), encoding="utf-8")

    passed = all(r.passed for r in results)
    logger.success(f"[validate] {'ALL CHECKS PASSED' if passed else 'SOME CHECKS FAILED'}")
    return state


def _infer_packages(repo_path: Path, edited_files: List[str]) -> str:
    """Infer Go package patterns from a list of edited files."""
    pkgs = set()
    for f in edited_files:
        p = Path(f)
        pkg_dir = str(p.parent)
        if pkg_dir == ".":
            pkgs.add(".")
        else:
            pkgs.add(f"./{pkg_dir}/...")
    if len(pkgs) == 1:
        return pkgs.pop()
    return "./..."
