package com.autosre.controlplane.dto;

import com.autosre.controlplane.model.AgentRun;
import com.autosre.controlplane.model.AgentStepName;
import java.time.OffsetDateTime;
import java.util.UUID;

public record AgentRunResponse(
        UUID id,
        UUID incidentId,
        AgentStepName stepName,
        int attemptNumber,
        String generatedPatchDiff,
        String generatedTestDiff,
        String sandboxStdout,
        String sandboxStderr,
        boolean passed,
        int tokensUsed,
        long durationMs,
        OffsetDateTime createdAt
) {
    public static AgentRunResponse from(AgentRun run) {
        return new AgentRunResponse(
                run.getId(),
                run.getIncident().getId(),
                run.getStepName(),
                run.getAttemptNumber(),
                run.getGeneratedPatchDiff(),
                run.getGeneratedTestDiff(),
                run.getSandboxStdout(),
                run.getSandboxStderr(),
                run.isPassed(),
                run.getTokensUsed(),
                run.getDurationMs(),
                run.getCreatedAt()
        );
    }
}
