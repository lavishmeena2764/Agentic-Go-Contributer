"""Search tools: ripgrep text search and symbol search."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional


def ripgrep_search(
    pattern: str,
    path: str,
    file_glob: Optional[str] = None,
    context_lines: int = 3,
    max_results: int = 50,
    case_sensitive: bool = False,
) -> str:
    """Run ripgrep and return formatted matches."""
    cmd = ["rg", "--line-number", "--no-heading", "--color=never"]
    if not case_sensitive:
        cmd.append("--ignore-case")
    if context_lines > 0:
        cmd += [f"--context={context_lines}"]
    if file_glob:
        cmd += ["--glob", file_glob]
    cmd += [pattern, path]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        output = result.stdout or ""
        if not output.strip():
            return f"No matches for pattern: {pattern!r} in {path}"
        lines = output.splitlines()
        if len(lines) > max_results * 5:
            lines = lines[: max_results * 5]
            output = "\n".join(lines) + f"\n... (truncated at {max_results * 5} lines)"
        return output
    except FileNotFoundError:
        return "ERROR: ripgrep (rg) not installed. Install it: https://github.com/BurntSushi/ripgrep#installation"
    except subprocess.TimeoutExpired:
        return f"ERROR: ripgrep timed out searching {path}"


def symbol_search(pattern: str, path: str, lang: str = "go") -> str:
    """Search for function/type/var definitions using ripgrep with Go-aware patterns."""
    # Build a pattern that matches common Go declaration forms
    go_patterns = [
        rf"^func\s.*{pattern}",
        rf"^type\s+{pattern}",
        rf"^var\s+{pattern}",
        rf"^const\s+{pattern}",
    ]
    combined = "|".join(go_patterns)
    return ripgrep_search(combined, path, file_glob="*.go", context_lines=2, case_sensitive=False)


def search_tool_fn(pattern: str, path: str, file_glob: Optional[str] = None, context_lines: int = 3) -> str:
    return ripgrep_search(pattern, path, file_glob=file_glob, context_lines=context_lines)


def symbol_tool_fn(symbol: str, path: str) -> str:
    return symbol_search(symbol, path)


from .base import ToolRegistry, ToolSpec


def register_search_tools(registry: ToolRegistry) -> None:
    registry.register(ToolSpec(
        name="search_code",
        description=(
            "Search for a text pattern in the repository using ripgrep. "
            "Returns matching lines with file paths and line numbers. "
            "Use this to find where a symbol, error message, or pattern appears."
        ),
        parameters={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Regex or literal pattern to search for"},
                "path": {"type": "string", "description": "Directory or file to search in"},
                "file_glob": {"type": "string", "description": "Optional glob filter, e.g. '*.go'"},
                "context_lines": {"type": "integer", "description": "Lines of context around match (default 3)"},
            },
            "required": ["pattern", "path"],
        },
        fn=search_tool_fn,
    ))

    registry.register(ToolSpec(
        name="search_symbol",
        description=(
            "Search for Go function/type/var/const declarations by name. "
            "More precise than search_code for finding where a symbol is defined."
        ),
        parameters={
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Symbol name to search for"},
                "path": {"type": "string", "description": "Directory to search in"},
            },
            "required": ["symbol", "path"],
        },
        fn=symbol_tool_fn,
    ))
