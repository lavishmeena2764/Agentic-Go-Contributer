"""Lightweight repository map using tree-sitter Go grammar."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

def _build_map_without_treesitter(repo_path: Path) -> Dict[str, Any]:
    """Fallback: build a basic map using regex-style parsing (no tree-sitter)."""
    import re
    pkg_map: Dict[str, Any] = {}
    func_pat = re.compile(r"^func\s+(?:\([^)]+\)\s+)?(\w+)\s*\(", re.MULTILINE)
    type_pat = re.compile(r"^type\s+(\w+)\s+", re.MULTILINE)
    pkg_pat = re.compile(r"^package\s+(\w+)", re.MULTILINE)

    for go_file in sorted(repo_path.rglob("*.go")):
        # Skip vendor and test-generated files
        rel = go_file.relative_to(repo_path)
        parts = rel.parts
        if any(p in ("vendor", ".git", "testdata") for p in parts):
            continue
        try:
            src = go_file.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        pkg_match = pkg_pat.search(src)
        pkg_name = pkg_match.group(1) if pkg_match else "unknown"
        funcs = func_pat.findall(src)
        types = type_pat.findall(src)

        pkg_dir = str(rel.parent)
        if pkg_dir not in pkg_map:
            pkg_map[pkg_dir] = {"package": pkg_name, "files": {}}

        pkg_map[pkg_dir]["files"][str(rel)] = {
            "functions": funcs[:50],   # cap to avoid huge maps
            "types": types[:30],
        }

    return pkg_map


def build_repo_map(repo_path: Path, use_cache: bool = True) -> Dict[str, Any]:
    """Build (or load from cache) a lightweight symbol map of the repo."""
    # Cache key based on HEAD commit
    cache_dir = Path(os.environ.get("REPO_CACHE_DIR", "/tmp/go-contributor-repos"))
    cache_dir.mkdir(parents=True, exist_ok=True)

    head_file = repo_path / ".git" / "HEAD"
    cache_key = ""
    if head_file.exists():
        head = head_file.read_text(encoding="utf-8").strip()
        if head.startswith("ref: "):
            ref_path = repo_path / ".git" / head[5:]
            if ref_path.exists():
                head = ref_path.read_text(encoding="utf-8").strip()
        cache_key = hashlib.md5(f"{repo_path}:{head}".encode()).hexdigest()

    cache_file = cache_dir / f"map_{cache_key}.json" if cache_key else None

    if cache_file and cache_file.exists() and use_cache:
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    # Try tree-sitter first; fall back to regex
    try:
        result = _build_map_with_treesitter(repo_path)
    except Exception:
        result = _build_map_without_treesitter(repo_path)

    if cache_file:
        try:
            cache_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
        except Exception:
            pass

    return result


def _build_map_with_treesitter(repo_path: Path) -> Dict[str, Any]:
    import tree_sitter_go
    from tree_sitter import Language, Parser

    GO_LANGUAGE = Language(tree_sitter_go.language())
    parser = Parser(GO_LANGUAGE)

    pkg_map: Dict[str, Any] = {}

    for go_file in sorted(repo_path.rglob("*.go")):
        rel = go_file.relative_to(repo_path)
        parts = rel.parts
        if any(p in ("vendor", ".git", "testdata") for p in parts):
            continue
        try:
            src_bytes = go_file.read_bytes()
        except Exception:
            continue

        tree = parser.parse(src_bytes)
        src = src_bytes.decode("utf-8", errors="replace")

        funcs: List[str] = []
        types: List[str] = []
        pkg_name = "unknown"

        def walk(node):
            nonlocal pkg_name
            if node.type == "package_clause":
                for child in node.children:
                    if child.type == "package_identifier":
                        pkg_name = child.text.decode()
            elif node.type in ("function_declaration", "method_declaration"):
                for child in node.children:
                    if child.type == "identifier":
                        funcs.append(child.text.decode())
                        break
            elif node.type == "type_declaration":
                for child in node.children:
                    if child.type == "type_spec":
                        for c2 in child.children:
                            if c2.type == "type_identifier":
                                types.append(c2.text.decode())
                                break
            for child in node.children:
                walk(child)

        walk(tree.root_node)

        pkg_dir = str(rel.parent)
        if pkg_dir not in pkg_map:
            pkg_map[pkg_dir] = {"package": pkg_name, "files": {}}

        pkg_map[pkg_dir]["files"][str(rel)] = {
            "functions": funcs[:50],
            "types": types[:30],
        }

    return pkg_map


def format_repo_map(pkg_map: Dict[str, Any], max_entries: int = 100) -> str:
    """Format the repo map as a readable string for LLM context."""
    lines = []
    count = 0
    for pkg_dir, info in sorted(pkg_map.items()):
        if count >= max_entries:
            lines.append(f"... ({len(pkg_map) - count} more packages)")
            break
        lines.append(f"\n## {pkg_dir}  (package {info['package']})")
        for fname, finfo in sorted(info["files"].items()):
            funcs = ", ".join(finfo.get("functions", [])[:10])
            types = ", ".join(finfo.get("types", [])[:5])
            line = f"  {fname}"
            if funcs:
                line += f"  funcs=[{funcs}]"
            if types:
                line += f"  types=[{types}]"
            lines.append(line)
        count += 1
    return "\n".join(lines)


from .base import ToolRegistry, ToolSpec


def register_repo_map_tools(registry: ToolRegistry, repo_path: Path) -> None:
    def _map_tool() -> str:
        m = build_repo_map(repo_path)
        return format_repo_map(m)

    registry.register(ToolSpec(
        name="get_repo_map",
        description="Get a high-level map of the repository: packages, files, and exported symbols.",
        parameters={"type": "object", "properties": {}, "required": []},
        fn=lambda: _map_tool(),
    ))
