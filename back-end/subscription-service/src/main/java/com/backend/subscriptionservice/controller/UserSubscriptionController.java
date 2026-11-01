package com.backend.subscriptionservice.controller;

import com.backend.subscriptionservice.dto.request.UpgradeRequest;
import com.backend.subscriptionservice.dto.response.*;
import com.backend.subscriptionservice.service.UserSubscriptionService;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/users")
@RequiredArgsConstructor
public class UserSubscriptionController {

    private final UserSubscriptionService subscriptionService;

    private UUID getLoggedInUserId() {
        return UUID.fromString(SecurityContextHolder.getContext().getAuthentication().getName());
    }

    @GetMapping
    public ApiResponse<UserSubscriptionResponse> getMySubscription() {
        return ApiResponse.<UserSubscriptionResponse>builder()
                .data(subscriptionService.getOrCreateActiveSubscription(getLoggedInUserId()))
                .build();
    }

    @GetMapping("/quotas")
    public ApiResponse<List<QuotaResponse>> getMyQuotas() {
        return ApiResponse.<List<QuotaResponse>>builder()
                .data(subscriptionService.getQuotas(getLoggedInUserId()))
                .build();
    }

    @GetMapping("/history")
    public ApiResponse<List<HistoryResponse>> getMyHistory() {
        return ApiResponse.<List<HistoryResponse>>builder()
                .data(subscriptionService.getHistory(getLoggedInUserId()))
                .build();
    }

    @PostMapping("/upgrade")
    public ApiResponse<UpgradeResponse> upgrade(@RequestBody UpgradeRequest request) {
        return ApiResponse.<UpgradeResponse>builder()
                .message("Upgrade request registered successfully")
                .data(subscriptionService.upgrade(getLoggedInUserId(), request))
                .build();
    }

    /** Rechecks a pending order at the payment gateway; it never trusts a client-reported result. */
    @PostMapping("/payments/{orderCode}/verify")
    public ApiResponse<PaymentVerificationResponse> verifyPayment(@PathVariable Long orderCode) {
        return ApiResponse.<PaymentVerificationResponse>builder()
                .data(subscriptionService.verifyAndProcessPayment(getLoggedInUserId(), orderCode))
                .build();
    }

    /** Returns only the locally persisted result; it never calls the payment gateway. */
    @GetMapping("/payments/{orderCode}/status")
    public ApiResponse<PaymentVerificationResponse> getPaymentStatus(@PathVariable Long orderCode) {
        return ApiResponse.<PaymentVerificationResponse>builder()
                .data(subscriptionService.getPaymentStatus(getLoggedInUserId(), orderCode))
                .build();
    }

    @GetMapping("/pending-payment")
    public ApiResponse<PaymentVerificationResponse> getPendingPayment() {
        return ApiResponse.<PaymentVerificationResponse>builder()
                .data(subscriptionService.getPendingPayment(getLoggedInUserId()))
                .build();
    }



    @PostMapping("/cancel")
    public ApiResponse<Void> cancel() {
        subscriptionService.cancel(getLoggedInUserId());
        return ApiResponse.<Void>builder()
                .message("Subscription canceled successfully")
                .build();
    }

    @PostMapping("/reactivate")
    public ApiResponse<Void> reactivate() {
        subscriptionService.reactivate(getLoggedInUserId());
        return ApiResponse.<Void>builder()
                .message("Subscription reactivated successfully")
                .build();
    }

    @PostMapping("/admin/package-codes")
    @PreAuthorize("hasAuthority('ROLE_ADMIN')")
    public ApiResponse<Map<String, String>> getPackageCodesForUsers(@RequestBody List<UUID> userIds) {
        return ApiResponse.<Map<String, String>>builder()
                .data(subscriptionService.getActivePackageCodesByUserIds(userIds))
                .build();
    }
}
