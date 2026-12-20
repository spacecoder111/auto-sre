"""Air-gapped ephemeral Docker sandbox runner for patch verification.

Copies the target repository workspace to a temporary directory, validates and applies
fix_unified_diff and regression_test_diff via `git apply --whitespace=nowarn`, and runs
`pytest -v --tb=short` inside an isolated container:
  - network_mode="none" (strictly air-gapped)
  - mem_limit="512m", nano_cpus=1_000_000_000 (1 CPU core)
  - cap_drop=["ALL"], security_opt=["no-new-privileges"]
  - Hard execution timeout (default 30s) killing runaway containers
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

from app.config import Settings, get_settings
from app.diff_utils import validate_unified_diff
from app.schemas import SandboxResult

logger = logging.getLogger(__name__)


def _apply_diff_with_git(workspace_dir: Path, diff_text: str, label: str) -> tuple[bool, str]:
    """Validate and apply a unified git diff inside workspace_dir."""
    is_valid, sanitized, err = validate_unified_diff(diff_text, allow_empty=(label == "test_diff"))
    if not is_valid:
        return False, f"Invalid {label}: {err}"
    if not sanitized.strip():
        return True, ""

    patch_path = workspace_dir / f".autosre_{label}.patch"
    try:
        patch_path.write_text(sanitized, encoding="utf-8")
        proc = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(patch_path)],
            cwd=str(workspace_dir),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            return False, f"git apply failed for {label}:\n{proc.stderr.strip() or proc.stdout.strip()}"
        return True, ""
    except subprocess.TimeoutExpired:
        return False, f"git apply timed out for {label}"
    finally:
        patch_path.unlink(missing_ok=True)


def _ensure_git_repo(workspace_dir: Path) -> None:
    if not (workspace_dir / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=str(workspace_dir), check=True, timeout=10)


def _run_in_docker(workspace_dir: Path, settings: Settings, command: list[str]) -> SandboxResult:
    import docker
    from docker.errors import APIError, DockerException, ImageNotFound
    from requests.exceptions import ReadTimeout

    client = docker.from_env()
    container = None
    start = time.monotonic()

    try:
        # Ensure writable /app bind mount while keeping rootfs read-only.
        container = client.containers.run(
            image=settings.sandbox_image,
            command=command,
            working_dir="/app",
            volumes={str(workspace_dir.resolve()): {"bind": "/app", "mode": "rw"}},
            network_mode="none",
            mem_limit=settings.sandbox_mem_limit,
            nano_cpus=settings.sandbox_nano_cpus,
            read_only=True,
            tmpfs={"/tmp": "rw,noexec,nosuid,size=64m"},
            cap_drop=["ALL"],
            security_opt=["no-new-privileges"],
            detach=True,
            stdout=True,
            stderr=True,
        )

        try:
            wait_result = container.wait(timeout=settings.sandbox_timeout_seconds)
            exit_code = int(wait_result.get("StatusCode", 1))
            timed_out = False
        except (ReadTimeout, TimeoutError, Exception) as timeout_exc:
            if "timed out" in str(timeout_exc).lower() or isinstance(timeout_exc, (ReadTimeout, TimeoutError)):
                timed_out = True
                exit_code = 124
                try:
                    container.kill()
                except DockerException:
                    pass
            else:
                raise

        stdout = container.logs(stdout=True, stderr=False).decode("utf-8", errors="replace")
        stderr = container.logs(stdout=False, stderr=True).decode("utf-8", errors="replace")
        duration_ms = int((time.monotonic() - start) * 1000)

        if timed_out:
            stderr = (stderr + f"\n[SANDBOX TIMEOUT] Killed container after {settings.sandbox_timeout_seconds}s.").strip()

        return SandboxResult(
            passed=(exit_code == 0 and not timed_out),
            exit_code=exit_code,
            stdout=stdout[-16000:],
            stderr=stderr[-16000:],
            timed_out=timed_out,
            duration_ms=duration_ms,
            error_reason="timeout" if timed_out else (None if exit_code == 0 else "pytest_failed"),
        )
    except ImageNotFound:
        duration_ms = int((time.monotonic() - start) * 1000)
        return SandboxResult(
            passed=False,
            exit_code=127,
            stderr=f"Sandbox image '{settings.sandbox_image}' not found. Run 'make build-sandbox'.",
            duration_ms=duration_ms,
            error_reason="image_not_found",
        )
    except (APIError, DockerException) as exc:
        duration_ms = int((time.monotonic() - start) * 1000)
        return SandboxResult(
            passed=False,
            exit_code=1,
            stderr=f"Docker sandbox execution error: {exc}",
            duration_ms=duration_ms,
            error_reason="docker_error",
        )
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except Exception:
                pass


def _run_local_subprocess(workspace_dir: Path, settings: Settings, command: list[str]) -> SandboxResult:
    """Explicit opt-in fallback for dev machines without Docker daemon."""
    start = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            cwd=str(workspace_dir),
            capture_output=True,
            text=True,
            timeout=settings.sandbox_timeout_seconds,
            check=False,
        )
        duration_ms = int((time.monotonic() - start) * 1000)
        return SandboxResult(
            passed=(proc.returncode == 0),
            exit_code=proc.returncode,
            stdout=proc.stdout[-16000:],
            stderr=proc.stderr[-16000:],
            timed_out=False,
            duration_ms=duration_ms,
            error_reason=None if proc.returncode == 0 else "pytest_failed",
        )
    except subprocess.TimeoutExpired as exc:
        duration_ms = int((time.monotonic() - start) * 1000)
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return SandboxResult(
            passed=False,
            exit_code=124,
            stdout=out[-16000:],
            stderr=(err + f"\n[SANDBOX TIMEOUT] Killed after {settings.sandbox_timeout_seconds}s.").strip()[-16000:],
            timed_out=True,
            duration_ms=duration_ms,
            error_reason="timeout",
        )


def _ignore_copy_patterns(_dir: str, names: list[str]) -> set[str]:
    return {n for n in names if n in ("__pycache__", ".pytest_cache", ".venv", "venv", ".mypy_cache")}


def run_sandbox_verification(
    repo_path: str | Path,
    patch_diff: str = "",
    test_diff: str = "",
    pytest_args: Optional[list[str]] = None,
    settings: Optional[Settings] = None,
) -> SandboxResult:
    """Copy workspace to temp dir, apply diffs, and run pytest in air-gapped Docker sandbox."""
    cfg = settings or get_settings()
    source_path = Path(repo_path).resolve()
    if not source_path.is_dir():
        return SandboxResult(
            passed=False,
            exit_code=1,
            stderr=f"Repository path does not exist: {source_path}",
            error_reason="invalid_repo_path",
        )

    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="auto-sre-sandbox-") as tmp_root:
        workspace_copy = Path(tmp_root) / "app"
        shutil.copytree(source_path, workspace_copy, ignore=_ignore_copy_patterns)
        _ensure_git_repo(workspace_copy)

        if patch_diff.strip():
            ok, err = _apply_diff_with_git(workspace_copy, patch_diff, "patch_diff")
            if not ok:
                return SandboxResult(
                    passed=False,
                    exit_code=2,
                    stderr=err,
                    duration_ms=int((time.monotonic() - start) * 1000),
                    error_reason="patch_apply_failed",
                )

        if test_diff.strip():
            ok, err = _apply_diff_with_git(workspace_copy, test_diff, "test_diff")
            if not ok:
                return SandboxResult(
                    passed=False,
                    exit_code=2,
                    stderr=err,
                    duration_ms=int((time.monotonic() - start) * 1000),
                    error_reason="test_apply_failed",
                )

        cmd = ["python", "-m", "pytest", "-v", "--tb=short"] + (pytest_args or [])
        if cfg.sandbox_use_local_fallback:
            logger.warning("Running sandbox verification via local subprocess fallback (Docker disabled)")
            return _run_local_subprocess(workspace_copy, cfg, cmd)
        return _run_in_docker(workspace_copy, cfg, cmd)
