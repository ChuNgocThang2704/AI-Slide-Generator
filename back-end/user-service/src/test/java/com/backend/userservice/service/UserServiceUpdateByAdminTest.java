package com.backend.userservice.service;

import com.backend.userservice.client.SubscriptionClient;
import com.backend.userservice.dto.request.AdminUpdateUserRequest;
import com.backend.userservice.dto.response.RoleResponse;
import com.backend.userservice.dto.response.UserResponse;
import com.backend.userservice.entity.UserEntity;
import com.backend.userservice.exception.AppException;
import com.backend.userservice.exception.ErrorCode;
import com.backend.userservice.repository.RoleRepository;
import com.backend.userservice.repository.UserProfileRepository;
import com.backend.userservice.repository.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class UserServiceUpdateByAdminTest {

    @Mock UserRepository userRepository;
    @Mock UserProfileRepository userProfileRepository;
    @Mock PasswordEncoder passwordEncoder;
    @Mock RoleRepository roleRepository;
    @Mock StringRedisTemplate redisTemplate;
    @Mock SubscriptionClient subscriptionClient;

    UserService service;
    final UUID userId = UUID.randomUUID();

    @BeforeEach
    void setUp() {
        service = new UserService(userRepository, userProfileRepository, passwordEncoder, roleRepository, redisTemplate, subscriptionClient);
    }

    private Set<String> roleNames(UserResponse response) {
        return response.getRoles().stream().map(RoleResponse::getName).collect(Collectors.toSet());
    }

    @Test
    void failsWhenTheUserDoesNotExist() {
        when(userRepository.findById(userId)).thenReturn(Optional.empty());

        AppException error = assertThrows(AppException.class,
                () -> service.updateUserByAdmin(userId, AdminUpdateUserRequest.builder().build()));

        assertEquals(ErrorCode.USER_NOT_EXISTED, error.getErrorCode());
    }

    @Test
    void refusesAnEmailBelongingToAnotherAccount() {
        UserEntity user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("USER"));
        UserEntity other = UserFixtures.user(UUID.randomUUID(), "taken@x.com", UserFixtures.role("USER"));
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(userRepository.findByEmail("taken@x.com")).thenReturn(Optional.of(other));

        AppException error = assertThrows(AppException.class,
                () -> service.updateUserByAdmin(userId, AdminUpdateUserRequest.builder().email(" Taken@x.com ").build()));

        assertEquals(ErrorCode.USER_EXISTED, error.getErrorCode());
        verify(userRepository, never()).save(any());
    }

    @Test
    void allowsKeepingTheSameEmailAndHashesANewPassword() {
        UserEntity user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("USER"));
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(userRepository.findByEmail("me@x.com")).thenReturn(Optional.of(user));
        when(passwordEncoder.encode("newpass")).thenReturn("NEWHASH");
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUserByAdmin(userId, AdminUpdateUserRequest.builder().email("me@x.com").password("newpass").build());

        assertEquals("NEWHASH", user.getPassword());
        assertTrue(user.getPasswordSet());
    }

    @Test
    void leavesThePasswordAloneWhenItIsBlank() {
        UserEntity user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("USER"));
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUserByAdmin(userId, AdminUpdateUserRequest.builder().password("   ").build());

        assertEquals("encoded", user.getPassword());
        verify(passwordEncoder, never()).encode(any());
    }

    @Test
    void grantingAdminReplacesUserWithAdmin() {
        UserEntity user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("USER"));
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(roleRepository.findAllById(List.of("ADMIN"))).thenReturn(List.of(UserFixtures.role("ADMIN")));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        UserResponse response = service.updateUserByAdmin(userId,
                AdminUpdateUserRequest.builder().roles(List.of("USER", "ADMIN")).build());

        assertEquals(Set.of("ADMIN"), roleNames(response));
    }

    @Test
    void takingAdminAwayLeavesUser() {
        UserEntity user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("ADMIN"));
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(roleRepository.findAllById(List.of("USER"))).thenReturn(List.of(UserFixtures.role("USER")));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        UserResponse response = service.updateUserByAdmin(userId,
                AdminUpdateUserRequest.builder().roles(List.of("USER")).build());

        assertEquals(Set.of("USER"), roleNames(response));
    }

    @Test
    void anEmptyRoleListMeansUser() {
        UserEntity user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("ADMIN"));
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(roleRepository.findAllById(List.of("USER"))).thenReturn(List.of(UserFixtures.role("USER")));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        UserResponse response = service.updateUserByAdmin(userId,
                AdminUpdateUserRequest.builder().roles(List.of()).build());

        assertEquals(Set.of("USER"), roleNames(response));
    }

    @Test
    void refusesALegacyPlanRole() {
        UserEntity user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("USER"));
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));

        AppException error = assertThrows(AppException.class, () -> service.updateUserByAdmin(userId,
                AdminUpdateUserRequest.builder().roles(List.of("USER_ULTRA")).build()));

        assertEquals(ErrorCode.ROLE_NOT_FOUND, error.getErrorCode());
        verify(userRepository, never()).save(any());
    }

    @Test
    void trimsProfileFieldsAndClearsBlankOnes() {
        UserEntity user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("USER"));
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUserByAdmin(userId, AdminUpdateUserRequest.builder()
                .fullName("  Tên Mới ")
                .phoneNumber("   ")
                .avatarUrl(" http://a/b.png ")
                .build());

        assertEquals("Tên Mới", user.getProfile().getFullName());
        assertEquals(null, user.getProfile().getPhoneNumber());
        assertEquals("http://a/b.png", user.getProfile().getAvatarUrl());
    }
}
