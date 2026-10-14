package com.backend.subscriptionservice.billing.domain;

/**
 * Business reason for issuing an invoice.
 */
public enum BillingDocumentType {
    INITIAL_PURCHASE,
    AUTOMATIC_RENEWAL,
    MANUAL_RENEWAL,
    PLAN_CHANGE
}
