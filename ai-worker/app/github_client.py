"""GitHub PR creation and local DRY_RUN_PR branch/commit handler."""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from uuid import UUID

from app.config import Settings, get_settings
from app.diff_utils import extract_modified_files, strip_markdown_fences

logger = logging.getLogger(__name__)


@dataclass
class PullRequestResult:
    pr_url: str
    pr_number: int
    branch_name: str
    dry_run: bool
    files_changed: list[str]


def _extract_github_slug(repo_url: str) -> Optional[str]:
    """Extract 'owner/repo' from HTTPS or SSH GitHub URLs."""
    https_match = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", repo_url.strip())
    if https_match:
        return f"{https_match.group(1)}/{https_match.group(2)}"
    return None


def _run_git(cwd: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )


def _format_pr_body(
    incident_id: UUID,
    exception_type: str,
    root_cause: str,
    files_changed: list[str],
    attempt_count: int,
    sandbox_stdout: str,
    confidence_score: float,
    local_verification: bool,
) -> str:
    runner = "local pytest subprocess" if local_verification else "Docker sandbox with networking disabled"
    files_md = "\n".join(f"- `{f}`" for f in files_changed) or "- (none listed)"
    trimmed_stdout = (sandbox_stdout or "").strip()[-4000:]
    return f"""## Auto-SRE Autonomous Hotfix

**Incident ID:** `{incident_id}`
**Exception:** `{exception_type}`
**Confidence Score:** `{confidence_score:.2f}`
**Verification Attempts:** `{attempt_count}`

### Root Cause Analysis
{root_cause}

### Files Changed
{files_md}

### Verification (`pytest -v --tb=short`)
```text
{trimmed_stdout}
```

---
*Generated and verified autonomously by [Auto-SRE](https://github.com/spacecoder111/auto-sre) using a {runner}.*
"""


def _apply_patch_file(repo_path: Path, diff_text: str, label: str) -> None:
    cleaned = strip_markdown_fences(diff_text)
    if not cleaned.strip():
        return
    patch_file = repo_path / f".autosre_pr_{label}.patch"
    try:
        patch_file.write_text(cleaned, encoding="utf-8")
        _run_git(repo_path, ["apply", "--whitespace=nowarn", str(patch_file)])
    finally:
        patch_file.unlink(missing_ok=True)


def create_fix_pull_request(
    *,
    incident_id: UUID,
    repo_url: str,
    base_branch: str,
    repo_path: str | Path,
    exception_type: str,
    root_cause: str,
    confidence_score: float,
    fix_unified_diff: str,
    regression_test_diff: str,
    attempt_count: int,
    sandbox_stdout: str,
    settings: Optional[Settings] = None,
) -> PullRequestResult:
    """Create a GitHub PR (when GITHUB_TOKEN set & DRY_RUN_PR=false) or a local git branch commit."""
    cfg = settings or get_settings()
    workspace = Path(repo_path).resolve()
    short_id = str(incident_id).split("-")[0]
    branch_name = f"auto-sre/fix-{short_id}"
    files_changed = sorted(
        set(extract_modified_files(fix_unified_diff) + extract_modified_files(regression_test_diff))
    )

    # Create branch and commit in cloned workspace
    _run_git(workspace, ["config", "user.name", "Auto-SRE Bot"])
    _run_git(workspace, ["config", "user.email", "auto-sre-bot@users.noreply.github.com"])
    _run_git(workspace, ["checkout", "-B", branch_name])

    _apply_patch_file(workspace, fix_unified_diff, "fix")
    _apply_patch_file(workspace, regression_test_diff, "test")

    _run_git(workspace, ["add", "-A"])
    commit_msg = f"fix: resolve {exception_type} (auto-sre incident {short_id})"
    _run_git(workspace, ["commit", "-m", commit_msg])

    pr_body = _format_pr_body(
        incident_id=incident_id,
        exception_type=exception_type,
        root_cause=root_cause,
        files_changed=files_changed,
        attempt_count=attempt_count,
        sandbox_stdout=sandbox_stdout,
        confidence_score=confidence_score,
        local_verification=cfg.sandbox_use_local_fallback,
    )

    # Persist diff artifact alongside workspace for inspection in DRY_RUN_PR mode
    artifact_path = workspace.parent / f"{branch_name.replace('/', '_')}.md"
    artifact_path.write_text(
        f"# Dry-Run PR: {commit_msg}\n\n{pr_body}\n\n## Fix Diff\n```diff\n{fix_unified_diff}\n```\n\n## Regression Test Diff\n```diff\n{regression_test_diff}\n```\n",
        encoding="utf-8",
    )

    slug = _extract_github_slug(repo_url)
    use_real_github = bool(cfg.github_token) and not cfg.dry_run_pr and slug is not None

    if use_real_github:
        from github import Auth, Github

        _run_git(workspace, ["push", "origin", branch_name])
        gh = Github(auth=Auth.Token(cfg.github_token or ""))
        gh_repo = gh.get_repo(slug or "")
        pr = gh_repo.create_pull(
            title=commit_msg,
            body=pr_body,
            head=branch_name,
            base=base_branch,
        )
        logger.info("Opened live GitHub PR #%s at %s", pr.number, pr.html_url)
        return PullRequestResult(
            pr_url=pr.html_url,
            pr_number=pr.number,
            branch_name=branch_name,
            dry_run=False,
            files_changed=files_changed,
        )

    pr_number = int(short_id, 16) % 10000 + 1
    simulated_url = f"file://{artifact_path.as_posix()}#branch={branch_name}"
    logger.info("DRY_RUN_PR active; committed fix to local branch %s (%s)", branch_name, simulated_url)
    return PullRequestResult(
        pr_url=simulated_url,
        pr_number=pr_number,
        branch_name=branch_name,
        dry_run=True,
        files_changed=files_changed,
    )
