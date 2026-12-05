package com.backend.documentservice.repository;

import com.backend.documentservice.entity.Project;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

@Repository
public interface ProjectRepository extends JpaRepository<Project, UUID> {
    Page<Project> findByOwnerId(UUID ownerId, Pageable pageable);

    /**
     * Danh sách của một user khi có lọc theo tên và/hoặc trạng thái (một trong hai có thể null).
     * {@code namePattern} là mẫu LIKE đã thêm % hai đầu, ký tự thoát là '!'.
     */
    @Query("""
            SELECT p FROM Project p
            WHERE p.ownerId = :ownerId
              AND (:namePattern IS NULL OR LOWER(p.name) LIKE LOWER(:namePattern) ESCAPE '!')
              AND (:status IS NULL OR p.status = :status)
            """)
    Page<Project> findByOwnerIdAndFilters(@Param("ownerId") UUID ownerId,
                                          @Param("namePattern") String namePattern,
                                          @Param("status") Integer status,
                                          Pageable pageable);

    @Query("SELECT COUNT(p) FROM Project p WHERE p.createdAt < :date")
    long countProjectsBefore(@Param("date") Instant date);

    @Query("SELECT COUNT(p) FROM Project p WHERE p.createdAt >= :startDate AND p.createdAt < :endDate")
    long countProjectsBetween(@Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    @Query("SELECT p.ownerId, COUNT(p) as cnt FROM Project p WHERE p.createdAt >= :startDate AND p.createdAt < :endDate GROUP BY p.ownerId ORDER BY cnt DESC")
    List<Object[]> findTopActiveUsersBetween(@Param("startDate") Instant startDate, @Param("endDate") Instant endDate, Pageable pageable);

    @Query("SELECT MONTH(p.createdAt) as m, COUNT(p) FROM Project p WHERE YEAR(p.createdAt) = :year AND p.createdAt >= :startDate AND p.createdAt < :endDate GROUP BY m")
    List<Object[]> countProjectsByMonth(@Param("year") int year, @Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    @Query("SELECT COUNT(DISTINCT p.ownerId) FROM Project p")
    long countDistinctOwners();

    @Query("SELECT COUNT(DISTINCT p.ownerId) FROM Project p WHERE p.createdAt >= :startDate AND p.createdAt < :endDate")
    long countDistinctOwnersBetween(@Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    long countByOwnerIdAndCreatedAtBefore(UUID ownerId, Instant date);
    long countByOwnerIdAndStatusAndCreatedAtAfter(UUID ownerId, Integer status, Instant createdAfter);
    @Query("SELECT COUNT(p) FROM Project p WHERE p.ownerId = :ownerId AND p.createdAt >= :startDate AND p.createdAt < :endDate")
    long countByOwnerIdAndCreatedAtBetween(@Param("ownerId") UUID ownerId, @Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    @Query("SELECT p.ownerId, COUNT(p) FROM Project p WHERE p.ownerId IN :userIds AND p.createdAt < :date GROUP BY p.ownerId")
    List<Object[]> countProjectsBeforeForUsers(@Param("userIds") List<UUID> userIds, @Param("date") Instant date);

    @Query("SELECT p.ownerId, COUNT(p) FROM Project p WHERE p.ownerId IN :userIds AND p.createdAt >= :startDate AND p.createdAt < :endDate GROUP BY p.ownerId")
    List<Object[]> countProjectsBetweenForUsers(@Param("userIds") List<UUID> userIds, @Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    @Query(value = "SELECT CAST(created_at AS DATE) as d, COUNT(id) FROM projects WHERE is_active = true AND created_at >= :startDate AND created_at < :endDate GROUP BY d ORDER BY d ASC", nativeQuery = true)
    List<Object[]> countProjectsByDay(@Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    /**
     * Decks a user created in a period, soft-deleted ones included. Plan limits count every deck that was
     * generated, so the statistics page must too, or deleting a deck makes the two numbers disagree.
     */
    @Query(value = "SELECT COUNT(*) FROM projects WHERE owner_id = :ownerId AND created_at >= :startDate AND created_at < :endDate", nativeQuery = true)
    long countCreatedByOwnerBetweenIncludingDeleted(@Param("ownerId") String ownerId, @Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    long countByOwnerId(UUID ownerId);

    @Query("SELECT p.status, COUNT(p) FROM Project p WHERE p.ownerId = :ownerId GROUP BY p.status")
    List<Object[]> countByStatusForOwner(@Param("ownerId") UUID ownerId);

    @Query("SELECT p.presentationMode, COUNT(p) FROM Project p WHERE p.ownerId = :ownerId GROUP BY p.presentationMode")
    List<Object[]> countByModeForOwner(@Param("ownerId") UUID ownerId);

    @Query(value = "SELECT CAST(created_at AS DATE) as d, COUNT(id) FROM projects WHERE is_active = true AND owner_id = :ownerId AND created_at >= :startDate AND created_at < :endDate GROUP BY d ORDER BY d ASC", nativeQuery = true)
    // owner_id is varchar(36): a native query would bind a UUID as raw bytes, so the id goes in as text.
    List<Object[]> countProjectsByDayForOwner(@Param("ownerId") String ownerId, @Param("startDate") Instant startDate, @Param("endDate") Instant endDate);
}
