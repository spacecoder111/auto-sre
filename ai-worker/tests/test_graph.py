"""Tests for the cyclic LangGraph self-healing state machine."""

from pathlib import Path
from uuid import uuid4

import pytest

pytest.importorskip("langgraph")

from app.agent.graph import build_auto_sre_graph
from app.config import Settings
from app.github_client import PullRequestResult
from app.schemas import PatchProposal, SandboxResult

VALID_FIX_DIFF = """diff --git a/app/orders.py b/app/orders.py
--- a/app/orders.py
+++ b/app/orders.py
@@ -1,2 +1,4 @@
 def avg(total, qty):
+    if qty == 0:
+        return 0.0
     return total / qty
"""

VALID_TEST_DIFF = """diff --git a/tests/test_reg.py b/tests/test_reg.py
new file mode 100644
--- /dev/null
+++ b/tests/test_reg.py
@@ -0,0 +1,3 @@
+def test_reg():
+    assert True
"""


class RecordingControlPlane:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def record_step(self, **kwargs) -> None:
        self.calls.append(kwargs)


class SequenceLLM:
    def __init__(self, responses: list[PatchProposal]) -> None:
        self._responses = list(responses)
        self.call_count = 0

    def invoke(self, _messages):
        item = self._responses[min(self.call_count, len(self._responses) - 1)]
        self.call_count += 1
        return {"parsed": item, "raw": type("Raw", (), {"usage_metadata": {"total_tokens": 250}})(), "parsing_error": None}


def _make_fake_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    (ws / "app").mkdir(parents=True)
    (ws / "app" / "orders.py").write_text("def avg(total, qty):\n    return total / qty\n", encoding="utf-8")
    return ws


def test_self_corrects_on_second_attempt_and_opens_pr(tmp_path: Path) -> None:
    ws = _make_fake_workspace(tmp_path)
    cp = RecordingControlPlane()
    llm = SequenceLLM(
        [
            PatchProposal(
                root_cause_analysis="first bad attempt",
                confidence_score=0.4,
                fix_unified_diff=VALID_FIX_DIFF,
                regression_test_diff=VALID_TEST_DIFF,
            ),
            PatchProposal(
                root_cause_analysis="second good attempt",
                confidence_score=0.95,
                fix_unified_diff=VALID_FIX_DIFF,
                regression_test_diff=VALID_TEST_DIFF,
            ),
        ]
    )

    verify_calls = {"n": 0}

    def fake_sandbox(*, repo_path, patch_diff, test_diff, settings):
        if not patch_diff:
            return SandboxResult(passed=True, exit_code=0, stdout="baseline ok")
        verify_calls["n"] += 1
        if verify_calls["n"] == 1:
            return SandboxResult(passed=False, exit_code=1, stderr="AssertionError on edge case")
        return SandboxResult(passed=True, exit_code=0, stdout="2 passed")

    def fake_pr(**kwargs):
        return PullRequestResult(
            pr_url="file:///tmp/pr.md#branch=auto-sre/fix-1",
            pr_number=42,
            branch_name="auto-sre/fix-1",
            dry_run=True,
            files_changed=["app/orders.py"],
        )

    graph = build_auto_sre_graph(
        settings=Settings(max_retries=3, auto_sre_workspace_dir=str(tmp_path)),
        llm_factory=lambda: llm,
        sandbox_fn=fake_sandbox,
        pr_fn=fake_pr,
        cp_client=cp,
        workspace_preparer=lambda *_args: ws,
    )

    result = graph.invoke(
        {
            "incident_id": uuid4(),
            "repo_url": str(ws),
            "branch": "main",
            "exception_type": "ZeroDivisionError",
            "raw_stack_trace": 'File "/app/app/orders.py", line 2, in avg\nZeroDivisionError',
            "max_retries": 3,
        }
    )

    assert result["final_status"] == "PR_OPENED"
    assert result["attempt"] == 2
    assert result["pr_number"] == 42
    assert result["total_tokens_used"] == 500
    assert llm.call_count == 2
    assert any(c.get("incident_status") == "PR_OPENED" for c in cp.calls)


def test_escalates_to_human_after_max_retries(tmp_path: Path) -> None:
    ws = _make_fake_workspace(tmp_path)
    cp = RecordingControlPlane()
    llm = SequenceLLM(
        [
            PatchProposal(
                root_cause_analysis="still broken",
                confidence_score=0.2,
                fix_unified_diff=VALID_FIX_DIFF,
                regression_test_diff=VALID_TEST_DIFF,
            )
        ]
    )

    def always_fail_sandbox(*, repo_path, patch_diff, test_diff, settings):
        if not patch_diff:
            return SandboxResult(passed=True, exit_code=0, stdout="baseline ok")
        return SandboxResult(passed=False, exit_code=1, stderr="persistent failure")

    graph = build_auto_sre_graph(
        settings=Settings(max_retries=3, auto_sre_workspace_dir=str(tmp_path)),
        llm_factory=lambda: llm,
        sandbox_fn=always_fail_sandbox,
        cp_client=cp,
        workspace_preparer=lambda *_args: ws,
    )

    result = graph.invoke(
        {
            "incident_id": uuid4(),
            "repo_url": str(ws),
            "branch": "main",
            "exception_type": "ZeroDivisionError",
            "raw_stack_trace": 'File "/app/app/orders.py", line 2, in avg\nZeroDivisionError',
            "max_retries": 3,
        }
    )

    assert result["final_status"] == "ESCALATED_HUMAN"
    assert result["attempt"] == 3
    assert llm.call_count == 3
    assert any(c.get("incident_status") == "ESCALATED_HUMAN" for c in cp.calls)


def test_unavailable_sandbox_stops_before_generation(tmp_path: Path) -> None:
    cp = RecordingControlPlane()
    llm = SequenceLLM([])
    graph = build_auto_sre_graph(
        workspace_preparer=lambda *_: tmp_path,
        sandbox_fn=lambda **_: SandboxResult(passed=False, exit_code=1, error_reason="docker_error"),
        llm_factory=lambda: llm,
        cp_client=cp,
    )
    result = graph.invoke(dict(incident_id=uuid4(), repo_url="fixture", raw_stack_trace="trace",
                               exception_type="ZeroDivisionError"))
    assert result["final_status"] == "FAILED"
    assert llm.call_count == 0
    assert len(cp.calls) == 1 and cp.calls[0]["incident_status"] == "FAILED"


def test_blank_compose_base_url_uses_default_endpoint(monkeypatch) -> None:
    from app.config import build_base_chat_model

    monkeypatch.setenv("OPENAI_BASE_URL", "")
    monkeypatch.delenv("ALL_PROXY", raising=False)
    monkeypatch.delenv("all_proxy", raising=False)
    model = build_base_chat_model(Settings(openai_api_key="test", llm_provider="openai"))
    assert str(model.root_client.base_url).rstrip("/") == "https://api.openai.com/v1"
