package com.backend.subscriptionservice.billing.controller;

import com.backend.subscriptionservice.billing.dto.*;
import com.backend.subscriptionservice.billing.service.AutoRenewalManagementService;
import com.backend.subscriptionservice.billing.service.BillingDocumentService;
import com.backend.subscriptionservice.dto.response.ApiResponse;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/billing")
@RequiredArgsConstructor
public class BillingController {

    private final AutoRenewalManagementService autoRenewalService;
    private final BillingDocumentService documentService;

    @GetMapping("/auto-renewal")
    public ApiResponse<AutoRenewalResponse> getAutoRenewal() {
        return ApiResponse.<AutoRenewalResponse>builder()
                .data(autoRenewalService.get(currentUserId()))
                .build();
    }

    @PostMapping("/auto-renewal")
    public ApiResponse<AutoRenewalResponse> enableAutoRenewal(
            @Valid @RequestBody EnableAutoRenewalRequest request
    ) {
        return ApiResponse.<AutoRenewalResponse>builder()
                .message("Automatic renewal enabled")
                .data(autoRenewalService.enable(currentUserId(), request))
                .build();
    }

    @PostMapping("/auto-renewal/pause")
    public ApiResponse<AutoRenewalResponse> pauseAutoRenewal() {
        return ApiResponse.<AutoRenewalResponse>builder()
                .message("Automatic renewal paused")
                .data(autoRenewalService.pause(currentUserId(), Instant.now()))
                .build();
    }

    @DeleteMapping("/auto-renewal")
    public ApiResponse<AutoRenewalResponse> cancelAutoRenewal() {
        return ApiResponse.<AutoRenewalResponse>builder()
                .message("Automatic renewal cancelled")
                .data(autoRenewalService.cancel(currentUserId(), Instant.now()))
                .build();
    }

    @GetMapping("/invoices")
    public ApiResponse<List<BillingInvoiceResponse>> getInvoices() {
        return ApiResponse.<List<BillingInvoiceResponse>>builder()
                .data(documentService.getInvoices(currentUserId()))
                .build();
    }

    @GetMapping("/invoices/{invoiceId}")
    public ApiResponse<BillingInvoiceResponse> getInvoice(@PathVariable UUID invoiceId) {
        return ApiResponse.<BillingInvoiceResponse>builder()
                .data(documentService.getInvoice(currentUserId(), invoiceId))
                .build();
    }

    @GetMapping("/receipts")
    public ApiResponse<List<BillingReceiptResponse>> getReceipts() {
        return ApiResponse.<List<BillingReceiptResponse>>builder()
                .data(documentService.getReceipts(currentUserId()))
                .build();
    }

    @GetMapping("/receipts/{receiptId}")
    public ApiResponse<BillingReceiptResponse> getReceipt(@PathVariable UUID receiptId) {
        return ApiResponse.<BillingReceiptResponse>builder()
                .data(documentService.getReceipt(currentUserId(), receiptId))
                .build();
    }

    private UUID currentUserId() {
        return UUID.fromString(SecurityContextHolder.getContext().getAuthentication().getName());
    }
}
