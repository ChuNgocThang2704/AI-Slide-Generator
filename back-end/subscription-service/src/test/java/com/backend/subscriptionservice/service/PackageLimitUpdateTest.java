package com.backend.subscriptionservice.service;

import com.backend.subscriptionservice.dto.request.UpdatePackageRequest;
import com.backend.subscriptionservice.entity.PackageFeature;
import com.backend.subscriptionservice.entity.SubscriptionPackage;
import com.backend.subscriptionservice.exception.AppException;
import com.backend.subscriptionservice.exception.ErrorCode;
import com.backend.subscriptionservice.repository.PackageFeatureRepository;
import com.backend.subscriptionservice.repository.SubscriptionPackageRepository;
import com.backend.subscriptionservice.util.Constants;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.mockito.junit.jupiter.MockitoSettings;
import org.mockito.quality.Strictness;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** Quản trị viên sửa giá cùng hạn mức của gói trong một lần lưu. */
@ExtendWith(MockitoExtension.class)
@MockitoSettings(strictness = Strictness.LENIENT)
class PackageLimitUpdateTest {

    @Mock SubscriptionPackageRepository packageRepository;
    @Mock PackageFeatureRepository featureRepository;

    SubscriptionPackageService service;
    SubscriptionPackage monthly;
    SubscriptionPackage yearly;
    PackageFeature monthlyRevisions;
    PackageFeature yearlyRevisions;

    @BeforeEach
    void setUp() {
        service = new SubscriptionPackageService(packageRepository, featureRepository);
        monthly = SubscriptionPackage.builder().id(UUID.randomUUID()).code("PRO").name("Pro").billingCycle(0).build();
        yearly = SubscriptionPackage.builder().id(UUID.randomUUID()).code("PRO").name("Pro").billingCycle(1).build();
        monthlyRevisions = feature(monthly, Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, 10);
        yearlyRevisions = feature(yearly, Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, 10);
        when(packageRepository.findById(monthly.getId())).thenReturn(Optional.of(monthly));
        when(packageRepository.save(any())).thenAnswer(call -> call.getArgument(0));
        when(packageRepository.findByCode("PRO")).thenReturn(List.of(monthly, yearly));
        when(featureRepository.findByPackageId(monthly.getId())).thenReturn(List.of(monthlyRevisions));
        when(featureRepository.findByPackageIdAndFeatureKey(monthly.getId(), Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY))
                .thenReturn(Optional.of(monthlyRevisions));
        when(featureRepository.findByPackageIdAndFeatureKey(yearly.getId(), Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY))
                .thenReturn(Optional.of(yearlyRevisions));
    }

    private static PackageFeature feature(SubscriptionPackage pack, String key, int value) {
        return PackageFeature.builder().id(UUID.randomUUID()).packageId(pack.getId()).featureKey(key).featureValue(value).build();
    }

    private UpdatePackageRequest request(Map<String, Integer> features) {
        return UpdatePackageRequest.builder()
                .name("Pro").billingCycle(0)
                .priceVnd(BigDecimal.valueOf(249000)).priceUsd(BigDecimal.valueOf(12))
                .features(features)
                .build();
    }

    @Test
    void newLimitAppliesToMonthlyAndYearlyPackagesOfThePlan() {
        service.updatePackage(monthly.getId(), request(Map.of(Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, 15)));

        assertEquals(15, monthlyRevisions.getFeatureValue());
        assertEquals(15, yearlyRevisions.getFeatureValue());
        assertEquals(BigDecimal.valueOf(249000), monthly.getPriceVnd());
        assertEquals(null, yearly.getPriceVnd(), "prices stay per package");
    }

    @Test
    void priceOnlyUpdateLeavesLimitsAlone() {
        service.updatePackage(monthly.getId(), request(null));

        assertEquals(10, monthlyRevisions.getFeatureValue());
        verify(featureRepository, never()).save(any());
    }

    @Test
    void limitThePackageDoesNotHaveIsRejected() {
        AppException error = assertThrows(AppException.class, () -> service.updatePackage(monthly.getId(),
                request(Map.of(Constants.FEATURE_KEY.MAX_SLIDES_TOTAL, 5))));
        assertEquals(ErrorCode.FEATURE_NOT_FOUND, error.getErrorCode());
        verify(featureRepository, never()).save(any());
    }

    @Test
    void negativeLimitIsRejectedBeforeAnythingIsSaved() {
        AppException error = assertThrows(AppException.class, () -> service.updatePackage(monthly.getId(),
                request(Map.of(Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, -1))));
        assertEquals(ErrorCode.INVALID_FEATURE_VALUE, error.getErrorCode());
        assertEquals(10, monthlyRevisions.getFeatureValue());
    }

    @Test
    void valueRulesFollowTheKindOfLimit() {
        assertDoesNotThrow(() -> SubscriptionPackageService.validateFeatureValue(Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, 0));
        assertDoesNotThrow(() -> SubscriptionPackageService.validateFeatureValue(Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, 999999));
        assertDoesNotThrow(() -> SubscriptionPackageService.validateFeatureValue(Constants.FEATURE_KEY.ALLOW_CUSTOM_TEMPLATE, 1));
        assertThrows(AppException.class, () -> SubscriptionPackageService.validateFeatureValue(Constants.FEATURE_KEY.ALLOW_CUSTOM_TEMPLATE, 2));
        assertThrows(AppException.class, () -> SubscriptionPackageService.validateFeatureValue(Constants.FEATURE_KEY.MAX_SLIDES_PER_DECK, 0));
        assertThrows(AppException.class, () -> SubscriptionPackageService.validateFeatureValue(Constants.FEATURE_KEY.MAX_IMAGES_PER_SLIDE, 0));
        assertThrows(AppException.class, () -> SubscriptionPackageService.validateFeatureValue(Constants.FEATURE_KEY.MAX_CHARS_PER_DECK, null));
        assertThrows(AppException.class, () -> SubscriptionPackageService.validateFeatureValue(Constants.FEATURE_KEY.MAX_SLIDES_TOTAL, 1000000));
    }
}
