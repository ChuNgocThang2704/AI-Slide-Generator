package com.backend.subscriptionservice.billing.renewal;

import io.micrometer.core.instrument.MeterRegistry;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
public class AutomaticRenewalMetrics {

    private final MeterRegistry meterRegistry;

    public void claimed() {
        meterRegistry.counter("billing.renewal.claimed").increment();
    }

    public void succeeded(String provider) {
        meterRegistry.counter("billing.renewal.succeeded", "provider", provider).increment();
    }

    public void failed(String provider, String reason) {
        meterRegistry.counter(
                "billing.renewal.failed",
                "provider", provider == null ? "UNKNOWN" : provider,
                "reason", normalize(reason)
        ).increment();
    }

    private String normalize(String value) {
        if (value == null || value.isBlank()) {
            return "UNKNOWN";
        }
        String normalized = value.replaceAll("[^A-Za-z0-9_-]", "_");
        return normalized.length() <= 50 ? normalized : normalized.substring(0, 50);
    }
}
