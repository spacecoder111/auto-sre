"""Pydantic schemas for AI Worker API, structured LLM outputs, and internal models."""

from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class HealJobRequest(BaseModel):
    incident_id: UUID
    repo_url: str = Field(..., min_length=1)
    branch: str = Field(default="main", min_length=1)
    exception_type: str = Field(..., min_length=1)
    raw_stack_trace: str = Field(..., min_length=1)


class HealJobAcceptedResponse(BaseModel):
    incident_id: UUID
    status: Literal["ACCEPTED"] = "ACCEPTED"
    message: str = "Healing job queued"


class PatchProposal(BaseModel):
    """Structured output enforced on the LLM during Node 2 (generate_patch)."""

    root_cause_analysis: str = Field(
        ...,
        description="Concise technical explanation of the exact bug and why it triggers the exception.",
    )
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Model confidence between 0.0 and 1.0 that this patch fixes the root cause without regressions.",
    )
    fix_unified_diff: str = Field(
        ...,
        description="Valid unified git diff (starting with 'diff --git a/... b/...') modifying application source code.",
    )
    regression_test_diff: str = Field(
        ...,
        description="Valid unified git diff adding a pytest unit test that reproduces the exact crash and verifies the fix.",
    )


class StackFrame(BaseModel):
    file_path: str
    repo_relative_path: Optional[str] = None
    line_number: int
    function_name: str


class HelperDefinition(BaseModel):
    name: str
    file_path: str
    start_line: int
    end_line: int
    source: str


class FileContextSlice(BaseModel):
    file_path: str
    crash_line: int
    language: str
    imports_and_constants: str
    enclosing_class: Optional[str] = None
    enclosing_function: str
    helper_definitions: list[HelperDefinition] = Field(default_factory=list)


class ExtractedContext(BaseModel):
    frames: list[StackFrame] = Field(default_factory=list)
    slices: list[FileContextSlice] = Field(default_factory=list)
    baseline_pytest_output: str = ""
    test_conventions: str = ""

    def to_prompt_text(self) -> str:
        sections: list[str] = []
        for s in self.slices:
            parts = [f"### File: `{s.file_path}` (crash line {s.crash_line}, language={s.language})"]
            if s.imports_and_constants.strip():
                parts.append(f"#### Imports & Module Constants\n```{s.language}\n{s.imports_and_constants}\n```")
            if s.enclosing_class:
                parts.append(f"#### Enclosing Class\n```{s.language}\n{s.enclosing_class}\n```")
            parts.append(f"#### Enclosing Function / Failing Window\n```{s.language}\n{s.enclosing_function}\n```")
            if s.helper_definitions:
                helper_blocks = []
                for h in s.helper_definitions:
                    helper_blocks.append(
                        f"# {h.file_path}:{h.start_line}-{h.end_line} ({h.name})\n{h.source}"
                    )
                parts.append(f"#### Direct 1-Hop Helper Definitions\n```{s.language}\n" + "\n\n".join(helper_blocks) + "\n```")
            sections.append("\n\n".join(parts))

        if self.test_conventions.strip():
            sections.append(f"### Existing Test Conventions\n```python\n{self.test_conventions}\n```")
        return "\n\n---\n\n".join(sections) if sections else "No matching repository source files found."


class SandboxResult(BaseModel):
    passed: bool
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    duration_ms: int = 0
    error_reason: Optional[str] = None
