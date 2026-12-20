package com.autosre.controlplane.repository;

import com.autosre.controlplane.model.AgentRun;
import com.autosre.controlplane.model.AgentStepName;
import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface AgentRunRepository extends JpaRepository<AgentRun, UUID> {

    List<AgentRun> findByIncidentIdOrderByAttemptNumberAscCreatedAtAsc(UUID incidentId);

    List<AgentRun> findByStepNameAndPassedTrue(AgentStepName stepName);
}
