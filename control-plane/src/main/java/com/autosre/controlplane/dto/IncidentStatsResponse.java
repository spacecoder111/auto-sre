package com.autosre.controlplane.dto;

public record IncidentStatsResponse(
        long totalIncidents,
        long deduplicatedCount,
        long prOpenedCount,
        long escalatedHumanCount,
        long failedCount,
        long inFlightCount,
        double passAt1Rate,
        double passAt3Rate,
        double averageFixLatencyMs,
        long totalTokensUsed
) {}
