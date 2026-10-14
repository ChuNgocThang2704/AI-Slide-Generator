package com.backend.subscriptionservice.billing.repository;

import com.backend.subscriptionservice.billing.domain.AutoRenewalAgreement;
import com.backend.subscriptionservice.billing.domain.AutoRenewalStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface AutoRenewalAgreementRepository extends JpaRepository<AutoRenewalAgreement, UUID> {

    Optional<AutoRenewalAgreement> findBySubscriptionId(UUID subscriptionId);

    List<AutoRenewalAgreement> findByUserIdOrderByCreatedAtDesc(UUID userId);

    boolean existsBySubscriptionIdAndStatus(UUID subscriptionId, AutoRenewalStatus status);
}
