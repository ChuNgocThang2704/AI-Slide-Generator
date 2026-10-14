package com.backend.subscriptionservice.billing.dto;

import com.backend.subscriptionservice.billing.domain.BillingDocumentType;
import com.backend.subscriptionservice.billing.domain.BillingInvoiceStatus;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

public record BillingInvoiceResponse(
        UUID id,
        String invoiceNumber,
        UUID subscriptionId,
        String packageCode,
        String packageName,
        BillingDocumentType documentType,
        BillingInvoiceStatus status,
        BigDecimal subtotal,
        BigDecimal discountAmount,
        BigDecimal taxAmount,
        BigDecimal totalAmount,
        String currency,
        String paymentProvider,
        Long orderCode,
        String providerTransactionId,
        Instant billingPeriodStart,
        Instant billingPeriodEnd,
        Instant issuedAt,
        Instant dueAt,
        Instant paidAt
) {
}
