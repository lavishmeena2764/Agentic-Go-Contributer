"""Central agent state passed through all phases."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class ValidationResult:
    phase: str          # "scoped" | "full"
    command: str
    returncode: int
    stdout: str
    stderr: str
    passed: bool

    @property
    def output(self) -> str:
        return (self.stdout + "\n" + self.stderr).strip()


@dataclass
class AgentState:
    # Identity
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    issue_url: str = ""
    repo: str = ""          # owner/repo
    issue_number: int = 0

    # Phase 1 — Ingest
    issue_title: str = ""
    issue_body: str = ""
    issue_labels: List[str] = field(default_factory=list)
    issue_comments: List[str] = field(default_factory=list)
    repo_path: Optional[Path] = None
    base_commit: str = ""
    contributing_md: str = ""
    pr_template: str = ""
    go_mod: str = ""

    # Phase 2 — Repo map (lightweight; stored as JSON-serialisable dict)
    repo_map: Dict[str, Any] = field(default_factory=dict)

    # Phase 3 — Localize
    localized_files: List[str] = field(default_factory=list)
    localization_rationale: Dict[str, str] = field(default_factory=dict)  # file -> reason

    # Phase 4 — Plan
    plan: Dict[str, Any] = field(default_factory=dict)
    scope_gate_passed: bool = False
    scope_gate_reason: str = ""

    # Phase 5 — Edit ⇄ Validate
    iteration: int = 0
    validation_results: List[ValidationResult] = field(default_factory=list)
    edited_files: List[str] = field(default_factory=list)

    # Phase 6 — Summarize
    pr_title: str = ""
    pr_body: str = ""

    # Phase 7 — Deliver
    branch_name: str = ""
    diff: str = ""

    # Runtime
    start_time: float = field(default_factory=time.time)
    artifacts_dir: Optional[Path] = None
    dry_run: bool = False
    errors: List[str] = field(default_factory=list)

    # -----------------------------------------------------------------------

    def elapsed(self) -> float:
        return time.time() - self.start_time

    def last_validation(self) -> Optional[ValidationResult]:
        return self.validation_results[-1] if self.validation_results else None

    def all_checks_passed(self) -> bool:
        if not self.validation_results:
            return False
        return all(r.passed for r in self.validation_results)

    def record_error(self, msg: str) -> None:
        self.errors.append(msg)
