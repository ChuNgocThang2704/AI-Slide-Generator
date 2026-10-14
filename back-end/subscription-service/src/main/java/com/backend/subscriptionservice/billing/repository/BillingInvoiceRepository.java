package com.backend.subscriptionservice.billing.repository;

import com.backend.subscriptionservice.billing.domain.BillingInvoice;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface BillingInvoiceRepository extends JpaRepository<BillingInvoice, UUID> {

    Optional<BillingInvoice> findByInvoiceNumber(String invoiceNumber);

    Optional<BillingInvoice> findByOrderCode(Long orderCode);

    Optional<BillingInvoice> findByProviderTransactionId(String providerTransactionId);

    List<BillingInvoice> findByUserIdOrderByIssuedAtDesc(UUID userId);

    boolean existsByInvoiceNumber(String invoiceNumber);
}
