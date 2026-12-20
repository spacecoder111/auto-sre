CREATE TABLE incidents (
    id                 UUID PRIMARY KEY,
    repo_url           VARCHAR(512) NOT NULL,
    branch             VARCHAR(255) NOT NULL DEFAULT 'main',
    stack_trace_hash   VARCHAR(64)  NOT NULL UNIQUE,
    exception_type     VARCHAR(255) NOT NULL,
    raw_stack_trace    TEXT         NOT NULL,
    status             VARCHAR(32)  NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'PR_OPENED', 'ESCALATED_HUMAN', 'FAILED')),
    pr_url             VARCHAR(1024),
    pr_number          INT,
    retry_count        INT          NOT NULL DEFAULT 0,
    total_tokens_used  INT          NOT NULL DEFAULT 0,
    resolution_time_ms BIGINT,
    deduplicated_hits  INT          NOT NULL DEFAULT 0,
    created_at         TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at         TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_incidents_status ON incidents (status);
CREATE INDEX idx_incidents_created_at ON incidents (created_at DESC);

CREATE TABLE agent_runs (
    id                   UUID PRIMARY KEY,
    incident_id          UUID        NOT NULL REFERENCES incidents (id) ON DELETE CASCADE,
    step_name            VARCHAR(32) NOT NULL CHECK (step_name IN ('LOCATE', 'PATCH', 'VERIFY', 'PR_CREATE')),
    attempt_number       INT         NOT NULL DEFAULT 1,
    generated_patch_diff TEXT,
    generated_test_diff  TEXT,
    sandbox_stdout       TEXT,
    sandbox_stderr       TEXT,
    passed               BOOLEAN     NOT NULL DEFAULT FALSE,
    tokens_used          INT         NOT NULL DEFAULT 0,
    duration_ms          BIGINT      NOT NULL DEFAULT 0,
    created_at           TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_agent_runs_incident_id ON agent_runs (incident_id, attempt_number, created_at);
