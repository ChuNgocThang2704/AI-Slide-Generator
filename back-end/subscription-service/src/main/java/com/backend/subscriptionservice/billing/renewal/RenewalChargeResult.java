package com.backend.subscriptionservice.billing.renewal;

public record RenewalChargeResult(
        boolean successful,
        String providerTransactionId,
        String failureCode,
        String failureMessage,
        boolean retryable
) {

    public static RenewalChargeResult success(String providerTransactionId) {
        return new RenewalChargeResult(true, providerTransactionId, null, null, false);
    }

    public static RenewalChargeResult failure(String code, String message, boolean retryable) {
        return new RenewalChargeResult(false, null, code, message, retryable);
    }
}
