"""Optional PR creation via GitHub API."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

import httpx
from loguru import logger


class PRCreator:
    BASE = "https://api.github.com"

    def __init__(self, token: Optional[str] = None) -> None:
        self.token = token or os.getenv("GITHUB_TOKEN", "")
        if not self.token:
            raise ValueError("GITHUB_TOKEN is required to open pull requests.")
        self._client = httpx.Client(
            headers={
                "Authorization": f"token {self.token}",
                "Accept": "application/vnd.github.v3+json",
                "User-Agent": "agentic-go-contributor/0.1",
            },
            timeout=30,
        )

    def create_pr(
        self,
        repo: str,
        title: str,
        body: str,
        head: str,          # "fork_owner:branch" or just "branch" for same-repo
        base: str = "main",
        draft: bool = True,
    ) -> Dict[str, Any]:
        url = f"{self.BASE}/repos/{repo}/pulls"
        payload = {
            "title": title,
            "body": body,
            "head": head,
            "base": base,
            "draft": draft,
        }
        logger.info(f"Opening PR: {title!r} → {repo}:{base}")
        resp = self._client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        logger.info(f"PR created: {data['html_url']}")
        return data
