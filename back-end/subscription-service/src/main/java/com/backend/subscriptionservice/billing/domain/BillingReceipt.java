package com.backend.subscriptionservice.billing.domain;

import com.backend.subscriptionservice.entity.AbstractAuditingEntity;
import jakarta.persistence.*;
import lombok.*;
import lombok.experimental.SuperBuilder;
import org.hibernate.annotations.Where;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

/**
 * Immutable proof of payment generated after an invoice is paid. Records are
 * retained for audit; voiding changes status instead of deleting the row.
 */
@Entity
@Table(
        name = "billing_receipts",
        uniqueConstraints = {
                @UniqueConstraint(name = "uk_billing_receipt_number", columnNames = "receipt_number"),
                @UniqueConstraint(name = "uk_billing_receipt_invoice", columnNames = "invoice_id"),
                @UniqueConstraint(
                        name = "uk_billing_receipt_provider_transaction",
                        columnNames = "provider_transaction_id"
                )
        },
        indexes = {
                @Index(name = "idx_billing_receipt_user", columnList = "user_id,issued_at"),
                @Index(name = "idx_billing_receipt_transaction", columnList = "provider_transaction_id")
        }
)
@Getter
@Setter(AccessLevel.PRIVATE)
@NoArgsConstructor
@AllArgsConstructor
@SuperBuilder
@Where(clause = "is_active = true")
public class BillingReceipt extends AbstractAuditingEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    @Column(name = "id", nullable = false, updatable = false)
    private UUID id;

    @Column(name = "receipt_number", nullable = false, updatable = false, length = 40)
    private String receiptNumber;

    @Column(name = "invoice_id", nullable = false, updatable = false)
    private UUID invoiceId;

    @Column(name = "user_id", nullable = false, updatable = false)
    private UUID userId;

    @Column(name = "subscription_id", nullable = false, updatable = false)
    private UUID subscriptionId;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, length = 16)
    @Builder.Default
    private BillingReceiptStatus status = BillingReceiptStatus.ISSUED;

    @Column(name = "amount", nullable = false, updatable = false, precision = 19, scale = 2)
    private BigDecimal amount;

    @Column(name = "currency", nullable = false, updatable = false, length = 3)
    private String currency;

    @Column(name = "payment_provider", nullable = false, updatable = false, length = 32)
    private String paymentProvider;

    @Column(name = "provider_transaction_id", nullable = false, updatable = false, length = 128)
    private String providerTransactionId;

    @Column(name = "issued_at", nullable = false, updatable = false)
    private Instant issuedAt;

    @Column(name = "voided_at")
    private Instant voidedAt;

    @Column(name = "void_reason", length = 500)
    private String voidReason;

    public void voidReceipt(Instant now, String reason) {
        if (status == BillingReceiptStatus.VOID) {
            return;
        }
        if (reason == null || reason.isBlank()) {
            throw new IllegalArgumentException("reason must not be blank");
        }
        voidedAt = Objects.requireNonNull(now, "now must not be null");
        voidReason = reason.trim();
        status = BillingReceiptStatus.VOID;
    }
}
