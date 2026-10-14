package com.backend.subscriptionservice.billing.domain;

/**
 * Lifecycle of an automatic-renewal agreement.
 */
public enum AutoRenewalStatus {
    ACTIVE,
    PAUSED,
    RETRY_SCHEDULED,
    EXHAUSTED,
    CANCELLED
}
