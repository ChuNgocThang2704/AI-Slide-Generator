package com.backend.subscriptionservice.billing.renewal;

import com.backend.subscriptionservice.billing.domain.AutoRenewalAgreement;
import com.backend.subscriptionservice.billing.dto.BillingPaymentRecordCommand;
import com.backend.subscriptionservice.billing.repository.AutoRenewalAgreementRepository;
import com.backend.subscriptionservice.billing.service.BillingDocumentService;
import com.backend.subscriptionservice.entity.UserSubscription;
import com.backend.subscriptionservice.repository.UserSubscriptionRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class AutomaticRenewalFinalizationService {

    private final AutoRenewalAgreementRepository agreementRepository;
    private final UserSubscriptionRepository subscriptionRepository;
    private final BillingDocumentService billingDocumentService;

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void complete(
            UUID agreementId,
            UUID subscriptionId,
            UUID invoiceId,
            String providerTransactionId,
            Instant paidAt,
            Instant nextRenewalAt
    ) {
        billingDocumentService.recordPayment(new BillingPaymentRecordCommand(
                invoiceId,
                providerTransactionId,
                paidAt
        ));

        UserSubscription subscription = subscriptionRepository.findById(subscriptionId)
                .orElseThrow(() -> new IllegalStateException("Subscription not found"));
        subscription.setExpireDate(LocalDateTime.ofInstant(nextRenewalAt, ZoneOffset.UTC));
        subscriptionRepository.save(subscription);

        AutoRenewalAgreement agreement = agreementRepository.findById(agreementId)
                .orElseThrow(() -> new IllegalStateException("Auto-renewal agreement not found"));
        agreement.recordSuccess(paidAt, nextRenewalAt);
        agreementRepository.save(agreement);
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void fail(
            UUID agreementId,
            UUID invoiceId,
            String failureReason,
            boolean retryable,
            Instant retryAt
    ) {
        billingDocumentService.markUncollectible(invoiceId, failureReason);
        AutoRenewalAgreement agreement = agreementRepository.findById(agreementId)
                .orElseThrow(() -> new IllegalStateException("Auto-renewal agreement not found"));
        if (retryable) {
            agreement.recordFailure(failureReason, retryAt);
        } else {
            agreement.recordTerminalFailure(failureReason);
        }
        agreementRepository.save(agreement);
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void recoverClaim(UUID agreementId, String failureReason, Instant retryAt) {
        AutoRenewalAgreement agreement = agreementRepository.findById(agreementId)
                .orElseThrow(() -> new IllegalStateException("Auto-renewal agreement not found"));
        agreement.recordFailure(failureReason, retryAt);
        agreementRepository.save(agreement);
    }
}
