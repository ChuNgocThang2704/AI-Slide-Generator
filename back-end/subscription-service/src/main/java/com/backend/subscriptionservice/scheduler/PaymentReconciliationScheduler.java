package com.backend.subscriptionservice.scheduler;

import com.backend.subscriptionservice.service.UserSubscriptionService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
@Slf4j
public class PaymentReconciliationScheduler {
    private final UserSubscriptionService subscriptionService;

    /** Reconciles pending payments at 01:00 daily, independently of a user's browser session. */
    @Scheduled(cron = "${app.payment-reconciliation-cron:0 0 1 * * *}")
    public void reconcilePendingPayments() {
        int reconciled = subscriptionService.reconcilePendingPayments();
        if (reconciled > 0) {
            log.info("[subscription-service] Reconciled {} pending payment(s)", reconciled);
        }
    }
}
