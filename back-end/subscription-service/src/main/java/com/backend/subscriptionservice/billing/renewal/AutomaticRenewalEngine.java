package com.backend.subscriptionservice.billing.renewal;

import com.backend.subscriptionservice.billing.domain.AutoRenewalAgreement;
import com.backend.subscriptionservice.billing.domain.BillingDocumentType;
import com.backend.subscriptionservice.billing.dto.BillingInvoiceIssueCommand;
import com.backend.subscriptionservice.billing.dto.BillingInvoiceResponse;
import com.backend.subscriptionservice.billing.service.BillingDocumentService;
import com.backend.subscriptionservice.entity.SubscriptionPackage;
import com.backend.subscriptionservice.entity.UserSubscription;
import com.backend.subscriptionservice.repository.SubscriptionPackageRepository;
import com.backend.subscriptionservice.repository.UserSubscriptionRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.*;
import java.util.Locale;
import java.util.UUID;

@Service
@RequiredArgsConstructor
@Slf4j
public class AutomaticRenewalEngine {

    private final AutomaticRenewalClaimService claimService;
    private final AutomaticRenewalGatewayRouter gatewayRouter;
    private final AutomaticRenewalRetryPolicy retryPolicy;
    private final AutomaticRenewalFinalizationService finalizationService;
    private final AutomaticRenewalMetrics metrics;
    private final BillingDocumentService billingDocumentService;
    private final UserSubscriptionRepository subscriptionRepository;
    private final SubscriptionPackageRepository packageRepository;

    public int processDueRenewals(Instant now, int batchSize) {
        int processed = 0;
        for (UUID agreementId : claimService.findDueAgreementIds(now, batchSize)) {
            if (processOne(agreementId, now)) {
                processed++;
            }
        }
        return processed;
    }

    public boolean processOne(UUID agreementId, Instant now) {
        AutoRenewalAgreement agreement = claimService.claim(agreementId, now).orElse(null);
        if (agreement == null) {
            return false;
        }
        metrics.claimed();

        BillingInvoiceResponse invoice = null;
        try {
            UserSubscription subscription = subscriptionRepository.findById(agreement.getSubscriptionId())
                    .orElseThrow(() -> new IllegalStateException("Subscription not found"));
            SubscriptionPackage subscriptionPackage = packageRepository.findById(agreement.getPackageId())
                    .orElseThrow(() -> new IllegalStateException("Subscription package not found"));

            String provider = agreement.getPaymentProvider().toUpperCase(Locale.ROOT);
            String currency = "STRIPE".equals(provider) ? "USD" : "VND";
            BigDecimal amount = "USD".equals(currency)
                    ? subscriptionPackage.getPriceUsd()
                    : subscriptionPackage.getPriceVnd();
            if (amount == null || amount.signum() <= 0) {
                throw new IllegalStateException("Package renewal price is not configured");
            }

            Instant periodStart = agreement.getNextRenewalAt();
            Instant periodEnd = ZonedDateTime.ofInstant(periodStart, ZoneOffset.UTC)
                    .plusMonths(agreement.getRenewalIntervalMonths())
                    .toInstant();
            invoice = billingDocumentService.issueInvoice(new BillingInvoiceIssueCommand(
                    agreement.getUserId(),
                    subscription.getId(),
                    subscriptionPackage.getId(),
                    subscriptionPackage.getCode(),
                    subscriptionPackage.getName(),
                    BillingDocumentType.AUTOMATIC_RENEWAL,
                    amount,
                    BigDecimal.ZERO,
                    BigDecimal.ZERO,
                    currency,
                    provider,
                    null,
                    periodStart,
                    periodEnd,
                    now,
                    now
            ));

            RenewalChargeCommand chargeCommand = new RenewalChargeCommand(
                    agreement.getId(),
                    invoice.id(),
                    agreement.getUserId(),
                    provider,
                    agreement.getProviderCustomerReference(),
                    agreement.getPaymentMethodReference(),
                    amount,
                    currency,
                    "Renewal for package " + subscriptionPackage.getCode(),
                    "renewal-" + agreement.getId() + "-" + periodStart.toEpochMilli()
            );
            RenewalChargeResult result = gatewayRouter.resolve(provider).charge(chargeCommand);
            if (result.successful()) {
                finalizationService.complete(
                        agreement.getId(),
                        subscription.getId(),
                        invoice.id(),
                        result.providerTransactionId(),
                        now,
                        periodEnd
                );
                metrics.succeeded(provider);
            } else {
                fail(agreement, invoice.id(), result, now);
                metrics.failed(provider, result.failureCode());
            }
            return true;
        } catch (Exception exception) {
            log.error("[billing-renewal] Renewal failed for agreement {}", agreementId, exception);
            metrics.failed(agreement.getPaymentProvider(), exception.getClass().getSimpleName());
            if (invoice != null) {
                RenewalChargeResult failure = RenewalChargeResult.failure(
                        "RENEWAL_ENGINE_ERROR",
                        safeMessage(exception),
                        true
                );
                fail(agreement, invoice.id(), failure, now);
            } else {
                releaseClaimWithoutInvoice(agreement, exception, now);
            }
            return true;
        }
    }

    private void fail(
            AutoRenewalAgreement agreement,
            UUID invoiceId,
            RenewalChargeResult result,
            Instant now
    ) {
        Instant retryAt = retryPolicy.nextRetryAt(now, agreement.getRetryCount());
        String reason = result.failureCode() + ": " + result.failureMessage();
        finalizationService.fail(agreement.getId(), invoiceId, reason, result.retryable(), retryAt);
    }

    private void releaseClaimWithoutInvoice(AutoRenewalAgreement agreement, Exception exception, Instant now) {
        Instant retryAt = retryPolicy.nextRetryAt(now, agreement.getRetryCount());
        finalizationService.recoverClaim(agreement.getId(), safeMessage(exception), retryAt);
    }

    private String safeMessage(Exception exception) {
        String message = exception.getMessage();
        return message == null || message.isBlank() ? exception.getClass().getSimpleName() : message;
    }
}
