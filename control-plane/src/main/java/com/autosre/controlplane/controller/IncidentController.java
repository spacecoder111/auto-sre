package com.autosre.controlplane.controller;

import com.autosre.controlplane.dto.AgentRunCallbackRequest;
import com.autosre.controlplane.dto.AgentRunResponse;
import com.autosre.controlplane.dto.CreateIncidentRequest;
import com.autosre.controlplane.dto.IncidentResponse;
import com.autosre.controlplane.dto.IncidentStatsResponse;
import com.autosre.controlplane.dto.PagedIncidentResponse;
import com.autosre.controlplane.service.IncidentService;
import com.autosre.controlplane.service.StatsService;
import jakarta.validation.Valid;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1")
public class IncidentController {

    private final IncidentService incidentService;
    private final StatsService statsService;

    public IncidentController(IncidentService incidentService, StatsService statsService) {
        this.incidentService = incidentService;
        this.statsService = statsService;
    }

    @PostMapping("/incidents")
    public ResponseEntity<IncidentResponse> createIncident(@Valid @RequestBody CreateIncidentRequest request) {
        IncidentService.IngestResult result = incidentService.ingestIncident(request);
        HttpStatus status = result.deduplicated() ? HttpStatus.OK : HttpStatus.ACCEPTED;
        return ResponseEntity.status(status).body(result.response());
    }

    @PostMapping("/incidents/{id}/runs")
    public ResponseEntity<AgentRunResponse> recordAgentRun(
            @PathVariable UUID id,
            @Valid @RequestBody AgentRunCallbackRequest request) {
        AgentRunResponse response = incidentService.recordAgentRun(id, request);
        return ResponseEntity.status(HttpStatus.CREATED).body(response);
    }

    @GetMapping("/incidents")
    public ResponseEntity<PagedIncidentResponse> listIncidents(
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size) {
        return ResponseEntity.ok(incidentService.listIncidents(page, size));
    }

    @GetMapping("/incidents/{id}")
    public ResponseEntity<IncidentResponse> getIncident(@PathVariable UUID id) {
        return ResponseEntity.ok(incidentService.getIncident(id));
    }

    @DeleteMapping("/incidents")
    public ResponseEntity<Void> clearIncidents() {
        incidentService.deleteAllIncidents();
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/stats")
    public ResponseEntity<IncidentStatsResponse> getStats() {
        return ResponseEntity.ok(statsService.getStats());
    }
}
