package com.backend.subscriptionservice.billing.renewal;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.Instant;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "billing.auto-renewal", name = "enabled", havingValue = "true")
@Slf4j
public class AutomaticRenewalScheduler {

    private final AutomaticRenewalEngine renewalEngine;

    @Value("${billing.auto-renewal.batch-size:25}")
    private int batchSize;

    @Scheduled(fixedDelayString = "${billing.auto-renewal.poll-delay-ms:60000}")
    public void processDueRenewals() {
        int processed = renewalEngine.processDueRenewals(Instant.now(), batchSize);
        if (processed > 0) {
            log.info("[billing-renewal] Processed {} due automatic renewals", processed);
        }
    }
}
