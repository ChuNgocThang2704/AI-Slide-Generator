package com.backend.userservice.service;

import com.backend.userservice.client.SubscriptionClient;
import com.backend.userservice.dto.request.UpdateUserRequest;
import com.backend.userservice.entity.UserEntity;
import com.backend.userservice.exception.AppException;
import com.backend.userservice.exception.ErrorCode;
import com.backend.userservice.repository.RoleRepository;
import com.backend.userservice.repository.UserProfileRepository;
import com.backend.userservice.repository.UserRepository;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class UserServiceSelfUpdateTest {

    @Mock UserRepository userRepository;
    @Mock UserProfileRepository userProfileRepository;
    @Mock PasswordEncoder passwordEncoder;
    @Mock RoleRepository roleRepository;
    @Mock StringRedisTemplate redisTemplate;
    @Mock SubscriptionClient subscriptionClient;

    UserService service;
    final UUID userId = UUID.randomUUID();
    UserEntity user;

    @BeforeEach
    void setUp() {
        service = new UserService(userRepository, userProfileRepository, passwordEncoder, roleRepository, redisTemplate, subscriptionClient);
        user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("USER"));
        lenient().when(userRepository.findById(userId)).thenReturn(Optional.of(user));
    }

    @AfterEach
    void clearSecurityContext() {
        SecurityContextHolder.clearContext();
    }

    private void loginAs(String name, String... authorities) {
        List<SimpleGrantedAuthority> granted = java.util.Arrays.stream(authorities)
                .map(SimpleGrantedAuthority::new).toList();
        SecurityContextHolder.getContext().setAuthentication(
                new UsernamePasswordAuthenticationToken(name, null, granted));
    }

    @Test
    void failsWhenTheUserDoesNotExist() {
        UUID missing = UUID.randomUUID();
        when(userRepository.findById(missing)).thenReturn(Optional.empty());

        AppException error = assertThrows(AppException.class,
                () -> service.updateUser(missing, UpdateUserRequest.builder().build()));

        assertEquals(ErrorCode.USER_NOT_EXISTED, error.getErrorCode());
    }

    @Test
    void changingOwnPasswordNeedsTheCurrentOne() {
        loginAs(userId.toString(), "ROLE_USER");

        AppException error = assertThrows(AppException.class,
                () -> service.updateUser(userId, UpdateUserRequest.builder().password("newpass").build()));

        assertEquals(ErrorCode.CURRENT_PASSWORD_INCORRECT, error.getErrorCode());
        verify(userRepository, never()).save(any());
    }

    @Test
    void changingOwnPasswordWithAWrongCurrentOneIsRefused() {
        loginAs(userId.toString(), "ROLE_USER");
        when(passwordEncoder.matches("wrong", "encoded")).thenReturn(false);

        AppException error = assertThrows(AppException.class, () -> service.updateUser(userId,
                UpdateUserRequest.builder().password("newpass").currentPassword("wrong").build()));

        assertEquals(ErrorCode.CURRENT_PASSWORD_INCORRECT, error.getErrorCode());
    }

    @Test
    void changingOwnPasswordWithTheRightCurrentOneWorks() {
        loginAs(userId.toString(), "ROLE_USER");
        when(passwordEncoder.matches("old", "encoded")).thenReturn(true);
        when(passwordEncoder.encode("newpass")).thenReturn("NEWHASH");
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUser(userId, UpdateUserRequest.builder().password("newpass").currentPassword("old").build());

        assertEquals("NEWHASH", user.getPassword());
    }

    @Test
    void aGoogleAccountWithoutAPasswordCanSetOneWithoutTheCurrentPassword() {
        user.setPasswordSet(false);
        loginAs(userId.toString(), "ROLE_USER");
        when(passwordEncoder.encode("newpass")).thenReturn("NEWHASH");
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUser(userId, UpdateUserRequest.builder().password("newpass").build());

        assertEquals("NEWHASH", user.getPassword());
        assertTrue(user.getPasswordSet());
    }

    @Test
    void anAdminResettingSomeoneElsesPasswordNeedsNoCurrentPassword() {
        loginAs(UUID.randomUUID().toString(), "ROLE_ADMIN");
        when(passwordEncoder.encode("newpass")).thenReturn("NEWHASH");
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUser(userId, UpdateUserRequest.builder().password("newpass").build());

        assertEquals("NEWHASH", user.getPassword());
    }

    @Test
    void aNormalUserCannotGrantThemselvesRoles() {
        loginAs(userId.toString(), "ROLE_USER");

        AppException error = assertThrows(AppException.class,
                () -> service.updateUser(userId, UpdateUserRequest.builder().roles(List.of("ADMIN")).build()));

        assertEquals(ErrorCode.UNAUTHORIZED, error.getErrorCode());
        verify(userRepository, never()).save(any());
    }

    @Test
    void anAdminCanMakeAnAccountAdmin() {
        loginAs(UUID.randomUUID().toString(), "ROLE_ADMIN");
        when(roleRepository.findAllById(List.of("ADMIN"))).thenReturn(List.of(UserFixtures.role("ADMIN")));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUser(userId, UpdateUserRequest.builder().roles(List.of("USER", "ADMIN")).build());

        assertEquals(1, user.getRoles().size());
        assertEquals("ADMIN", user.getRoles().iterator().next().getName());
    }

    @Test
    void updatesProfileFieldsAndSavesTheProfile() {
        loginAs(userId.toString(), "ROLE_USER");
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.updateUser(userId, UpdateUserRequest.builder()
                .fullName("Tên Mới").phoneNumber("0901234567").avatarUrl("a.png").build());

        assertEquals("Tên Mới", user.getProfile().getFullName());
        assertEquals("0901234567", user.getProfile().getPhoneNumber());
        assertEquals("a.png", user.getProfile().getAvatarUrl());
        verify(userProfileRepository).save(user.getProfile());
    }
}
