package com.backend.subscriptionservice.service;

import com.backend.subscriptionservice.client.PaymentClient;
import com.backend.subscriptionservice.dto.request.PaymentCreateRequest;
import com.backend.subscriptionservice.dto.request.UpgradeRequest;
import com.backend.subscriptionservice.dto.response.*;
import com.backend.subscriptionservice.entity.PackageFeature;
import com.backend.subscriptionservice.entity.SubscriptionHistory;
import com.backend.subscriptionservice.entity.SubscriptionPackage;
import com.backend.subscriptionservice.entity.UserFeatureUsage;
import com.backend.subscriptionservice.entity.UserSubscription;
import com.backend.subscriptionservice.exception.AppException;
import com.backend.subscriptionservice.exception.ErrorCode;
import com.backend.subscriptionservice.repository.*;
import com.backend.subscriptionservice.util.Constants;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.LocalDate;
import java.time.YearMonth;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.ZonedDateTime;
import java.util.*;
import java.util.stream.Collectors;

@Service
@RequiredArgsConstructor
@Slf4j
public class UserSubscriptionService {

    static final ZoneId USAGE_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");

    private final UserSubscriptionRepository subscriptionRepository;
    private final SubscriptionPackageRepository packageRepository;
    private final PackageFeatureRepository featureRepository;
    private final SubscriptionHistoryRepository historyRepository;
    private final UserFeatureUsageRepository usageRepository;
    private final PaymentClient paymentClient;
    private final Random random = new Random();

    @Value("${payos.return-url:http://localhost:5173/success}")
    private String returnUrl;

    @Value("${payos.cancel-url:http://localhost:5173/cancel}")
    private String cancelUrl;

    @Value("${app.pending-payment-expiry-hours:24}")
    private long pendingPaymentExpiryHours;

    @Value("${app.payment-callback-secret}")
    private String paymentCallbackSecret;

    @Transactional
    public UserSubscriptionResponse getOrCreateActiveSubscription(UUID userId) {
        // Serialize first-time creation per user: without this, two simultaneous first requests both find
        // nothing and each insert a FREE subscription.
        subscriptionRepository.lockUser(userId.toString());
        return subscriptionRepository.findActiveOrCanceledNotExpired(userId, LocalDateTime.now())
                .map(this::mapToSubscriptionResponse)
                .orElseGet(() -> {
                    SubscriptionPackage freePack = packageRepository.findByCodeAndBillingCycle(Constants.PACKAGE_CODE.FREE, Constants.BILLING_CYCLE.MONTHLY)
                            .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));

                    UserSubscription freeSub = UserSubscription.builder()
                            .userId(userId)
                            .packageId(freePack.getId())
                            .startDate(LocalDateTime.now())
                            .expireDate(null)
                            .status(Constants.SUBSCRIPTION_STATUS.ACTIVE)
                            .build();

                    UserSubscription savedSub = subscriptionRepository.save(freeSub);

                    SubscriptionHistory history = SubscriptionHistory.builder()
                            .userId(userId)
                            .action(Constants.SUBSCRIPTION_ACTION.REGISTER)
                            .newPackageCode(Constants.PACKAGE_CODE.FREE)
                            .build();
                    historyRepository.save(history);

                    return mapToSubscriptionResponse(savedSub);
                });
    }

    public List<HistoryResponse> getHistory(UUID userId) {
        return historyRepository.findByUserIdOrderByCreatedAtDesc(userId).stream()
                .map(h -> HistoryResponse.builder()
                        .id(h.getId())
                        .userId(h.getUserId())
                        .action(h.getAction())
                        .previousPackageCode(h.getPreviousPackageCode())
                        .newPackageCode(h.getNewPackageCode())
                        .createdAt(h.getCreatedAt())
                        .note(h.getNote())
                        .build())
                .collect(Collectors.toList());
    }

    @Transactional
    public UpgradeResponse upgrade(UUID userId, UpgradeRequest request) {
        expirePreviousPendingPayments(userId);
        int billingCycle = request.getBillingCycle() != null
                ? request.getBillingCycle()
                : Constants.BILLING_CYCLE.MONTHLY;
        SubscriptionPackage targetPack = packageRepository
                .findByCodeAndBillingCycle(request.getPackageCode().toUpperCase(Locale.ROOT), billingCycle)
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));

        // Nếu là gói FREE, chuyển thẳng thành ACTIVE
        if (Constants.PACKAGE_CODE.FREE.equalsIgnoreCase(targetPack.getCode())) {
            deactivateAllActiveSubscriptions(userId);

            UserSubscription newSub = UserSubscription.builder()
                    .userId(userId)
                    .packageId(targetPack.getId())
                    .startDate(LocalDateTime.now())
                    .expireDate(null)
                    .status(Constants.SUBSCRIPTION_STATUS.ACTIVE)
                    .build();

            UserSubscription saved = subscriptionRepository.save(newSub);
            saveHistoryLog(userId, Constants.SUBSCRIPTION_ACTION.DOWNGRADE, Constants.PACKAGE_CODE.FREE, "Upgrade to FREE");

            return UpgradeResponse.builder()
                    .subscriptionId(saved.getId())
                    .status(Constants.SUBSCRIPTION_STATUS.ACTIVE)
                    .build();
        }

        long orderCode = generateOrderCode();

        String payProvider = request.getPaymentProvider() != null
                ? request.getPaymentProvider().toUpperCase(Locale.ROOT)
                : Constants.PAYMENT_PROVIDER.STRIPE;
        boolean isPayOs = Constants.PAYMENT_PROVIDER.PAYOS.equals(payProvider);
        BigDecimal paymentAmount = isPayOs ? targetPack.getPriceVnd() : targetPack.getPriceUsd();
        String paymentCurrency = isPayOs ? "VND" : "USD";
        long amount = paymentAmount != null ? paymentAmount.longValue() : 0L;

        UserSubscription pendingSub = UserSubscription.builder()
                .userId(userId)
                .packageId(targetPack.getId())
                .startDate(LocalDateTime.now())
                .expireDate(null)
                .status(Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT)
                .orderCode(orderCode)
                .paymentProvider(payProvider)
                .paymentAmount(paymentAmount)
                .paymentCurrency(paymentCurrency)
                .paymentStatus(Constants.PAYMENT_STATUS.PENDING)
                .build();

        UserSubscription saved = subscriptionRepository.save(pendingSub);

        PaymentCreateRequest payRequest = PaymentCreateRequest.builder()
                .paymentCode(orderCode)
                .amount(amount)
                .description("Nang cap goi " + targetPack.getCode())
                .returnUrl(returnUrl)
                .cancelUrl(cancelUrl)
                .paymentProvider(payProvider)
                .build();

        ApiResponse<PaymentCreateResponse> payResponse = paymentClient.createPaymentLink(payRequest);
        String redirectUrl = (payResponse != null && payResponse.getData() != null) 
                ? payResponse.getData().getPaymentUrl() 
                : null;
        String clientSecret = (payResponse != null && payResponse.getData() != null) 
                ? payResponse.getData().getClientSecret() 
                : null;

        return UpgradeResponse.builder()
                .subscriptionId(saved.getId())
                .paymentCode(orderCode)
                .status(Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT)
                .paymentRedirectUrl(redirectUrl)
                .clientSecret(clientSecret)
                .build();
    }

    /**
     * Webhook của cổng thanh toán. Chữ ký chỉ chứng minh cổng đã gửi sự kiện, không chứng minh đã thu đúng giá,
     * nên trước khi kích hoạt phải so cổng và số tiền cổng báo đã thu với cổng và số tiền của đơn.
     * Lệch thì giữ đơn ở trạng thái chờ.
     */
    @Transactional
    public void processWebhookPayment(Long orderCode, String provider, BigDecimal gatewayAmount) {
        UserSubscription sub = subscriptionRepository.findByOrderCode(orderCode)
                .orElseThrow(() -> new AppException(ErrorCode.SUBSCRIPTION_NOT_FOUND));
        if (provider == null || !provider.equalsIgnoreCase(sub.getPaymentProvider())) {
            log.warn("[subscription-service] Webhook cho orderCode {} đến từ cổng {}, không phải cổng của đơn ({}); không kích hoạt gói.",
                    orderCode, provider, sub.getPaymentProvider());
            return;
        }
        if (!isAmountMatching(sub, gatewayAmount)) {
            log.warn("[subscription-service] Webhook cho orderCode {} báo số tiền {}, không khớp đơn ({} {}); không kích hoạt gói.",
                    orderCode, gatewayAmount, sub.getPaymentAmount(), sub.getPaymentCurrency());
            return;
        }
        processPaymentCallback(orderCode);
    }

    @Transactional
    public void processPaymentCallback(Long orderCode) {
        log.info("[subscription-service] Nhận tín hiệu callback thanh toán cho orderCode: {}", orderCode);
        UserSubscription sub = subscriptionRepository.findByOrderCodeForUpdate(orderCode)
                .orElseThrow(() -> new AppException(ErrorCode.SUBSCRIPTION_NOT_FOUND));

        if (sub.getStatus() == Constants.SUBSCRIPTION_STATUS.ACTIVE) {
            log.info("[subscription-service] Subscription cho orderCode: {} đã ACTIVE trước đó.", orderCode);
            return;
        }

        if (sub.getStatus() != Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT) {
            log.warn("[subscription-service] Ignoring payment callback for orderCode {} with status {}", orderCode, sub.getStatus());
            return;
        }

        SubscriptionPackage pack = packageRepository.findById(sub.getPackageId())
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));
        LocalDateTime now = LocalDateTime.now();
        UserSubscription currentSubscription = subscriptionRepository
                .findActiveOrCanceledNotExpiredForUpdate(sub.getUserId(), now)
                .orElse(null);

        // A second successful payment for the same plan is not discarded: it adds another cycle.
        if (currentSubscription != null
                && currentSubscription.getStatus() == Constants.SUBSCRIPTION_STATUS.ACTIVE
                && currentSubscription.getPackageId().equals(sub.getPackageId())
                && !Constants.PACKAGE_CODE.FREE.equalsIgnoreCase(pack.getCode())) {
            LocalDateTime extensionStart = currentSubscription.getExpireDate() != null
                    && currentSubscription.getExpireDate().isAfter(now)
                    ? currentSubscription.getExpireDate() : now;
            currentSubscription.setExpireDate(addBillingCycle(extensionStart, pack));
            subscriptionRepository.save(currentSubscription);

            sub.setStatus(Constants.SUBSCRIPTION_STATUS.EXPIRED);
            sub.setPaymentStatus(Constants.PAYMENT_STATUS.SUCCESS);
            sub.setPaidAt(now);
            subscriptionRepository.save(sub);
            saveHistoryLog(sub.getUserId(), Constants.SUBSCRIPTION_ACTION.EXTEND, pack.getCode(),
                    "Thanh toan bo sung " + sub.getPaymentProvider() + " cho orderCode: " + orderCode);
            return;
        }

        if (currentSubscription != null) {
            currentSubscription.setStatus(Constants.SUBSCRIPTION_STATUS.EXPIRED);
            subscriptionRepository.save(currentSubscription);
        }

        sub.setStatus(Constants.SUBSCRIPTION_STATUS.ACTIVE);
        sub.setPaymentStatus(Constants.PAYMENT_STATUS.SUCCESS);
        sub.setPaidAt(now);
        sub.setStartDate(now);
        sub.setExpireDate(addBillingCycle(now, pack));
        subscriptionRepository.save(sub);

        // A paid checkout always moves the user onto a paid plan, so it is logged as an upgrade.
        saveHistoryLog(sub.getUserId(), Constants.SUBSCRIPTION_ACTION.UPGRADE, pack.getCode(),
                "Thanh toan " + sub.getPaymentProvider() + " thanh cong cho orderCode: " + orderCode);
        log.info("[subscription-service] Nâng cấp thành công gói {} cho userId: {}", pack.getCode(), sub.getUserId());
    }

    /**
     * Recovery path for a missed webhook. The browser can request this check, but only the
     * payment gateway's server-side response may activate the subscription.
     */
    @Transactional
    public PaymentVerificationResponse verifyAndProcessPayment(UUID userId, Long orderCode) {
        UserSubscription sub = subscriptionRepository.findByOrderCode(orderCode)
                .orElseThrow(() -> new AppException(ErrorCode.SUBSCRIPTION_NOT_FOUND));
        if (!userId.equals(sub.getUserId())) {
            throw new AppException(ErrorCode.UNAUTHORIZED);
        }
        return reconcilePayment(sub);
    }

    public PaymentVerificationResponse getPaymentStatus(UUID userId, Long orderCode) {
        UserSubscription sub = subscriptionRepository.findByOrderCode(orderCode)
                .orElseThrow(() -> new AppException(ErrorCode.SUBSCRIPTION_NOT_FOUND));
        if (!userId.equals(sub.getUserId())) {
            throw new AppException(ErrorCode.UNAUTHORIZED);
        }
        boolean activated = Constants.PAYMENT_STATUS.SUCCESS.equals(sub.getPaymentStatus());
        return PaymentVerificationResponse.builder()
                .orderCode(orderCode).paymentStatus(sub.getPaymentStatus())
                .subscriptionActivated(activated)
                .message(activated ? "Payment processed by webhook" : "Waiting for payment webhook")
                .build();
    }

    @Transactional
    public int expireDueSubscriptions() {
        List<UserSubscription> expiredSubscriptions = subscriptionRepository
                .findExpiredActiveSubscriptions(LocalDateTime.now());
        if (expiredSubscriptions.isEmpty()) return 0;

        SubscriptionPackage freePack = packageRepository
                .findByCodeAndBillingCycle(Constants.PACKAGE_CODE.FREE, Constants.BILLING_CYCLE.MONTHLY)
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));
        LocalDateTime now = LocalDateTime.now();
        for (UserSubscription expiredSub : expiredSubscriptions) {
            expiredSub.setStatus(Constants.SUBSCRIPTION_STATUS.EXPIRED);
            subscriptionRepository.save(expiredSub);
            subscriptionRepository.save(UserSubscription.builder()
                    .userId(expiredSub.getUserId()).packageId(freePack.getId())
                    .startDate(now).status(Constants.SUBSCRIPTION_STATUS.ACTIVE).build());
            saveHistoryLog(expiredSub.getUserId(), Constants.SUBSCRIPTION_ACTION.DOWNGRADE,
                    Constants.PACKAGE_CODE.FREE, "Subscription expired; downgraded to Free");
        }
        return expiredSubscriptions.size();
    }

    @Transactional
    public int expireStalePendingPayments() {
        List<UserSubscription> stalePayments = subscriptionRepository.findStalePendingPayments(
                Instant.now().minus(Duration.ofHours(pendingPaymentExpiryHours)));
        for (UserSubscription payment : stalePayments) {
            payment.setStatus(Constants.SUBSCRIPTION_STATUS.EXPIRED);
            payment.setPaymentStatus(Constants.PAYMENT_STATUS.EXPIRED);
            subscriptionRepository.save(payment);
        }
        return stalePayments.size();
    }

    /** Background recovery for payments that reached the gateway but whose webhook/callback failed. */
    @Transactional
    public int reconcilePendingPayments() {
        int reconciled = 0;
        for (UserSubscription pendingPayment : subscriptionRepository
                .findAllByStatus(Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT)) {
            try {
                PaymentVerificationResponse result = reconcilePayment(pendingPayment);
                if (result.isSubscriptionActivated()) {
                    reconciled++;
                }
            } catch (Exception exception) {
                log.warn("[subscription-service] Reconciliation failed for orderCode {}", pendingPayment.getOrderCode());
            }
        }
        return reconciled;
    }

    @Transactional
    public void cancel(UUID userId) {
        UserSubscription sub = subscriptionRepository.findActiveOrCanceledNotExpired(userId, LocalDateTime.now())
                .orElseThrow(() -> new AppException(ErrorCode.SUBSCRIPTION_NOT_FOUND));

        if (sub.getStatus() == Constants.SUBSCRIPTION_STATUS.CANCELED) {
            return; // Already canceled, do nothing
        }

        sub.setStatus(Constants.SUBSCRIPTION_STATUS.CANCELED);
        subscriptionRepository.save(sub);

        saveHistoryLog(userId, Constants.SUBSCRIPTION_ACTION.CANCEL, null, "User requested cancellation");
    }

    /**
     * Ends every subscription of a deleted user (active, canceled or awaiting payment). Uses EXPIRED rather than
     * CANCELED so the expiry job does not pick the row up and hand the user a new Free plan. Safe to call again.
     */
    @Transactional
    public int deactivateUserSubscriptions(UUID userId) {
        List<UserSubscription> subscriptions = new ArrayList<>();
        for (int status : new int[] {
                Constants.SUBSCRIPTION_STATUS.ACTIVE,
                Constants.SUBSCRIPTION_STATUS.CANCELED,
                Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT}) {
            subscriptions.addAll(subscriptionRepository.findAllByUserIdAndStatus(userId, status));
        }
        for (UserSubscription subscription : subscriptions) {
            if (subscription.getStatus() == Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT) {
                subscription.setPaymentStatus(Constants.PAYMENT_STATUS.EXPIRED);
            }
            subscription.setStatus(Constants.SUBSCRIPTION_STATUS.EXPIRED);
            subscriptionRepository.save(subscription);
        }
        if (!subscriptions.isEmpty()) {
            saveHistoryLog(userId, Constants.SUBSCRIPTION_ACTION.CANCEL, null, "Account deleted");
        }
        log.info("[subscription-service] Ended {} subscription(s) of deleted user {}", subscriptions.size(), userId);
        return subscriptions.size();
    }

    @Transactional
    public void reactivate(UUID userId) {
        UserSubscription sub = subscriptionRepository.findActiveOrCanceledNotExpired(userId, LocalDateTime.now())
                .orElseThrow(() -> new AppException(ErrorCode.SUBSCRIPTION_NOT_FOUND));

        if (sub.getStatus() == Constants.SUBSCRIPTION_STATUS.ACTIVE) {
            return; // Already active, do nothing
        }

        sub.setStatus(Constants.SUBSCRIPTION_STATUS.ACTIVE);
        subscriptionRepository.save(sub);

        saveHistoryLog(userId, Constants.SUBSCRIPTION_ACTION.EXTEND, null, "User reactivated subscription");
    }

    /** Every feature of a plan with its value (limits and on/off switches such as ALLOW_CUSTOM_TEMPLATE). */
    public Map<String, Integer> getPlanFeatures(UUID packageId) {
        Map<String, Integer> features = new LinkedHashMap<>();
        for (PackageFeature feature : featureRepository.findByPackageId(packageId)) {
            features.put(feature.getFeatureKey(), feature.getFeatureValue());
        }
        return features;
    }

    // Transactional so the per-user lock taken in getOrCreateActiveSubscription (a self-call, which
    // bypasses the proxy) lives until the new subscription is committed.
    @Transactional
    public List<QuotaResponse> getQuotas(UUID userId) {
        UserSubscriptionResponse activeSub = getOrCreateActiveSubscription(userId);
        SubscriptionPackage pack = packageRepository.findById(activeSub.getPackageId())
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));

        List<PackageFeature> features = featureRepository.findByPackageId(pack.getId());

        List<QuotaResponse> quotaResponses = new ArrayList<>();
        for (PackageFeature feature : features) {
            // A cap on one deck (slides, characters) is not something the user uses up, so it is not listed.
            if (feature.getFeatureKey().startsWith("MAX_") && !feature.getFeatureKey().endsWith("_PER_DECK")) {
                UserFeatureUsage usage = getOrInitUsage(userId, feature.getFeatureKey());
                int limit = feature.getFeatureValue();
                int current = usage.getUsageValue();
                int remaining = Math.max(0, limit - current);

                quotaResponses.add(QuotaResponse.builder()
                        .featureKey(feature.getFeatureKey())
                        .displayName(getDisplayName(feature.getFeatureKey()))
                        .limitValue(limit)
                        .currentUsage(current)
                        .remaining(remaining)
                        .lastResetTime(usage.getLastResetTime())
                        .build());
            }
        }
        return quotaResponses;
    }

    // --- INTERNAL API SERVICES ---

    @Transactional
    public QuotaCheckResponse checkQuota(UUID userId, String featureKey) {
        UserSubscriptionResponse activeSub = getOrCreateActiveSubscription(userId);
        SubscriptionPackage pack = packageRepository.findById(activeSub.getPackageId())
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));

        PackageFeature feature = featureRepository.findByPackageIdAndFeatureKey(pack.getId(), featureKey)
                .orElse(null);

        if (feature == null) {
            return QuotaCheckResponse.builder()
                    .userId(userId)
                    .featureKey(featureKey)
                    .allowed(true)
                    .limitValue(999999)
                    .currentUsage(0)
                    .remaining(999999)
                    .build();
        }

        UserFeatureUsage usage = getOrInitUsage(userId, featureKey);
        int limit = feature.getFeatureValue();
        int current = usage.getUsageValue();
        int remaining = Math.max(0, limit - current);

        return QuotaCheckResponse.builder()
                .userId(userId)
                .featureKey(featureKey)
                .allowed(current < limit)
                .limitValue(limit)
                .currentUsage(current)
                .remaining(remaining)
                .build();
    }

    @Transactional
    public QuotaConsumeResponse consumeQuota(UUID userId, String featureKey, int amount) {
        UserFeatureUsage usage = getOrInitUsage(userId, featureKey);
        usage.setUsageValue(usage.getUsageValue() + amount);
        UserFeatureUsage saved = usageRepository.save(usage);

        return QuotaConsumeResponse.builder()
                .success(true)
                .userId(userId)
                .featureKey(featureKey)
                .newUsageValue(saved.getUsageValue())
                .build();
    }

    @Transactional
    public QuotaConsumeResponse revertQuota(UUID userId, String featureKey, int amount) {
        UserFeatureUsage usage = getOrInitUsage(userId, featureKey);
        int newVal = Math.max(0, usage.getUsageValue() - amount);
        usage.setUsageValue(newVal);
        UserFeatureUsage saved = usageRepository.save(usage);

        return QuotaConsumeResponse.builder()
                .success(true)
                .userId(userId)
                .featureKey(featureKey)
                .newUsageValue(saved.getUsageValue())
                .build();
    }

    @Transactional
    public InternalUserStatusResponse getUserStatus(UUID userId) {
        UserSubscriptionResponse activeSub = getOrCreateActiveSubscription(userId);
        return InternalUserStatusResponse.builder()
                .userId(userId)
                .packageCode(activeSub.getPackageCode())
                .roleName("USER_" + activeSub.getPackageCode().toUpperCase())
                .status(activeSub.getStatus())
                .expireDate(activeSub.getExpireDate())
                .build();
    }

    private boolean isGatewayPaymentSuccessful(String provider, Map<String, Object> gatewayPayment) {
        if (gatewayPayment == null || provider == null) return false;
        if (Constants.PAYMENT_PROVIDER.STRIPE.equalsIgnoreCase(provider)) {
            String paymentStatus = String.valueOf(gatewayPayment.get("paymentStatus"));
            return "PAID".equalsIgnoreCase(paymentStatus) || "SUCCESS".equalsIgnoreCase(paymentStatus);
        }
        if (Constants.PAYMENT_PROVIDER.PAYOS.equalsIgnoreCase(provider)) {
            String status = String.valueOf(gatewayPayment.get("status"));
            return "PAID".equalsIgnoreCase(status) || "SUCCESS".equalsIgnoreCase(status);
        }
        return false;
    }

    /** Shared by the success page and the scheduled recovery job. */
    private PaymentVerificationResponse reconcilePayment(UserSubscription subscription) {
        Long orderCode = subscription.getOrderCode();
        if (Constants.PAYMENT_STATUS.SUCCESS.equals(subscription.getPaymentStatus())) {
            return PaymentVerificationResponse.builder().orderCode(orderCode)
                    .paymentStatus(Constants.PAYMENT_STATUS.SUCCESS)
                    .subscriptionActivated(true).message("Payment was already processed").build();
        }
        if (subscription.getStatus() != Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT) {
            return PaymentVerificationResponse.builder().orderCode(orderCode)
                    .paymentStatus(subscription.getPaymentStatus())
                    .subscriptionActivated(false).message("Payment is not eligible for activation").build();
        }

        Map<String, Object> gatewayPayment = paymentClient.getPaymentLinkInformation(
                orderCode, subscription.getPaymentProvider(), paymentCallbackSecret).getData();
        String terminalStatus = gatewayTerminalStatus(subscription.getPaymentProvider(), gatewayPayment);
        if (terminalStatus != null) {
            subscription.setPaymentStatus(terminalStatus);
            subscription.setStatus(Constants.SUBSCRIPTION_STATUS.EXPIRED);
            subscriptionRepository.save(subscription);
            return PaymentVerificationResponse.builder().orderCode(orderCode)
                    .paymentStatus(terminalStatus).subscriptionActivated(false)
                    .message("Payment was not completed at the gateway").build();
        }
        if (!isGatewayPaymentSuccessful(subscription.getPaymentProvider(), gatewayPayment)
                || !isGatewayAmountMatching(subscription, gatewayPayment)) {
            return PaymentVerificationResponse.builder().orderCode(orderCode)
                    .paymentStatus(Constants.PAYMENT_STATUS.PENDING)
                    .subscriptionActivated(false).message("Payment has not been confirmed by the gateway").build();
        }

        processPaymentCallback(orderCode);
        return PaymentVerificationResponse.builder().orderCode(orderCode)
                .paymentStatus(Constants.PAYMENT_STATUS.SUCCESS)
                .subscriptionActivated(true).message("Payment verified and subscription activated").build();
    }

    private String gatewayTerminalStatus(String provider, Map<String, Object> gatewayPayment) {
        if (gatewayPayment == null) return null;
        String status = String.valueOf(gatewayPayment.get("status"));
        String paymentStatus = String.valueOf(gatewayPayment.get("paymentStatus"));
        if ("CANCELLED".equalsIgnoreCase(status) || "CANCELED".equalsIgnoreCase(status)
                || "CANCELLED".equalsIgnoreCase(paymentStatus) || "CANCELED".equalsIgnoreCase(paymentStatus)) {
            return Constants.PAYMENT_STATUS.CANCELLED;
        }
        if ("EXPIRED".equalsIgnoreCase(status) || "FAILED".equalsIgnoreCase(status)
                || "EXPIRED".equalsIgnoreCase(paymentStatus) || "FAILED".equalsIgnoreCase(paymentStatus)) {
            return Constants.PAYMENT_STATUS.EXPIRED;
        }
        return null;
    }

    private boolean isGatewayAmountMatching(UserSubscription subscription, Map<String, Object> gatewayPayment) {
        return isAmountMatching(subscription, gatewayPayment.get("amount"));
    }

    /** Số tiền cổng báo đã thu có đúng bằng số tiền của đơn không (Stripe tính USD bằng cent). */
    private boolean isAmountMatching(UserSubscription subscription, Object receivedAmount) {
        if (receivedAmount == null || subscription.getPaymentAmount() == null) return false;
        try {
            BigDecimal expected = subscription.getPaymentAmount();
            BigDecimal actual = new BigDecimal(String.valueOf(receivedAmount));
            // Stripe reports USD totals in cents while subscription prices are stored in dollars.
            if (Constants.PAYMENT_PROVIDER.STRIPE.equalsIgnoreCase(subscription.getPaymentProvider())
                    && "USD".equalsIgnoreCase(subscription.getPaymentCurrency())) {
                expected = expected.multiply(BigDecimal.valueOf(100));
            }
            return expected.compareTo(actual) == 0;
        } catch (NumberFormatException exception) {
            log.warn("[subscription-service] Invalid amount returned by payment gateway for orderCode {}",
                    subscription.getOrderCode());
            return false;
        }
    }

    private LocalDateTime addBillingCycle(LocalDateTime from, SubscriptionPackage pack) {
        return pack.getBillingCycle() != null && pack.getBillingCycle() == Constants.BILLING_CYCLE.YEARLY
                ? from.plusYears(1) : from.plusDays(30);
    }

    // --- PRIVATE UTILITIES ---

    /** Mã đơn hàng lớn nhất cổng thanh toán nhận được: số nguyên an toàn của JavaScript (2^53 - 1). */
    static final long MAX_ORDER_CODE = 9_007_199_254_740_991L;

    /** Mã đơn = thời điểm (mili giây) ghép với 3 chữ số ngẫu nhiên, khoảng 1,8 x 10^15 và còn nằm trong giới hạn tới năm 2255. */
    static long buildOrderCode(long epochMillis, int suffix) {
        return epochMillis * 1000L + suffix;
    }

    private long generateOrderCode() {
        for (int attempt = 0; attempt < 10; attempt++) {
            long candidate = buildOrderCode(System.currentTimeMillis(), random.nextInt(1000));
            if (candidate <= MAX_ORDER_CODE && !subscriptionRepository.existsByOrderCode(candidate)) return candidate;
        }
        throw new AppException(ErrorCode.UNCATEGORIZED_EXCEPTION);
    }

    /** A new checkout replaces any unfinished checkout for this user. */
    private void expirePreviousPendingPayments(UUID userId) {
        List<UserSubscription> pendingPayments = subscriptionRepository.findAllByUserIdAndStatus(
                userId, Constants.SUBSCRIPTION_STATUS.PENDING_PAYMENT);
        for (UserSubscription pendingPayment : pendingPayments) {
            pendingPayment.setStatus(Constants.SUBSCRIPTION_STATUS.EXPIRED);
            pendingPayment.setPaymentStatus(Constants.PAYMENT_STATUS.EXPIRED);
            subscriptionRepository.save(pendingPayment);
        }
    }

    private UserSubscriptionResponse mapToSubscriptionResponse(UserSubscription sub) {
        SubscriptionPackage pack = packageRepository.findById(sub.getPackageId())
                .orElseThrow(() -> new AppException(ErrorCode.PACKAGE_NOT_FOUND));

        return UserSubscriptionResponse.builder()
                .id(sub.getId())
                .userId(sub.getUserId())
                .packageId(pack.getId())
                .packageCode(pack.getCode())
                .packageName(pack.getName())
                .billingCycle(pack.getBillingCycle())
                .startDate(sub.getStartDate())
                .expireDate(sub.getExpireDate())
                .status(sub.getStatus())
                .build();
    }

    private void deactivateAllActiveSubscriptions(UUID userId) {
        subscriptionRepository.findActiveOrCanceledNotExpired(userId, LocalDateTime.now())
                .ifPresent(sub -> {
                    sub.setStatus(Constants.SUBSCRIPTION_STATUS.EXPIRED);
                    subscriptionRepository.save(sub);
                });
    }

    private void saveHistoryLog(UUID userId, int action, String newPackageCode, String note) {
        SubscriptionHistory log = SubscriptionHistory.builder()
                .userId(userId)
                .action(action)
                .newPackageCode(newPackageCode)
                .note(note)
                .build();
        historyRepository.save(log);
    }

    private UserFeatureUsage getOrInitUsage(UUID userId, String featureKey) {
        UserFeatureUsage usage = usageRepository.findByUserIdAndFeatureKey(userId, featureKey)
                .orElseGet(() -> UserFeatureUsage.builder()
                        .userId(userId)
                        .featureKey(featureKey)
                        .usageValue(0)
                        .lastResetTime(LocalDateTime.now())
                        .build());

        if (shouldResetUsage(featureKey, usage.getLastResetTime())) {
            usage.setUsageValue(0);
            usage.setLastResetTime(LocalDateTime.now());
        }

        return usageRepository.save(usage);
    }

    /**
     * A daily or monthly counter starts again at midnight in Vietnam, where the users are. lastResetTime is
     * stored in the server's own zone (UTC in the containers), so it is moved to Vietnam time before the dates
     * are compared; otherwise the new day would begin at 07:00.
     */
    static boolean shouldResetUsage(String featureKey, LocalDateTime lastResetTime, ZonedDateTime now) {
        LocalDate last = lastResetTime.atZone(ZoneId.systemDefault()).withZoneSameInstant(USAGE_ZONE).toLocalDate();
        LocalDate today = now.withZoneSameInstant(USAGE_ZONE).toLocalDate();
        if (featureKey.contains("TODAY") || featureKey.contains("DAILY") || featureKey.contains("DAY")) {
            return last.isBefore(today);
        }
        if (featureKey.contains("MONTH")) {
            return YearMonth.from(last).isBefore(YearMonth.from(today));
        }
        return false;
    }

    private boolean shouldResetUsage(String featureKey, LocalDateTime lastResetTime) {
        return shouldResetUsage(featureKey, lastResetTime, ZonedDateTime.now());
    }

    private String getDisplayName(String featureKey) {
        if (Constants.FEATURE_KEY.MAX_SLIDES_PER_DAY.equals(featureKey)) {
            return "Số bài trình chiếu được tạo trong ngày";
        } else if (Constants.FEATURE_KEY.MAX_SLIDES_TOTAL.equals(featureKey)) {
            return "Tổng số bài trình chiếu được tạo";
        } else if (Constants.FEATURE_KEY.MAX_IMAGES_PER_SLIDE.equals(featureKey)) {
            return "Số ảnh tối đa mỗi bài trình chiếu";
        }
        if (Constants.FEATURE_KEY.MAX_REVISIONS_PER_DAY.equals(featureKey)) {
            return "Số lần sửa slide trong ngày";
        }
        return featureKey;
    }

    public Map<String, Object> getSubscriptionStats() {
        log.info("[subscription-service] Đang tính toán dữ liệu thống kê subscription...");
        long activeCount = subscriptionRepository.countActiveSubscriptions();
        BigDecimal revVnd = subscriptionRepository.sumTotalRevenueVnd();
        BigDecimal revUsd = subscriptionRepository.sumTotalRevenueUsd();

        Map<String, Object> stats = new HashMap<>();
        stats.put("activeSubscriptionsCount", activeCount);
        stats.put("totalRevenueVnd", revVnd != null ? revVnd.doubleValue() : 0.0);
        stats.put("totalRevenueUsd", revUsd != null ? revUsd.doubleValue() : 0.0);
        return stats;
    }

    public Map<String, Object> getSubscriptionStatsInRange(Instant start, Instant end) {
        log.info("[subscription-service] Đang tính toán dữ liệu thống kê subscription theo khoảng thời gian...");
        Duration rangeDuration = Duration.between(start, end);
        Instant previousStart = start.minus(rangeDuration);
        LocalDateTime startUtc = LocalDateTime.ofInstant(start, ZoneOffset.UTC);
        LocalDateTime endUtc = LocalDateTime.ofInstant(end, ZoneOffset.UTC);
        LocalDateTime previousStartUtc = LocalDateTime.ofInstant(previousStart, ZoneOffset.UTC);

        long activeCountTotal = subscriptionRepository.countActiveSubscriptions();
        long activeCountPrev = subscriptionRepository.countActiveSubscriptionsBetween(previousStart, start);
        long activeCountBetween = subscriptionRepository.countActiveSubscriptionsBetween(start, end);

        BigDecimal revVndTotal = subscriptionRepository.sumTotalRevenueVnd();
        BigDecimal revVndPrev = subscriptionRepository.sumRevenueVndBetween(previousStartUtc, startUtc);
        BigDecimal revVndBetween = subscriptionRepository.sumRevenueVndBetween(startUtc, endUtc);

        BigDecimal revUsdTotal = subscriptionRepository.sumTotalRevenueUsd();
        BigDecimal revUsdPrev = subscriptionRepository.sumRevenueUsdBetween(previousStartUtc, startUtc);
        BigDecimal revUsdBetween = subscriptionRepository.sumRevenueUsdBetween(startUtc, endUtc);

        Map<String, Object> stats = new HashMap<>();
        
        Map<String, Object> activeSubMap = new HashMap<>();
        activeSubMap.put("previous_value", activeCountPrev);
        activeSubMap.put("current_value", activeCountBetween);
        activeSubMap.put("total_value", activeCountTotal);
        stats.put("active_subscriptions", activeSubMap);

        Map<String, Object> revVndMap = new HashMap<>();
        revVndMap.put("previous_value", revVndPrev != null ? revVndPrev.doubleValue() : 0.0);
        revVndMap.put("current_value", revVndBetween != null ? revVndBetween.doubleValue() : 0.0);
        revVndMap.put("total_value", revVndTotal != null ? revVndTotal.doubleValue() : 0.0);
        stats.put("revenue_vnd", revVndMap);

        Map<String, Object> revUsdMap = new HashMap<>();
        revUsdMap.put("previous_value", revUsdPrev != null ? revUsdPrev.doubleValue() : 0.0);
        revUsdMap.put("current_value", revUsdBetween != null ? revUsdBetween.doubleValue() : 0.0);
        revUsdMap.put("total_value", revUsdTotal != null ? revUsdTotal.doubleValue() : 0.0);
        stats.put("revenue_usd", revUsdMap);

        // Phân bổ gói cước thực tế từ DB
        List<Object[]> pkgDist = subscriptionRepository.getPackageDistributionInRange(start, end);
        List<Map<String, Object>> packageDistributionList = new ArrayList<>();
        double totalPackages = 0;
        for (Object[] row : pkgDist) {
            totalPackages += ((Number) row[1]).doubleValue();
        }
        for (Object[] row : pkgDist) {
            Map<String, Object> map = new HashMap<>();
            String pkgName = (String) row[0];
            long count = ((Number) row[1]).longValue();
            map.put("package_name", pkgName);
            map.put("count", count);
            map.put("percent", totalPackages > 0 ? Math.round((count / totalPackages) * 1000.0) / 10.0 : 0.0);
            packageDistributionList.add(map);
        }
        stats.put("package_distribution", packageDistributionList);

        // Chỉ phân bổ trạng thái thanh toán; không trộn với trạng thái vòng đời gói cước.
        List<Object[]> statusDist = subscriptionRepository.getTransactionStatusDistributionInRange(start, end);
        long legacyUnclassifiedPayments = subscriptionRepository.countLegacyUnclassifiedPaymentsInRange(start, end);
        List<Map<String, Object>> statusDistributionList = new ArrayList<>();
        double totalStatuses = legacyUnclassifiedPayments;
        for (Object[] row : statusDist) {
            totalStatuses += ((Number) row[1]).doubleValue();
        }
        for (Object[] row : statusDist) {
            Map<String, Object> map = new HashMap<>();
            String statusVal = String.valueOf(row[0]);
            long count = ((Number) row[1]).longValue();
            String statusName = switch (statusVal) {
                case Constants.PAYMENT_STATUS.PENDING -> "Đang xử lý (PENDING)";
                case Constants.PAYMENT_STATUS.SUCCESS -> "Thành công (SUCCESS)";
                case Constants.PAYMENT_STATUS.CANCELLED -> "Bị hủy (CANCELLED)";
                case Constants.PAYMENT_STATUS.FAILED -> "Thất bại (FAILED)";
                case Constants.PAYMENT_STATUS.EXPIRED -> "Hết hạn thanh toán (EXPIRED)";
                default -> "Không xác định (UNKNOWN)";
            };
            
            map.put("package_name", statusName);
            map.put("status", statusVal);
            map.put("count", count);
            map.put("percent", totalStatuses > 0 ? Math.round((count / totalStatuses) * 1000.0) / 10.0 : 0.0);
            statusDistributionList.add(map);
        }
        if (legacyUnclassifiedPayments > 0) {
            Map<String, Object> legacyMap = new HashMap<>();
            legacyMap.put("package_name", "Dữ liệu cũ chưa phân loại");
            legacyMap.put("status", "LEGACY_UNKNOWN");
            legacyMap.put("count", legacyUnclassifiedPayments);
            legacyMap.put("percent", Math.round((legacyUnclassifiedPayments / totalStatuses) * 1000.0) / 10.0);
            statusDistributionList.add(legacyMap);
        }
        stats.put("transaction_status_distribution", statusDistributionList);
        stats.put("unclassified_payment_records", legacyUnclassifiedPayments);

        long expiringCount = subscriptionRepository.countExpiringSubscriptions(
            LocalDateTime.now(),
            LocalDateTime.now().plusDays(3)
        );
        stats.put("expiring_subscriptions_count", expiringCount);

        return stats;
    }

    public Map<String, String> getActivePackageCodesByUserIds(List<UUID> userIds) {
        Map<String, String> map = new HashMap<>();
        if (userIds == null || userIds.isEmpty()) return map;
        List<Object[]> results = subscriptionRepository.findActivePackageCodesByUserIds(
                userIds, LocalDateTime.now());
        for (Object[] row : results) {
            map.put(row[0].toString(), (String) row[1]);
        }
        return map;
    }
}
