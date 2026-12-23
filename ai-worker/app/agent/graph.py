"""Cyclic LangGraph self-healing state machine.

Graph topology:
    locate_context -> generate_patch -> verify_in_sandbox
        |-- (tests_passed == True)              -> open_pr        -> END
        |-- (not passed and attempt < retries)  -> generate_patch (loop with error feedback)
        |-- (attempt >= retries)                -> escalate_human -> END
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Literal, Optional
from uuid import UUID

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph

from app.agent.prompts import SYSTEM_PROMPT, build_patch_prompt
from app.agent.state import AutoSREState
from app.ast_extractor import extract_context
from app.config import Settings, build_structured_patch_llm, get_settings
from app.control_plane_client import ControlPlaneClient
from app.diff_utils import validate_unified_diff
from app.github_client import create_fix_pull_request
from app.sandbox_runner import run_sandbox_verification
from app.schemas import PatchProposal, SandboxResult

logger = logging.getLogger(__name__)


def _ignore_git_copy(_dir: str, names: list[str]) -> set[str]:
    return {n for n in names if n.startswith(".env") or n in (".git", "__pycache__", ".pytest_cache", ".venv", "venv")}


def _prepare_workspace(repo_url: str, branch: str, incident_id: UUID, base_dir: str) -> Path:
    """Clone a remote repo or copy a local repo path into an isolated per-incident directory."""
    root = Path(base_dir)
    root.mkdir(parents=True, exist_ok=True)
    target = root / str(incident_id)
    if target.exists():
        shutil.rmtree(target)

    local_candidate = Path(repo_url)
    if local_candidate.is_dir():
        shutil.copytree(local_candidate, target, ignore=_ignore_git_copy)
        subprocess.run(["git", "init", "-q"], cwd=str(target), check=True, timeout=15)
        subprocess.run(["git", "config", "user.name", "Auto-SRE"], cwd=str(target), check=True, timeout=10)
        subprocess.run(["git", "config", "user.email", "auto-sre@local"], cwd=str(target), check=True, timeout=10)
        subprocess.run(["git", "add", "-A"], cwd=str(target), check=True, timeout=15)
        subprocess.run(["git", "commit", "-q", "-m", "baseline"], cwd=str(target), check=True, timeout=15)
        return target

    subprocess.run(
        ["git", "clone", "--depth", "1", "--branch", branch, repo_url, str(target)],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return target


def _extract_tokens(raw_response: Any) -> int:
    """Extract total token usage from a LangChain AIMessage across OpenAI/Anthropic formats."""
    if raw_response is None:
        return 0
    usage = getattr(raw_response, "usage_metadata", None)
    if isinstance(usage, dict):
        total = usage.get("total_tokens")
        if isinstance(total, int):
            return total
        return int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
    resp_meta = getattr(raw_response, "response_metadata", None)
    if isinstance(resp_meta, dict):
        token_usage = resp_meta.get("token_usage") or resp_meta.get("usage")
        if isinstance(token_usage, dict):
            total = token_usage.get("total_tokens")
            if isinstance(total, int):
                return total
            return int(token_usage.get("prompt_tokens", 0) or token_usage.get("input_tokens", 0)) + int(
                token_usage.get("completion_tokens", 0) or token_usage.get("output_tokens", 0)
            )
    return 0


def build_auto_sre_graph(
    *,
    settings: Optional[Settings] = None,
    llm_factory: Optional[Callable[[], Any]] = None,
    sandbox_fn: Callable[..., SandboxResult] = run_sandbox_verification,
    pr_fn: Callable[..., Any] = create_fix_pull_request,
    cp_client: Optional[ControlPlaneClient] = None,
    workspace_preparer: Callable[[str, str, UUID, str], Path] = _prepare_workspace,
):
    """Compile and return the cyclic LangGraph state machine with injectable dependencies."""
    cfg = settings or get_settings()
    control_plane = cp_client or ControlPlaneClient(cfg.control_plane_url)
    get_llm = llm_factory or (lambda: build_structured_patch_llm(cfg))

    def locate_context(state: AutoSREState) -> dict[str, Any]:
        start = time.monotonic()
        incident_id = state["incident_id"]
        logger.info("Node locate_context started", extra={"incident_id": str(incident_id), "step_name": "LOCATE"})

        try:
            workspace_path = workspace_preparer(
                state["repo_url"], state.get("branch", "main"), incident_id, cfg.auto_sre_workspace_dir
            )
            baseline = sandbox_fn(repo_path=workspace_path, patch_diff="", test_diff="", settings=cfg)
            if baseline.error_reason in {"docker_error", "image_not_found", "invalid_repo_path", "timeout"}:
                raise RuntimeError(baseline.stderr or baseline.error_reason)
            extracted = extract_context(
                raw_stack_trace=state["raw_stack_trace"],
                repo_root=workspace_path,
                baseline_pytest_output=baseline.stdout + ("\n" + baseline.stderr if baseline.stderr else ""),
            )
            duration_ms = int((time.monotonic() - start) * 1000)
            control_plane.record_step(
                incident_id=incident_id,
                step_name="LOCATE",
                attempt_number=1,
                passed=True,
                tokens_used=0,
                duration_ms=duration_ms,
                sandbox_stdout=baseline.stdout,
                sandbox_stderr=baseline.stderr,
                incident_status="RUNNING",
            )
            return {
                "workspace_path": str(workspace_path),
                "ast_context": extracted.to_prompt_text(),
                "baseline_pytest_output": extracted.baseline_pytest_output,
                "attempt": 0,
                "total_tokens_used": 0,
                "tests_passed": False,
                "started_at_monotonic": state.get("started_at_monotonic") or time.monotonic(),
            }
        except Exception as exc:
            duration_ms = int((time.monotonic() - start) * 1000)
            logger.exception("locate_context failed", extra={"incident_id": str(incident_id)})
            control_plane.record_step(
                incident_id=incident_id,
                step_name="LOCATE",
                attempt_number=1,
                passed=False,
                duration_ms=duration_ms,
                sandbox_stderr=str(exc),
                incident_status="FAILED",
            )
            return {"final_status": "FAILED"}

    def generate_patch(state: AutoSREState) -> dict[str, Any]:
        start = time.monotonic()
        incident_id = state["incident_id"]
        attempt = int(state.get("attempt", 0)) + 1
        logger.info(
            "Node generate_patch started",
            extra={"incident_id": str(incident_id), "step_name": "PATCH", "attempt": attempt},
        )

        prompt_text = build_patch_prompt(
            exception_type=state["exception_type"],
            raw_stack_trace=state["raw_stack_trace"],
            ast_context=state.get("ast_context", ""),
            baseline_pytest_output=state.get("baseline_pytest_output", ""),
            attempt=attempt,
            previous_patch_diff=state.get("fix_unified_diff", ""),
            previous_test_diff=state.get("regression_test_diff", ""),
            previous_stderr=state.get("sandbox_stderr", ""),
            previous_stdout=state.get("sandbox_stdout", ""),
        )

        tokens = 0
        try:
            llm = get_llm()
            response = llm.invoke([SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt_text)])

            if isinstance(response, dict) and "parsed" in response:
                proposal = response["parsed"]
                tokens = _extract_tokens(response.get("raw"))
                parsing_error = response.get("parsing_error")
                if proposal is None or parsing_error is not None:
                    raise ValueError(f"LLM structured output parsing failed: {parsing_error}")
            elif isinstance(response, PatchProposal):
                proposal = response
            else:
                raise TypeError(f"Unexpected LLM response type: {type(response).__name__}")

            duration_ms = int((time.monotonic() - start) * 1000)
            total_tokens = int(state.get("total_tokens_used", 0)) + tokens
            control_plane.record_step(
                incident_id=incident_id,
                step_name="PATCH",
                attempt_number=attempt,
                passed=True,
                tokens_used=tokens,
                duration_ms=duration_ms,
                generated_patch_diff=proposal.fix_unified_diff,
                generated_test_diff=proposal.regression_test_diff,
            )
            return {
                "attempt": attempt,
                "root_cause_analysis": proposal.root_cause_analysis,
                "confidence_score": proposal.confidence_score,
                "fix_unified_diff": proposal.fix_unified_diff,
                "regression_test_diff": proposal.regression_test_diff,
                "total_tokens_used": total_tokens,
            }
        except Exception as exc:
            duration_ms = int((time.monotonic() - start) * 1000)
            logger.warning(
                "generate_patch failed on attempt %s: %s",
                attempt,
                exc,
                extra={"incident_id": str(incident_id), "step_name": "PATCH", "attempt": attempt},
            )
            control_plane.record_step(
                incident_id=incident_id,
                step_name="PATCH",
                attempt_number=attempt,
                passed=False,
                tokens_used=tokens,
                duration_ms=duration_ms,
                sandbox_stderr=str(exc),
            )
            return {
                "attempt": attempt,
                "fix_unified_diff": "",
                "regression_test_diff": "",
                "sandbox_stderr": f"Patch generation error: {exc}",
                "sandbox_stdout": "",
                "tests_passed": False,
                "total_tokens_used": int(state.get("total_tokens_used", 0)) + tokens,
            }

    def verify_in_sandbox(state: AutoSREState) -> dict[str, Any]:
        start = time.monotonic()
        incident_id = state["incident_id"]
        attempt = int(state.get("attempt", 1))
        fix_diff = state.get("fix_unified_diff", "")
        test_diff = state.get("regression_test_diff", "")

        fix_ok, clean_fix, fix_err = validate_unified_diff(fix_diff, allow_empty=False)
        test_ok, clean_test, test_err = validate_unified_diff(test_diff, allow_empty=False)

        if not fix_ok or not test_ok:
            stderr = "\n".join(filter(None, [
                f"fix_unified_diff invalid: {fix_err}" if not fix_ok else "",
                f"regression_test_diff invalid: {test_err}" if not test_ok else "",
            ]))
            duration_ms = int((time.monotonic() - start) * 1000)
            control_plane.record_step(
                incident_id=incident_id,
                step_name="VERIFY",
                attempt_number=attempt,
                passed=False,
                duration_ms=duration_ms,
                generated_patch_diff=fix_diff,
                generated_test_diff=test_diff,
                sandbox_stdout="",
                sandbox_stderr=stderr,
            )
            return {
                "tests_passed": False,
                "sandbox_stdout": "",
                "sandbox_stderr": stderr,
            }

        result = sandbox_fn(
            repo_path=state["workspace_path"],
            patch_diff=clean_fix,
            test_diff=clean_test,
            settings=cfg,
        )
        duration_ms = result.duration_ms or int((time.monotonic() - start) * 1000)
        control_plane.record_step(
            incident_id=incident_id,
            step_name="VERIFY",
            attempt_number=attempt,
            passed=result.passed,
            duration_ms=duration_ms,
            generated_patch_diff=clean_fix,
            generated_test_diff=clean_test,
            sandbox_stdout=result.stdout,
            sandbox_stderr=result.stderr,
        )
        return {
            "fix_unified_diff": clean_fix,
            "regression_test_diff": clean_test,
            "tests_passed": result.passed,
            "sandbox_stdout": result.stdout,
            "sandbox_stderr": result.stderr,
        }

    def route_after_verify(state: AutoSREState) -> Literal["open_pr", "generate_patch", "escalate_human"]:
        max_retries = int(state.get("max_retries", cfg.max_retries))
        if state.get("tests_passed", False):
            return "open_pr"
        if int(state.get("attempt", 0)) < max_retries:
            return "generate_patch"
        return "escalate_human"

    def open_pr(state: AutoSREState) -> dict[str, Any]:
        start = time.monotonic()
        incident_id = state["incident_id"]
        attempt = int(state.get("attempt", 1))
        try:
            pr_result = pr_fn(
                incident_id=incident_id,
                repo_url=state["repo_url"],
                base_branch=state.get("branch", "main"),
                repo_path=state["workspace_path"],
                exception_type=state["exception_type"],
                root_cause=state.get("root_cause_analysis", "Resolved runtime exception."),
                confidence_score=float(state.get("confidence_score", 0.0)),
                fix_unified_diff=state.get("fix_unified_diff", ""),
                regression_test_diff=state.get("regression_test_diff", ""),
                attempt_count=attempt,
                sandbox_stdout=state.get("sandbox_stdout", ""),
                settings=cfg,
            )
        except Exception as exc:
            logger.exception("PR creation failed", extra={"incident_id": str(incident_id)})
            control_plane.record_step(
                incident_id=incident_id,
                step_name="PR_CREATE",
                attempt_number=attempt,
                passed=False,
                duration_ms=int((time.monotonic() - start) * 1000),
                sandbox_stderr=str(exc),
                incident_status="FAILED",
            )
            return {"final_status": "FAILED"}
        duration_ms = int((time.monotonic() - start) * 1000)
        total_elapsed_ms = int((time.monotonic() - state.get("started_at_monotonic", start)) * 1000)
        control_plane.record_step(
            incident_id=incident_id,
            step_name="PR_CREATE",
            attempt_number=attempt,
            passed=True,
            duration_ms=duration_ms,
            generated_patch_diff=state.get("fix_unified_diff", ""),
            generated_test_diff=state.get("regression_test_diff", ""),
            sandbox_stdout=state.get("sandbox_stdout", ""),
            incident_status="PR_OPENED",
            pr_url=pr_result.pr_url,
            pr_number=pr_result.pr_number,
            resolution_time_ms=total_elapsed_ms,
        )
        return {
            "pr_url": pr_result.pr_url,
            "pr_number": pr_result.pr_number,
            "final_status": "PR_OPENED",
        }

    def escalate_human(state: AutoSREState) -> dict[str, Any]:
        incident_id = state["incident_id"]
        attempt = int(state.get("attempt", cfg.max_retries))
        summary = (
            f"Auto-SRE could not produce a sandbox-verified fix after {attempt} attempt(s) "
            f"for {state['exception_type']}.\n"
            f"Last root cause hypothesis: {state.get('root_cause_analysis', 'N/A')}\n"
            f"Last sandbox error:\n{state.get('sandbox_stderr', '')[-1500:]}"
        )
        total_elapsed_ms = int((time.monotonic() - state.get("started_at_monotonic", time.monotonic())) * 1000)
        control_plane.record_step(
            incident_id=incident_id,
            step_name="VERIFY",
            attempt_number=attempt,
            passed=False,
            sandbox_stderr=summary,
            sandbox_stdout=state.get("sandbox_stdout", ""),
            incident_status="ESCALATED_HUMAN",
            resolution_time_ms=total_elapsed_ms,
        )
        logger.warning(
            "Escalated incident %s to human engineer after %s attempts",
            incident_id,
            attempt,
            extra={"incident_id": str(incident_id), "attempt": attempt},
        )
        return {
            "final_status": "ESCALATED_HUMAN",
            "escalation_summary": summary,
        }

    graph = StateGraph(AutoSREState)
    graph.add_node("locate_context", locate_context)
    graph.add_node("generate_patch", generate_patch)
    graph.add_node("verify_in_sandbox", verify_in_sandbox)
    graph.add_node("open_pr", open_pr)
    graph.add_node("escalate_human", escalate_human)

    graph.set_entry_point("locate_context")
    graph.add_conditional_edges(
        "locate_context",
        lambda state: "stop" if state.get("final_status") == "FAILED" else "patch",
        {"stop": END, "patch": "generate_patch"},
    )
    graph.add_edge("generate_patch", "verify_in_sandbox")
    graph.add_conditional_edges(
        "verify_in_sandbox",
        route_after_verify,
        {
            "open_pr": "open_pr",
            "generate_patch": "generate_patch",
            "escalate_human": "escalate_human",
        },
    )
    graph.add_edge("open_pr", END)
    graph.add_edge("escalate_human", END)

    return graph.compile()
