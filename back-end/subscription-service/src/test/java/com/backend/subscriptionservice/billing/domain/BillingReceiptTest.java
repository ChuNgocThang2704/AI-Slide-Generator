package com.backend.subscriptionservice.billing.domain;

import org.junit.jupiter.api.Test;

import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class BillingReceiptTest {

    @Test
    void voidsIssuedReceiptWithoutDeletingAuditRecord() {
        Instant voidedAt = Instant.parse("2026-10-14T00:00:00Z");
        BillingReceipt receipt = BillingReceipt.builder()
                .status(BillingReceiptStatus.ISSUED)
                .build();

        receipt.voidReceipt(voidedAt, "Payment was refunded");

        assertThat(receipt.getStatus()).isEqualTo(BillingReceiptStatus.VOID);
        assertThat(receipt.getVoidedAt()).isEqualTo(voidedAt);
        assertThat(receipt.getVoidReason()).isEqualTo("Payment was refunded");
    }

    @Test
    void requiresReasonWhenVoidingReceipt() {
        BillingReceipt receipt = BillingReceipt.builder()
                .status(BillingReceiptStatus.ISSUED)
                .build();

        assertThatThrownBy(() -> receipt.voidReceipt(Instant.now(), " "))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessage("reason must not be blank");
    }
}
