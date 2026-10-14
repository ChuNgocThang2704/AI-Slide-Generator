package com.backend.subscriptionservice.billing.repository;

import com.backend.subscriptionservice.billing.domain.BillingReceipt;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface BillingReceiptRepository extends JpaRepository<BillingReceipt, UUID> {

    Optional<BillingReceipt> findByReceiptNumber(String receiptNumber);

    Optional<BillingReceipt> findByInvoiceId(UUID invoiceId);

    Optional<BillingReceipt> findByProviderTransactionId(String providerTransactionId);

    List<BillingReceipt> findByUserIdOrderByIssuedAtDesc(UUID userId);

    boolean existsByReceiptNumber(String receiptNumber);
}
