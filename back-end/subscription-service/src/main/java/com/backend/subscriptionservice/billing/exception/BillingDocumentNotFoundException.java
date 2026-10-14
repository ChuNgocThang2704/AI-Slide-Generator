package com.backend.subscriptionservice.billing.exception;

public class BillingDocumentNotFoundException extends RuntimeException {

    public BillingDocumentNotFoundException(String message) {
        super(message);
    }
}
