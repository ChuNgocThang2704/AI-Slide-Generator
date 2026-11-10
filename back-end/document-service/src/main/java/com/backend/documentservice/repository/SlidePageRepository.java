package com.backend.documentservice.repository;

import com.backend.documentservice.entity.SlidePage;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.UUID;

@Repository
public interface SlidePageRepository extends JpaRepository<SlidePage, UUID> {
    List<SlidePage> findByProjectIdOrderByPageIndexAsc(UUID projectId);

    @Query("SELECT COUNT(s) FROM SlidePage s WHERE s.projectId IN (SELECT p.id FROM Project p WHERE p.ownerId = :ownerId)")
    long countForOwner(@Param("ownerId") UUID ownerId);
}
