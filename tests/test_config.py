"""Tests for config loading."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
import yaml

from go_contributor.config import (
    ProjectProfile,
    Settings,
    infer_issue_number,
    infer_project_from_url,
    load_settings,
)


def test_infer_project_from_url():
    assert infer_project_from_url("https://github.com/gin-gonic/gin/issues/123") == "gin-gonic/gin"
    assert infer_project_from_url("https://github.com/spf13/cobra/issues/456") == "spf13/cobra"


def test_infer_issue_number():
    assert infer_issue_number("https://github.com/gin-gonic/gin/issues/123") == 123
    assert infer_issue_number("https://github.com/spf13/cobra/issues/456") == 456


def test_load_settings_defaults():
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "settings.yaml"
        p.write_text(yaml.dump({}))
        s = load_settings(p)
        assert s.llm.provider == "gemini"
        assert s.budgets.max_iters == 15


def test_load_settings_override():
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "settings.yaml"
        p.write_text(yaml.dump({"llm": {"provider": "anthropic", "model": "claude-3-5-sonnet-20241022"}}))
        s = load_settings(p)
        assert s.llm.provider == "anthropic"
        assert s.llm.model == "claude-3-5-sonnet-20241022"


def test_project_profile_scope_gate():
    from go_contributor.config import ProjectCommands, ScopeGate
    profile = ProjectProfile(
        name="test",
        repo="owner/repo",
        commands=ProjectCommands(
            build=["go", "build", "./..."],
            test_all=["go", "test", "./..."],
            test_scoped=["go", "test", "{packages}"],
            vet=["go", "vet", "./..."],
            fmt=["gofmt", "-w", "{files}"],
        ),
        scope_gate=ScopeGate(max_files=3, max_changed_lines=50, forbid_patterns=["crypto"]),
    )
    assert profile.scope_gate.max_files == 3
    assert "crypto" in profile.scope_gate.forbid_patterns
