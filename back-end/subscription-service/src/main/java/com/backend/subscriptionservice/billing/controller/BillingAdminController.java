package com.backend.subscriptionservice.billing.controller;

import com.backend.subscriptionservice.billing.dto.*;
import com.backend.subscriptionservice.billing.renewal.AutomaticRenewalEngine;
import com.backend.subscriptionservice.billing.service.AutoRenewalManagementService;
import com.backend.subscriptionservice.billing.service.BillingDocumentService;
import com.backend.subscriptionservice.dto.response.ApiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/billing/admin")
@PreAuthorize("hasRole('ADMIN')")
@RequiredArgsConstructor
public class BillingAdminController {

    private final AutoRenewalManagementService autoRenewalService;
    private final AutomaticRenewalEngine renewalEngine;
    private final BillingDocumentService documentService;

    @GetMapping("/auto-renewals")
    public ApiResponse<List<AutoRenewalResponse>> listAutoRenewals(
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size
    ) {
        return ApiResponse.<List<AutoRenewalResponse>>builder()
                .data(autoRenewalService.list(page, size))
                .build();
    }

    @PostMapping("/auto-renewals/{agreementId}/retry")
    public ApiResponse<AutoRenewalResponse> retry(@PathVariable UUID agreementId) {
        Instant now = Instant.now();
        AutoRenewalResponse agreement = autoRenewalService.forceRetry(agreementId, now);
        renewalEngine.processOne(agreementId, now);
        return ApiResponse.<AutoRenewalResponse>builder()
                .message("Automatic renewal retry requested")
                .data(agreement)
                .build();
    }

    @GetMapping("/users/{userId}/invoices")
    public ApiResponse<List<BillingInvoiceResponse>> getUserInvoices(@PathVariable UUID userId) {
        return ApiResponse.<List<BillingInvoiceResponse>>builder()
                .data(documentService.getInvoices(userId))
                .build();
    }

    @GetMapping("/users/{userId}/receipts")
    public ApiResponse<List<BillingReceiptResponse>> getUserReceipts(@PathVariable UUID userId) {
        return ApiResponse.<List<BillingReceiptResponse>>builder()
                .data(documentService.getReceipts(userId))
                .build();
    }
}
