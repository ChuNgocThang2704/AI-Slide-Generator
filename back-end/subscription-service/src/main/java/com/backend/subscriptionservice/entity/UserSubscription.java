package com.backend.subscriptionservice.entity;

import jakarta.persistence.*;
import lombok.*;
import lombok.experimental.SuperBuilder;
import org.hibernate.annotations.SQLDelete;
import org.hibernate.annotations.Where;

import java.time.LocalDateTime;
import java.math.BigDecimal;
import java.util.UUID;

@Entity
@Table(name = "user_subscriptions", uniqueConstraints = {
        @UniqueConstraint(name = "uk_user_subscriptions_order_code", columnNames = "order_code")
}, indexes = {
        @Index(name = "idx_user_subscriptions_user_id", columnList = "user_id"),
        @Index(name = "idx_user_subscriptions_status", columnList = "status"),
        @Index(name = "idx_user_subscriptions_order_code", columnList = "order_code")
})
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@SuperBuilder
@Where(clause = "is_active = true")
@SQLDelete(sql = "UPDATE user_subscriptions SET is_active = false WHERE id = ?")
public class UserSubscription extends AbstractAuditingEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    @Column(name = "id", updatable = false, nullable = false)
    private UUID id;

    @Version
    @Builder.Default
    private Long version = 0L;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "package_id", nullable = false)
    private UUID packageId;

    /**
     * Read-only JPA view of packageId. packageId remains the writable mapping
     * to preserve the existing subscription service API and repository logic.
     */
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(
            name = "package_id",
            referencedColumnName = "id",
            nullable = false,
            insertable = false,
            updatable = false,
            foreignKey = @ForeignKey(name = "fk_user_subscriptions_package")
    )
    private SubscriptionPackage subscriptionPackage;

    @Column(name = "start_date", nullable = false)
    private LocalDateTime startDate;

    @Column(name = "expire_date")
    private LocalDateTime expireDate;

    @Column(name = "status", nullable = false)
    private Integer status;

    @Column(name = "quota_reset_date")
    private LocalDateTime quotaResetDate;

    @Column(name = "order_code")
    private Long orderCode;

    /** Nhà cung cấp thực sự xử lý giao dịch, ví dụ PAYOS hoặc STRIPE. */
    @Column(name = "payment_provider", length = 20)
    private String paymentProvider;

    /** Số tiền tại thời điểm tạo giao dịch, không phụ thuộc giá gói thay đổi sau này. */
    @Column(name = "payment_amount", precision = 19, scale = 2)
    private BigDecimal paymentAmount;

    @Column(name = "payment_currency", length = 3)
    private String paymentCurrency;

    /** Trạng thái giao dịch tách biệt với trạng thái vòng đời subscription. */
    @Column(name = "payment_status", length = 20)
    private String paymentStatus;

    @Column(name = "paid_at")
    private LocalDateTime paidAt;
}
