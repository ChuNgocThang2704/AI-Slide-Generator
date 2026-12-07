package com.backend.userservice.service;

import com.backend.userservice.client.SubscriptionClient;
import com.backend.userservice.dto.request.AdminUpdateUserRequest;
import com.backend.userservice.entity.UserEntity;
import com.backend.userservice.exception.AppException;
import com.backend.userservice.repository.RoleRepository;
import com.backend.userservice.repository.UserProfileRepository;
import com.backend.userservice.repository.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** Xóa hoặc khóa tài khoản phải làm mất hiệu lực các token đã cấp. */
@ExtendWith(MockitoExtension.class)
class UserServiceSessionRevocationTest {

    @Mock UserRepository userRepository;
    @Mock UserProfileRepository userProfileRepository;
    @Mock PasswordEncoder passwordEncoder;
    @Mock RoleRepository roleRepository;
    @Mock StringRedisTemplate redisTemplate;
    @Mock SubscriptionClient subscriptionClient;
    @Mock ValueOperations<String, String> valueOperations;

    UserService service;
    final UUID userId = UUID.randomUUID();
    UserEntity user;

    @BeforeEach
    void setUp() {
        service = new UserService(userRepository, userProfileRepository, passwordEncoder, roleRepository, redisTemplate, subscriptionClient);
        ReflectionTestUtils.setField(service, "sessionMarkTtlSeconds", 36000L);
        lenient().when(redisTemplate.opsForValue()).thenReturn(valueOperations);
        user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("USER"));
    }

    @Test
    void deletingAnAccountEndsItsSessions() {
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));

        service.deleteUser(userId);

        verify(userRepository).delete(user);
        verify(valueOperations).set(eq("USER_REVOKED_" + userId), anyString(), eq(36000L), eq(TimeUnit.SECONDS));
    }

    @Test
    void deletingAnUnknownAccountRevokesNothing() {
        when(userRepository.findById(userId)).thenReturn(Optional.empty());

        assertThrows(AppException.class, () -> service.deleteUser(userId));

        verify(valueOperations, never()).set(anyString(), anyString(), anyLong(), any());
    }

    @Test
    void deactivatingAnAccountEndsItsSessions() {
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUserByAdmin(userId, AdminUpdateUserRequest.builder().status(3).build());

        verify(valueOperations).set(eq("USER_REVOKED_" + userId), anyString(), eq(36000L), eq(TimeUnit.SECONDS));
    }

    @Test
    void otherStatusChangesKeepTheSessions() {
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUserByAdmin(userId, AdminUpdateUserRequest.builder().status(2).build());

        verify(valueOperations, never()).set(anyString(), anyString(), anyLong(), any());
    }

    @Test
    void updatingWithoutAStatusKeepsTheSessions() {
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUserByAdmin(userId, AdminUpdateUserRequest.builder().fullName("Tên Mới").build());

        verify(valueOperations, never()).set(anyString(), anyString(), anyLong(), any());
    }

    @Test
    void aFailedSaveDoesNotRevokeAnything() {
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(userRepository.save(any(UserEntity.class))).thenThrow(new DataIntegrityViolationException("dup"));

        assertThrows(AppException.class,
                () -> service.updateUserByAdmin(userId, AdminUpdateUserRequest.builder().status(3).build()));

        verify(valueOperations, never()).set(anyString(), anyString(), anyLong(), any());
    }
}
