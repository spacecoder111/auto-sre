package com.autosre.controlplane.service;

import com.autosre.controlplane.dto.WorkerHealJobRequest;
import com.autosre.controlplane.model.Incident;
import com.autosre.controlplane.model.IncidentStatus;
import com.autosre.controlplane.repository.IncidentRepository;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

@Service
public class WorkerDispatchService {

    private static final Logger log = LoggerFactory.getLogger(WorkerDispatchService.class);

    private final RestClient aiWorkerRestClient;
    private final IncidentRepository incidentRepository;
    private final int maxDispatchAttempts;
    private final long initialBackoffMs;
    private final double backoffMultiplier;

    public WorkerDispatchService(
            RestClient aiWorkerRestClient,
            IncidentRepository incidentRepository,
            @Value("${autosre.ai-worker.max-dispatch-attempts:4}") int maxDispatchAttempts,
            @Value("${autosre.ai-worker.initial-backoff-ms:500}") long initialBackoffMs,
            @Value("${autosre.ai-worker.backoff-multiplier:2.0}") double backoffMultiplier) {
        this.aiWorkerRestClient = aiWorkerRestClient;
        this.incidentRepository = incidentRepository;
        this.maxDispatchAttempts = Math.max(1, maxDispatchAttempts);
        this.initialBackoffMs = Math.max(0L, initialBackoffMs);
        this.backoffMultiplier = Math.max(1.0, backoffMultiplier);
    }

    @Async("workerDispatchExecutor")
    public void dispatchHealJob(WorkerHealJobRequest request) {
        UUID incidentId = request.incidentId();
        MDC.put("incidentId", incidentId.toString());
        try {
            long backoffMs = initialBackoffMs;
            for (int attempt = 1; attempt <= maxDispatchAttempts; attempt++) {
                try {
                    aiWorkerRestClient.post()
                            .uri("/jobs/heal")
                            .contentType(MediaType.APPLICATION_JSON)
                            .body(request)
                            .retrieve()
                            .toBodilessEntity();
                    markStatus(incidentId, IncidentStatus.RUNNING, IncidentStatus.PENDING);
                    log.info("Dispatched heal job to ai-worker on attempt {}/{}", attempt, maxDispatchAttempts);
                    return;
                } catch (RestClientException ex) {
                    log.warn(
                            "Failed to dispatch heal job on attempt {}/{}: {}",
                            attempt,
                            maxDispatchAttempts,
                            ex.getMessage());
                    if (attempt < maxDispatchAttempts) {
                        sleepQuietly(backoffMs);
                        backoffMs = Math.round(backoffMs * backoffMultiplier);
                    }
                }
            }
            log.error("Exhausted all {} dispatch attempts to ai-worker", maxDispatchAttempts);
            markStatus(incidentId, IncidentStatus.FAILED, IncidentStatus.PENDING);
        } finally {
            MDC.remove("incidentId");
        }
    }

    private void markStatus(UUID incidentId, IncidentStatus target, IncidentStatus expectedCurrent) {
        incidentRepository.findById(incidentId).ifPresent(incident -> {
            if (incident.getStatus() == expectedCurrent) {
                incident.setStatus(target);
                incidentRepository.save(incident);
            }
        });
    }

    private void sleepQuietly(long millis) {
        if (millis <= 0) {
            return;
        }
        try {
            Thread.sleep(millis);
        } catch (InterruptedException ie) {
            Thread.currentThread().interrupt();
        }
    }
}
