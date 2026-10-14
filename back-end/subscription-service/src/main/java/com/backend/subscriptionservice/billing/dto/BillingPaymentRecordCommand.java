package com.backend.subscriptionservice.billing.dto;

import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

public record BillingPaymentRecordCommand(
        UUID invoiceId,
        String providerTransactionId,
        Instant paidAt
) {

    public BillingPaymentRecordCommand {
        Objects.requireNonNull(invoiceId, "invoiceId must not be null");
        Objects.requireNonNull(paidAt, "paidAt must not be null");
        if (providerTransactionId == null || providerTransactionId.isBlank()) {
            throw new IllegalArgumentException("providerTransactionId must not be blank");
        }
        providerTransactionId = providerTransactionId.trim();
    }
}
