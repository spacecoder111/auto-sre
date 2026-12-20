"""FastAPI entrypoint for the Auto-SRE AI Worker service."""

from __future__ import annotations

import logging
import time

from fastapi import BackgroundTasks, FastAPI, status

from app.agent.graph import build_auto_sre_graph
from app.config import get_settings
from app.control_plane_client import ControlPlaneClient
from app.logging_config import configure_logging
from app.schemas import HealJobAcceptedResponse, HealJobRequest

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Auto-SRE AI Worker",
    version="1.0.0",
    description="AST context slicing, cyclic LangGraph patch generation, air-gapped Docker verification, and PR automation.",
)


def _execute_heal_job(job: HealJobRequest) -> None:
    """Run the compiled LangGraph self-healing state machine for an incident."""
    logger.info("Starting autonomous healing workflow", extra={"incident_id": str(job.incident_id)})
    try:
        compiled = build_auto_sre_graph(settings=settings)
        initial_state = {
            "incident_id": job.incident_id,
            "repo_url": job.repo_url,
            "branch": job.branch,
            "exception_type": job.exception_type,
            "raw_stack_trace": job.raw_stack_trace,
            "max_retries": settings.max_retries,
            "started_at_monotonic": time.monotonic(),
        }
        final_state = compiled.invoke(initial_state)
        logger.info(
            "Healing workflow finished with status=%s pr_url=%s",
            final_state.get("final_status"),
            final_state.get("pr_url"),
            extra={"incident_id": str(job.incident_id)},
        )
    except Exception as exc:
        logger.exception("Fatal error during healing workflow", extra={"incident_id": str(job.incident_id)})
        cp_client = ControlPlaneClient(settings.control_plane_url)
        cp_client.record_step(
            incident_id=job.incident_id,
            step_name="LOCATE",
            attempt_number=1,
            passed=False,
            sandbox_stderr=f"Unhandled worker exception: {exc}",
            incident_status="FAILED",
        )


@app.get("/health")
def health_check() -> dict[str, str]:
    return {
        "status": "UP",
        "service": "auto-sre-ai-worker",
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
        "dry_run_pr": str(settings.dry_run_pr).lower(),
    }


@app.post(
    "/jobs/heal",
    response_model=HealJobAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def accept_heal_job(job: HealJobRequest, background_tasks: BackgroundTasks) -> HealJobAcceptedResponse:
    background_tasks.add_task(_execute_heal_job, job)
    return HealJobAcceptedResponse(incident_id=job.incident_id)
