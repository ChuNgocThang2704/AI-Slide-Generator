package com.backend.subscriptionservice.billing.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

import java.time.Instant;
import java.util.UUID;

public record BillingPaymentReconciliationRequest(
        @NotNull UUID invoiceId,
        @NotBlank String providerTransactionId,
        Instant paidAt
) {
}
