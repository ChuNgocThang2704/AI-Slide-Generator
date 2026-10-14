package com.backend.subscriptionservice.billing.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;

public record EnableAutoRenewalRequest(
        @NotBlank String paymentProvider,
        @NotBlank String providerCustomerReference,
        @NotBlank String paymentMethodReference,
        @Min(1) @Max(10) Integer maxRetryCount
) {
}
