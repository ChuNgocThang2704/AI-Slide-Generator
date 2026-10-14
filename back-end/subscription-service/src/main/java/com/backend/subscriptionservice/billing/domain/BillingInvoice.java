package com.backend.subscriptionservice.billing.domain;

import com.backend.subscriptionservice.entity.AbstractAuditingEntity;
import jakarta.persistence.*;
import lombok.*;
import lombok.experimental.SuperBuilder;
import org.hibernate.annotations.SQLDelete;
import org.hibernate.annotations.Where;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

/**
 * Financial snapshot issued for a subscription charge. Prices are copied to
 * the invoice so later package-price changes do not alter historical records.
 */
@Entity
@Table(
        name = "billing_invoices",
        uniqueConstraints = {
                @UniqueConstraint(name = "uk_billing_invoice_number", columnNames = "invoice_number"),
                @UniqueConstraint(name = "uk_billing_invoice_order_code", columnNames = "order_code")
        },
        indexes = {
                @Index(name = "idx_billing_invoice_user", columnList = "user_id,issued_at"),
                @Index(name = "idx_billing_invoice_subscription", columnList = "subscription_id"),
                @Index(name = "idx_billing_invoice_status_due", columnList = "status,due_at")
        }
)
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@SuperBuilder
@Where(clause = "is_active = true")
@SQLDelete(sql = "UPDATE billing_invoices SET is_active = false WHERE id = ? AND version = ?")
public class BillingInvoice extends AbstractAuditingEntity {

    private static final int MONEY_SCALE = 2;

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    @Column(name = "id", nullable = false, updatable = false)
    private UUID id;

    @Column(name = "invoice_number", nullable = false, updatable = false, length = 40)
    private String invoiceNumber;

    @Column(name = "user_id", nullable = false, updatable = false)
    private UUID userId;

    @Column(name = "subscription_id", nullable = false, updatable = false)
    private UUID subscriptionId;

    @Column(name = "package_id", nullable = false, updatable = false)
    private UUID packageId;

    @Column(name = "package_code", nullable = false, updatable = false, length = 50)
    private String packageCode;

    @Column(name = "package_name", nullable = false, updatable = false, length = 100)
    private String packageName;

    @Enumerated(EnumType.STRING)
    @Column(name = "document_type", nullable = false, updatable = false, length = 32)
    private BillingDocumentType documentType;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, length = 24)
    @Builder.Default
    private BillingInvoiceStatus status = BillingInvoiceStatus.DRAFT;

    @Column(name = "subtotal", nullable = false, precision = 19, scale = 2)
    @Builder.Default
    private BigDecimal subtotal = BigDecimal.ZERO.setScale(MONEY_SCALE);

    @Column(name = "discount_amount", nullable = false, precision = 19, scale = 2)
    @Builder.Default
    private BigDecimal discountAmount = BigDecimal.ZERO.setScale(MONEY_SCALE);

    @Column(name = "tax_amount", nullable = false, precision = 19, scale = 2)
    @Builder.Default
    private BigDecimal taxAmount = BigDecimal.ZERO.setScale(MONEY_SCALE);

    @Column(name = "total_amount", nullable = false, precision = 19, scale = 2)
    @Builder.Default
    private BigDecimal totalAmount = BigDecimal.ZERO.setScale(MONEY_SCALE);

    @Column(name = "currency", nullable = false, updatable = false, length = 3)
    private String currency;

    @Column(name = "payment_provider", length = 32)
    private String paymentProvider;

    @Column(name = "order_code")
    private Long orderCode;

    @Column(name = "provider_transaction_id", length = 128)
    private String providerTransactionId;

    @Column(name = "billing_period_start", nullable = false, updatable = false)
    private Instant billingPeriodStart;

    @Column(name = "billing_period_end", nullable = false, updatable = false)
    private Instant billingPeriodEnd;

    @Column(name = "issued_at")
    private Instant issuedAt;

    @Column(name = "due_at")
    private Instant dueAt;

    @Column(name = "paid_at")
    private Instant paidAt;

    @Column(name = "voided_at")
    private Instant voidedAt;

    @Column(name = "failure_reason", length = 500)
    private String failureReason;

    @Version
    @Column(name = "version", nullable = false)
    private Long version;

    public void calculateTotal() {
        BigDecimal safeSubtotal = normalizedMoney(subtotal);
        BigDecimal safeDiscount = normalizedMoney(discountAmount);
        BigDecimal safeTax = normalizedMoney(taxAmount);
        BigDecimal calculated = safeSubtotal.subtract(safeDiscount).add(safeTax);

        if (calculated.signum() < 0) {
            throw new IllegalStateException("Invoice total must not be negative");
        }

        subtotal = safeSubtotal;
        discountAmount = safeDiscount;
        taxAmount = safeTax;
        totalAmount = calculated.setScale(MONEY_SCALE, RoundingMode.HALF_UP);
    }

    public void issue(Instant issuedAt, Instant dueAt) {
        if (status != BillingInvoiceStatus.DRAFT) {
            throw new IllegalStateException("Only a draft invoice can be issued");
        }
        this.issuedAt = Objects.requireNonNull(issuedAt, "issuedAt must not be null");
        this.dueAt = Objects.requireNonNull(dueAt, "dueAt must not be null");
        if (dueAt.isBefore(issuedAt)) {
            throw new IllegalArgumentException("dueAt must not be before issuedAt");
        }
        calculateTotal();
        status = BillingInvoiceStatus.OPEN;
    }

    public void markPaid(String transactionId, Instant paidAt) {
        if (status != BillingInvoiceStatus.OPEN) {
            throw new IllegalStateException("Only an open invoice can be paid");
        }
        providerTransactionId = requireText(transactionId, "transactionId");
        this.paidAt = Objects.requireNonNull(paidAt, "paidAt must not be null");
        failureReason = null;
        status = BillingInvoiceStatus.PAID;
    }

    public void markUncollectible(String reason) {
        if (status == BillingInvoiceStatus.PAID || status == BillingInvoiceStatus.VOID) {
            throw new IllegalStateException("A paid or void invoice cannot become uncollectible");
        }
        failureReason = requireText(reason, "reason");
        status = BillingInvoiceStatus.UNCOLLECTIBLE;
    }

    public void voidInvoice(Instant now, String reason) {
        if (status == BillingInvoiceStatus.PAID) {
            throw new IllegalStateException("A paid invoice cannot be voided");
        }
        voidedAt = Objects.requireNonNull(now, "now must not be null");
        failureReason = requireText(reason, "reason");
        status = BillingInvoiceStatus.VOID;
    }

    private BigDecimal normalizedMoney(BigDecimal value) {
        return value == null ? BigDecimal.ZERO.setScale(MONEY_SCALE) : value.setScale(MONEY_SCALE, RoundingMode.HALF_UP);
    }

    private String requireText(String value, String fieldName) {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException(fieldName + " must not be blank");
        }
        return value.trim();
    }
}
