package com.autosre.controlplane.service;

import com.autosre.controlplane.dto.IncidentStatsResponse;
import com.autosre.controlplane.model.AgentRun;
import com.autosre.controlplane.model.AgentStepName;
import com.autosre.controlplane.model.Incident;
import com.autosre.controlplane.model.IncidentStatus;
import com.autosre.controlplane.repository.IncidentRepository;
import java.util.List;
import java.util.OptionalInt;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class StatsService {

    private final IncidentRepository incidentRepository;

    public StatsService(IncidentRepository incidentRepository) {
        this.incidentRepository = incidentRepository;
    }

    @Transactional(readOnly = true)
    public IncidentStatsResponse getStats() {
        List<Incident> allIncidents = incidentRepository.findAllByOrderByCreatedAtDesc();
        long total = allIncidents.size();
        long deduplicatedCount = allIncidents.stream().mapToLong(Incident::getDeduplicatedHits).sum();
        long prOpened = allIncidents.stream().filter(i -> i.getStatus() == IncidentStatus.PR_OPENED).count();
        long escalated = allIncidents.stream().filter(i -> i.getStatus() == IncidentStatus.ESCALATED_HUMAN).count();
        long failed = allIncidents.stream().filter(i -> i.getStatus() == IncidentStatus.FAILED).count();
        long inFlight = total - prOpened - escalated - failed;
        long totalTokens = allIncidents.stream().mapToLong(Incident::getTotalTokensUsed).sum();

        long passAt1 = 0;
        long passAt3 = 0;
        for (Incident incident : allIncidents) {
            if (incident.getStatus() == IncidentStatus.PR_OPENED) {
                OptionalInt firstPassAttempt = incident.getAgentRuns().stream()
                        .filter(r -> r.getStepName() == AgentStepName.VERIFY && r.isPassed())
                        .mapToInt(AgentRun::getAttemptNumber)
                        .min();
                int attempt = firstPassAttempt.orElse(incident.getRetryCount() + 1);
                if (attempt <= 1) {
                    passAt1++;
                }
                if (attempt <= 3) {
                    passAt3++;
                }
            }
        }

        double passAt1Rate = total == 0 ? 0.0 : round2((passAt1 * 100.0) / total);
        double passAt3Rate = total == 0 ? 0.0 : round2((passAt3 * 100.0) / total);

        double avgLatencyMs = allIncidents.stream()
                .filter(i -> i.getStatus() == IncidentStatus.PR_OPENED && i.getResolutionTimeMs() != null)
                .mapToLong(Incident::getResolutionTimeMs)
                .average()
                .orElse(0.0);

        return new IncidentStatsResponse(
                total,
                deduplicatedCount,
                prOpened,
                escalated,
                failed,
                inFlight,
                passAt1Rate,
                passAt3Rate,
                round2(avgLatencyMs),
                totalTokens);
    }

    private double round2(double value) {
        return Math.round(value * 100.0) / 100.0;
    }
}
