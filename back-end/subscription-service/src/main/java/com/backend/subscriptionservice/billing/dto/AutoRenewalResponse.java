package com.backend.subscriptionservice.billing.dto;

import com.backend.subscriptionservice.billing.domain.AutoRenewalStatus;

import java.time.Instant;
import java.util.UUID;

public record AutoRenewalResponse(
        UUID id,
        UUID subscriptionId,
        UUID packageId,
        AutoRenewalStatus status,
        String paymentProvider,
        boolean paymentMethodConfigured,
        Integer renewalIntervalMonths,
        Instant nextRenewalAt,
        Instant lastAttemptAt,
        Instant lastSuccessAt,
        Integer retryCount,
        Integer maxRetryCount,
        String lastFailureReason
) {
}
