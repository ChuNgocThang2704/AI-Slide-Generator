package com.backend.subscriptionservice.billing.renewal;

import java.math.BigDecimal;
import java.util.UUID;

public record RenewalChargeCommand(
        UUID agreementId,
        UUID invoiceId,
        UUID userId,
        String provider,
        String customerReference,
        String paymentMethodReference,
        BigDecimal amount,
        String currency,
        String description,
        String idempotencyKey
) {
}
