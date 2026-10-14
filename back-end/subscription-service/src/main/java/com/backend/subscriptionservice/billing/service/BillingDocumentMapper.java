package com.backend.subscriptionservice.billing.service;

import com.backend.subscriptionservice.billing.domain.BillingInvoice;
import com.backend.subscriptionservice.billing.domain.BillingReceipt;
import com.backend.subscriptionservice.billing.dto.BillingInvoiceResponse;
import com.backend.subscriptionservice.billing.dto.BillingReceiptResponse;

final class BillingDocumentMapper {

    private BillingDocumentMapper() {
    }

    static BillingInvoiceResponse toResponse(BillingInvoice invoice) {
        return new BillingInvoiceResponse(
                invoice.getId(),
                invoice.getInvoiceNumber(),
                invoice.getSubscriptionId(),
                invoice.getPackageCode(),
                invoice.getPackageName(),
                invoice.getDocumentType(),
                invoice.getStatus(),
                invoice.getSubtotal(),
                invoice.getDiscountAmount(),
                invoice.getTaxAmount(),
                invoice.getTotalAmount(),
                invoice.getCurrency(),
                invoice.getPaymentProvider(),
                invoice.getOrderCode(),
                invoice.getProviderTransactionId(),
                invoice.getBillingPeriodStart(),
                invoice.getBillingPeriodEnd(),
                invoice.getIssuedAt(),
                invoice.getDueAt(),
                invoice.getPaidAt()
        );
    }

    static BillingReceiptResponse toResponse(BillingReceipt receipt) {
        return new BillingReceiptResponse(
                receipt.getId(),
                receipt.getReceiptNumber(),
                receipt.getInvoiceId(),
                receipt.getSubscriptionId(),
                receipt.getStatus(),
                receipt.getAmount(),
                receipt.getCurrency(),
                receipt.getPaymentProvider(),
                receipt.getProviderTransactionId(),
                receipt.getIssuedAt(),
                receipt.getVoidedAt(),
                receipt.getVoidReason()
        );
    }
}
