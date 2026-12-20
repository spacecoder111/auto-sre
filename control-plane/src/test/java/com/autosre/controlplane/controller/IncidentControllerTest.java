package com.autosre.controlplane.controller;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.autosre.controlplane.dto.IncidentResponse;
import com.autosre.controlplane.dto.IncidentStatsResponse;
import com.autosre.controlplane.model.IncidentStatus;
import com.autosre.controlplane.service.IncidentService;
import com.autosre.controlplane.service.StatsService;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(IncidentController.class)
class IncidentControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private IncidentService incidentService;

    @MockitoBean
    private StatsService statsService;

    @Test
    void returns202AcceptedForNewIncident() throws Exception {
        UUID id = UUID.randomUUID();
        IncidentResponse resp = new IncidentResponse(
                id, "/workspace/demo-target-app", "main", "abc123",
                "ZeroDivisionError", "trace", IncidentStatus.PENDING,
                null, null, 0, 0, null, 0, false,
                OffsetDateTime.now(ZoneOffset.UTC), OffsetDateTime.now(ZoneOffset.UTC), List.of());

        when(incidentService.ingestIncident(any()))
                .thenReturn(new IncidentService.IngestResult(resp, false));

        mockMvc.perform(post("/api/v1/incidents")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {
                                  "repoUrl": "/workspace/demo-target-app",
                                  "branch": "main",
                                  "exceptionType": "ZeroDivisionError",
                                  "rawStackTrace": "Traceback..."
                                }
                                """))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.id").value(id.toString()))
                .andExpect(jsonPath("$.deduplicated").value(false))
                .andExpect(jsonPath("$.status").value("PENDING"));
    }

    @Test
    void returns200OkForDeduplicatedIncident() throws Exception {
        UUID id = UUID.randomUUID();
        IncidentResponse resp = new IncidentResponse(
                id, "/workspace/demo-target-app", "main", "abc123",
                "ZeroDivisionError", "trace", IncidentStatus.PR_OPENED,
                "https://github.com/org/repo/pull/7", 7, 1, 1200, 3200L, 2, true,
                OffsetDateTime.now(ZoneOffset.UTC), OffsetDateTime.now(ZoneOffset.UTC), List.of());

        when(incidentService.ingestIncident(any()))
                .thenReturn(new IncidentService.IngestResult(resp, true));

        mockMvc.perform(post("/api/v1/incidents")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {
                                  "repoUrl": "/workspace/demo-target-app",
                                  "branch": "main",
                                  "exceptionType": "ZeroDivisionError",
                                  "rawStackTrace": "Traceback..."
                                }
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.deduplicated").value(true))
                .andExpect(jsonPath("$.prUrl").value("https://github.com/org/repo/pull/7"));
    }

    @Test
    void returns400OnMissingRequiredFields() throws Exception {
        mockMvc.perform(post("/api/v1/incidents")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {
                                  "repoUrl": ""
                                }
                                """))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("Validation failed for request payload"));
    }

    @Test
    void returnsAggregatedStats() throws Exception {
        when(statsService.getStats()).thenReturn(
                new IncidentStatsResponse(6, 3, 5, 1, 0, 0, 66.67, 83.33, 4500.0, 9200));

        mockMvc.perform(get("/api/v1/stats"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalIncidents").value(6))
                .andExpect(jsonPath("$.deduplicatedCount").value(3))
                .andExpect(jsonPath("$.passAt1Rate").value(66.67))
                .andExpect(jsonPath("$.passAt3Rate").value(83.33));
    }
}
