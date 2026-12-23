package com.autosre.controlplane.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.verify;

import com.autosre.controlplane.dto.AgentRunCallbackRequest;
import com.autosre.controlplane.dto.CreateIncidentRequest;
import com.autosre.controlplane.dto.IncidentStatsResponse;
import com.autosre.controlplane.model.AgentStepName;
import com.autosre.controlplane.model.IncidentStatus;
import org.junit.jupiter.api.Test;
import org.springframework.test.context.transaction.TestTransaction;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.transaction.annotation.Transactional;

@SpringBootTest
@ActiveProfiles("test")
@Transactional
class IncidentServiceTest {

    @Autowired
    private IncidentService incidentService;

    @Autowired
    private StatsService statsService;

    @MockitoBean
    private WorkerDispatchService workerDispatchService;

    @Test
    void deduplicatesActiveCrashStormAndDoesNotRedispatch() {
        CreateIncidentRequest req = new CreateIncidentRequest(
                "/workspace/demo-target-app",
                "main",
                "ZeroDivisionError",
                """
                Traceback (most recent call last):
                  File "/app/app/orders.py", line 68, in calculate_average_unit_price
                ZeroDivisionError: division by zero
                """);

        IncidentService.IngestResult first = incidentService.ingestIncident(req);
        IncidentService.IngestResult second = incidentService.ingestIncident(req);

        assertThat(first.deduplicated()).isFalse();
        assertThat(first.response().status()).isEqualTo(IncidentStatus.PENDING);
        assertThat(second.deduplicated()).isTrue();
        assertThat(second.response().id()).isEqualTo(first.response().id());
        assertThat(second.response().deduplicatedHits()).isEqualTo(1);
        verifyNoInteractions(workerDispatchService);
        TestTransaction.flagForCommit();
        TestTransaction.end();
        incidentService.deleteAllIncidents();
        verify(workerDispatchService, times(1)).dispatchHealJob(any());
    }

    @Test
    void keepsDifferentBranchesSeparateAndSkipsRolledBackDispatch() {
        var first = incidentService.ingestIncident(new CreateIncidentRequest("repo", "Feature", "Error", "trace"));
        var second = incidentService.ingestIncident(new CreateIncidentRequest("repo", "feature", "Error", "trace"));
        assertThat(second.response().id()).isNotEqualTo(first.response().id());
        TestTransaction.flagForRollback();
        TestTransaction.end();
        verifyNoInteractions(workerDispatchService);
    }

    @Test
    void recordsCallbacksAndComputesPassAt1AndPassAt3Stats() {
        CreateIncidentRequest req = new CreateIncidentRequest(
                "/workspace/demo-target-app",
                "main",
                "AttributeError",
                """
                Traceback (most recent call last):
                  File "/app/app/billing.py", line 30, in apply_promo_code
                AttributeError: 'NoneType' object has no attribute 'lower'
                """);

        IncidentService.IngestResult created = incidentService.ingestIncident(req);
        var incidentId = created.response().id();

        incidentService.recordAgentRun(incidentId, new AgentRunCallbackRequest(
                AgentStepName.LOCATE, 1, null, null, null, null, true, 0, 120L,
                IncidentStatus.RUNNING, null, null, null));

        incidentService.recordAgentRun(incidentId, new AgentRunCallbackRequest(
                AgentStepName.VERIFY, 1, "diff --git a/app/billing.py b/app/billing.py",
                "diff --git a/tests/test_reg.py b/tests/test_reg.py",
                "1 passed", "", true, 850, 950L,
                IncidentStatus.PR_OPENED, "local://branches/auto-sre/fix-1", 1, 2500L));

        IncidentStatsResponse stats = statsService.getStats();
        assertThat(stats.totalIncidents()).isEqualTo(1);
        assertThat(stats.prOpenedCount()).isEqualTo(1);
        assertThat(stats.passAt1Rate()).isEqualTo(100.0);
        assertThat(stats.passAt3Rate()).isEqualTo(100.0);
        assertThat(stats.averageFixLatencyMs()).isEqualTo(2500.0);
        assertThat(stats.totalTokensUsed()).isEqualTo(850);
    }
}
