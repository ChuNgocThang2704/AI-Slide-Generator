package com.backend.subscriptionservice.billing.domain;

import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class BillingInvoiceTest {

    @Test
    void calculatesTotalAndMovesFromDraftToPaid() {
        Instant issuedAt = Instant.parse("2026-10-14T00:00:00Z");
        BillingInvoice invoice = BillingInvoice.builder()
                .status(BillingInvoiceStatus.DRAFT)
                .subtotal(new BigDecimal("100.00"))
                .discountAmount(new BigDecimal("10.00"))
                .taxAmount(new BigDecimal("8.00"))
                .build();

        invoice.issue(issuedAt, issuedAt.plusSeconds(86400));

        assertThat(invoice.getStatus()).isEqualTo(BillingInvoiceStatus.OPEN);
        assertThat(invoice.getTotalAmount()).isEqualByComparingTo("98.00");

        invoice.markPaid("provider-tx-001", issuedAt.plusSeconds(60));

        assertThat(invoice.getStatus()).isEqualTo(BillingInvoiceStatus.PAID);
        assertThat(invoice.getProviderTransactionId()).isEqualTo("provider-tx-001");
    }

    @Test
    void refusesNegativeInvoiceTotal() {
        BillingInvoice invoice = BillingInvoice.builder()
                .subtotal(new BigDecimal("5.00"))
                .discountAmount(new BigDecimal("10.00"))
                .taxAmount(BigDecimal.ZERO)
                .build();

        assertThatThrownBy(invoice::calculateTotal)
                .isInstanceOf(IllegalStateException.class)
                .hasMessage("Invoice total must not be negative");
    }
}
