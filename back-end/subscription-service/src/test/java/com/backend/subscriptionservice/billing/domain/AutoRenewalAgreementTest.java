package com.backend.subscriptionservice.billing.domain;

import org.junit.jupiter.api.Test;

import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;

class AutoRenewalAgreementTest {

    @Test
    void schedulesRetryThenExhaustsConfiguredAttempts() {
        Instant now = Instant.parse("2026-10-14T00:00:00Z");
        AutoRenewalAgreement agreement = AutoRenewalAgreement.builder()
                .status(AutoRenewalStatus.ACTIVE)
                .nextRenewalAt(now)
                .retryCount(0)
                .maxRetryCount(2)
                .build();

        agreement.recordFailure("Provider temporarily unavailable", now.plusSeconds(3600));

        assertThat(agreement.getStatus()).isEqualTo(AutoRenewalStatus.RETRY_SCHEDULED);
        assertThat(agreement.getRetryCount()).isEqualTo(1);
        assertThat(agreement.getNextRenewalAt()).isEqualTo(now.plusSeconds(3600));

        agreement.recordFailure("Payment method declined", now.plusSeconds(7200));

        assertThat(agreement.getStatus()).isEqualTo(AutoRenewalStatus.EXHAUSTED);
        assertThat(agreement.getRetryCount()).isEqualTo(2);
        assertThat(agreement.getLastFailureReason()).isEqualTo("Payment method declined");
    }

    @Test
    void successfulRenewalClearsRetryState() {
        Instant now = Instant.parse("2026-10-14T00:00:00Z");
        Instant nextMonth = Instant.parse("2026-11-14T00:00:00Z");
        AutoRenewalAgreement agreement = AutoRenewalAgreement.builder()
                .status(AutoRenewalStatus.RETRY_SCHEDULED)
                .retryCount(2)
                .lastFailureReason("Timeout")
                .build();

        agreement.recordSuccess(now, nextMonth);

        assertThat(agreement.getStatus()).isEqualTo(AutoRenewalStatus.ACTIVE);
        assertThat(agreement.getRetryCount()).isZero();
        assertThat(agreement.getLastFailureReason()).isNull();
        assertThat(agreement.getLastSuccessAt()).isEqualTo(now);
        assertThat(agreement.getNextRenewalAt()).isEqualTo(nextMonth);
    }
}
