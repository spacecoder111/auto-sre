package com.autosre.controlplane.service;

import com.autosre.controlplane.dto.AgentRunCallbackRequest;
import com.autosre.controlplane.dto.AgentRunResponse;
import com.autosre.controlplane.dto.CreateIncidentRequest;
import com.autosre.controlplane.dto.IncidentResponse;
import com.autosre.controlplane.dto.PagedIncidentResponse;
import com.autosre.controlplane.dto.WorkerHealJobRequest;
import com.autosre.controlplane.exception.IncidentNotFoundException;
import com.autosre.controlplane.model.AgentRun;
import com.autosre.controlplane.model.AgentStepName;
import com.autosre.controlplane.model.Incident;
import com.autosre.controlplane.model.IncidentStatus;
import com.autosre.controlplane.repository.AgentRunRepository;
import com.autosre.controlplane.repository.IncidentRepository;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.EnumSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.jdbc.core.ConnectionCallback;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class IncidentService {

    private static final Logger log = LoggerFactory.getLogger(IncidentService.class);
    private static final Set<IncidentStatus> DEDUP_ACTIVE_STATUSES = EnumSet.of(
            IncidentStatus.PENDING,
            IncidentStatus.RUNNING,
            IncidentStatus.PR_OPENED);

    private final JdbcTemplate db;
    private final IncidentRepository incidentRepository;
    private final AgentRunRepository agentRunRepository;
    private final DeduplicationService deduplicationService;
    private final WorkerDispatchService workerDispatchService;

    public IncidentService(
            JdbcTemplate db,
            IncidentRepository incidentRepository,
            AgentRunRepository agentRunRepository,
            DeduplicationService deduplicationService,
            WorkerDispatchService workerDispatchService) {
        this.db = db;
        this.incidentRepository = incidentRepository;
        this.agentRunRepository = agentRunRepository;
        this.deduplicationService = deduplicationService;
        this.workerDispatchService = workerDispatchService;
    }

    public record IngestResult(IncidentResponse response, boolean deduplicated) {}

    @Transactional
    public IngestResult ingestIncident(CreateIncidentRequest request) {
        String branch = request.resolvedBranch();
        String hash = deduplicationService.computeHash(
                request.repoUrl(), request.exceptionType(), request.rawStackTrace(), branch);

        MDC.put("stackTraceHash", hash);
        try {
            // A row lock alone cannot serialize simultaneous first reports of a new hash.
            // PostgreSQL releases this transaction-scoped lock on both commit and rollback.
            db.execute((ConnectionCallback<Void>) connection -> {
                if ("PostgreSQL".equals(connection.getMetaData().getDatabaseProductName())) {
                    try (var statement = connection.prepareStatement("select pg_advisory_xact_lock(?)")) {
                        statement.setLong(1, Long.parseUnsignedLong(hash.substring(0, 16), 16));
                        statement.execute();
                    }
                }
                return null;
            });
            Optional<Incident> match = incidentRepository.findByStackTraceHash(hash);
            if (match.isPresent() && DEDUP_ACTIVE_STATUSES.contains(match.get().getStatus())) {
                Incident existing = match.get();
                existing.setDeduplicatedHits(existing.getDeduplicatedHits() + 1);
                incidentRepository.save(existing);
                log.info(
                        "Deduplicated incoming crash storm for incident {} (status={}, hits={})",
                        existing.getId(),
                        existing.getStatus(),
                        existing.getDeduplicatedHits());
                return new IngestResult(IncidentResponse.from(existing, true), true);
            }

            // If a previously FAILED/ESCALATED_HUMAN incident shares the exact hash,
            // reopen it in place to keep the UNIQUE constraint intact while retrying.
            Incident incident;
            if (match.isPresent()) {
                incident = match.get();
                incident.setStatus(IncidentStatus.PENDING);
                incident.setRawStackTrace(request.rawStackTrace());
                incident.setBranch(branch);
                incident.setPrUrl(null);
                incident.setPrNumber(null);
                incident.setResolutionTimeMs(null);
                incident.setRetryCount(0);
                incident = incidentRepository.save(incident);
            } else {
                incident = new Incident();
                incident.setId(UUID.randomUUID());
                incident.setRepoUrl(request.repoUrl().trim());
                incident.setBranch(branch);
                incident.setStackTraceHash(hash);
                incident.setExceptionType(request.exceptionType().trim());
                incident.setRawStackTrace(request.rawStackTrace());
                incident.setStatus(IncidentStatus.PENDING);
                incident = incidentRepository.saveAndFlush(incident);
            }

            WorkerHealJobRequest job = new WorkerHealJobRequest(
                    incident.getId(),
                    incident.getRepoUrl(),
                    incident.getBranch(),
                    incident.getExceptionType(),
                    incident.getRawStackTrace());
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    workerDispatchService.dispatchHealJob(job);
                }
            });

            log.info("Accepted new incident {} for autonomous healing", incident.getId());
            return new IngestResult(IncidentResponse.from(incident, false), false);
        } finally {
            MDC.remove("stackTraceHash");
        }
    }

    @Transactional
    public AgentRunResponse recordAgentRun(UUID incidentId, AgentRunCallbackRequest request) {
        Incident incident = incidentRepository.findLockedById(incidentId)
                .orElseThrow(() -> new IncidentNotFoundException(incidentId));

        AgentRun run = new AgentRun();
        run.setId(UUID.randomUUID());
        run.setStepName(request.stepName());
        run.setAttemptNumber(request.attemptNumber());
        run.setGeneratedPatchDiff(request.generatedPatchDiff());
        run.setGeneratedTestDiff(request.generatedTestDiff());
        run.setSandboxStdout(request.sandboxStdout());
        run.setSandboxStderr(request.sandboxStderr());
        run.setPassed(request.passed());
        run.setTokensUsed(request.tokensUsed());
        run.setDurationMs(request.durationMs());
        incident.addAgentRun(run);
        run = agentRunRepository.save(run);

        incident.setTotalTokensUsed(incident.getTotalTokensUsed() + request.tokensUsed());
        if (request.stepName() == AgentStepName.PATCH || request.stepName() == AgentStepName.VERIFY) {
            int retries = Math.max(0, request.attemptNumber() - 1);
            if (retries > incident.getRetryCount()) {
                incident.setRetryCount(retries);
            }
        }
        if (request.prUrl() != null && !request.prUrl().isBlank()) {
            incident.setPrUrl(request.prUrl().trim());
        }
        if (request.prNumber() != null) {
            incident.setPrNumber(request.prNumber());
        }
        if (request.incidentStatus() != null) {
            incident.setStatus(request.incidentStatus());
            if (request.resolutionTimeMs() != null) {
                incident.setResolutionTimeMs(request.resolutionTimeMs());
            } else if (isTerminal(request.incidentStatus()) && incident.getCreatedAt() != null) {
                long elapsedMs = Duration.between(
                        incident.getCreatedAt(), OffsetDateTime.now(ZoneOffset.UTC)).toMillis();
                incident.setResolutionTimeMs(Math.max(0L, elapsedMs));
            }
        } else if (incident.getStatus() == IncidentStatus.PENDING) {
            incident.setStatus(IncidentStatus.RUNNING);
        }

        incidentRepository.save(incident);
        return AgentRunResponse.from(run);
    }

    @Transactional(readOnly = true)
    public PagedIncidentResponse listIncidents(int page, int size) {
        int safePage = Math.max(0, page);
        int safeSize = Math.min(Math.max(1, size), 100);
        Pageable pageable = PageRequest.of(safePage, safeSize, Sort.by(Sort.Direction.DESC, "createdAt"));
        Page<Incident> result = incidentRepository.findAll(pageable);
        List<IncidentResponse> content = result.getContent().stream()
                .map(i -> IncidentResponse.from(i, false))
                .toList();
        return new PagedIncidentResponse(
                content,
                result.getNumber(),
                result.getSize(),
                result.getTotalElements(),
                result.getTotalPages());
    }

    @Transactional(readOnly = true)
    public IncidentResponse getIncident(UUID id) {
        Incident incident = incidentRepository.findWithRunsById(id)
                .orElseThrow(() -> new IncidentNotFoundException(id));
        return IncidentResponse.from(incident, false);
    }

    @Transactional
    public void deleteAllIncidents() {
        incidentRepository.deleteAll();
    }

    private boolean isTerminal(IncidentStatus status) {
        return status == IncidentStatus.PR_OPENED
                || status == IncidentStatus.ESCALATED_HUMAN
                || status == IncidentStatus.FAILED;
    }
}
