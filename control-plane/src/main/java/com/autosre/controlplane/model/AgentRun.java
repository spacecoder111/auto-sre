package com.autosre.controlplane.model;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;

@Entity
@Table(name = "agent_runs")
public class AgentRun {

    @Id
    @Column(name = "id", nullable = false, updatable = false)
    private UUID id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "incident_id", nullable = false)
    private Incident incident;

    @Enumerated(EnumType.STRING)
    @Column(name = "step_name", nullable = false, length = 32)
    private AgentStepName stepName;

    @Column(name = "attempt_number", nullable = false)
    private int attemptNumber = 1;

    @Column(name = "generated_patch_diff", columnDefinition = "TEXT")
    private String generatedPatchDiff;

    @Column(name = "generated_test_diff", columnDefinition = "TEXT")
    private String generatedTestDiff;

    @Column(name = "sandbox_stdout", columnDefinition = "TEXT")
    private String sandboxStdout;

    @Column(name = "sandbox_stderr", columnDefinition = "TEXT")
    private String sandboxStderr;

    @Column(name = "passed", nullable = false)
    private boolean passed = false;

    @Column(name = "tokens_used", nullable = false)
    private int tokensUsed = 0;

    @Column(name = "duration_ms", nullable = false)
    private long durationMs = 0L;

    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @PrePersist
    protected void onCreate() {
        if (this.id == null) {
            this.id = UUID.randomUUID();
        }
        if (this.createdAt == null) {
            this.createdAt = OffsetDateTime.now(ZoneOffset.UTC);
        }
    }

    public UUID getId() {
        return id;
    }

    public void setId(UUID id) {
        this.id = id;
    }

    public Incident getIncident() {
        return incident;
    }

    public void setIncident(Incident incident) {
        this.incident = incident;
    }

    public AgentStepName getStepName() {
        return stepName;
    }

    public void setStepName(AgentStepName stepName) {
        this.stepName = stepName;
    }

    public int getAttemptNumber() {
        return attemptNumber;
    }

    public void setAttemptNumber(int attemptNumber) {
        this.attemptNumber = attemptNumber;
    }

    public String getGeneratedPatchDiff() {
        return generatedPatchDiff;
    }

    public void setGeneratedPatchDiff(String generatedPatchDiff) {
        this.generatedPatchDiff = generatedPatchDiff;
    }

    public String getGeneratedTestDiff() {
        return generatedTestDiff;
    }

    public void setGeneratedTestDiff(String generatedTestDiff) {
        this.generatedTestDiff = generatedTestDiff;
    }

    public String getSandboxStdout() {
        return sandboxStdout;
    }

    public void setSandboxStdout(String sandboxStdout) {
        this.sandboxStdout = sandboxStdout;
    }

    public String getSandboxStderr() {
        return sandboxStderr;
    }

    public void setSandboxStderr(String sandboxStderr) {
        this.sandboxStderr = sandboxStderr;
    }

    public boolean isPassed() {
        return passed;
    }

    public void setPassed(boolean passed) {
        this.passed = passed;
    }

    public int getTokensUsed() {
        return tokensUsed;
    }

    public void setTokensUsed(int tokensUsed) {
        this.tokensUsed = tokensUsed;
    }

    public long getDurationMs() {
        return durationMs;
    }

    public void setDurationMs(long durationMs) {
        this.durationMs = durationMs;
    }

    public OffsetDateTime getCreatedAt() {
        return createdAt;
    }

    public void setCreatedAt(OffsetDateTime createdAt) {
        this.createdAt = createdAt;
    }
}
