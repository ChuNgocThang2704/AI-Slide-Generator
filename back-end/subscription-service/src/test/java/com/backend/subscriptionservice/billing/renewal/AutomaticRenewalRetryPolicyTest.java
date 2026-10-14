package com.backend.subscriptionservice.billing.renewal;

import org.junit.jupiter.api.Test;

import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;

class AutomaticRenewalRetryPolicyTest {

    @Test
    void appliesIncreasingBackoffAndCapsAtTwentyFourHours() {
        Instant failedAt = Instant.parse("2026-10-14T00:00:00Z");
        AutomaticRenewalRetryPolicy policy = new AutomaticRenewalRetryPolicy();

        assertThat(policy.nextRetryAt(failedAt, 0)).isEqualTo(failedAt.plusSeconds(3600));
        assertThat(policy.nextRetryAt(failedAt, 1)).isEqualTo(failedAt.plusSeconds(21600));
        assertThat(policy.nextRetryAt(failedAt, 2)).isEqualTo(failedAt.plusSeconds(86400));
        assertThat(policy.nextRetryAt(failedAt, 9)).isEqualTo(failedAt.plusSeconds(86400));
    }
}
