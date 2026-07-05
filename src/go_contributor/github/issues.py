"""Fetch GitHub issues, comments, labels."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import httpx
from loguru import logger


class GitHubClient:
    BASE = "https://api.github.com"

    def __init__(self, token: Optional[str] = None) -> None:
        self.token = token or os.getenv("GITHUB_TOKEN", "")
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "agentic-go-contributor/0.1",
        }
        if self.token:
            headers["Authorization"] = f"token {self.token}"
        self._client = httpx.Client(headers=headers, timeout=30)

    def get_issue(self, repo: str, number: int) -> Dict[str, Any]:
        """Fetch issue metadata."""
        url = f"{self.BASE}/repos/{repo}/issues/{number}"
        resp = self._client.get(url)
        resp.raise_for_status()
        return resp.json()

    def get_issue_comments(self, repo: str, number: int) -> List[Dict[str, Any]]:
        """Fetch all comments on an issue."""
        url = f"{self.BASE}/repos/{repo}/issues/{number}/comments"
        resp = self._client.get(url, params={"per_page": 100})
        resp.raise_for_status()
        return resp.json()

    def get_file_content(self, repo: str, path: str, ref: str = "HEAD") -> str:
        """Fetch a file's content from the GitHub API (base64-decoded)."""
        import base64
        url = f"{self.BASE}/repos/{repo}/contents/{path}"
        resp = self._client.get(url, params={"ref": ref})
        if resp.status_code == 404:
            return ""
        resp.raise_for_status()
        data = resp.json()
        if data.get("encoding") == "base64":
            return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
        return data.get("content", "")

    def get_pull_requests_for_issue(self, repo: str, issue_number: int) -> List[Dict[str, Any]]:
        """Find PRs that reference the given issue number."""
        # Search for PRs mentioning the issue
        url = f"{self.BASE}/search/issues"
        q = f"repo:{repo} is:pr #{issue_number} in:body"
        resp = self._client.get(url, params={"q": q, "per_page": 5})
        if resp.status_code != 200:
            return []
        return resp.json().get("items", [])


def format_issue_context(
    issue: Dict[str, Any],
    comments: List[Dict[str, Any]],
    max_comment_chars: int = 500,
) -> str:
    """Format issue + comments into a single context string for the LLM."""
    parts = [
        f"# Issue #{issue['number']}: {issue['title']}",
        f"**State:** {issue.get('state', 'unknown')}",
        f"**Labels:** {', '.join(l['name'] for l in issue.get('labels', []))}",
        "",
        "## Description",
        issue.get("body") or "(no description)",
    ]

    if comments:
        parts.append("\n## Comments")
        for c in comments[:10]:  # cap at 10 comments
            author = c.get("user", {}).get("login", "unknown")
            body = c.get("body", "")
            if len(body) > max_comment_chars:
                body = body[:max_comment_chars] + " [truncated]"
            parts.append(f"\n**{author}:**\n{body}")

    return "\n".join(parts)
