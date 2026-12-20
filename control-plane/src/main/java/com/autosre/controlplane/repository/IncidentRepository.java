package com.autosre.controlplane.repository;

import com.autosre.controlplane.model.Incident;
import com.autosre.controlplane.model.IncidentStatus;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface IncidentRepository extends JpaRepository<Incident, UUID> {

    Optional<Incident> findByStackTraceHash(String stackTraceHash);

    Optional<Incident> findByStackTraceHashAndStatusIn(String stackTraceHash, Collection<IncidentStatus> statuses);

    @EntityGraph(attributePaths = {"agentRuns"})
    Optional<Incident> findWithRunsById(UUID id);

    @Override
    @EntityGraph(attributePaths = {"agentRuns"})
    Page<Incident> findAll(Pageable pageable);

    @EntityGraph(attributePaths = {"agentRuns"})
    List<Incident> findAllByOrderByCreatedAtDesc();

    @Query("SELECT COALESCE(SUM(i.deduplicatedHits), 0) FROM Incident i")
    long sumDeduplicatedHits();

    @Query("SELECT COALESCE(SUM(i.totalTokensUsed), 0) FROM Incident i")
    long sumTotalTokensUsed();

    long countByStatus(IncidentStatus status);
}
