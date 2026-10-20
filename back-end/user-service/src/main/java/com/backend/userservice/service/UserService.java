package com.backend.userservice.service;

import com.backend.userservice.constant.RoleEnum;
import com.backend.userservice.constant.Status;
import com.backend.userservice.dto.request.AdminCreateUserRequest;
import com.backend.userservice.dto.request.AdminUpdateUserRequest;
import com.backend.userservice.dto.request.CreateUserRequest;
import com.backend.userservice.dto.request.EmailRequest;
import com.backend.userservice.dto.request.UpdateUserRequest;
import com.backend.userservice.dto.request.VerifyCodeRequest;
import com.backend.userservice.dto.response.RoleResponse;
import com.backend.userservice.dto.response.UserPagination;
import com.backend.userservice.dto.response.UserProfileResponse;
import com.backend.userservice.dto.response.UserResponse;
import com.backend.userservice.entity.RoleEntity;
import com.backend.userservice.entity.UserEntity;
import com.backend.userservice.entity.UserProfileEntity;
import com.backend.userservice.exception.AppException;
import com.backend.userservice.exception.ErrorCode;
import com.backend.userservice.repository.RoleRepository;
import com.backend.userservice.repository.UserProfileRepository;
import com.backend.userservice.repository.UserRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.persistence.criteria.JoinType;
import jakarta.persistence.criteria.Predicate;

import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.stream.Collectors;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@Slf4j
@RequiredArgsConstructor
@Transactional
public class UserService {
    private final UserRepository userRepository;
    private final UserProfileRepository userProfileRepository;
    private final PasswordEncoder passwordEncoder;
    private final RoleRepository roleRepository;
    private final StringRedisTemplate redisTemplate;

    private boolean isAdmin() {
        var authentication = SecurityContextHolder.getContext().getAuthentication();
        return authentication != null && authentication.getAuthorities().stream()
                .anyMatch(authority -> "ROLE_ADMIN".equals(authority.getAuthority()));
    }

    public UserResponse getMyInfo() {
        String uuid = SecurityContextHolder.getContext().getAuthentication().getName();
        log.info("[user-service] lấy thông tin cá nhân của user: {}", uuid);
        UserEntity user = userRepository.findById(UUID.fromString(uuid))
                .orElseThrow(() -> new AppException(ErrorCode.USER_NOT_EXISTED));
        return toUserResponse(user);
    }

    public UserResponse createUserByAdmin(AdminCreateUserRequest request) {
        String email = normalizeEmail(request.getEmail());
        if (userRepository.existsByEmail(email)) {
            throw new AppException(ErrorCode.USER_EXISTED);
        }

        UserEntity user = UserEntity.builder()
                .email(email)
                .username(generateUsernameFromEmail(email))
                .password(passwordEncoder.encode(request.getPassword()))
                .status(request.getStatus() != null ? request.getStatus() : Status.USER_STATUS.ACTIVE)
                .emailVerified(request.getEmailVerified() == null || request.getEmailVerified())
                .roles(resolveRoles(request.getRoles()))
                .build();

        user.setProfile(UserProfileEntity.builder()
                .fullName(request.getFullName().trim())
                .dateOfBirth(request.getDateOfBirth())
                .phoneNumber(trimToNull(request.getPhoneNumber()))
                .avatarUrl(trimToNull(request.getAvatarUrl()))
                .build());

        try {
            return toUserResponse(userRepository.save(user));
        } catch (DataIntegrityViolationException exception) {
            throw new AppException(ErrorCode.USER_EXISTED);
        }
    }

    public UserResponse updateUserByAdmin(UUID userId, AdminUpdateUserRequest request) {
        UserEntity user = userRepository.findById(userId)
                .orElseThrow(() -> new AppException(ErrorCode.USER_NOT_EXISTED));

        if (request.getEmail() != null) {
            String email = normalizeEmail(request.getEmail());
            userRepository.findByEmail(email)
                    .filter(existing -> !existing.getId().equals(userId))
                    .ifPresent(existing -> {
                        throw new AppException(ErrorCode.USER_EXISTED);
                    });
            user.setEmail(email);
        }
        if (request.getPassword() != null && !request.getPassword().isBlank()) {
            user.setPassword(passwordEncoder.encode(request.getPassword()));
        }
        if (request.getStatus() != null) {
            user.setStatus(request.getStatus());
        }
        if (request.getEmailVerified() != null) {
            user.setEmailVerified(request.getEmailVerified());
        }
        if (request.getRoles() != null) {
            user.setRoles(resolveAdminRolesWithoutChangingPlan(user.getRoles(), request.getRoles()));
        }

        UserProfileEntity profile = user.getProfile();
        if (profile == null) {
            profile = UserProfileEntity.builder().build();
            user.setProfile(profile);
        }
        if (request.getFullName() != null) {
            profile.setFullName(request.getFullName().trim());
        }
        profile.setDateOfBirth(request.getDateOfBirth());
        if (request.getPhoneNumber() != null) {
            profile.setPhoneNumber(trimToNull(request.getPhoneNumber()));
        }
        if (request.getAvatarUrl() != null) {
            profile.setAvatarUrl(trimToNull(request.getAvatarUrl()));
        }

        try {
            return toUserResponse(userRepository.save(user));
        } catch (DataIntegrityViolationException exception) {
            throw new AppException(ErrorCode.USER_EXISTED);
        }
    }

    public UserResponse updateUser(UUID userId, UpdateUserRequest request) {
        log.info("[user-service] cập nhật thông tin user: {}", userId);
        UserEntity user = userRepository.findById(userId)
                .orElseThrow(() -> new AppException(ErrorCode.USER_NOT_EXISTED));

        UserProfileEntity profile = user.getProfile();
        if (profile == null) {
            profile = UserProfileEntity.builder().build();
            user.setProfile(profile);
        }

        if (request.getDateOfBirth() != null) {
            profile.setDateOfBirth(request.getDateOfBirth());
        }
        if (request.getPassword() != null && !request.getPassword().isEmpty()) {
            user.setPassword(passwordEncoder.encode(request.getPassword()));
        }
        if (request.getFullName() != null) {
            profile.setFullName(request.getFullName());
        }
        if (request.getAvatarUrl() != null) {
            profile.setAvatarUrl(request.getAvatarUrl());
        }
        if (request.getPhoneNumber() != null) {
            profile.setPhoneNumber(request.getPhoneNumber());
        }
        // Only an admin may change a user's roles; otherwise a user could grant themselves
        // ADMIN/ULTRA by posting to their own id (the update endpoint is open to the owner too).
        if (request.getRoles() != null && !request.getRoles().isEmpty()) {
            if (!isAdmin()) {
                throw new AppException(ErrorCode.UNAUTHORIZED);
            }
            List<RoleEntity> roles = roleRepository.findAllById(request.getRoles());
            user.setRoles(new HashSet<>(roles));
        }

        UserEntity savedUser = userRepository.save(user);
        if (savedUser.getProfile() != null) {
            userProfileRepository.save(savedUser.getProfile());
        }
        return toUserResponse(savedUser);
    }

    public void deleteUser(UUID userId) {
        log.info("[user-service] xóa user: {}", userId);
        UserEntity userEntity = userRepository.findById(userId)
                .orElseThrow(() -> new AppException(ErrorCode.USER_NOT_EXISTED));
        userRepository.delete(userEntity);
        log.info("[user-service] xóa user thành công: {}", userId);
    }

    public UserPagination getAllUsers(
            int page,
            int size,
            String search,
            Integer status,
            String role,
            String sortBy,
            String sortDirection
    ) {
        int safePage = Math.max(page, 0);
        int safeSize = Math.min(Math.max(size, 1), 100);
        Sort.Direction direction = "desc".equalsIgnoreCase(sortDirection)
                ? Sort.Direction.DESC
                : Sort.Direction.ASC;
        String sortProperty = resolveUserSortProperty(sortBy);
        Pageable pageable = PageRequest.of(safePage, safeSize, Sort.by(direction, sortProperty));

        String normalizedSearch = trimToNull(search);
        String normalizedRole = role == null ? null : trimToNull(role.toUpperCase(Locale.ROOT));
        Specification<UserEntity> specification = buildUserSearchSpecification(
                normalizedSearch,
                status,
                normalizedRole
        );

        log.info(
                "[user-service] lấy danh sách user, trang: {}, kích thước: {}, tìm kiếm: {}, trạng thái: {}, vai trò: {}",
                safePage,
                safeSize,
                normalizedSearch,
                status,
                normalizedRole
        );
        Page<UserResponse> result = userRepository.findAll(specification, pageable).map(this::toUserResponse);

        return UserPagination.builder()
                .content(result.getContent())
                .page(result.getNumber())
                .size(result.getSize())
                .totalElements(result.getTotalElements())
                .totalPages(result.getTotalPages())
                .build();
    }

    private Specification<UserEntity> buildUserSearchSpecification(
            String search,
            Integer status,
            String role
    ) {
        return (root, query, criteriaBuilder) -> {
            List<Predicate> predicates = new ArrayList<>();

            if (search != null) {
                String pattern = "%" + search.toLowerCase(Locale.ROOT) + "%";
                var profile = root.join("profile", JoinType.LEFT);
                predicates.add(criteriaBuilder.or(
                        criteriaBuilder.like(criteriaBuilder.lower(root.get("email")), pattern),
                        criteriaBuilder.like(criteriaBuilder.lower(root.get("username")), pattern),
                        criteriaBuilder.like(criteriaBuilder.lower(profile.get("fullName")), pattern)
                ));
            }
            if (status != null) {
                predicates.add(criteriaBuilder.equal(root.get("status"), status));
            }
            if (role != null) {
                if ("USER".equals(role)) {
                    var adminSubquery = query.subquery(UUID.class);
                    var adminUser = adminSubquery.from(UserEntity.class);
                    var adminRole = adminUser.join("roles");
                    adminSubquery.select(adminUser.get("id"))
                            .where(
                                    criteriaBuilder.equal(adminUser.get("id"), root.get("id")),
                                    criteriaBuilder.equal(adminRole.get("name"), RoleEnum.ADMIN.name())
                            );
                    predicates.add(criteriaBuilder.not(criteriaBuilder.exists(adminSubquery)));
                } else {
                    var roles = root.join("roles");
                    predicates.add(criteriaBuilder.equal(roles.get("name"), role));
                    query.distinct(true);
                }
            }

            return criteriaBuilder.and(predicates.toArray(Predicate[]::new));
        };
    }

    private String resolveUserSortProperty(String sortBy) {
        if (sortBy == null) {
            return "username";
        }
        return switch (sortBy) {
            case "email", "status", "lastLoginAt", "createdAt", "username" -> sortBy;
            case "fullName" -> "profile.fullName";
            default -> "username";
        };
    }

    public UserResponse getUser(String id) {
        log.info("[user-service] lấy thông tin user theo id: {}", id);
        UserEntity userEntity = userRepository.findById(UUID.fromString(id))
                .orElseThrow(() -> new AppException(ErrorCode.USER_NOT_EXISTED));
        return toUserResponse(userEntity);
    }

    private UserResponse toUserResponse(UserEntity userEntity) {
        return UserResponse.builder()
                .id(userEntity.getId())
                .username(userEntity.getUsername())
                .email(userEntity.getEmail())
                .status(userEntity.getStatus())
                .emailVerified(userEntity.isEmailVerified())
                .lastLoginAt(userEntity.getLastLoginAt())
                .profile(toUserProfileResponse(userEntity.getProfile()))
                .roles(mapRoles(userEntity.getRoles()))
                .createdAt(userEntity.getCreatedAt())
                .build();
    }

    private UserProfileResponse toUserProfileResponse(UserProfileEntity profileEntity) {
        if (profileEntity == null) {
            return null;
        }
        return UserProfileResponse.builder()
                .userId(profileEntity.getUserId())
                .fullName(profileEntity.getFullName())
                .avatarUrl(profileEntity.getAvatarUrl())
                .dateOfBirth(profileEntity.getDateOfBirth())
                .phoneNumber(profileEntity.getPhoneNumber())
                .build();
    }

    private Set<RoleResponse> mapRoles(Set<RoleEntity> roles) {
        return roles.stream()
                .map(role -> RoleResponse.builder()
                        .name(role.getName())
                        .description(role.getDescription())
                        .build())
                .collect(Collectors.toSet());
    }

    public long countTotalUsers() {
        return userRepository.count();
    }

    public long countUsersBefore(Instant date) {
        return userRepository.countUsersBefore(date);
    }

    public long countUsersBetween(Instant startDate, Instant endDate) {
        return userRepository.countUsersBetween(startDate, endDate);
    }

    public Map<String, String> getUserEmailsMap(List<UUID> userIds) {
        Map<String, String> map = new HashMap<>();
        userRepository.findAllById(userIds).forEach(user -> map.put(user.getId().toString(), user.getEmail()));
        return map;
    }

    public long countUnverifiedEmails() {
        return userRepository.countByEmailVerifiedFalse();
    }

    private Set<RoleEntity> resolveRoles(List<String> requestedRoles) {
        List<String> roleNames = requestedRoles == null || requestedRoles.isEmpty()
                ? List.of(RoleEnum.USER_FREE.name())
                : requestedRoles.stream().distinct().toList();
        List<RoleEntity> roles = roleRepository.findAllById(roleNames);
        if (roles.size() != roleNames.size()) {
            throw new AppException(ErrorCode.ROLE_NOT_FOUND);
        }
        return new HashSet<>(roles);
    }

    private Set<RoleEntity> resolveAdminRolesWithoutChangingPlan(
            Set<RoleEntity> currentRoles,
            List<String> requestedRoles
    ) {
        List<String> preservedRoles = currentRoles.stream()
                .map(RoleEntity::getName)
                .filter(roleName -> !RoleEnum.ADMIN.name().equals(roleName))
                .toList();

        List<String> roleNames = new ArrayList<>(preservedRoles.isEmpty()
                ? List.of(RoleEnum.USER_FREE.name())
                : preservedRoles);
        if (requestedRoles.stream().anyMatch(RoleEnum.ADMIN.name()::equals)) {
            roleNames.add(RoleEnum.ADMIN.name());
        }
        return resolveRoles(roleNames);
    }

    private String normalizeEmail(String email) {
        if (email == null || email.isBlank()) {
            throw new AppException(ErrorCode.EMAIL_IS_REQUIRED);
        }
        return email.trim().toLowerCase();
    }

    private String generateUsernameFromEmail(String email) {
        String base = email.substring(0, email.indexOf('@')).replaceAll("[^a-zA-Z0-9_]", "_");
        if (base.isBlank()) {
            base = "user";
        }
        String candidate = base;
        int suffix = 1;
        while (userRepository.findByUsername(candidate).isPresent()) {
            candidate = base + "_" + suffix++;
        }
        return candidate;
    }

    private String trimToNull(String value) {
        if (value == null) {
            return null;
        }
        String trimmed = value.trim();
        return trimmed.isEmpty() ? null : trimmed;
    }
}
