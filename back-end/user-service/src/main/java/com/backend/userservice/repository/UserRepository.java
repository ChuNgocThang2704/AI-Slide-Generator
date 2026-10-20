package com.backend.userservice.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import com.backend.userservice.entity.UserEntity;
import org.springframework.stereotype.Repository;

import java.time.Instant;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface UserRepository extends JpaRepository<UserEntity, UUID> {
     Optional<UserEntity> findByEmail(String email);
     boolean existsByEmail(String email);
     Optional<UserEntity> findByUsername(String name);
     Optional<UserEntity> findByGoogleId(String googleId);

     @Query("""
             SELECT DISTINCT u FROM users u
             LEFT JOIN u.profile p
             WHERE (:search IS NULL OR LOWER(u.email) LIKE :search
                    OR LOWER(u.username) LIKE :search OR LOWER(p.fullName) LIKE :search)
               AND (:status IS NULL OR u.status = :status)
               AND (:role IS NULL
                    OR (:role = 'USER' AND NOT EXISTS (
                        SELECT au.id FROM users au JOIN au.roles ar
                        WHERE au.id = u.id AND ar.name = 'ADMIN'))
                    OR (:role <> 'USER' AND EXISTS (
                        SELECT ru.id FROM users ru JOIN ru.roles rr
                        WHERE ru.id = u.id AND rr.name = :role)))
             """)
     Page<UserEntity> searchUsers(@Param("search") String search,
                                  @Param("status") Integer status,
                                  @Param("role") String role,
                                  Pageable pageable);

     @Query("SELECT COUNT(u) FROM users u WHERE u.createdAt < :date")
     long countUsersBefore(@Param("date") Instant date);

     @Query("SELECT COUNT(u) FROM users u WHERE u.createdAt >= :startDate AND u.createdAt < :endDate")
     long countUsersBetween(@Param("startDate") Instant startDate, @Param("endDate") Instant endDate);

     long countByEmailVerifiedFalse();
}
