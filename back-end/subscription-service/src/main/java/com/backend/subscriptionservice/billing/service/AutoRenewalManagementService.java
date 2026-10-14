package com.backend.subscriptionservice.billing.service;

import com.backend.subscriptionservice.billing.domain.AutoRenewalAgreement;
import com.backend.subscriptionservice.billing.dto.AutoRenewalResponse;
import com.backend.subscriptionservice.billing.dto.EnableAutoRenewalRequest;
import com.backend.subscriptionservice.billing.exception.BillingConflictException;
import com.backend.subscriptionservice.billing.exception.BillingDocumentNotFoundException;
import com.backend.subscriptionservice.billing.renewal.AutomaticRenewalGatewayRouter;
import com.backend.subscriptionservice.billing.repository.AutoRenewalAgreementRepository;
import com.backend.subscriptionservice.entity.SubscriptionPackage;
import com.backend.subscriptionservice.entity.UserSubscription;
import com.backend.subscriptionservice.repository.SubscriptionPackageRepository;
import com.backend.subscriptionservice.repository.UserSubscriptionRepository;
import com.backend.subscriptionservice.util.Constants;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Locale;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class AutoRenewalManagementService {

    private final AutoRenewalAgreementRepository agreementRepository;
    private final UserSubscriptionRepository subscriptionRepository;
    private final SubscriptionPackageRepository packageRepository;
    private final AutomaticRenewalGatewayRouter gatewayRouter;

    @Transactional
    public AutoRenewalResponse enable(UUID userId, EnableAutoRenewalRequest request) {
        UserSubscription subscription = subscriptionRepository
                .findActiveOrCanceledNotExpired(userId, LocalDateTime.now())
                .orElseThrow(() -> new BillingDocumentNotFoundException("Active subscription not found"));
        if (subscription.getStatus() != Constants.SUBSCRIPTION_STATUS.ACTIVE) {
            throw new BillingConflictException("Cancelled subscription cannot enable automatic renewal");
        }
        if (subscription.getExpireDate() == null) {
            throw new BillingConflictException("A non-expiring subscription cannot enable automatic renewal");
        }

        SubscriptionPackage subscriptionPackage = packageRepository.findById(subscription.getPackageId())
                .orElseThrow(() -> new BillingDocumentNotFoundException("Subscription package not found"));
        String provider = request.paymentProvider().trim().toUpperCase(Locale.ROOT);
        gatewayRouter.resolve(provider);

        Instant renewalAt = subscription.getExpireDate().toInstant(ZoneOffset.UTC);
        if (renewalAt.isBefore(Instant.now())) {
            renewalAt = Instant.now();
        }
        int intervalMonths = subscriptionPackage.getBillingCycle() != null
                && subscriptionPackage.getBillingCycle() == Constants.BILLING_CYCLE.YEARLY ? 12 : 1;

        AutoRenewalAgreement agreement = agreementRepository.findBySubscriptionId(subscription.getId())
                .orElseGet(() -> AutoRenewalAgreement.builder()
                        .userId(userId)
                        .subscriptionId(subscription.getId())
                        .packageId(subscriptionPackage.getId())
                        .build());
        agreement.setPackageId(subscriptionPackage.getId());
        agreement.setPaymentProvider(provider);
        agreement.setProviderCustomerReference(request.providerCustomerReference().trim());
        agreement.setPaymentMethodReference(request.paymentMethodReference().trim());
        agreement.setRenewalIntervalMonths(intervalMonths);
        agreement.setMaxRetryCount(request.maxRetryCount() == null ? 3 : request.maxRetryCount());
        agreement.enable(renewalAt);

        return map(agreementRepository.save(agreement));
    }

    @Transactional(readOnly = true)
    public AutoRenewalResponse get(UUID userId) {
        return map(requireUserAgreement(userId));
    }

    @Transactional
    public AutoRenewalResponse pause(UUID userId, Instant now) {
        AutoRenewalAgreement agreement = requireUserAgreement(userId);
        agreement.pause(now);
        return map(agreementRepository.save(agreement));
    }

    @Transactional
    public AutoRenewalResponse cancel(UUID userId, Instant now) {
        AutoRenewalAgreement agreement = requireUserAgreement(userId);
        agreement.cancel(now);
        return map(agreementRepository.save(agreement));
    }

    @Transactional
    public AutoRenewalResponse forceRetry(UUID agreementId, Instant now) {
        AutoRenewalAgreement agreement = agreementRepository.findById(agreementId)
                .orElseThrow(() -> new BillingDocumentNotFoundException("Auto-renewal agreement not found"));
        agreement.enable(now);
        return map(agreementRepository.save(agreement));
    }

    @Transactional(readOnly = true)
    public List<AutoRenewalResponse> list(int page, int size) {
        return agreementRepository.findAll(PageRequest.of(Math.max(page, 0), Math.min(Math.max(size, 1), 100)))
                .stream()
                .map(this::map)
                .toList();
    }

    private AutoRenewalAgreement requireUserAgreement(UUID userId) {
        return agreementRepository.findByUserIdOrderByCreatedAtDesc(userId).stream()
                .findFirst()
                .orElseThrow(() -> new BillingDocumentNotFoundException("Auto-renewal agreement not found"));
    }

    private AutoRenewalResponse map(AutoRenewalAgreement agreement) {
        return new AutoRenewalResponse(
                agreement.getId(),
                agreement.getSubscriptionId(),
                agreement.getPackageId(),
                agreement.getStatus(),
                agreement.getPaymentProvider(),
                agreement.getPaymentMethodReference() != null && !agreement.getPaymentMethodReference().isBlank(),
                agreement.getRenewalIntervalMonths(),
                agreement.getNextRenewalAt(),
                agreement.getLastAttemptAt(),
                agreement.getLastSuccessAt(),
                agreement.getRetryCount(),
                agreement.getMaxRetryCount(),
                agreement.getLastFailureReason()
        );
    }
}
