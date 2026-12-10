package com.backend.subscriptionservice.service;

import com.backend.subscriptionservice.dto.request.CreatePackageRequest;
import com.backend.subscriptionservice.dto.request.FeatureRequest;
import com.backend.subscriptionservice.dto.request.UpdatePackageRequest;
import com.backend.subscriptionservice.dto.response.FeatureResponse;
import com.backend.subscriptionservice.dto.response.PackageResponse;
import com.backend.subscriptionservice.entity.PackageFeature;
import com.backend.subscriptionservice.entity.SubscriptionPackage;
import com.backend.subscriptionservice.exception.AppException;
import com.backend.subscriptionservice.exception.ErrorCode;
import com.backend.subscriptionservice.repository.PackageFeatureRepository;
import com.backend.subscriptionservice.repository.SubscriptionPackageRepository;
import com.backend.subscriptionservice.util.Constants;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

@Service
@RequiredArgsConstructor
public class SubscriptionPackageService {

    private final SubscriptionPackageRepository packageRepository;
    private final PackageFeatureRepository featureRepository;

    public List<PackageResponse> getPackages() {
        return packageRepository.findAll().stream()
                .map(this::mapToPackageResponse)
                .collect(Collectors.toList());
    }

    public PackageResponse getPackageByCode(String code) {
        SubscriptionPackage subscriptionPackage = packageRepository.findFirstByCodeOrderByBillingCycleAsc(code)
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));
        return mapToPackageResponse(subscriptionPackage);
    }

    @Transactional
    public PackageResponse createPackage(CreatePackageRequest request) {
        boolean exists = request.getBillingCycle() != null
                ? packageRepository.existsByCodeAndBillingCycle(request.getCode(), request.getBillingCycle())
                : packageRepository.existsByCode(request.getCode());
        if (exists) {
            throw new AppException(ErrorCode.PACKAGE_ALREADY_EXISTS);
        }
        SubscriptionPackage pack = SubscriptionPackage.builder()
                .code(request.getCode())
                .name(request.getName())
                .description(request.getDescription())
                .priceVnd(request.getPriceVnd())
                .priceUsd(request.getPriceUsd())
                .billingCycle(request.getBillingCycle())
                .build();
        SubscriptionPackage saved = packageRepository.save(pack);
        return mapToPackageResponse(saved);
    }

    @Transactional
    public PackageResponse updatePackage(UUID id, UpdatePackageRequest request) {
        SubscriptionPackage pack = packageRepository.findById(id)
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));
        pack.setName(request.getName());
        pack.setDescription(request.getDescription());
        if (request.getPriceVnd() != null) pack.setPriceVnd(request.getPriceVnd());
        if (request.getPriceUsd() != null) pack.setPriceUsd(request.getPriceUsd());
        pack.setBillingCycle(request.getBillingCycle());
        SubscriptionPackage saved = packageRepository.save(pack);
        if (request.getFeatures() != null && !request.getFeatures().isEmpty()) {
            updatePlanLimits(pack, request.getFeatures());
        }
        return mapToPackageResponse(saved);
    }

    /**
     * Sets new limit values on a plan. A plan's limits do not depend on how it is billed, so the monthly and the
     * yearly package of the same code get the same values: quotas read the user's own package, ai-service reads
     * the monthly one. Only limits the package already has can be changed here; nothing is added or removed.
     */
    private void updatePlanLimits(SubscriptionPackage pack, Map<String, Integer> limits) {
        Set<String> existing = featureRepository.findByPackageId(pack.getId()).stream()
                .map(PackageFeature::getFeatureKey)
                .collect(Collectors.toSet());
        limits.forEach((key, value) -> {
            if (!existing.contains(key)) throw new AppException(ErrorCode.FEATURE_NOT_FOUND);
            validateFeatureValue(key, value);
        });
        List<SubscriptionPackage> samePlan = pack.getCode() == null
                ? List.of(pack)
                : packageRepository.findByCode(pack.getCode());
        for (SubscriptionPackage plan : samePlan) {
            limits.forEach((key, value) -> featureRepository.findByPackageIdAndFeatureKey(plan.getId(), key)
                    .ifPresent(feature -> {
                        feature.setFeatureValue(value);
                        featureRepository.save(feature);
                    }));
        }
    }

    /**
     * A switch (ALLOW_CUSTOM_TEMPLATE) is 0 or 1. A cap on one deck must allow at least 1 (slides, characters,
     * images). A usage counter may be 0, which turns that feature off. 999999 or more is shown as unlimited.
     */
    static void validateFeatureValue(String key, Integer value) {
        if (value == null || value < 0 || value > UNLIMITED) {
            throw new AppException(ErrorCode.INVALID_FEATURE_VALUE);
        }
        if (Constants.FEATURE_KEY.ALLOW_CUSTOM_TEMPLATE.equals(key) && value > 1) {
            throw new AppException(ErrorCode.INVALID_FEATURE_VALUE);
        }
        boolean perDeckCap = key != null && (key.endsWith("_PER_DECK") || Constants.FEATURE_KEY.MAX_IMAGES_PER_SLIDE.equals(key));
        if (perDeckCap && value < 1) {
            throw new AppException(ErrorCode.INVALID_FEATURE_VALUE);
        }
    }

    private static final int UNLIMITED = 999999;

    @Transactional
    public void deletePackage(UUID id) {
        SubscriptionPackage pack = packageRepository.findById(id)
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));
        packageRepository.delete(pack);
    }

    @Transactional
    public void addFeature(UUID packageId, FeatureRequest request) {
        SubscriptionPackage pack = packageRepository.findById(packageId)
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));

        if (featureRepository.findByPackageIdAndFeatureKey(packageId, request.getFeatureKey()).isPresent()) {
            throw new AppException(ErrorCode.FEATURE_ALREADY_EXISTS);
        }

        validateFeatureValue(request.getFeatureKey(), request.getFeatureValue());
        PackageFeature feature = PackageFeature.builder()
                .packageId(packageId)
                .featureKey(request.getFeatureKey())
                .featureValue(request.getFeatureValue())
                .build();
        featureRepository.save(feature);
    }

    @Transactional
    public void updateFeature(UUID packageId, String featureKey, FeatureRequest request) {
        SubscriptionPackage pack = packageRepository.findById(packageId)
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));

        PackageFeature feature = featureRepository.findByPackageIdAndFeatureKey(packageId, featureKey)
                .orElseThrow(() -> new AppException(ErrorCode.FEATURE_NOT_FOUND));

        validateFeatureValue(featureKey, request.getFeatureValue());
        feature.setFeatureValue(request.getFeatureValue());
        featureRepository.save(feature);
    }

    @Transactional
    public void deleteFeature(UUID packageId, String featureKey) {
        SubscriptionPackage pack = packageRepository.findById(packageId)
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));

        PackageFeature feature = featureRepository.findByPackageIdAndFeatureKey(packageId, featureKey)
                .orElseThrow(() -> new AppException(ErrorCode.FEATURE_NOT_FOUND));

        featureRepository.delete(feature);
    }

    private PackageResponse mapToPackageResponse(SubscriptionPackage pack) {
        List<FeatureResponse> features = featureRepository.findByPackageId(pack.getId()).stream()
                .map(f -> FeatureResponse.builder()
                        .featureKey(f.getFeatureKey())
                        .featureValue(f.getFeatureValue())
                        .build())
                .collect(Collectors.toList());

        return PackageResponse.builder()
                .id(pack.getId())
                .code(pack.getCode())
                .name(pack.getName())
                .description(pack.getDescription())
                .priceVnd(pack.getPriceVnd())
                .priceUsd(pack.getPriceUsd())
                .billingCycle(pack.getBillingCycle())
                .features(features)
                .build();
    }
}
