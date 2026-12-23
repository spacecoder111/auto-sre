package com.autosre.controlplane.repository;

import com.autosre.controlplane.model.Incident;
import com.autosre.controlplane.model.IncidentStatus;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.transaction.annotation.Transactional;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface IncidentRepository extends JpaRepository<Incident, UUID> {

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    Optional<Incident> findByStackTraceHash(String stackTraceHash);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    Optional<Incident> findLockedById(UUID id);

    @Transactional
    @Modifying
    @Query("update Incident i set i.status = ?2, i.updatedAt = ?3 where i.id = ?1 and i.status = 'PENDING'")
    int transitionPending(UUID id, IncidentStatus status, java.time.OffsetDateTime updatedAt);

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
