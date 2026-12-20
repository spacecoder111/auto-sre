"""HTTP callback client for reporting LangGraph step telemetry to Control Plane."""

from __future__ import annotations

import logging
from typing import Optional
from uuid import UUID

import httpx

logger = logging.getLogger(__name__)


class ControlPlaneClient:
    """Reports agent_runs step telemetry back to Control Plane."""

    def __init__(self, base_url: str, timeout_seconds: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def record_step(
        self,
        *,
        incident_id: UUID,
        step_name: str,
        attempt_number: int,
        passed: bool,
        tokens_used: int = 0,
        duration_ms: int = 0,
        generated_patch_diff: Optional[str] = None,
        generated_test_diff: Optional[str] = None,
        sandbox_stdout: Optional[str] = None,
        sandbox_stderr: Optional[str] = None,
        incident_status: Optional[str] = None,
        pr_url: Optional[str] = None,
        pr_number: Optional[int] = None,
        resolution_time_ms: Optional[int] = None,
    ) -> None:
        payload = {
            "stepName": step_name,
            "attemptNumber": max(1, attempt_number),
            "generatedPatchDiff": generated_patch_diff,
            "generatedTestDiff": generated_test_diff,
            "sandboxStdout": sandbox_stdout,
            "sandboxStderr": sandbox_stderr,
            "passed": passed,
            "tokensUsed": max(0, tokens_used),
            "durationMs": max(0, duration_ms),
            "incidentStatus": incident_status,
            "prUrl": pr_url,
            "prNumber": pr_number,
            "resolutionTimeMs": resolution_time_ms,
        }
        url = f"{self.base_url}/api/v1/incidents/{incident_id}/runs"
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(url, json=payload)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning(
                "Failed to report step %s (attempt=%s) for incident %s to Control Plane: %s",
                step_name,
                attempt_number,
                incident_id,
                exc,
            )
