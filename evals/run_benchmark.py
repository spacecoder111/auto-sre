#!/usr/bin/env python3
"""Automated end-to-end evaluation benchmark runner for Auto-SRE.

Workflow:
1. Optionally resets the target repo to clean `main` (if it is a standalone git checkout).
2. Clears previous test incidents via DELETE /api/v1/incidents.
3. Fires all 6 bug-triggering HTTP requests from evals/bug_catalog.json against demo-target-app.
4. Discovers each created incident and polls GET /api/v1/incidents/{id} until terminal state
   (PR_OPENED, ESCALATED_HUMAN, or FAILED).
5. Prints a formatted summary table (Pass@1 %, Pass@3 %, MTTR, Avg Tokens/Fix, Est. Cost/Fix)
   and writes the live results directly into BENCHMARKS.md.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

TERMINAL_STATUSES = {"PR_OPENED", "ESCALATED_HUMAN", "FAILED"}

# Blended approximate cost per 1K tokens (USD) for reference reporting.
DEFAULT_COST_PER_1K_TOKENS = 0.005


@dataclass
class BugResult:
    bug_id: str
    module: str
    expected_exception: str
    incident_id: str
    status: str
    attempts_used: int
    tokens_used: int
    resolution_time_ms: int
    pr_url: str


def reset_target_repo(repo_path: Path, branch: str = "main") -> None:
    """Reset target repo to clean base branch only when it owns a standalone .git directory."""
    if not (repo_path / ".git").exists():
        print(f"[INFO] Skipping git reset for {repo_path} (no standalone .git directory).")
        return
    subprocess.run(["git", "checkout", "-f", branch], cwd=str(repo_path), check=True)
    subprocess.run(["git", "clean", "-fd"], cwd=str(repo_path), check=True)
    print(f"[INFO] Reset {repo_path} to clean '{branch}'.")


def clear_incidents(client: httpx.Client, control_plane_url: str) -> None:
    resp = client.delete(f"{control_plane_url}/api/v1/incidents")
    resp.raise_for_status()
    print("[INFO] Cleared previous incidents in Control Plane.")


def list_incidents(client: httpx.Client, control_plane_url: str) -> list[dict[str, Any]]:
    resp = client.get(f"{control_plane_url}/api/v1/incidents", params={"page": 0, "size": 100})
    resp.raise_for_status()
    return resp.json().get("content", [])


def find_incident_for_exception(
    client: httpx.Client,
    control_plane_url: str,
    exception_type: str,
    seen_ids: set[str],
    wait_seconds: float = 15.0,
) -> dict[str, Any] | None:
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        for incident in list_incidents(client, control_plane_url):
            if incident["id"] not in seen_ids and incident.get("exceptionType") == exception_type:
                return incident
        time.sleep(0.5)
    return None


def poll_until_terminal(
    client: httpx.Client,
    control_plane_url: str,
    incident_id: str,
    timeout_seconds: float,
    poll_interval: float = 2.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    latest: dict[str, Any] = {}
    while time.monotonic() < deadline:
        resp = client.get(f"{control_plane_url}/api/v1/incidents/{incident_id}")
        resp.raise_for_status()
        latest = resp.json()
        if latest.get("status") in TERMINAL_STATUSES:
            return latest
        time.sleep(poll_interval)
    return latest


def compute_attempts_used(incident: dict[str, Any]) -> int:
    runs = incident.get("agentRuns", [])
    verify_passes = [
        int(r.get("attemptNumber", 1))
        for r in runs
        if r.get("stepName") == "VERIFY" and r.get("passed") is True
    ]
    if verify_passes:
        return min(verify_passes)
    patch_attempts = [
        int(r.get("attemptNumber", 1))
        for r in runs
        if r.get("stepName") in ("PATCH", "VERIFY")
    ]
    return max(patch_attempts) if patch_attempts else int(incident.get("retryCount", 0)) + 1


def format_summary_table(results: list[BugResult], cost_per_1k: float) -> tuple[str, dict[str, float]]:
    total = len(results)
    resolved = [r for r in results if r.status == "PR_OPENED"]
    pass_at_1 = sum(1 for r in resolved if r.attempts_used <= 1)
    pass_at_3 = sum(1 for r in resolved if r.attempts_used <= 3)

    pass_at_1_pct = round((pass_at_1 * 100.0) / total, 2) if total else 0.0
    pass_at_3_pct = round((pass_at_3 * 100.0) / total, 2) if total else 0.0
    mttr_s = (
        round(sum(r.resolution_time_ms for r in resolved) / len(resolved) / 1000.0, 2)
        if resolved
        else 0.0
    )
    avg_tokens = round(sum(r.tokens_used for r in resolved) / len(resolved), 1) if resolved else 0.0
    est_cost = round((avg_tokens / 1000.0) * cost_per_1k, 4)

    lines = [
        "+--------------------------------+-----------------+-----------+----------+--------+-----------+",
        "| Bug ID                         | Exception       | Status    | Attempts | Tokens | MTTR (s)  |",
        "+--------------------------------+-----------------+-----------+----------+--------+-----------+",
    ]
    for r in results:
        lines.append(
            f"| {r.bug_id:<30} | {r.expected_exception:<15} | {r.status:<9} | {r.attempts_used:<8} | {r.tokens_used:<6} | {r.resolution_time_ms / 1000.0:<9.2f} |"
        )
    lines.extend(
        [
            "+--------------------------------+-----------------+-----------+----------+--------+-----------+",
            f"Pass@1: {pass_at_1_pct:.2f}% ({pass_at_1}/{total}) | "
            f"Pass@3: {pass_at_3_pct:.2f}% ({pass_at_3}/{total}) | "
            f"MTTR: {mttr_s:.2f}s | "
            f"Avg Tokens/Fix: {avg_tokens:.1f} | "
            f"Est. Cost/Fix: ${est_cost:.4f}",
        ]
    )
    metrics = {
        "total": float(total),
        "resolved": float(len(resolved)),
        "pass_at_1_pct": pass_at_1_pct,
        "pass_at_3_pct": pass_at_3_pct,
        "mttr_s": mttr_s,
        "avg_tokens": avg_tokens,
        "est_cost_usd": est_cost,
    }
    return "\n".join(lines), metrics


def write_benchmarks_markdown(
    output_path: Path,
    results: list[BugResult],
    metrics: dict[str, float],
    model_label: str,
    cost_per_1k: float,
) -> None:
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    rows = "\n".join(
        f"| `{r.bug_id}` | `{r.module}` | `{r.expected_exception}` | `{r.status}` | "
        f"{r.attempts_used} | {r.tokens_used} | {r.resolution_time_ms / 1000.0:.2f}s | {r.pr_url or 'N/A'} |"
        for r in results
    )
    content = f"""# Auto-SRE Evaluation Benchmarks

> **Last Run:** {timestamp}
> **Model / Rate:** `{model_label}` (`${cost_per_1k:.4f}` per 1K tokens blended estimate)

## Aggregate Metrics

| Metric | Value |
| :--- | :--- |
| **Bugs Evaluated** | {int(metrics['total'])} |
| **Verified PRs Opened** | {int(metrics['resolved'])} / {int(metrics['total'])} |
| **Pass@1 (%)** | **{metrics['pass_at_1_pct']:.2f}%** |
| **Pass@3 (%)** | **{metrics['pass_at_3_pct']:.2f}%** |
| **Mean Time to Resolution (MTTR)** | {metrics['mttr_s']:.2f}s |
| **Avg Tokens / Fix** | {metrics['avg_tokens']:.1f} |
| **Est. Cost / Fix (USD)** | ${metrics['est_cost_usd']:.4f} |

## Per-Bug Results

| Bug ID | Module | Exception | Status | Attempts | Tokens | Latency | PR / Branch Artifact |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | :--- |
{rows}

## Reproduce This Benchmark

```bash
make up
make benchmark
```
"""
    output_path.write_text(content, encoding="utf-8")
    print(f"[INFO] Wrote live benchmark results to {output_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Auto-SRE 6-bug evaluation benchmark.")
    parser.add_argument("--demo-url", default="http://localhost:8001", help="demo-target-app base URL")
    parser.add_argument("--control-plane-url", default="http://localhost:8080", help="Control Plane base URL")
    parser.add_argument("--catalog", default="evals/bug_catalog.json", help="Path to bug_catalog.json")
    parser.add_argument("--repo-path", default="demo-target-app", help="Target repository path")
    parser.add_argument("--branch", default="main", help="Base branch to reset to")
    parser.add_argument("--output", default="BENCHMARKS.md", help="Markdown output path")
    parser.add_argument("--incident-timeout", type=float, default=180.0, help="Seconds to wait per incident")
    parser.add_argument("--cost-per-1k", type=float, default=DEFAULT_COST_PER_1K_TOKENS, help="Blended USD per 1K tokens")
    parser.add_argument("--model-label", default="configured-llm", help="Model label written to BENCHMARKS.md")
    args = parser.parse_args()

    catalog_path = Path(args.catalog)
    bugs = json.loads(catalog_path.read_text(encoding="utf-8"))
    demo_url = args.demo_url.rstrip("/")
    cp_url = args.control_plane_url.rstrip("/")

    reset_target_repo(Path(args.repo_path), args.branch)

    results: list[BugResult] = []
    seen_ids: set[str] = set()

    with httpx.Client(timeout=30.0) as client:
        clear_incidents(client, cp_url)

        for bug in bugs:
            bug_id = bug["id"]
            exc_type = bug["expected_exception"]
            print(f"\n[RUN] Triggering {bug_id} ({bug['method']} {bug['path']})...")
            try:
                resp = client.request(bug["method"], f"{demo_url}{bug['path']}", json=bug["payload"])
                print(f"[INFO] Target app returned HTTP {resp.status_code}")
            except httpx.HTTPError as exc:
                print(f"[ERROR] Failed calling demo-target-app for {bug_id}: {exc}", file=sys.stderr)
                results.append(
                    BugResult(
                        bug_id=bug_id,
                        module=bug["module"],
                        expected_exception=exc_type,
                        incident_id="N/A",
                        status="FAILED",
                        attempts_used=0,
                        tokens_used=0,
                        resolution_time_ms=0,
                        pr_url="",
                    )
                )
                continue

            incident = find_incident_for_exception(client, cp_url, exc_type, seen_ids)
            if not incident:
                print(f"[WARN] Timed out waiting for incident ingestion ({exc_type}).", file=sys.stderr)
                results.append(
                    BugResult(
                        bug_id=bug_id,
                        module=bug["module"],
                        expected_exception=exc_type,
                        incident_id="MISSING",
                        status="FAILED",
                        attempts_used=0,
                        tokens_used=0,
                        resolution_time_ms=0,
                        pr_url="",
                    )
                )
                continue

            inc_id = incident["id"]
            seen_ids.add(inc_id)
            print(f"[INFO] Polling incident {inc_id} until terminal state...")
            final_inc = poll_until_terminal(client, cp_url, inc_id, timeout_seconds=args.incident_timeout)
            status = final_inc.get("status", "UNKNOWN")
            attempts = compute_attempts_used(final_inc)
            tokens = int(final_inc.get("totalTokensUsed", 0))
            res_ms = int(final_inc.get("resolutionTimeMs") or 0)
            pr_url = str(final_inc.get("prUrl") or "")
            print(f"[DONE] {bug_id} -> {status} (attempts={attempts}, tokens={tokens}, latency={res_ms / 1000.0:.2f}s)")
            results.append(
                BugResult(
                    bug_id=bug_id,
                    module=bug["module"],
                    expected_exception=exc_type,
                    incident_id=inc_id,
                    status=status,
                    attempts_used=attempts,
                    tokens_used=tokens,
                    resolution_time_ms=res_ms,
                    pr_url=pr_url,
                )
            )

    table, metrics = format_summary_table(results, args.cost_per_1k)
    print("\n" + table)
    write_benchmarks_markdown(Path(args.output), results, metrics, args.model_label, args.cost_per_1k)
    return 0 if metrics["resolved"] == metrics["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
