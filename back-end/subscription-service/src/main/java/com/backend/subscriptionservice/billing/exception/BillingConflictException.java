package com.backend.subscriptionservice.billing.exception;

public class BillingConflictException extends RuntimeException {

    public BillingConflictException(String message) {
        super(message);
    }
}
