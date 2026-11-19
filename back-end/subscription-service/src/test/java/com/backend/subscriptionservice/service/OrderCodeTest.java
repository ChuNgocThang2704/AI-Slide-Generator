package com.backend.subscriptionservice.service;

import com.backend.subscriptionservice.client.PaymentClient;
import com.backend.subscriptionservice.exception.AppException;
import com.backend.subscriptionservice.repository.PackageFeatureRepository;
import com.backend.subscriptionservice.repository.SubscriptionHistoryRepository;
import com.backend.subscriptionservice.repository.SubscriptionPackageRepository;
import com.backend.subscriptionservice.repository.UserFeatureUsageRepository;
import com.backend.subscriptionservice.repository.UserSubscriptionRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import java.time.Instant;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** Mã đơn hàng gửi cho PayOS phải là số nguyên không vượt quá 2^53 - 1. */
@ExtendWith(MockitoExtension.class)
class OrderCodeTest {

    @Mock UserSubscriptionRepository subscriptionRepository;
    @Mock SubscriptionPackageRepository packageRepository;
    @Mock PackageFeatureRepository featureRepository;
    @Mock SubscriptionHistoryRepository historyRepository;
    @Mock UserFeatureUsageRepository usageRepository;
    @Mock PaymentClient paymentClient;

    UserSubscriptionService service;

    @BeforeEach
    void setUp() {
        service = new UserSubscriptionService(subscriptionRepository, packageRepository, featureRepository,
                historyRepository, usageRepository, paymentClient);
    }

    private long generate() {
        Long code = ReflectionTestUtils.invokeMethod(service, "generateOrderCode");
        return code;
    }

    @Test
    void theLimitIsTheLargestSafeJavaScriptInteger() {
        assertEquals(9007199254740991L, UserSubscriptionService.MAX_ORDER_CODE);
        assertEquals((1L << 53) - 1, UserSubscriptionService.MAX_ORDER_CODE);
    }

    @Test
    void codesGeneratedNowStayInsideTheLimit() {
        for (int i = 0; i < 2000; i++) {
            long code = generate();
            assertTrue(code > 0 && code <= UserSubscriptionService.MAX_ORDER_CODE, "order code " + code);
        }
    }

    @Test
    void theWorstCaseOfTheOldFormulaWouldHaveBeenTooLarge() {
        long oldWorstCase = 9_999_999_999L * 1_000_000L + 999_999L;

        assertTrue(oldWorstCase > UserSubscriptionService.MAX_ORDER_CODE);
    }

    @Test
    void theFormulaStaysInsideTheLimitFarIntoTheFuture() {
        long year2200 = Instant.parse("2200-01-01T00:00:00Z").toEpochMilli();

        assertTrue(UserSubscriptionService.buildOrderCode(year2200, 999) <= UserSubscriptionService.MAX_ORDER_CODE);
    }

    @Test
    void codesIssuedLaterAreLarger() {
        long earlier = UserSubscriptionService.buildOrderCode(1_800_000_000_000L, 999);
        long later = UserSubscriptionService.buildOrderCode(1_800_000_000_001L, 0);

        assertTrue(later > earlier);
    }

    @Test
    void aCollisionIsRetriedWithANewCode() {
        when(subscriptionRepository.existsByOrderCode(anyLong())).thenReturn(true, false);

        long code = generate();

        assertTrue(code <= UserSubscriptionService.MAX_ORDER_CODE);
        verify(subscriptionRepository, times(2)).existsByOrderCode(anyLong());
    }

    @Test
    void givesUpAfterTenCollisions() {
        when(subscriptionRepository.existsByOrderCode(anyLong())).thenReturn(true);

        assertThrows(AppException.class, this::generate);
    }
}
