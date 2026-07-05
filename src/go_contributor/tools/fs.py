"""Filesystem tools: read_file, list_dir, edit_file, create_file."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from .base import ToolRegistry, ToolSpec


def _read_file(path: str, start_line: Optional[int] = None, end_line: Optional[int] = None) -> str:
    """Read a file, optionally a line range."""
    p = Path(path)
    if not p.exists():
        return f"ERROR: File not found: {path}"
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    except Exception as e:
        return f"ERROR reading {path}: {e}"
    if start_line is not None or end_line is not None:
        s = (start_line or 1) - 1
        e_idx = end_line or len(lines)
        lines = lines[s:e_idx]
    content = "".join(lines)
    # Prepend line numbers for easy reference
    numbered = ""
    base = (start_line or 1)
    for i, line in enumerate(lines, start=base):
        numbered += f"{i:4d}  {line}"
    return numbered or "(empty file)"


def _list_dir(path: str, recursive: bool = False) -> str:
    """List files in a directory."""
    p = Path(path)
    if not p.exists():
        return f"ERROR: Directory not found: {path}"
    if not p.is_dir():
        return f"ERROR: Not a directory: {path}"
    results = []
    if recursive:
        for f in sorted(p.rglob("*")):
            if f.is_file() and not any(part.startswith(".") for part in f.parts):
                results.append(str(f.relative_to(p)))
    else:
        for f in sorted(p.iterdir()):
            kind = "/" if f.is_dir() else ""
            results.append(f"{f.name}{kind}")
    return "\n".join(results) if results else "(empty)"


def _edit_file(path: str, old_str: str, new_str: str) -> str:
    """Replace old_str with new_str in the file (exact match, first occurrence)."""
    p = Path(path)
    if not p.exists():
        return f"ERROR: File not found: {path}"
    content = p.read_text(encoding="utf-8", errors="replace")
    if old_str not in content:
        return f"ERROR: old_str not found in {path}. Check whitespace/indentation."
    new_content = content.replace(old_str, new_str, 1)
    p.write_text(new_content, encoding="utf-8")
    return f"OK: replaced in {path}"


def _create_file(path: str, content: str) -> str:
    """Create or overwrite a file with the given content."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"OK: wrote {path} ({len(content)} chars)"


def _delete_lines(path: str, start_line: int, end_line: int) -> str:
    """Delete a range of lines (1-indexed, inclusive) from a file."""
    p = Path(path)
    if not p.exists():
        return f"ERROR: File not found: {path}"
    lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
    deleted = lines[start_line - 1 : end_line]
    remaining = lines[:start_line - 1] + lines[end_line:]
    p.write_text("".join(remaining), encoding="utf-8")
    return f"OK: deleted {len(deleted)} lines ({start_line}-{end_line}) from {path}"


def register_fs_tools(registry: ToolRegistry, repo_root: Optional[Path] = None) -> None:
    """Register all filesystem tools into the given registry."""
    registry.register(ToolSpec(
        name="read_file",
        description="Read a source file. Optionally restrict to a line range. Returns numbered lines.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute or repo-relative file path"},
                "start_line": {"type": "integer", "description": "First line to read (1-indexed)"},
                "end_line": {"type": "integer", "description": "Last line to read (inclusive)"},
            },
            "required": ["path"],
        },
        fn=_read_file,
    ))

    registry.register(ToolSpec(
        name="list_dir",
        description="List files in a directory.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory path"},
                "recursive": {"type": "boolean", "description": "If true, list all files recursively"},
            },
            "required": ["path"],
        },
        fn=_list_dir,
    ))

    registry.register(ToolSpec(
        name="edit_file",
        description=(
            "Edit a file by replacing an exact string. old_str must match exactly "
            "(including whitespace and indentation). Replaces the FIRST occurrence."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_str": {"type": "string", "description": "Exact text to replace"},
                "new_str": {"type": "string", "description": "Replacement text"},
            },
            "required": ["path", "old_str", "new_str"],
        },
        fn=_edit_file,
        mutates=True,
    ))

    registry.register(ToolSpec(
        name="create_file",
        description="Create a new file or overwrite an existing one with given content.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string", "description": "Full file content to write"},
            },
            "required": ["path", "content"],
        },
        fn=_create_file,
        mutates=True,
    ))
