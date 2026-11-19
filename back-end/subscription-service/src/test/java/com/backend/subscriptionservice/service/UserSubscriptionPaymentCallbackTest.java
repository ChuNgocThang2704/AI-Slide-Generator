package com.backend.subscriptionservice.service;

import com.backend.subscriptionservice.client.PaymentClient;
import com.backend.subscriptionservice.entity.SubscriptionHistory;
import com.backend.subscriptionservice.entity.SubscriptionPackage;
import com.backend.subscriptionservice.entity.UserSubscription;
import com.backend.subscriptionservice.exception.AppException;
import com.backend.subscriptionservice.exception.ErrorCode;
import com.backend.subscriptionservice.repository.PackageFeatureRepository;
import com.backend.subscriptionservice.repository.SubscriptionHistoryRepository;
import com.backend.subscriptionservice.repository.SubscriptionPackageRepository;
import com.backend.subscriptionservice.repository.UserFeatureUsageRepository;
import com.backend.subscriptionservice.repository.UserSubscriptionRepository;
import com.backend.subscriptionservice.util.Constants;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDateTime;
import java.util.Optional;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** Kiểm tra logic kích hoạt gói sau khi cổng thanh toán báo thành công. */
@ExtendWith(MockitoExtension.class)
class UserSubscriptionPaymentCallbackTest {

    @Mock UserSubscriptionRepository subscriptionRepository;
    @Mock SubscriptionPackageRepository packageRepository;
    @Mock PackageFeatureRepository featureRepository;
    @Mock SubscriptionHistoryRepository historyRepository;
    @Mock UserFeatureUsageRepository usageRepository;
    @Mock PaymentClient paymentClient;

    UserSubscriptionService service;

    final UUID userId = UUID.randomUUID();
    final UUID proPackageId = UUID.randomUUID();
    final UUID ultraPackageId = UUID.randomUUID();
    final long orderCode = 123456L;

    @BeforeEach
    void setUp() {
        service = new UserSubscriptionService(subscriptionRepository, packageRepository, featureRepository,
                historyRepository, usageRepository, paymentClient);
    }

    private SubscriptionPackage pack(UUID id, String code, int cycle) {
        return SubscriptionPackage.builder().id(id).code(code).name(code).billingCycle(cycle).build();
    }

    private UserSubscription pending(UUID packageId) {
        return UserSubscription.builder()
                .id(UUID.randomUUID()).userId(userId).packageId(packageId)
                .status(Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT).orderCode(orderCode)
                .paymentProvider(Constants.PAYMENT_PROVIDER.PAYOS)
                .paymentStatus(Constants.PAYMENT_STATUS.PENDING)
                .startDate(LocalDateTime.now()).build();
    }

    private UserSubscription active(UUID packageId, LocalDateTime expireDate) {
        return UserSubscription.builder()
                .id(UUID.randomUUID()).userId(userId).packageId(packageId)
                .status(Constants.SUBSCRIPTION_STATUS.ACTIVE)
                .startDate(LocalDateTime.now().minusDays(5)).expireDate(expireDate).build();
    }

    @Test
    void unknownOrderCodeIsRejected() {
        when(subscriptionRepository.findByOrderCodeForUpdate(orderCode)).thenReturn(Optional.empty());

        AppException error = assertThrows(AppException.class, () -> service.processPaymentCallback(orderCode));

        assertEquals(ErrorCode.SUBSCRIPTION_NOT_FOUND, error.getErrorCode());
    }

    @Test
    void aSecondCallbackForAnActivatedOrderChangesNothing() {
        UserSubscription sub = pending(proPackageId);
        sub.setStatus(Constants.SUBSCRIPTION_STATUS.ACTIVE);
        when(subscriptionRepository.findByOrderCodeForUpdate(orderCode)).thenReturn(Optional.of(sub));

        service.processPaymentCallback(orderCode);

        verify(subscriptionRepository, never()).save(any());
        verify(historyRepository, never()).save(any());
    }

    @Test
    void aCallbackForAnExpiredOrderIsIgnored() {
        UserSubscription sub = pending(proPackageId);
        sub.setStatus(Constants.SUBSCRIPTION_STATUS.EXPIRED);
        when(subscriptionRepository.findByOrderCodeForUpdate(orderCode)).thenReturn(Optional.of(sub));

        service.processPaymentCallback(orderCode);

        verify(subscriptionRepository, never()).save(any());
        assertEquals(Constants.SUBSCRIPTION_STATUS.EXPIRED, sub.getStatus());
    }

    @Test
    void firstPaidOrderBecomesActiveForThirtyDaysAndReplacesTheFreePlan() {
        UserSubscription sub = pending(proPackageId);
        UserSubscription free = active(UUID.randomUUID(), null);
        when(subscriptionRepository.findByOrderCodeForUpdate(orderCode)).thenReturn(Optional.of(sub));
        when(packageRepository.findById(proPackageId))
                .thenReturn(Optional.of(pack(proPackageId, "PRO", Constants.BILLING_CYCLE.MONTHLY)));
        when(subscriptionRepository.findActiveOrCanceledNotExpiredForUpdate(any(), any()))
                .thenReturn(Optional.of(free));

        service.processPaymentCallback(orderCode);

        assertEquals(Constants.SUBSCRIPTION_STATUS.EXPIRED, free.getStatus());
        assertEquals(Constants.SUBSCRIPTION_STATUS.ACTIVE, sub.getStatus());
        assertEquals(Constants.PAYMENT_STATUS.SUCCESS, sub.getPaymentStatus());
        assertNotNull(sub.getPaidAt());
        assertEquals(sub.getStartDate().plusDays(30), sub.getExpireDate());

        ArgumentCaptor<SubscriptionHistory> history = ArgumentCaptor.forClass(SubscriptionHistory.class);
        verify(historyRepository).save(history.capture());
        assertEquals(Constants.SUBSCRIPTION_ACTION.UPGRADE, history.getValue().getAction());
        assertEquals("PRO", history.getValue().getNewPackageCode());
    }

    @Test
    void aYearlyPackageLastsOneYear() {
        UserSubscription sub = pending(proPackageId);
        when(subscriptionRepository.findByOrderCodeForUpdate(orderCode)).thenReturn(Optional.of(sub));
        when(packageRepository.findById(proPackageId))
                .thenReturn(Optional.of(pack(proPackageId, "PRO", Constants.BILLING_CYCLE.YEARLY)));
        when(subscriptionRepository.findActiveOrCanceledNotExpiredForUpdate(any(), any()))
                .thenReturn(Optional.empty());

        service.processPaymentCallback(orderCode);

        assertEquals(sub.getStartDate().plusYears(1), sub.getExpireDate());
    }

    @Test
    void payingForTheSamePlanAgainAddsAnotherCycleToTheCurrentOne() {
        LocalDateTime currentExpiry = LocalDateTime.now().plusDays(10);
        UserSubscription current = active(proPackageId, currentExpiry);
        UserSubscription sub = pending(proPackageId);
        when(subscriptionRepository.findByOrderCodeForUpdate(orderCode)).thenReturn(Optional.of(sub));
        when(packageRepository.findById(proPackageId))
                .thenReturn(Optional.of(pack(proPackageId, "PRO", Constants.BILLING_CYCLE.MONTHLY)));
        when(subscriptionRepository.findActiveOrCanceledNotExpiredForUpdate(any(), any()))
                .thenReturn(Optional.of(current));

        service.processPaymentCallback(orderCode);

        assertEquals(currentExpiry.plusDays(30), current.getExpireDate());
        assertEquals(Constants.SUBSCRIPTION_STATUS.ACTIVE, current.getStatus());
        // The paid order itself is closed so the user never holds two active plans.
        assertEquals(Constants.SUBSCRIPTION_STATUS.EXPIRED, sub.getStatus());
        assertEquals(Constants.PAYMENT_STATUS.SUCCESS, sub.getPaymentStatus());

        ArgumentCaptor<SubscriptionHistory> history = ArgumentCaptor.forClass(SubscriptionHistory.class);
        verify(historyRepository).save(history.capture());
        assertEquals(Constants.SUBSCRIPTION_ACTION.EXTEND, history.getValue().getAction());
    }

    @Test
    void payingForADifferentPlanSwitchesInsteadOfExtending() {
        UserSubscription current = active(proPackageId, LocalDateTime.now().plusDays(10));
        UserSubscription sub = pending(ultraPackageId);
        when(subscriptionRepository.findByOrderCodeForUpdate(orderCode)).thenReturn(Optional.of(sub));
        when(packageRepository.findById(ultraPackageId))
                .thenReturn(Optional.of(pack(ultraPackageId, "ULTRA", Constants.BILLING_CYCLE.MONTHLY)));
        when(subscriptionRepository.findActiveOrCanceledNotExpiredForUpdate(any(), any()))
                .thenReturn(Optional.of(current));

        service.processPaymentCallback(orderCode);

        assertEquals(Constants.SUBSCRIPTION_STATUS.EXPIRED, current.getStatus());
        assertEquals(Constants.SUBSCRIPTION_STATUS.ACTIVE, sub.getStatus());
        assertTrue(sub.getExpireDate().isAfter(LocalDateTime.now().plusDays(29)));

        ArgumentCaptor<SubscriptionHistory> history = ArgumentCaptor.forClass(SubscriptionHistory.class);
        verify(historyRepository).save(history.capture());
        assertEquals("ULTRA", history.getValue().getNewPackageCode());
    }
}
