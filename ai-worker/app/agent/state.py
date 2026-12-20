"""Typed state schema for the Auto-SRE cyclic LangGraph workflow."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from typing_extensions import TypedDict


class AutoSREState(TypedDict, total=False):
    incident_id: UUID
    repo_url: str
    branch: str
    exception_type: str
    raw_stack_trace: str
    max_retries: int

    # Workspace & context
    workspace_path: str
    ast_context: str
    baseline_pytest_output: str

    # Iterative patch loop state
    attempt: int
    root_cause_analysis: str
    confidence_score: float
    fix_unified_diff: str
    regression_test_diff: str
    sandbox_stdout: str
    sandbox_stderr: str
    tests_passed: bool

    # Telemetry & terminal outcome
    started_at_monotonic: float
    total_tokens_used: int
    pr_url: Optional[str]
    pr_number: Optional[int]
    final_status: str
    escalation_summary: Optional[str]
