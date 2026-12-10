package com.backend.subscriptionservice.repository;

import com.backend.subscriptionservice.entity.SubscriptionPackage;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface SubscriptionPackageRepository extends JpaRepository<SubscriptionPackage, UUID> {

    Optional<SubscriptionPackage> findFirstByCodeOrderByBillingCycleAsc(String code);

    Optional<SubscriptionPackage> findByCodeAndBillingCycle(String code, Integer billingCycle);

    List<SubscriptionPackage> findByCode(String code);

    boolean existsByCode(String code);

    boolean existsByCodeAndBillingCycle(String code, Integer billingCycle);
}
