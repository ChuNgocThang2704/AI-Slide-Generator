package com.backend.subscriptionservice.repository;

import com.backend.subscriptionservice.entity.UserSubscription;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.Lock;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.*;

@Repository
public interface UserSubscriptionRepository extends JpaRepository<UserSubscription, UUID> {

    /**
     * Lấy subscription đang ACTIVE của user
     */
    Optional<UserSubscription> findByUserIdAndStatus(UUID userId, Integer status);

    /**
     * Kiểm tra user có subscription ACTIVE không
     */
    boolean existsByUserIdAndStatus(UUID userId, Integer status);

    /**
     * Lấy subscription mới nhất của user (bất kể trạng thái)
     */
    Optional<UserSubscription> findTopByUserIdOrderByCreatedAtDesc(UUID userId);

    /**
     * Lấy subscription theo mã đơn hàng orderCode
     */
    Optional<UserSubscription> findByOrderCode(Long orderCode);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("SELECT s FROM UserSubscription s WHERE s.orderCode = :orderCode")
    Optional<UserSubscription> findByOrderCodeForUpdate(@Param("orderCode") Long orderCode);

    boolean existsByOrderCode(Long orderCode);

    List<UserSubscription> findAllByUserIdAndStatus(UUID userId, Integer status);

    @Query("SELECT s FROM UserSubscription s WHERE s.status = 0 AND s.createdAt < :cutoff")
    List<UserSubscription> findStalePendingPayments(@Param("cutoff") Instant cutoff);

    @Query("SELECT s FROM UserSubscription s WHERE s.status IN (1, 3) AND s.expireDate IS NOT NULL AND s.expireDate <= :now")
    List<UserSubscription> findExpiredActiveSubscriptions(@Param("now") LocalDateTime now);

    /**
     * Lấy subscription đang hoạt động (ACTIVE hoặc CANCELED nhưng chưa hết hạn)
     */
    @Query("SELECT s FROM UserSubscription s WHERE s.userId = :userId AND " +
           "((s.status = 1 OR s.status = 3) AND (s.expireDate IS NULL OR s.expireDate > :now)) " +
           "ORDER BY s.createdAt DESC")
    List<UserSubscription> findAllActiveOrCanceledNotExpired(@Param("userId") UUID userId, @Param("now") LocalDateTime now);

    /**
     * Một user chỉ nên có một subscription đang hoạt động; nếu dữ liệu cũ bị trùng thì lấy bản mới nhất
     * thay vì ném lỗi "không duy nhất" làm hỏng mọi thao tác của user đó.
     */
    default Optional<UserSubscription> findActiveOrCanceledNotExpired(UUID userId, LocalDateTime now) {
        return findAllActiveOrCanceledNotExpired(userId, now).stream().findFirst();
    }

    /**
     * Khoá theo user đến hết transaction để hai request đầu tiên của user mới không cùng tạo gói FREE.
     */
    @Query(value = "SELECT 1 FROM (SELECT pg_advisory_xact_lock(hashtext(:key))) AS locked", nativeQuery = true)
    Integer lockUser(@Param("key") String key);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("SELECT s FROM UserSubscription s WHERE s.userId = :userId AND " +
           "((s.status = 1 OR s.status = 3) AND (s.expireDate IS NULL OR s.expireDate > :now)) " +
           "ORDER BY s.createdAt DESC")
    List<UserSubscription> findAllActiveOrCanceledNotExpiredForUpdate(
            @Param("userId") UUID userId, @Param("now") LocalDateTime now);

    /** Như findActiveOrCanceledNotExpired nhưng khoá các dòng đó đến hết transaction. */
    default Optional<UserSubscription> findActiveOrCanceledNotExpiredForUpdate(UUID userId, LocalDateTime now) {
        return findAllActiveOrCanceledNotExpiredForUpdate(userId, now).stream().findFirst();
    }

    List<UserSubscription> findAllByStatus(Integer status);

    @Query("SELECT COUNT(s) FROM UserSubscription s WHERE s.status = 1")
    long countActiveSubscriptions();

    @Query("SELECT SUM(s.paymentAmount) FROM UserSubscription s WHERE s.paymentStatus = 'SUCCESS' AND s.paymentCurrency = 'VND'")
    BigDecimal sumTotalRevenueVnd();

    @Query("SELECT SUM(s.paymentAmount) FROM UserSubscription s WHERE s.paymentStatus = 'SUCCESS' AND s.paymentCurrency = 'USD'")
    BigDecimal sumTotalRevenueUsd();

    @Query("SELECT COUNT(s) FROM UserSubscription s WHERE s.status = 1 AND s.createdAt < :date")
    long countActiveSubscriptionsBefore(@Param("date") Instant date);

    @Query("SELECT COUNT(s) FROM UserSubscription s WHERE s.status = 1 AND s.createdAt >= :startDate AND s.createdAt < :endDate")
    long countActiveSubscriptionsBetween(@Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    @Query("SELECT SUM(s.paymentAmount) FROM UserSubscription s WHERE s.paymentStatus = 'SUCCESS' AND s.paymentCurrency = 'VND' AND s.paidAt >= :startDate AND s.paidAt < :endDate")
    BigDecimal sumRevenueVndBetween(@Param("startDate") LocalDateTime startDate, @Param("endDate") LocalDateTime endDate);

    @Query("SELECT SUM(s.paymentAmount) FROM UserSubscription s WHERE s.paymentStatus = 'SUCCESS' AND s.paymentCurrency = 'USD' AND s.paidAt >= :startDate AND s.paidAt < :endDate")
    BigDecimal sumRevenueUsdBetween(@Param("startDate") LocalDateTime startDate, @Param("endDate") LocalDateTime endDate);


    @Query("SELECT s.userId, p.code FROM UserSubscription s JOIN SubscriptionPackage p ON s.packageId = p.id " +
           "WHERE s.userId IN :userIds AND (s.status = 1 OR (s.status = 3 AND (s.expireDate IS NULL OR s.expireDate > :now)))")
    List<Object[]> findActivePackageCodesByUserIds(
            @Param("userIds") List<UUID> userIds,
            @Param("now") LocalDateTime now);

    @Query("SELECT p.name, COUNT(s) FROM UserSubscription s JOIN SubscriptionPackage p ON s.packageId = p.id WHERE s.status = 1 AND s.createdAt >= :startDate AND s.createdAt < :endDate GROUP BY p.name")
    List<Object[]> getPackageDistributionInRange(@Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    @Query("SELECT s.paymentStatus, COUNT(s) FROM UserSubscription s WHERE s.paymentStatus IS NOT NULL AND s.createdAt >= :startDate AND s.createdAt < :endDate GROUP BY s.paymentStatus")
    List<Object[]> getTransactionStatusDistributionInRange(@Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    @Query("SELECT COUNT(s) FROM UserSubscription s WHERE s.orderCode IS NOT NULL AND s.paymentStatus IS NULL AND s.createdAt >= :startDate AND s.createdAt < :endDate")
    long countLegacyUnclassifiedPaymentsInRange(@Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

    @Query("SELECT COUNT(s) FROM UserSubscription s WHERE s.status = 1 AND s.expireDate >= :now AND s.expireDate <= :future")
    long countExpiringSubscriptions(@Param("now") LocalDateTime now, @Param("future") LocalDateTime future);
}
