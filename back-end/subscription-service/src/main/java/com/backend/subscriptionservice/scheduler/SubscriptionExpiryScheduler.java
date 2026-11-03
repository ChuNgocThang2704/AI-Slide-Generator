package com.backend.subscriptionservice.scheduler;

import com.backend.subscriptionservice.service.UserSubscriptionService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
@Slf4j
public class SubscriptionExpiryScheduler {
    private final UserSubscriptionService subscriptionService;

    /** Expires paid subscriptions and creates the user's Free subscription at 01:00 daily. */
    @Scheduled(cron = "${app.subscription-expiry-cron:0 0 1 * * *}")
    public void expireDueSubscriptions() {
        int expired = subscriptionService.expireDueSubscriptions();
        if (expired > 0) {
            log.info("[subscription-service] Downgraded {} expired subscription(s) to Free", expired);
        }
        int expiredPayments = subscriptionService.expireStalePendingPayments();
        if (expiredPayments > 0) {
            log.info("[subscription-service] Expired {} stale pending payment(s)", expiredPayments);
        }
    }
}
