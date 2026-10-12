package com.backend.paymentservice.dto.response;

import java.time.Instant;

public record PaymentWebhookResult(
        String provider,
        String eventId,
        Long paymentCode,
        String status,
        boolean duplicate,
        boolean subscriptionNotified,
        Instant receivedAt
) {

    public PaymentWebhookResult asDuplicate() {
        return new PaymentWebhookResult(
                provider,
                eventId,
                paymentCode,
                status,
                true,
                subscriptionNotified,
                receivedAt
        );
    }
}
