package com.autosre.controlplane.dto;

import com.autosre.controlplane.model.Incident;
import com.autosre.controlplane.model.IncidentStatus;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

public record IncidentResponse(
        UUID id,
        String repoUrl,
        String branch,
        String stackTraceHash,
        String exceptionType,
        String rawStackTrace,
        IncidentStatus status,
        String prUrl,
        Integer prNumber,
        int retryCount,
        int totalTokensUsed,
        Long resolutionTimeMs,
        int deduplicatedHits,
        boolean deduplicated,
        OffsetDateTime createdAt,
        OffsetDateTime updatedAt,
        List<AgentRunResponse> agentRuns
) {
    public static IncidentResponse from(Incident incident, boolean deduplicated) {
        List<AgentRunResponse> runs = incident.getAgentRuns() == null
                ? List.of()
                : incident.getAgentRuns().stream().map(AgentRunResponse::from).toList();
        return new IncidentResponse(
                incident.getId(),
                incident.getRepoUrl(),
                incident.getBranch(),
                incident.getStackTraceHash(),
                incident.getExceptionType(),
                incident.getRawStackTrace(),
                incident.getStatus(),
                incident.getPrUrl(),
                incident.getPrNumber(),
                incident.getRetryCount(),
                incident.getTotalTokensUsed(),
                incident.getResolutionTimeMs(),
                incident.getDeduplicatedHits(),
                deduplicated,
                incident.getCreatedAt(),
                incident.getUpdatedAt(),
                runs
        );
    }
}
