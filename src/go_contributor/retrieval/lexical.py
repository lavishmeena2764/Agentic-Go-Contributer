"""Lexical retrieval: extract candidate files from the repo using ripgrep."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Keyword extraction
# ---------------------------------------------------------------------------

def extract_keywords(issue_title: str, issue_body: str, issue_comments: List[str]) -> List[str]:
    """Extract likely identifiers / error strings / keywords from the issue."""
    combined = " ".join([issue_title, issue_body] + issue_comments)

    keywords: List[str] = []

    # Backtick-quoted identifiers  `foo`
    keywords += re.findall(r"`([^`]+)`", combined)
    # CamelCase identifiers (likely Go symbols)
    keywords += re.findall(r"\b([A-Z][a-zA-Z0-9]{2,})\b", combined)
    # Error strings (lower-case phrases in quotes)
    keywords += re.findall(r'"([a-z][a-z0-9 _-]{3,40})"', combined)
    # Function-call-like patterns  foo(
    keywords += re.findall(r"\b([a-zA-Z_][a-zA-Z0-9_]{2,})\(", combined)
    # Package paths  foo/bar
    keywords += re.findall(r"\b([a-z][a-z0-9_-]+/[a-z][a-z0-9_/-]+)\b", combined)

    # Deduplicate, filter noise
    seen = set()
    result = []
    noise = {"the", "and", "for", "with", "this", "that", "from", "func", "type", "var", "const", "package", "import"}
    for kw in keywords:
        kw = kw.strip()
        if kw and kw.lower() not in noise and kw not in seen and len(kw) >= 3:
            seen.add(kw)
            result.append(kw)

    return result[:30]  # cap


# ---------------------------------------------------------------------------
# Ripgrep-based file scoring
# ---------------------------------------------------------------------------

def score_files(repo_path: Path, keywords: List[str]) -> Dict[str, int]:
    """Score each .go file by how many keywords appear in it."""
    scores: Dict[str, int] = {}

    for kw in keywords:
        cmd = [
            "rg", "--line-number", "--no-heading", "--color=never",
            "--ignore-case", "-l",  # files-only
            "--glob", "*.go",
            kw, str(repo_path),
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
            for line in (result.stdout or "").splitlines():
                f = line.strip()
                if f:
                    rel = _relativize(f, repo_path)
                    scores[rel] = scores.get(rel, 0) + 1
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

    return scores


def _relativize(path: str, base: Path) -> str:
    try:
        return str(Path(path).relative_to(base))
    except ValueError:
        return path


# ---------------------------------------------------------------------------
# File context extraction
# ---------------------------------------------------------------------------

def get_file_context(
    repo_path: Path,
    rel_path: str,
    keywords: List[str],
    max_chars: int = 3000,
) -> str:
    """Extract relevant snippets from a file around keyword matches."""
    abs_path = repo_path / rel_path
    if not abs_path.exists():
        return ""
    try:
        content = abs_path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""

    if len(content) <= max_chars:
        return content

    # Find lines containing keywords and extract windows around them
    lines = content.splitlines()
    interesting: List[int] = []
    for i, line in enumerate(lines):
        for kw in keywords:
            if kw.lower() in line.lower():
                interesting.append(i)
                break

    if not interesting:
        # Just return the first max_chars
        return content[:max_chars]

    # Extract windows of ±15 lines around interesting lines
    window = 15
    selected: List[str] = []
    used_lines: set = set()
    for li in interesting[:10]:
        start = max(0, li - window)
        end = min(len(lines), li + window + 1)
        for idx in range(start, end):
            if idx not in used_lines:
                selected.append(f"{idx+1:4d}  {lines[idx]}")
                used_lines.add(idx)

    result = "\n".join(selected)
    return result[:max_chars]


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def retrieve_candidate_files(
    repo_path: Path,
    issue_title: str,
    issue_body: str,
    issue_comments: List[str],
    top_k: int = 20,
) -> List[Tuple[str, int, str]]:
    """
    Return a ranked list of (rel_path, score, snippet) for candidate files.
    """
    keywords = extract_keywords(issue_title, issue_body, issue_comments)
    if not keywords:
        # Fallback: return all .go files (excluding tests)
        files = [
            str(f.relative_to(repo_path))
            for f in repo_path.rglob("*.go")
            if "vendor" not in str(f) and "_test" not in f.name
        ]
        return [(f, 0, "") for f in files[:top_k]]

    scores = score_files(repo_path, keywords)

    # Filter out vendor, testdata
    filtered = {
        f: s for f, s in scores.items()
        if "vendor/" not in f and "testdata/" not in f
    }

    # Sort by score descending
    ranked = sorted(filtered.items(), key=lambda x: x[1], reverse=True)[:top_k]

    result = []
    for rel_path, score in ranked:
        snippet = get_file_context(repo_path, rel_path, keywords)
        result.append((rel_path, score, snippet))

    return result
