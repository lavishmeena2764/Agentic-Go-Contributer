"""Go toolchain tools: build, test, vet, fmt, lint."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Optional

from loguru import logger

from .base import ToolRegistry, ToolSpec


# ---------------------------------------------------------------------------
# Core runners
# ---------------------------------------------------------------------------

def _run_command(
    cmd: List[str],
    cwd: Path,
    timeout: int = 300,
    env: Optional[dict] = None,
) -> tuple[int, str, str]:
    """Run a shell command; return (returncode, stdout, stderr)."""
    logger.debug(f"Running: {' '.join(cmd)} in {cwd}")
    try:
        result = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
        return result.returncode, result.stdout or "", result.stderr or ""
    except subprocess.TimeoutExpired:
        return 1, "", f"Command timed out after {timeout}s: {' '.join(cmd)}"
    except FileNotFoundError as e:
        return 1, "", f"Command not found: {e}"


def run_build(repo_path: Path) -> str:
    rc, out, err = _run_command(["go", "build", "./..."], repo_path)
    if rc == 0:
        return "BUILD OK"
    return f"BUILD FAILED (exit {rc})\n{out}\n{err}".strip()


def run_vet(repo_path: Path) -> str:
    rc, out, err = _run_command(["go", "vet", "./..."], repo_path)
    if rc == 0:
        return "VET OK"
    return f"VET FAILED (exit {rc})\n{out}\n{err}".strip()


def run_tests(repo_path: Path, packages: Optional[str] = None, timeout: int = 240) -> str:
    if packages and packages != "./...":
        cmd = ["go", "test", "-v", "-count=1", packages]
    else:
        cmd = ["go", "test", "-v", "-count=1", "./..."]
    rc, out, err = _run_command(cmd, repo_path, timeout=timeout)
    combined = (out + "\n" + err).strip()
    if rc == 0:
        # Summarise: count PASS/FAIL
        pass_count = combined.count("--- PASS")
        fail_count = combined.count("--- FAIL")
        return f"TESTS OK ({pass_count} passed, {fail_count} failed)\n{combined[-2000:]}"
    return f"TESTS FAILED (exit {rc})\n{combined[-3000:]}"


def run_fmt(repo_path: Path, files: Optional[List[str]] = None) -> str:
    """Run goimports (falls back to gofmt) on modified files."""
    targets = files if files else ["."]
    # Try goimports first
    cmd_imp = ["goimports", "-w"] + targets
    rc, out, err = _run_command(cmd_imp, repo_path, timeout=60)
    if rc == 0:
        return f"FMT OK (goimports): {targets}"
    # Fallback to gofmt
    cmd_fmt = ["gofmt", "-w"] + targets
    rc2, out2, err2 = _run_command(cmd_fmt, repo_path, timeout=60)
    if rc2 == 0:
        return f"FMT OK (gofmt): {targets}"
    return f"FMT FAILED\n{err}\n{err2}"


def run_lint(repo_path: Path, config: Optional[str] = None) -> str:
    cmd = ["golangci-lint", "run", "--timeout=3m"]
    if config:
        cmd += [f"--config={config}"]
    rc, out, err = _run_command(cmd, repo_path, timeout=200)
    combined = (out + "\n" + err).strip()
    if rc == 0:
        return "LINT OK"
    return f"LINT FAILED (exit {rc})\n{combined[-2000:]}"


# ---------------------------------------------------------------------------
# Tool registrations
# ---------------------------------------------------------------------------

def register_go_tools(registry: ToolRegistry, repo_path: Path) -> None:
    registry.register(ToolSpec(
        name="run_build",
        description="Run 'go build ./...' in the repository. Returns build errors if any.",
        parameters={"type": "object", "properties": {}, "required": []},
        fn=lambda: run_build(repo_path),
    ))

    registry.register(ToolSpec(
        name="run_vet",
        description="Run 'go vet ./...' to catch common Go mistakes.",
        parameters={"type": "object", "properties": {}, "required": []},
        fn=lambda: run_vet(repo_path),
    ))

    registry.register(ToolSpec(
        name="run_tests",
        description=(
            "Run the Go test suite. Optionally scope to specific packages "
            "(e.g. './pkg/...' or './router'). Pass './...' for all packages."
        ),
        parameters={
            "type": "object",
            "properties": {
                "packages": {
                    "type": "string",
                    "description": "Package pattern, e.g. './...' or './router/...'",
                },
            },
            "required": [],
        },
        fn=lambda packages="./...": run_tests(repo_path, packages),
    ))

    registry.register(ToolSpec(
        name="run_fmt",
        description="Run goimports (or gofmt) to format modified Go files. Pass a list of file paths.",
        parameters={
            "type": "object",
            "properties": {
                "files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of .go file paths to format",
                },
            },
            "required": [],
        },
        fn=lambda files=None: run_fmt(repo_path, files),
    ))

    registry.register(ToolSpec(
        name="run_lint",
        description="Run golangci-lint on the repository. Returns lint findings.",
        parameters={"type": "object", "properties": {}, "required": []},
        fn=lambda: run_lint(repo_path),
    ))
