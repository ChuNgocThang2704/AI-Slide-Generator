package com.backend.subscriptionservice.billing.controller;

import com.backend.subscriptionservice.billing.dto.BillingPaymentReconciliationRequest;
import com.backend.subscriptionservice.billing.dto.BillingPaymentRecordCommand;
import com.backend.subscriptionservice.billing.dto.BillingReceiptResponse;
import com.backend.subscriptionservice.billing.service.BillingDocumentService;
import com.backend.subscriptionservice.dto.response.ApiResponse;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;

@RestController
@RequestMapping("/billing/internal")
@PreAuthorize("hasAuthority('ROLE_SERVICE') or hasRole('ADMIN')")
@RequiredArgsConstructor
public class BillingInternalController {

    private final BillingDocumentService documentService;

    @PostMapping("/payments/reconcile")
    public ApiResponse<BillingReceiptResponse> reconcilePayment(
            @Valid @RequestBody BillingPaymentReconciliationRequest request
    ) {
        Instant paidAt = request.paidAt() == null ? Instant.now() : request.paidAt();
        BillingReceiptResponse receipt = documentService.recordPayment(new BillingPaymentRecordCommand(
                request.invoiceId(),
                request.providerTransactionId(),
                paidAt
        ));
        return ApiResponse.<BillingReceiptResponse>builder()
                .message("Payment reconciled")
                .data(receipt)
                .build();
    }
}
