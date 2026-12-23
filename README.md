# Auto-SRE — Autonomous Self-Healing Production Engineer

[![CI](https://github.com/spacecoder111/auto-sre/actions/workflows/ci.yml/badge.svg)](https://github.com/spacecoder111/auto-sre/actions/workflows/ci.yml)
![Java 21](https://img.shields.io/badge/Java-21-orange)
![Spring Boot 3.4](https://img.shields.io/badge/Spring%20Boot-3.4-brightgreen)
![Python 3.11](https://img.shields.io/badge/Python-3.11-blue)
![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-purple)
![Docker](https://img.shields.io/badge/Sandbox-Air--Gapped%20Docker-2496ED)

**Auto-SRE** is an event-driven AI reliability system that intercepts unhandled runtime crashes, deduplicates crash storms in real time, extracts surgical AST-level code context, generates and self-corrects unified Git patches via a cyclic LangGraph agent, verifies every fix inside an **air-gapped Docker sandbox**, and opens verified GitHub Pull Requests with regression tests.

---

## Incident console

Launch with `make up` and open [the console](http://localhost:8080). The welcome screen uses a bundled recording of six deterministic fixture repairs collected in a separate local benchmark. The measurements describe local pytest and simulated PRs. They do not measure the connected model or a hosted service.

Choose **Recorded demo**, enter the read-only value of `CONSOLE_KEY` from your environment and select **Connect to control plane**. The Compose default is `local-reader-only`. The browser keeps the key in memory until reload or disconnect. Without Compose set the key explicitly before starting Spring Boot. An empty key disables the console API.

- Browse the 100 newest incidents. The dashboard refreshes every 15 seconds while visible and when you return to the tab. Select **Refresh** to update immediately. Rates reflect this window. The chart shows up to ten measurements.
- Select a chart point or use **Next** to focus a repair. Open a row for step results, the latest proposed diff and a GitHub PR link when available. Check verification status before applying any proposed patch.
- Search by branch, file, exception or incident ID, filter by outcome, sort by duration and export the filtered table as CSV.
- GET /api/v1/console returns a bounded summary. GET /api/v1/console/{id} loads the patch on demand. Both require X-Key, disable caching and omit raw traces and subprocess logs.

**Local fix** means the worker committed a verified change in its own workspace. The original checkout stays unchanged. The console exports this outcome as `LOCAL_FIX`. The legacy incident API still uses `PR_OPENED` with a local URL. A dry run still needs a configured model to generate new patches. Only the bundled recording works without one.

### Browser checks

Run these commands from the repository root in a Python virtual environment. The test uses the actual static files and simulated API responses, including connection failures. It needs no database or keys.

```bash
python -m pip install playwright
python -m playwright install chromium
python tests/console_smoke.py
```

### Hosting safely

Use a dedicated Linux host with Compose v2 and Git. Copy .env.example to .env, restrict its permissions, set a random database password and console key, and configure the selected provider. Keep DRY_RUN_PR=true and SANDBOX_USE_LOCAL_FALLBACK=false. Run `make up`, check `docker compose ps` and tunnel port 8080 over SSH for private access. The console ships in the Spring Boot JAR. No Node server is needed.

All published Compose ports bind to loopback. The console key covers only its two read endpoints. Legacy incident and job routes still require a private network. Do not expose them, the Docker daemon or database to the public internet. The Docker socket grants control over the host. Use isolated infrastructure for untrusted code. Keep secrets out of target repositories. Review patches and require CI before merging. `make down` preserves database volumes.

## System Architecture

```mermaid
flowchart LR
    subgraph Prod["Production Microservice (demo-target-app)"]
        API["FastAPI Service<br/>(orders / inventory / billing)"]
        MW["Exception Interceptor Middleware<br/>(non-blocking background POST)"]
        API --> MW
    end

    subgraph CP["Control Plane (Java 21 / Spring Boot 3.4)"]
        IC["IncidentController<br/>REST API"]
        DEDUP["DeduplicationService<br/>SHA-256 Normalization"]
        DISP["WorkerDispatchService<br/>Async + Exp. Backoff"]
        STATS["StatsService<br/>Pass@1, Pass@3, MTTR"]
        PG[("PostgreSQL 16<br/>Flyway V1 Schema")]
        IC --> DEDUP --> PG
        IC --> DISP
        IC --> STATS --> PG
    end

    subgraph Worker["AI Worker (Python 3.11 / FastAPI / LangGraph)"]
        LOC["Node 1: locate_context<br/>AST + 1-Hop Call Graph"]
        PAT["Node 2: generate_patch<br/>Structured Output (PatchProposal)"]
        VER["Node 3: verify_in_sandbox<br/>git apply + pytest"]
        PR["Node 4: open_pr<br/>PyGithub / Dry-Run Local Branch"]
        ESC["Node 5: escalate_human<br/>Diagnostic Summary"]
        LOC --> PAT --> VER
        VER -- "pass" --> PR
        VER -- "fail & attempt < 3" --> PAT
        VER -- "fail & attempt >= 3" --> ESC
    end

    subgraph SBX["Air-Gapped Sandbox (auto-sre-sandbox:latest)"]
        CTN["Ephemeral Container<br/>network=none | 512m | 1 CPU<br/>cap_drop=ALL | 30s timeout"]
    end

    MW -- "POST /api/v1/incidents" --> IC
    DISP -- "POST /jobs/heal" --> LOC
    VER --> CTN
    VER -. "POST /api/v1/incidents/{id}/runs" .-> IC
    PR -. "POST /api/v1/incidents/{id}/runs" .-> IC
    ESC -. "POST /api/v1/incidents/{id}/runs" .-> IC
    PR --> GH["GitHub PR (or Local Branch)"]
```

```
[demo-target-app] --(unhandled 500)--> [Control Plane :8080] --(dedup via SHA-256)--> [PostgreSQL :5432]
                                              |
                                    (async POST /jobs/heal)
                                              v
                                     [AI Worker :8000]
                                       |  1. locate_context (AST + 1-hop calls)
                                       |  2. generate_patch (Structured LLM output)
                                       |  3. verify_in_sandbox (network=none Docker)
                                       |     └─ fail & retry < 3 -> loop to (2)
                                       |  4. open_pr (PyGithub / DRY_RUN_PR local branch)
                                       |  5. escalate_human (after MAX_RETRIES)
                                              |
                                              v
                                  [GitHub Pull Request / Local Diff Artifact]
```

---

## Key Engineering Trade-offs

| Decision | Chosen Approach | Why Not the Alternative? |
| :--- | :--- | :--- |
| **Execution Isolation** | Ephemeral air-gapped Docker container (`network_mode="none"`, `512m`, `1 CPU`, `cap_drop=["ALL"]`, `no-new-privileges`, `30s` hard kill) | Executing LLM-generated patches on the worker host risks secret exfiltration, fork bombs, filesystem corruption, and cross-run state bleed. Pre-baking dependencies into `auto-sre-sandbox:latest` keeps cold start under 1 second with zero internet access. |
| **Context Extraction** | Python `ast` slicer capturing enclosing function/class, module imports/constants, and 1-hop repo helper definitions (with line-window fallback for non-Python files) | Naive vector RAG drags in semantically similar but irrelevant files while missing exact helper signatures. Surgical AST slicing maximizes signal-to-token ratio, reduces hallucinated imports, and keeps prompts deterministic and cheap. |
| **Crash-Storm Control** | SHA-256 hash of `repo_url + branch + exception_type + normalized_top_3_frames` (stripping memory addresses, UUIDs, timestamps, and external line offsets) | During a production outage, thousands of identical 500s fire per second. Without idempotent deduplication, each request would trigger a redundant LLM loop, blowing up token spend and opening duplicate PRs. Returning `HTTP 200 OK` with `deduplicated: true` collapses storms to a single run. |
| **Self-Correction Loop** | Cyclic LangGraph state machine passing previous `patch_diff` + `sandbox_stderr` back into `generate_patch` up to `MAX_RETRIES=3` | Single-shot code generation frequently misses edge cases, diff hunk offsets, or test assertions. Grounded compiler/pytest feedback turns `Pass@1` failures into verified `Pass@3` fixes before escalating to humans. |
| **Dual-Plane Architecture** | Java 21 / Spring Boot 3.4 Control Plane + Python 3.11 / LangGraph AI Worker | Separates durable transactional state, Flyway-managed schema migrations, deduplication, and metrics (where JVM/Spring excels) from AST parsing, Docker SDK orchestration, and LLM tooling (where Python excels). |

---

## Monorepo Layout

```text
auto-sre/
├── control-plane/      # Java 21, Spring Boot 3.4, PostgreSQL 16, Flyway, Actuator
├── ai-worker/          # Python 3.11, FastAPI, LangGraph, AST extractor, Docker sandbox, PyGithub
├── demo-target-app/    # Simulated FastAPI Order & Inventory service with 6 seeded bugs
├── evals/              # Automated benchmark harness (bug_catalog.json + run_benchmark.py)
├── docker-compose.yml  # Full local stack with healthchecks & sandbox image builder
├── Makefile            # Single-command build, test, startup, and benchmark targets
├── BENCHMARKS.md       # Live evaluation results generated by evals/run_benchmark.py
└── .github/workflows/  # CI workflow (Maven tests, pytest, air-gapped sandbox smoke test)
```

---

## Quick Start (Zero-Friction Local Demo)

### Prerequisites
- Docker Engine & Docker Compose v2
- (Optional for local dev without Docker) JDK 21, Maven 3.9+, Python 3.11+
- An LLM API key (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or a local OpenAI-compatible `OPENAI_BASE_URL`)

### 1. Configure environment

```bash
cp .env.example .env
# Edit .env and set OPENAI_API_KEY (or ANTHROPIC_API_KEY / OPENAI_BASE_URL).
# Leave GITHUB_TOKEN empty and DRY_RUN_PR=true for zero-credential local PR simulation.
```

### 2. Start the full stack

```bash
make up
# Equivalent:
# docker build -t auto-sre-sandbox:latest -f ai-worker/sandbox.Dockerfile ai-worker
# docker compose up --build -d
```

Services exposed locally:
- **Control Plane API**: `http://localhost:8080` (Health: `/actuator/health`, Stats: `/api/v1/stats`)
- **AI Worker API**: `http://localhost:8000` (Health: `/health`)
- **Demo Target App**: `http://localhost:8001` (Docs: `/docs`)
- **PostgreSQL 16**: `localhost:5432`

### 3. Trigger a live crash & watch Auto-SRE heal it

```bash
# Trigger Bug #1: ZeroDivisionError on 100% discount / zero quantity average price
curl -i -X POST http://localhost:8001/orders/average-unit-price \
  -H "Content-Type: application/json" \
  -d '{"order_id": "ord-demo-1", "total_amount": 150.0, "quantity": 0}'

# Inspect incidents and nested LangGraph audit trail
curl -s http://localhost:8080/api/v1/incidents | python -m json.tool

# Check aggregated SRE metrics (Pass@1, Pass@3, MTTR, tokens)
curl -s http://localhost:8080/api/v1/stats | python -m json.tool
```

Sending the same failing request again immediately demonstrates **idempotent deduplication**: Control Plane returns `HTTP 200 OK` with `"deduplicated": true` and increments `deduplicatedHits` without spawning a second agent run.

### 4. Run the automated 6-bug evaluation benchmark

```bash
make benchmark
```

This resets `demo-target-app`, fires all 6 crash scenarios from `evals/bug_catalog.json`, polls `GET /api/v1/incidents/{id}` until every incident reaches `PR_OPENED` or `ESCALATED_HUMAN`, prints a summary table, and writes live metrics to [BENCHMARKS.md](BENCHMARKS.md).

---

## Local Verification (Without Docker)

```bash
# Java Control Plane tests (H2 PostgreSQL compatibility mode, zero external DB required)
make test-java

# Python AI Worker + Demo Target App tests
make test-python

# Compile check across all modules
make build
```

---

## Control Plane API Reference

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `POST` | `/api/v1/incidents` | Validate, normalize, deduplicate (`200 OK` on duplicate / `202 Accepted` on new), persist `PENDING`, asynchronously dispatch to `ai-worker`. |
| `POST` | `/api/v1/incidents/{id}/runs` | Internal callback from `ai-worker` persisting step telemetry (`LOCATE`, `PATCH`, `VERIFY`, `PR_CREATE`) and updating parent status/tokens/PR/MTTR. |
| `GET` | `/api/v1/incidents?page=0&size=20` | Paginated incident history with nested `agentRuns` audit trail. |
| `GET` | `/api/v1/incidents/{id}` | Single incident detail with complete audit trail. |
| `GET` | `/api/v1/stats` | Aggregated metrics: `totalIncidents`, `deduplicatedCount`, `passAt1Rate`, `passAt3Rate`, `averageFixLatencyMs`, `totalTokensUsed`. |
| `DELETE` | `/api/v1/incidents` | Benchmark helper to reset incident history between evaluation runs. |

---

## Seeded Bugs in `demo-target-app`

| ID | File | Exception | Scenario |
| :--- | :--- | :--- | :--- |
| `bug-01` | `app/orders.py` | `ZeroDivisionError` | Computing average unit price when `quantity == 0` |
| `bug-02` | `app/orders.py` | `KeyError` | Reading optional `shipping_tier` metadata field without default |
| `bug-03` | `app/inventory.py` | `IndexError` | Popping warehouse allocation from an empty sorted batch list |
| `bug-04` | `app/inventory.py` | `TypeError` | Comparing string restock threshold directly against integer stock count |
| `bug-05` | `app/billing.py` | `AttributeError` | Calling `.lower()` on `None` promo code during invoice calculation |
| `bug-06` | `app/billing.py` | `ValueError` | Parsing malformed decimal currency string in tax override without handling |

---

## Security Hardening

- **Air-gapped sandbox**: `network_mode="none"` prevents outbound HTTP/DNS calls from untrusted generated code.
- **Resource & privilege caps**: `mem_limit="512m"`, `nano_cpus=1_000_000_000`, `cap_drop=["ALL"]`, `security_opt=["no-new-privileges"]`, and a 30-second kill timeout prevent runaway loops and privilege escalation.
- **Safe diff application**: `diff_utils.py` validates unified diff syntax and rejects path traversal (`../`) or absolute file paths before `git apply --whitespace=nowarn` executes.
- **Zero-secret defaults**: `DRY_RUN_PR=true` runs the full pipeline end-to-end without requiring GitHub credentials.
- **Structured JSON logging**: Both Java (Logstash JSON layout via Logback) and Python emit machine-parseable JSON logs for ingestion by Loki/Datadog/OpenTelemetry.

---

## License

MIT
