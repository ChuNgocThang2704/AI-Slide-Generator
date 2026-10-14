package com.backend.subscriptionservice.billing.domain;

/**
 * A receipt is immutable after issue and can only be voided for audit purposes.
 */
public enum BillingReceiptStatus {
    ISSUED,
    VOID
}
