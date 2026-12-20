"""Prompt templates for the LangGraph patch generation & self-correction loop."""

from __future__ import annotations

SYSTEM_PROMPT = """You are Auto-SRE, a Principal Production Reliability Engineer specializing in surgical root-cause bug fixes.

Rules you MUST strictly follow:
1. Emit valid unified Git diffs starting with `diff --git a/<path> b/<path>`, `--- a/<path>`, `+++ b/<path>`, and exact `@@ -l,s +l,s @@` hunk headers.
2. Do NOT wrap diffs inside markdown code fences.
3. Keep `fix_unified_diff` minimal, surgical, and strictly scoped to the root cause. Do NOT modify unrelated files or break existing happy-path behavior.
4. Keep `regression_test_diff` in a valid pytest file (either appending to an existing test file or creating `tests/test_regression_<short>.py` using `--- /dev/null`). It MUST reproduce the exact crash scenario and assert the fixed behavior.
5. Never use relative path traversal (`..`) or absolute file paths in diff headers.
6. Ensure line numbers and context lines match the provided numbered source code exactly.
"""


def build_patch_prompt(
    *,
    exception_type: str,
    raw_stack_trace: str,
    ast_context: str,
    baseline_pytest_output: str,
    attempt: int,
    previous_patch_diff: str = "",
    previous_test_diff: str = "",
    previous_stderr: str = "",
    previous_stdout: str = "",
) -> str:
    sections = [
        f"## Production Crash Report (Attempt {attempt})",
        f"**Exception Type:** `{exception_type}`",
        f"### Raw Stack Trace\n```text\n{raw_stack_trace.strip()}\n```",
        f"### Extracted AST Code Context\n{ast_context}",
    ]

    if baseline_pytest_output.strip():
        sections.append(
            f"### Baseline Existing Test Suite Output\n```text\n{baseline_pytest_output[-2500:]}\n```"
        )

    if attempt > 1:
        sections.append(
            "## Previous Attempt Failed — Self-Correct Based On Sandbox Feedback"
        )
        if previous_patch_diff.strip():
            sections.append(
                f"### Previous `fix_unified_diff`\n```diff\n{previous_patch_diff[-4000:]}\n```"
            )
        if previous_test_diff.strip():
            sections.append(
                f"### Previous `regression_test_diff`\n```diff\n{previous_test_diff[-3000:]}\n```"
            )
        if previous_stderr.strip():
            sections.append(
                f"### Sandbox STDERR / Diff Error\n```text\n{previous_stderr[-4000:]}\n```"
            )
        if previous_stdout.strip():
            sections.append(
                f"### Sandbox Pytest STDOUT\n```text\n{previous_stdout[-4000:]}\n```"
            )

    sections.append(
        "Return a structured `PatchProposal` containing `root_cause_analysis`, `confidence_score`, `fix_unified_diff`, and `regression_test_diff`."
    )
    return "\n\n".join(sections)
