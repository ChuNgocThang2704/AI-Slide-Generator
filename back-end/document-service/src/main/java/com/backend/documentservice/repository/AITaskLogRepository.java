package com.backend.documentservice.repository;

import com.backend.documentservice.entity.AITaskLog;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

@Repository
public interface AITaskLogRepository extends JpaRepository<AITaskLog, UUID> {
    List<AITaskLog> findByProjectId(UUID projectId);
    List<AITaskLog> findByProjectIdOrderByStartedAtDesc(UUID projectId);

    /** Status, start and end of one owner's text-generation runs (first run and each revision) in a range. */
    @Query("SELECT l.status, l.startedAt, l.completedAt FROM AITaskLog l WHERE l.taskType = :taskType " +
            "AND l.startedAt >= :startDate AND l.startedAt < :endDate " +
            "AND l.projectId IN (SELECT p.id FROM Project p WHERE p.ownerId = :ownerId)")
    List<Object[]> findRunsForOwner(@Param("ownerId") UUID ownerId, @Param("taskType") int taskType,
                                    @Param("startDate") Instant startDate, @Param("endDate") Instant endDate);
}
