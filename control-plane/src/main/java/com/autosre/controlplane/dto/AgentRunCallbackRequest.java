package com.autosre.controlplane.dto;

import com.autosre.controlplane.model.AgentStepName;
import com.autosre.controlplane.model.IncidentStatus;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

public record AgentRunCallbackRequest(
        @NotNull(message = "stepName is required")
        AgentStepName stepName,

        @Min(value = 1, message = "attemptNumber must be >= 1")
        int attemptNumber,

        String generatedPatchDiff,
        String generatedTestDiff,
        String sandboxStdout,
        String sandboxStderr,
        boolean passed,

        @Min(value = 0, message = "tokensUsed must be >= 0")
        int tokensUsed,

        @Min(value = 0, message = "durationMs must be >= 0")
        long durationMs,

        IncidentStatus incidentStatus,
        String prUrl,
        Integer prNumber,
        Long resolutionTimeMs
) {}
