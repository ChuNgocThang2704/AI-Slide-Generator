package com.backend.subscriptionservice.configuration;

import com.backend.subscriptionservice.entity.PackageFeature;
import com.backend.subscriptionservice.entity.SubscriptionPackage;
import com.backend.subscriptionservice.repository.PackageFeatureRepository;
import com.backend.subscriptionservice.repository.SubscriptionPackageRepository;
import com.backend.subscriptionservice.util.Constants;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;

import java.math.BigDecimal;
import java.util.UUID;

@Configuration
@RequiredArgsConstructor
@Slf4j
public class ApplicationInitConfig {

    private final SubscriptionPackageRepository packageRepository;
    private final PackageFeatureRepository featureRepository;
    private final JdbcTemplate jdbcTemplate;

    private static final String FREE_DESCRIPTION = "Dành cho trải nghiệm cơ bản (tổng cộng 5 bài trình chiếu)";
    private static final int ULTRA_DECKS_PER_DAY = 50;
    // Ký tự tài liệu tối đa mỗi bài của gói cao nhất. AI service chỉ đưa vào mô hình khoảng 30.000-50.000 ký tự sau khi
    // chọn trang liên quan, nên hạn mức này chỉ quyết định tài liệu nào được nhận, không làm bài nào tốn thêm.
    // 700.000 nhận được giáo trình khoảng 440 trang (cuốn đại số 276 trang có 438.798 ký tự).
    private static final int ULTRA_CHARS_PER_DECK = 700000;
    private static final int PRO_DECKS_PER_DAY = 10;
    private static final String PRO_DESCRIPTION = "Tính năng nâng cao (10 bài trình chiếu/ngày, tối đa 30 slide mỗi bài)";
    private static final String ULTRA_DESCRIPTION = "Đầy đủ quyền năng (50 bài trình chiếu/ngày, tải template riêng)";

    @Bean
    ApplicationRunner initDatabase() {
        return args -> {
            log.info("Start initializing subscription-service packages and features...");
            migratePackageBillingCycleConstraint();
            migrateUserSubscriptionVersions();
            migrateLegacyPaymentStatuses();
            retireUnusedFeatureKeys();

            // 1. Khởi tạo Gói FREE ($0 USD / 0 VNĐ)
            SubscriptionPackage freePack = packageRepository.findByCodeAndBillingCycle(Constants.PACKAGE_CODE.FREE, Constants.BILLING_CYCLE.MONTHLY).orElseGet(() ->
                    packageRepository.save(SubscriptionPackage.builder()
                            .code(Constants.PACKAGE_CODE.FREE)
                            .name("Gói Miễn Phí")
                            .description(FREE_DESCRIPTION)
                            .priceVnd(BigDecimal.ZERO)
                            .priceUsd(BigDecimal.ZERO)
                            .billingCycle(Constants.BILLING_CYCLE.MONTHLY)
                            .build())
            );
            updatePackagePricesIfNull(freePack, BigDecimal.ZERO, BigDecimal.ZERO);
            // Free is a trial: a number of decks for the whole account instead of a daily allowance.
            initFeatureIfNotExist(freePack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_TOTAL, 5);
            removeFeatureIfValue(freePack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, 3);
            replaceDescriptionIf(freePack, "Dành cho trải nghiệm cơ bản (3 bài trình chiếu/ngày)", FREE_DESCRIPTION);
            initFeatureIfNotExist(freePack.getId(), Constants.FEATURE_KEY.MAX_IMAGES_PER_SLIDE, 5);
            initFeatureIfNotExist(freePack.getId(), Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, 2);
            initFeatureIfNotExist(freePack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DECK, 10);
            initFeatureIfNotExist(freePack.getId(), Constants.FEATURE_KEY.MAX_CHARS_PER_DECK, 10000);
            initFeatureIfNotExist(freePack.getId(), Constants.FEATURE_KEY.ALLOW_CUSTOM_TEMPLATE, 0);

            // 2. Khởi tạo Gói PRO ($10 USD / 199.000 VNĐ)
            SubscriptionPackage proPack = packageRepository.findByCodeAndBillingCycle(Constants.PACKAGE_CODE.PRO, Constants.BILLING_CYCLE.MONTHLY).orElseGet(() ->
                    packageRepository.save(SubscriptionPackage.builder()
                            .code(Constants.PACKAGE_CODE.PRO)
                            .name("Gói Chuyên Nghiệp")
                            .description(PRO_DESCRIPTION)
                            .priceVnd(new BigDecimal("199000"))
                            .priceUsd(new BigDecimal("10"))
                            .billingCycle(Constants.BILLING_CYCLE.MONTHLY)
                            .build())
            );
            updatePackagePricesIfNull(proPack, new BigDecimal("199000"), new BigDecimal("10"));
            replaceDescriptionIf(proPack, "Tính năng nâng cao (20 bài trình chiếu/ngày, ảnh HD, Xuất PDF)", PRO_DESCRIPTION);
            initFeatureIfNotExist(proPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, PRO_DECKS_PER_DAY);
            updateFeatureIfValue(proPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, 20, PRO_DECKS_PER_DAY);
            initFeatureIfNotExist(proPack.getId(), Constants.FEATURE_KEY.MAX_IMAGES_PER_SLIDE, 15);
            initFeatureIfNotExist(proPack.getId(), Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, 10);
            initFeatureIfNotExist(proPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DECK, 30);
            initFeatureIfNotExist(proPack.getId(), Constants.FEATURE_KEY.MAX_CHARS_PER_DECK, 100000);
            initFeatureIfNotExist(proPack.getId(), Constants.FEATURE_KEY.ALLOW_CUSTOM_TEMPLATE, 0);

            SubscriptionPackage proYearlyPack = packageRepository.findByCodeAndBillingCycle(Constants.PACKAGE_CODE.PRO, Constants.BILLING_CYCLE.YEARLY).orElseGet(() ->
                    packageRepository.save(SubscriptionPackage.builder()
                            .code(Constants.PACKAGE_CODE.PRO)
                            .name("Gói Chuyên Nghiệp - Hàng năm")
                            .description("Tính năng nâng cao, thanh toán theo năm")
                            .priceVnd(new BigDecimal("1990000"))
                            .priceUsd(new BigDecimal("100"))
                            .billingCycle(Constants.BILLING_CYCLE.YEARLY)
                            .build())
            );
            updatePackagePricesIfNull(proYearlyPack, new BigDecimal("1990000"), new BigDecimal("100"));
            initFeatureIfNotExist(proYearlyPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, PRO_DECKS_PER_DAY);
            updateFeatureIfValue(proYearlyPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, 20, PRO_DECKS_PER_DAY);
            initFeatureIfNotExist(proYearlyPack.getId(), Constants.FEATURE_KEY.MAX_IMAGES_PER_SLIDE, 15);
            initFeatureIfNotExist(proYearlyPack.getId(), Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, 10);
            initFeatureIfNotExist(proYearlyPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DECK, 30);
            initFeatureIfNotExist(proYearlyPack.getId(), Constants.FEATURE_KEY.MAX_CHARS_PER_DECK, 100000);
            initFeatureIfNotExist(proYearlyPack.getId(), Constants.FEATURE_KEY.ALLOW_CUSTOM_TEMPLATE, 0);

            // 3. Khởi tạo Gói ULTRA ($20 USD / 499.000 VNĐ)
            SubscriptionPackage ultraPack = packageRepository.findByCodeAndBillingCycle(Constants.PACKAGE_CODE.ULTRA, Constants.BILLING_CYCLE.MONTHLY).orElseGet(() ->
                    packageRepository.save(SubscriptionPackage.builder()
                            .code(Constants.PACKAGE_CODE.ULTRA)
                            .name("Gói Vô Cực")
                            .description(ULTRA_DESCRIPTION)
                            .priceVnd(new BigDecimal("499000"))
                            .priceUsd(new BigDecimal("20"))
                            .billingCycle(Constants.BILLING_CYCLE.MONTHLY)
                            .build())
            );
            updatePackagePricesIfNull(ultraPack, new BigDecimal("499000"), new BigDecimal("20"));
            initFeatureIfNotExist(ultraPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, ULTRA_DECKS_PER_DAY);
            updateFeatureIfValue(ultraPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, 999999, ULTRA_DECKS_PER_DAY);
            replaceDescriptionIf(ultraPack, "Đầy đủ quyền năng thiết kế slide không giới hạn", ULTRA_DESCRIPTION);
            initFeatureIfNotExist(ultraPack.getId(), Constants.FEATURE_KEY.MAX_IMAGES_PER_SLIDE, 35);
            initFeatureIfNotExist(ultraPack.getId(), Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, 30);
            initFeatureIfNotExist(ultraPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DECK, 50);
            initFeatureIfNotExist(ultraPack.getId(), Constants.FEATURE_KEY.MAX_CHARS_PER_DECK, ULTRA_CHARS_PER_DECK);
            updateFeatureIfValue(ultraPack.getId(), Constants.FEATURE_KEY.MAX_CHARS_PER_DECK, 350000, ULTRA_CHARS_PER_DECK);
            initFeatureIfNotExist(ultraPack.getId(), Constants.FEATURE_KEY.ALLOW_CUSTOM_TEMPLATE, 1);

            SubscriptionPackage ultraYearlyPack = packageRepository.findByCodeAndBillingCycle(Constants.PACKAGE_CODE.ULTRA, Constants.BILLING_CYCLE.YEARLY).orElseGet(() ->
                    packageRepository.save(SubscriptionPackage.builder()
                            .code(Constants.PACKAGE_CODE.ULTRA)
                            .name("Gói Vô Cực - Hàng năm")
                            .description("Đầy đủ quyền năng thiết kế slide, thanh toán theo năm")
                            .priceVnd(new BigDecimal("4990000"))
                            .priceUsd(new BigDecimal("200"))
                            .billingCycle(Constants.BILLING_CYCLE.YEARLY)
                            .build())
            );
            updatePackagePricesIfNull(ultraYearlyPack, new BigDecimal("4990000"), new BigDecimal("200"));
            initFeatureIfNotExist(ultraYearlyPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, ULTRA_DECKS_PER_DAY);
            updateFeatureIfValue(ultraYearlyPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY, 999999, ULTRA_DECKS_PER_DAY);
            initFeatureIfNotExist(ultraYearlyPack.getId(), Constants.FEATURE_KEY.MAX_IMAGES_PER_SLIDE, 35);
            initFeatureIfNotExist(ultraYearlyPack.getId(), Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY, 30);
            initFeatureIfNotExist(ultraYearlyPack.getId(), Constants.FEATURE_KEY.MAX_SLIDES_PER_DECK, 50);
            initFeatureIfNotExist(ultraYearlyPack.getId(), Constants.FEATURE_KEY.MAX_CHARS_PER_DECK, ULTRA_CHARS_PER_DECK);
            updateFeatureIfValue(ultraYearlyPack.getId(), Constants.FEATURE_KEY.MAX_CHARS_PER_DECK, 350000, ULTRA_CHARS_PER_DECK);
            initFeatureIfNotExist(ultraYearlyPack.getId(), Constants.FEATURE_KEY.ALLOW_CUSTOM_TEMPLATE, 1);

            log.info("Subscription-service database initialization completed successfully.");
        };
    }

    private void migratePackageBillingCycleConstraint() {
        jdbcTemplate.execute("""
                DO $$
                DECLARE existing_constraint RECORD;
                BEGIN
                    FOR existing_constraint IN
                        SELECT constraint_entry.conname
                        FROM pg_constraint constraint_entry
                        JOIN pg_class table_entry ON table_entry.oid = constraint_entry.conrelid
                        JOIN pg_namespace schema_entry ON schema_entry.oid = table_entry.relnamespace
                        WHERE table_entry.relname = 'subscription_packages'
                          AND schema_entry.nspname = current_schema()
                          AND constraint_entry.contype = 'u'
                          AND pg_get_constraintdef(constraint_entry.oid) = 'UNIQUE (code)'
                    LOOP
                        EXECUTE format(
                            'ALTER TABLE subscription_packages DROP CONSTRAINT %I',
                            existing_constraint.conname
                        );
                    END LOOP;
                END $$
                """);
        jdbcTemplate.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS uk_subscription_packages_code_billing_cycle_idx
                ON subscription_packages (code, billing_cycle)
                """);
        log.info("Subscription package uniqueness now uses code and billing_cycle.");
    }

    /** PDF export is open to every plan and nothing ever read this key; older databases still list it. */
    private void retireUnusedFeatureKeys() {
        int retired = jdbcTemplate.update("""
                UPDATE package_features SET is_active = false
                WHERE feature_key = 'ALLOW_EXPORT_PDF' AND is_active = true
                """);
        if (retired > 0) {
            log.info("Retired {} unused package feature row(s).", retired);
        }
    }

    /** Backfills rows created before optimistic locking was added to subscriptions. */
    private void migrateUserSubscriptionVersions() {
        int updated = jdbcTemplate.update("UPDATE user_subscriptions SET version = 0 WHERE version IS NULL");
        if (updated > 0) {
            log.info("Backfilled optimistic-lock version for {} subscription(s).", updated);
        }
    }

    /**
     * Gives a payment status to transactions created before the payment_status column existed, so the
     * statistics no longer show them as "unclassified". Before that column, only a successful payment set
     * expire_date (and reset start_date to the moment of payment), so a row counts as paid when it has
     * paid_at or expire_date, or is ACTIVE or CANCELED (cancel only applies to a running, paid plan). A paid
     * plan that later ran out is EXPIRED but still has its expire_date, so it is not mistaken for an unpaid
     * order. Paid rows also get paid_at from start_date, so total revenue matches the sum of the per-period
     * revenue. Every other row never reached payment and is marked EXPIRED. Only rows with no payment
     * status are touched, so it is safe to run on every start and never overwrites the payment flow.
     */
    private void migrateLegacyPaymentStatuses() {
        int updated = jdbcTemplate.update("""
                UPDATE user_subscriptions
                SET payment_status = CASE
                        WHEN paid_at IS NOT NULL OR expire_date IS NOT NULL OR status IN (?, ?) THEN ?
                        ELSE ?
                    END,
                    paid_at = CASE
                        WHEN paid_at IS NULL AND (expire_date IS NOT NULL OR status IN (?, ?)) THEN start_date
                        ELSE paid_at
                    END
                WHERE order_code IS NOT NULL AND payment_status IS NULL
                """,
                Constants.SUBSCRIPTION_STATUS.ACTIVE, Constants.SUBSCRIPTION_STATUS.CANCELED,
                Constants.PAYMENT_STATUS.SUCCESS, Constants.PAYMENT_STATUS.EXPIRED,
                Constants.SUBSCRIPTION_STATUS.ACTIVE, Constants.SUBSCRIPTION_STATUS.CANCELED);
        if (updated > 0) {
            log.info("Backfilled payment status for {} legacy transaction(s).", updated);
        }
    }

    private void updatePackagePricesIfNull(SubscriptionPackage pack, BigDecimal priceVnd, BigDecimal priceUsd) {
        boolean updated = false;
        if (pack.getPriceVnd() == null) {
            pack.setPriceVnd(priceVnd);
            updated = true;
        }
        if (pack.getPriceUsd() == null) {
            pack.setPriceUsd(priceUsd);
            updated = true;
        }
        if (updated) {
            packageRepository.save(pack);
        }
    }

    /**
     * The helpers below move a database seeded by an older version to the current plan limits. Each one only
     * touches a value still equal to the old default, so a limit an administrator has changed is kept.
     */
    private void removeFeatureIfValue(UUID packageId, String featureKey, int oldDefault) {
        featureRepository.findByPackageIdAndFeatureKey(packageId, featureKey)
                .filter(feature -> feature.getFeatureValue() != null && feature.getFeatureValue() == oldDefault)
                .ifPresent(feature -> {
                    featureRepository.delete(feature);
                    log.info("Removed {} = {} from package {}.", featureKey, oldDefault, packageId);
                });
    }

    private void updateFeatureIfValue(UUID packageId, String featureKey, int oldDefault, int newValue) {
        featureRepository.findByPackageIdAndFeatureKey(packageId, featureKey)
                .filter(feature -> feature.getFeatureValue() != null && feature.getFeatureValue() == oldDefault)
                .ifPresent(feature -> {
                    feature.setFeatureValue(newValue);
                    featureRepository.save(feature);
                    log.info("Changed {} of package {} from {} to {}.", featureKey, packageId, oldDefault, newValue);
                });
    }

    private void replaceDescriptionIf(SubscriptionPackage pack, String oldDescription, String newDescription) {
        if (oldDescription.equals(pack.getDescription())) {
            pack.setDescription(newDescription);
            packageRepository.save(pack);
        }
    }

    private void initFeatureIfNotExist(UUID packageId, String featureKey, Integer value) {
        if (featureRepository.findByPackageIdAndFeatureKey(packageId, featureKey).isEmpty()) {
            // A switched-off row still holds the (package_id, feature_key) unique key: switch it back on instead.
            int revived = jdbcTemplate.update(
                    "UPDATE package_features SET is_active = true, feature_value = ? "
                            + "WHERE package_id = ? AND feature_key = ? AND is_active = false",
                    value, packageId, featureKey);
            if (revived > 0) {
                log.info("Switched {} = {} back on for package {}.", featureKey, value, packageId);
                return;
            }
            featureRepository.save(PackageFeature.builder()
                    .packageId(packageId)
                    .featureKey(featureKey)
                    .featureValue(value)
                    .build());
        }
    }
}
