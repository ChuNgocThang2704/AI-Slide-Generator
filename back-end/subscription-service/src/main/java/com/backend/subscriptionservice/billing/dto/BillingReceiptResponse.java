package com.backend.subscriptionservice.billing.dto;

import com.backend.subscriptionservice.billing.domain.BillingReceiptStatus;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

public record BillingReceiptResponse(
        UUID id,
        String receiptNumber,
        UUID invoiceId,
        UUID subscriptionId,
        BillingReceiptStatus status,
        BigDecimal amount,
        String currency,
        String paymentProvider,
        String providerTransactionId,
        Instant issuedAt,
        Instant voidedAt,
        String voidReason
) {
}
