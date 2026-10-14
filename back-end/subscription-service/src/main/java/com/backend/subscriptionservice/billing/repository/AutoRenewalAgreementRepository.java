package com.backend.subscriptionservice.billing.repository;

import com.backend.subscriptionservice.billing.domain.AutoRenewalAgreement;
import com.backend.subscriptionservice.billing.domain.AutoRenewalStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.domain.Pageable;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface AutoRenewalAgreementRepository extends JpaRepository<AutoRenewalAgreement, UUID> {

    Optional<AutoRenewalAgreement> findBySubscriptionId(UUID subscriptionId);

    List<AutoRenewalAgreement> findByUserIdOrderByCreatedAtDesc(UUID userId);

    boolean existsBySubscriptionIdAndStatus(UUID subscriptionId, AutoRenewalStatus status);

    @Query("SELECT agreement.id FROM AutoRenewalAgreement agreement " +
            "WHERE agreement.status IN :statuses AND agreement.nextRenewalAt <= :now " +
            "ORDER BY agreement.nextRenewalAt ASC")
    List<UUID> findDueAgreementIds(
            @Param("statuses") Collection<AutoRenewalStatus> statuses,
            @Param("now") Instant now,
            Pageable pageable
    );

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE AutoRenewalAgreement agreement " +
            "SET agreement.status = :processingStatus, agreement.lastAttemptAt = :now " +
            "WHERE agreement.id = :agreementId " +
            "AND agreement.status IN :claimableStatuses " +
            "AND agreement.nextRenewalAt <= :now")
    int claimDueAgreement(
            @Param("agreementId") UUID agreementId,
            @Param("now") Instant now,
            @Param("processingStatus") AutoRenewalStatus processingStatus,
            @Param("claimableStatuses") Collection<AutoRenewalStatus> claimableStatuses
    );
}
