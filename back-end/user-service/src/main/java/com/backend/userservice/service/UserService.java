package com.backend.userservice.service;

import com.backend.userservice.client.SubscriptionClient;
import com.backend.userservice.constant.RoleEnum;
import com.backend.userservice.constant.Status;
import com.backend.userservice.dto.request.AdminCreateUserRequest;
import com.backend.userservice.dto.request.AdminUpdateUserRequest;
import com.backend.userservice.dto.request.CreateUserRequest;
import com.backend.userservice.dto.request.EmailRequest;
import com.backend.userservice.dto.request.UpdateUserRequest;
import com.backend.userservice.dto.request.UserSearchRequest;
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

import java.time.Instant;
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
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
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
    private final SubscriptionClient subscriptionClient;

    /** Redis key the API Gateway reads: tokens issued at or before the stored second no longer work. */
    public static final String SESSION_REVOKED_PREFIX = "USER_REVOKED_";

    // A revoked mark only has to outlive the longest token, so it expires with the refresh token.
    @Value("${jwt.refreshable-duration:36000}")
    private long sessionMarkTtlSeconds;

    /**
     * Ends every session of a user at once: tokens already issued (access and refresh) are rejected
     * from now on. Used when the account is deleted or deactivated, since a token alone stays valid
     * until it expires.
     */
    public void revokeSessions(UUID userId) {
        redisTemplate.opsForValue().set(
                SESSION_REVOKED_PREFIX + userId,
                String.valueOf(Instant.now().getEpochSecond()),
                sessionMarkTtlSeconds,
                TimeUnit.SECONDS);
    }

    private boolean isAdmin() {
        var authentication = SecurityContextHolder.getContext().getAuthentication();
        return authentication != null && authentication.getAuthorities().stream()
                .anyMatch(authority -> "ROLE_ADMIN".equals(authority.getAuthority()));
    }

    /** Thông tin của người đang đăng nhập (id lấy từ JWT đã được API Gateway kiểm). */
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
                .passwordSet(true)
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
            user.setPasswordSet(true);
        }
        boolean deactivated = request.getStatus() != null
                && request.getStatus() == Status.USER_STATUS.DEACTIVATED;
        if (request.getStatus() != null) {
            user.setStatus(request.getStatus());
        }
        if (request.getEmailVerified() != null) {
            user.setEmailVerified(request.getEmailVerified());
        }
        if (request.getRoles() != null) {
            user.setRoles(resolveRoles(request.getRoles()));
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

        UserResponse response;
        try {
            response = toUserResponse(userRepository.save(user));
        } catch (DataIntegrityViolationException exception) {
            throw new AppException(ErrorCode.USER_EXISTED);
        }
        if (deactivated) {
            // A locked account must stop working now, not when its tokens expire.
            revokeSessions(userId);
        }
        return response;
    }

    /**
     * Cập nhật hồ sơ: chỉ đổi những trường có gửi lên. Đổi mật khẩu cho chính mình thì phải nhập đúng mật khẩu
     * hiện tại (trừ tài khoản Google chưa từng đặt mật khẩu). Chỉ quản trị viên được đổi vai trò.
     */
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
            boolean ownAccount = user.getId().toString().equals(
                    SecurityContextHolder.getContext().getAuthentication().getName());
            if (ownAccount && hasPassword(user) && (request.getCurrentPassword() == null
                    || !passwordEncoder.matches(request.getCurrentPassword(), user.getPassword()))) {
                throw new AppException(ErrorCode.CURRENT_PASSWORD_INCORRECT);
            }
            user.setPassword(passwordEncoder.encode(request.getPassword()));
            user.setPasswordSet(true);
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
        // Chỉ quản trị viên được đổi vai trò; nếu không, người dùng có thể tự cấp ADMIN
        // bằng cách gửi yêu cầu cập nhật cho chính id của mình (endpoint này mở cho cả chủ tài khoản).
        if (request.getRoles() != null && !request.getRoles().isEmpty()) {
            if (!isAdmin()) {
                throw new AppException(ErrorCode.UNAUTHORIZED);
            }
            user.setRoles(resolveRoles(request.getRoles()));
        }

        UserEntity savedUser = userRepository.save(user);
        if (savedUser.getProfile() != null) {
            userProfileRepository.save(savedUser.getProfile());
        }
        return toUserResponse(savedUser);
    }

    /**
     * Ends the user's subscriptions in subscription-service first, then soft-deletes the account. If that call
     * fails nothing is deleted, so the admin can retry. Runs outside a transaction so no DB connection is held
     * while waiting on the network; each repository call has its own.
     */
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    public void deleteUser(UUID userId) {
        log.info("[user-service] xóa user: {}", userId);
        UserEntity userEntity = userRepository.findById(userId)
                .orElseThrow(() -> new AppException(ErrorCode.USER_NOT_EXISTED));
        subscriptionClient.deactivateUser(userId);
        userRepository.delete(userEntity);
        revokeSessions(userId);
        log.info("[user-service] xóa user thành công: {}", userId);
    }

    public UserPagination getAllUsers(UserSearchRequest request) {
        int safePage = Math.max(request.getPage(), 0);
        int safeSize = Math.min(Math.max(request.getSize(), 1), 100);
        Pageable pageable = PageRequest.of(safePage, safeSize, Sort.by(Sort.Direction.DESC, "createdAt"));

        String normalizedSearch = trimToNull(request.getSearch());
        normalizedSearch = normalizedSearch == null
                ? null
                : "%" + normalizedSearch.toLowerCase(Locale.ROOT) + "%";
        String role = request.getRole();
        String normalizedRole = role == null ? null : trimToNull(role.toUpperCase(Locale.ROOT));
        Page<UserResponse> result = userRepository
                .searchUsers(normalizedSearch, request.getStatus(), normalizedRole, pageable)
                .map(this::toUserResponse);

        return UserPagination.builder()
                .content(result.getContent())
                .page(result.getNumber())
                .size(result.getSize())
                .totalElements(result.getTotalElements())
                .totalPages(result.getTotalPages())
                .build();
    }

    public UserResponse getUser(String id) {
        log.info("[user-service] lấy thông tin user theo id: {}", id);
        UserEntity userEntity = userRepository.findById(UUID.fromString(id))
                .orElseThrow(() -> new AppException(ErrorCode.USER_NOT_EXISTED));
        return toUserResponse(userEntity);
    }

    UserResponse toUserResponse(UserEntity userEntity) {
        return UserResponse.builder()
                .id(userEntity.getId())
                .username(userEntity.getUsername())
                .email(userEntity.getEmail())
                .status(userEntity.getStatus())
                .emailVerified(userEntity.isEmailVerified())
                .hasPassword(hasPassword(userEntity))
                .lastLoginAt(userEntity.getLastLoginAt())
                .profile(toUserProfileResponse(userEntity.getProfile()))
                .roles(mapRoles(userEntity.getRoles()))
                .createdAt(userEntity.getCreatedAt())
                .build();
    }

    private static boolean hasPassword(UserEntity user) {
        return user.getPasswordSet() != null ? user.getPasswordSet() : user.getGoogleId() == null;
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

    // --- Số liệu cho màn thống kê (statistic-service gọi qua Feign) ---

    public long countTotalUsers() {
        return userRepository.count();
    }

    public long countUsersBefore(Instant date) {
        return userRepository.countUsersBefore(date);
    }

    public long countUsersBetween(Instant startDate, Instant endDate) {
        return userRepository.countUsersBetween(startDate, endDate);
    }

    /** Email theo id, để màn thống kê hiện email của top người dùng. */
    public Map<String, String> getUserEmailsMap(List<UUID> userIds) {
        Map<String, String> map = new HashMap<>();
        userRepository.findAllById(userIds).forEach(user -> map.put(user.getId().toString(), user.getEmail()));
        return map;
    }

    public long countUnverifiedEmails() {
        return userRepository.countByEmailVerifiedFalse();
    }

    /**
     * Mỗi tài khoản mang đúng một vai trò: ADMIN nếu yêu cầu có ADMIN, còn lại là USER.
     * Tên vai trò khác USER và ADMIN bị từ chối.
     */
    private Set<RoleEntity> resolveRoles(List<String> requestedRoles) {
        List<String> requested = requestedRoles == null ? List.of() : requestedRoles;
        boolean unknownRole = requested.stream()
                .anyMatch(name -> !RoleEnum.USER.name().equals(name) && !RoleEnum.ADMIN.name().equals(name));
        if (unknownRole) {
            throw new AppException(ErrorCode.ROLE_NOT_FOUND);
        }
        String roleName = requested.contains(RoleEnum.ADMIN.name()) ? RoleEnum.ADMIN.name() : RoleEnum.USER.name();
        List<RoleEntity> roles = roleRepository.findAllById(List.of(roleName));
        if (roles.isEmpty()) {
            throw new AppException(ErrorCode.ROLE_NOT_FOUND);
        }
        return new HashSet<>(roles);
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
