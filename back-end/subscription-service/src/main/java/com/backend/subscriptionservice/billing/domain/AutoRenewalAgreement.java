package com.backend.subscriptionservice.billing.domain;

import com.backend.subscriptionservice.entity.AbstractAuditingEntity;
import jakarta.persistence.*;
import lombok.*;
import lombok.experimental.SuperBuilder;
import org.hibernate.annotations.SQLDelete;
import org.hibernate.annotations.Where;

import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

/**
 * Stores the user's consent and the operational state required to renew one
 * subscription automatically. The payment method reference must be an opaque
 * provider token; card or bank-account details must never be stored here.
 */
@Entity
@Table(
        name = "billing_auto_renewal_agreements",
        uniqueConstraints = {
                @UniqueConstraint(
                        name = "uk_billing_auto_renewal_subscription",
                        columnNames = "subscription_id"
                )
        },
        indexes = {
                @Index(
                        name = "idx_billing_auto_renewal_due",
                        columnList = "status,next_renewal_at"
                ),
                @Index(
                        name = "idx_billing_auto_renewal_user",
                        columnList = "user_id"
                )
        }
)
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@SuperBuilder
@Where(clause = "is_active = true")
@SQLDelete(sql = "UPDATE billing_auto_renewal_agreements SET is_active = false WHERE id = ? AND version = ?")
public class AutoRenewalAgreement extends AbstractAuditingEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    @Column(name = "id", nullable = false, updatable = false)
    private UUID id;

    @Column(name = "user_id", nullable = false, updatable = false)
    private UUID userId;

    @Column(name = "subscription_id", nullable = false, updatable = false)
    private UUID subscriptionId;

    @Column(name = "package_id", nullable = false)
    private UUID packageId;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, length = 32)
    @Builder.Default
    private AutoRenewalStatus status = AutoRenewalStatus.ACTIVE;

    @Column(name = "payment_provider", nullable = false, length = 32)
    private String paymentProvider;

    @Column(name = "payment_method_reference", nullable = false, length = 255)
    private String paymentMethodReference;

    @Column(name = "provider_customer_reference", length = 255)
    private String providerCustomerReference;

    @Column(name = "renewal_interval_months", nullable = false)
    @Builder.Default
    private Integer renewalIntervalMonths = 1;

    @Column(name = "next_renewal_at", nullable = false)
    private Instant nextRenewalAt;

    @Column(name = "last_attempt_at")
    private Instant lastAttemptAt;

    @Column(name = "last_success_at")
    private Instant lastSuccessAt;

    @Column(name = "paused_at")
    private Instant pausedAt;

    @Column(name = "cancelled_at")
    private Instant cancelledAt;

    @Column(name = "retry_count", nullable = false)
    @Builder.Default
    private Integer retryCount = 0;

    @Column(name = "max_retry_count", nullable = false)
    @Builder.Default
    private Integer maxRetryCount = 3;

    @Column(name = "last_failure_reason", length = 500)
    private String lastFailureReason;

    @Version
    @Column(name = "version", nullable = false)
    private Long version;

    public boolean isDue(Instant now) {
        Objects.requireNonNull(now, "now must not be null");
        return (status == AutoRenewalStatus.ACTIVE || status == AutoRenewalStatus.RETRY_SCHEDULED)
                && nextRenewalAt != null
                && !nextRenewalAt.isAfter(now);
    }

    public void enable(Instant renewalAt) {
        nextRenewalAt = Objects.requireNonNull(renewalAt, "renewalAt must not be null");
        status = AutoRenewalStatus.ACTIVE;
        retryCount = 0;
        pausedAt = null;
        cancelledAt = null;
        lastFailureReason = null;
    }

    public void pause(Instant now) {
        pausedAt = Objects.requireNonNull(now, "now must not be null");
        status = AutoRenewalStatus.PAUSED;
    }

    public void cancel(Instant now) {
        cancelledAt = Objects.requireNonNull(now, "now must not be null");
        status = AutoRenewalStatus.CANCELLED;
    }

    public void recordAttempt(Instant now) {
        lastAttemptAt = Objects.requireNonNull(now, "now must not be null");
        status = AutoRenewalStatus.PROCESSING;
    }

    public void recordSuccess(Instant paidAt, Instant followingRenewalAt) {
        lastSuccessAt = Objects.requireNonNull(paidAt, "paidAt must not be null");
        nextRenewalAt = Objects.requireNonNull(followingRenewalAt, "followingRenewalAt must not be null");
        status = AutoRenewalStatus.ACTIVE;
        retryCount = 0;
        lastFailureReason = null;
    }

    public void recordFailure(String reason, Instant retryAt) {
        retryCount = currentRetryCount() + 1;
        lastFailureReason = normalizeFailureReason(reason);

        if (retryCount >= effectiveMaxRetryCount()) {
            status = AutoRenewalStatus.EXHAUSTED;
            return;
        }

        nextRenewalAt = Objects.requireNonNull(retryAt, "retryAt must not be null");
        status = AutoRenewalStatus.RETRY_SCHEDULED;
    }

    public void recordTerminalFailure(String reason) {
        retryCount = currentRetryCount() + 1;
        lastFailureReason = normalizeFailureReason(reason);
        status = AutoRenewalStatus.EXHAUSTED;
    }

    private int currentRetryCount() {
        return retryCount == null ? 0 : retryCount;
    }

    private int effectiveMaxRetryCount() {
        return maxRetryCount == null || maxRetryCount < 1 ? 1 : maxRetryCount;
    }

    private String normalizeFailureReason(String reason) {
        if (reason == null || reason.isBlank()) {
            return "UNKNOWN";
        }
        String trimmed = reason.trim();
        return trimmed.length() <= 500 ? trimmed : trimmed.substring(0, 500);
    }
}
