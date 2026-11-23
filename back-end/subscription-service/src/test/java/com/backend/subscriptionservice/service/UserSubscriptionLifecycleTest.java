package com.backend.subscriptionservice.service;

import com.backend.subscriptionservice.client.PaymentClient;
import com.backend.subscriptionservice.entity.SubscriptionHistory;
import com.backend.subscriptionservice.entity.SubscriptionPackage;
import com.backend.subscriptionservice.entity.UserFeatureUsage;
import com.backend.subscriptionservice.entity.UserSubscription;
import com.backend.subscriptionservice.dto.response.QuotaConsumeResponse;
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
import org.springframework.test.util.ReflectionTestUtils;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** Hủy, kích hoạt lại, hết hạn gói và bộ đếm hạn mức. */
@ExtendWith(MockitoExtension.class)
class UserSubscriptionLifecycleTest {

    @Mock UserSubscriptionRepository subscriptionRepository;
    @Mock SubscriptionPackageRepository packageRepository;
    @Mock PackageFeatureRepository featureRepository;
    @Mock SubscriptionHistoryRepository historyRepository;
    @Mock UserFeatureUsageRepository usageRepository;
    @Mock PaymentClient paymentClient;

    UserSubscriptionService service;
    final UUID userId = UUID.randomUUID();

    @BeforeEach
    void setUp() {
        service = new UserSubscriptionService(subscriptionRepository, packageRepository, featureRepository,
                historyRepository, usageRepository, paymentClient);
        ReflectionTestUtils.setField(service, "pendingPaymentExpiryHours", 24L);
    }

    private UserSubscription subscription(int status) {
        return UserSubscription.builder()
                .id(UUID.randomUUID()).userId(userId).packageId(UUID.randomUUID())
                .status(status).startDate(LocalDateTime.now().minusDays(3)).build();
    }

    @Test
    void cancelMarksTheCurrentPlanAndWritesHistory() {
        UserSubscription sub = subscription(Constants.SUBSCRIPTION_STATUS.ACTIVE);
        when(subscriptionRepository.findActiveOrCanceledNotExpired(any(), any())).thenReturn(Optional.of(sub));

        service.cancel(userId);

        assertEquals(Constants.SUBSCRIPTION_STATUS.CANCELED, sub.getStatus());
        ArgumentCaptor<SubscriptionHistory> history = ArgumentCaptor.forClass(SubscriptionHistory.class);
        verify(historyRepository).save(history.capture());
        assertEquals(Constants.SUBSCRIPTION_ACTION.CANCEL, history.getValue().getAction());
    }

    @Test
    void cancellingTwiceDoesNothingTheSecondTime() {
        UserSubscription sub = subscription(Constants.SUBSCRIPTION_STATUS.CANCELED);
        when(subscriptionRepository.findActiveOrCanceledNotExpired(any(), any())).thenReturn(Optional.of(sub));

        service.cancel(userId);

        verify(subscriptionRepository, never()).save(any());
        verify(historyRepository, never()).save(any());
    }

    @Test
    void cancelFailsWhenThereIsNoSubscription() {
        when(subscriptionRepository.findActiveOrCanceledNotExpired(any(), any())).thenReturn(Optional.empty());

        AppException error = assertThrows(AppException.class, () -> service.cancel(userId));

        assertEquals(ErrorCode.SUBSCRIPTION_NOT_FOUND, error.getErrorCode());
    }

    @Test
    void reactivateTurnsACanceledPlanBackOn() {
        UserSubscription sub = subscription(Constants.SUBSCRIPTION_STATUS.CANCELED);
        when(subscriptionRepository.findActiveOrCanceledNotExpired(any(), any())).thenReturn(Optional.of(sub));

        service.reactivate(userId);

        assertEquals(Constants.SUBSCRIPTION_STATUS.ACTIVE, sub.getStatus());
        verify(historyRepository).save(any(SubscriptionHistory.class));
    }

    @Test
    void reactivatingAnActivePlanDoesNothing() {
        UserSubscription sub = subscription(Constants.SUBSCRIPTION_STATUS.ACTIVE);
        when(subscriptionRepository.findActiveOrCanceledNotExpired(any(), any())).thenReturn(Optional.of(sub));

        service.reactivate(userId);

        verify(subscriptionRepository, never()).save(any());
    }

    @Test
    void expiredPlansDropToFreeAndAreCounted() {
        UserSubscription first = subscription(Constants.SUBSCRIPTION_STATUS.ACTIVE);
        UserSubscription second = subscription(Constants.SUBSCRIPTION_STATUS.CANCELED);
        UUID freeId = UUID.randomUUID();
        when(subscriptionRepository.findExpiredActiveSubscriptions(any())).thenReturn(List.of(first, second));
        when(packageRepository.findByCodeAndBillingCycle(Constants.PACKAGE_CODE.FREE, Constants.BILLING_CYCLE.MONTHLY))
                .thenReturn(Optional.of(SubscriptionPackage.builder().id(freeId).code("FREE").build()));

        int count = service.expireDueSubscriptions();

        assertEquals(2, count);
        assertEquals(Constants.SUBSCRIPTION_STATUS.EXPIRED, first.getStatus());
        assertEquals(Constants.SUBSCRIPTION_STATUS.EXPIRED, second.getStatus());
        ArgumentCaptor<UserSubscription> saved = ArgumentCaptor.forClass(UserSubscription.class);
        verify(subscriptionRepository, org.mockito.Mockito.times(4)).save(saved.capture());
        long newFreePlans = saved.getAllValues().stream()
                .filter(s -> freeId.equals(s.getPackageId()) && s.getStatus() == Constants.SUBSCRIPTION_STATUS.ACTIVE)
                .count();
        assertEquals(2, newFreePlans);
        verify(historyRepository, org.mockito.Mockito.times(2)).save(any(SubscriptionHistory.class));
    }

    @Test
    void nothingExpiredMeansNoLookupOfTheFreePlan() {
        when(subscriptionRepository.findExpiredActiveSubscriptions(any())).thenReturn(List.of());

        assertEquals(0, service.expireDueSubscriptions());

        verify(packageRepository, never()).findByCodeAndBillingCycle(any(), org.mockito.ArgumentMatchers.anyInt());
    }

    @Test
    void stalePendingPaymentsAreExpired() {
        UserSubscription stale = subscription(Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT);
        when(subscriptionRepository.findStalePendingPayments(any(Instant.class))).thenReturn(List.of(stale));

        int count = service.expireStalePendingPayments();

        assertEquals(1, count);
        assertEquals(Constants.SUBSCRIPTION_STATUS.EXPIRED, stale.getStatus());
        assertEquals(Constants.PAYMENT_STATUS.EXPIRED, stale.getPaymentStatus());
    }

    @Test
    void consumingQuotaAddsToTheCounter() {
        UserFeatureUsage usage = UserFeatureUsage.builder().userId(userId).featureKey("MAX_SLIDES_PER_DAY")
                .usageValue(2).lastResetTime(LocalDateTime.now()).build();
        when(usageRepository.findByUserIdAndFeatureKey(userId, "MAX_SLIDES_PER_DAY")).thenReturn(Optional.of(usage));
        when(usageRepository.save(any(UserFeatureUsage.class))).thenAnswer(call -> call.getArgument(0));

        QuotaConsumeResponse response = service.consumeQuota(userId, "MAX_SLIDES_PER_DAY", 1);

        assertEquals(3, response.getNewUsageValue());
    }

    @Test
    void revertingQuotaNeverGoesBelowZero() {
        UserFeatureUsage usage = UserFeatureUsage.builder().userId(userId).featureKey("MAX_SLIDES_PER_DAY")
                .usageValue(1).lastResetTime(LocalDateTime.now()).build();
        when(usageRepository.findByUserIdAndFeatureKey(userId, "MAX_SLIDES_PER_DAY")).thenReturn(Optional.of(usage));
        when(usageRepository.save(any(UserFeatureUsage.class))).thenAnswer(call -> call.getArgument(0));

        QuotaConsumeResponse response = service.revertQuota(userId, "MAX_SLIDES_PER_DAY", 5);

        assertEquals(0, response.getNewUsageValue());
    }

    @Test
    void aDailyCounterFromYesterdayStartsAgainFromZero() {
        UserFeatureUsage usage = UserFeatureUsage.builder().userId(userId).featureKey("MAX_SLIDES_PER_DAY")
                .usageValue(9).lastResetTime(LocalDateTime.now().minusDays(1)).build();
        when(usageRepository.findByUserIdAndFeatureKey(userId, "MAX_SLIDES_PER_DAY")).thenReturn(Optional.of(usage));
        when(usageRepository.save(any(UserFeatureUsage.class))).thenAnswer(call -> call.getArgument(0));

        QuotaConsumeResponse response = service.consumeQuota(userId, "MAX_SLIDES_PER_DAY", 1);

        assertEquals(1, response.getNewUsageValue());
    }

    @Test
    void aCounterWithoutADailyKeyIsNotResetByTheNewDay() {
        UserFeatureUsage usage = UserFeatureUsage.builder().userId(userId).featureKey("MAX_IMAGES_PER_SLIDE")
                .usageValue(4).lastResetTime(LocalDateTime.now().minusDays(3)).build();
        when(usageRepository.findByUserIdAndFeatureKey(userId, "MAX_IMAGES_PER_SLIDE")).thenReturn(Optional.of(usage));
        when(usageRepository.save(any(UserFeatureUsage.class))).thenAnswer(call -> call.getArgument(0));

        QuotaConsumeResponse response = service.consumeQuota(userId, "MAX_IMAGES_PER_SLIDE", 1);

        assertEquals(5, response.getNewUsageValue());
    }

    @Test
    void theDailyCounterStartsAgainAtMidnightInVietnamNotAtMidnightUtc() {
        ZoneId utc = ZoneId.of("UTC");
        // 16:30 UTC is 23:30 in Vietnam; 17:30 UTC is already 00:30 the next day there.
        LocalDateTime usedAt = ZonedDateTime.of(2026, 11, 23, 16, 30, 0, 0, utc)
                .withZoneSameInstant(ZoneId.systemDefault()).toLocalDateTime();
        ZonedDateTime sameVietnamDay = ZonedDateTime.of(2026, 11, 23, 16, 50, 0, 0, utc);
        ZonedDateTime nextVietnamDay = ZonedDateTime.of(2026, 11, 23, 17, 30, 0, 0, utc);

        assertFalse(UserSubscriptionService.shouldResetUsage("MAX_REVISIONS_PER_DAY", usedAt, sameVietnamDay));
        assertTrue(UserSubscriptionService.shouldResetUsage("MAX_REVISIONS_PER_DAY", usedAt, nextVietnamDay));
        assertFalse(UserSubscriptionService.shouldResetUsage("MAX_SLIDES_TOTAL", usedAt, nextVietnamDay.plusYears(1)));
    }

    @Test
    void theFreeTrialDeckTotalNeverStartsAgain() {
        UserFeatureUsage usage = UserFeatureUsage.builder().userId(userId).featureKey(Constants.FEATURE_KEY.MAX_SLIDES_TOTAL)
                .usageValue(4).lastResetTime(LocalDateTime.now().minusMonths(2)).build();
        when(usageRepository.findByUserIdAndFeatureKey(userId, Constants.FEATURE_KEY.MAX_SLIDES_TOTAL)).thenReturn(Optional.of(usage));
        when(usageRepository.save(any(UserFeatureUsage.class))).thenAnswer(call -> call.getArgument(0));

        QuotaConsumeResponse response = service.consumeQuota(userId, Constants.FEATURE_KEY.MAX_SLIDES_TOTAL, 1);

        assertEquals(5, response.getNewUsageValue());
    }
}
