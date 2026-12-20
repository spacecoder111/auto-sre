"""Custom FastAPI exception interceptor middleware reporting crashes to Auto-SRE Control Plane."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import traceback
from typing import Callable

import httpx
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("demo-target-app.middleware")


async def _report_incident(exception_type: str, raw_stack_trace: str) -> None:
    if os.getenv("INCIDENT_REPORTING_ENABLED", "true").lower() != "true":
        return

    control_plane_url = os.getenv("CONTROL_PLANE_URL", "http://control-plane:8080").rstrip("/")
    repo_url = os.getenv("DEMO_REPO_URL", "/workspace/demo-target-app")
    branch = os.getenv("DEMO_REPO_BRANCH", "main")

    payload = {
        "repoUrl": repo_url,
        "branch": branch,
        "exceptionType": exception_type,
        "rawStackTrace": raw_stack_trace,
    }
    endpoint = f"{control_plane_url}/api/v1/incidents"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(endpoint, json=payload)
            logger.info(
                json.dumps(
                    {
                        "event": "incident_reported",
                        "exception_type": exception_type,
                        "status_code": resp.status_code,
                    }
                )
            )
    except Exception as exc:
        logger.warning(
            json.dumps(
                {
                    "event": "incident_report_failed",
                    "exception_type": exception_type,
                    "error": str(exc),
                }
            )
        )


class AutoSREExceptionMiddleware(BaseHTTPMiddleware):
    """Captures unhandled 500 exceptions and fires a non-blocking POST to Control Plane."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        try:
            return await call_next(request)
        except Exception as exc:
            exc_type = type(exc).__name__
            tb = traceback.format_exc()
            logger.error(
                json.dumps(
                    {
                        "event": "unhandled_exception",
                        "path": request.url.path,
                        "exception_type": exc_type,
                    }
                )
            )
            # Fire-and-forget so production request latency is never blocked by incident reporting.
            asyncio.create_task(_report_incident(exc_type, tb))
            return JSONResponse(
                status_code=500,
                content={
                    "error": "Internal Server Error",
                    "exception_type": exc_type,
                    "detail": str(exc),
                },
            )
