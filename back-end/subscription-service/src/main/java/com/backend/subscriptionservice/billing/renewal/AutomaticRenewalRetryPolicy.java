package com.backend.subscriptionservice.billing.renewal;

import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.Instant;
import java.util.List;

@Component
public class AutomaticRenewalRetryPolicy {

    private static final List<Duration> BACKOFFS = List.of(
            Duration.ofHours(1),
            Duration.ofHours(6),
            Duration.ofHours(24)
    );

    public Instant nextRetryAt(Instant failedAt, int completedFailures) {
        int index = Math.max(0, Math.min(completedFailures, BACKOFFS.size() - 1));
        return failedAt.plus(BACKOFFS.get(index));
    }
}
