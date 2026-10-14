package com.backend.subscriptionservice.billing.dto;

import com.backend.subscriptionservice.billing.domain.BillingDocumentType;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.Locale;
import java.util.Objects;
import java.util.UUID;

public record BillingInvoiceIssueCommand(
        UUID userId,
        UUID subscriptionId,
        UUID packageId,
        String packageCode,
        String packageName,
        BillingDocumentType documentType,
        BigDecimal subtotal,
        BigDecimal discountAmount,
        BigDecimal taxAmount,
        String currency,
        String paymentProvider,
        Long orderCode,
        Instant billingPeriodStart,
        Instant billingPeriodEnd,
        Instant issuedAt,
        Instant dueAt
) {

    public BillingInvoiceIssueCommand {
        Objects.requireNonNull(userId, "userId must not be null");
        Objects.requireNonNull(subscriptionId, "subscriptionId must not be null");
        Objects.requireNonNull(packageId, "packageId must not be null");
        Objects.requireNonNull(documentType, "documentType must not be null");
        Objects.requireNonNull(subtotal, "subtotal must not be null");
        Objects.requireNonNull(billingPeriodStart, "billingPeriodStart must not be null");
        Objects.requireNonNull(billingPeriodEnd, "billingPeriodEnd must not be null");
        Objects.requireNonNull(issuedAt, "issuedAt must not be null");
        Objects.requireNonNull(dueAt, "dueAt must not be null");

        packageCode = requireText(packageCode, "packageCode").toUpperCase(Locale.ROOT);
        packageName = requireText(packageName, "packageName");
        currency = requireText(currency, "currency").toUpperCase(Locale.ROOT);
        paymentProvider = requireText(paymentProvider, "paymentProvider").toUpperCase(Locale.ROOT);
        discountAmount = discountAmount == null ? BigDecimal.ZERO : discountAmount;
        taxAmount = taxAmount == null ? BigDecimal.ZERO : taxAmount;

        if (subtotal.signum() < 0 || discountAmount.signum() < 0 || taxAmount.signum() < 0) {
            throw new IllegalArgumentException("Money components must not be negative");
        }
        if (!billingPeriodEnd.isAfter(billingPeriodStart)) {
            throw new IllegalArgumentException("billingPeriodEnd must be after billingPeriodStart");
        }
        if (dueAt.isBefore(issuedAt)) {
            throw new IllegalArgumentException("dueAt must not be before issuedAt");
        }
        if (currency.length() != 3) {
            throw new IllegalArgumentException("currency must contain exactly three characters");
        }
    }

    private static String requireText(String value, String fieldName) {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException(fieldName + " must not be blank");
        }
        return value.trim();
    }
}
