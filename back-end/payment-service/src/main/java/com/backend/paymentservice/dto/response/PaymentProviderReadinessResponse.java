package com.backend.paymentservice.dto.response;

import lombok.Builder;
import lombok.Value;

import java.time.Instant;
import java.util.List;

@Value
@Builder
public class PaymentProviderReadinessResponse {
    String provider;
    boolean registered;
    boolean configured;
    String environment;
    List<String> missingConfiguration;
    List<String> warnings;
    Instant checkedAt;
}
