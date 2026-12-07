package com.backend.userservice.service;

import com.backend.userservice.client.SubscriptionClient;
import com.backend.userservice.dto.request.AdminCreateUserRequest;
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
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Collectors;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class UserServiceCreateByAdminTest {

    @Mock UserRepository userRepository;
    @Mock UserProfileRepository userProfileRepository;
    @Mock PasswordEncoder passwordEncoder;
    @Mock RoleRepository roleRepository;
    @Mock StringRedisTemplate redisTemplate;
    @Mock SubscriptionClient subscriptionClient;

    UserService service;

    @BeforeEach
    void setUp() {
        service = new UserService(userRepository, userProfileRepository, passwordEncoder, roleRepository, redisTemplate, subscriptionClient);
    }

    private AdminCreateUserRequest request(String email) {
        return AdminCreateUserRequest.builder()
                .fullName("  Nguyễn Văn A  ")
                .email(email)
                .password("secret1")
                .build();
    }

    private void stubHappyPath() {
        when(userRepository.existsByEmail("a@x.com")).thenReturn(false);
        when(userRepository.findByUsername("a")).thenReturn(Optional.empty());
        when(passwordEncoder.encode("secret1")).thenReturn("HASH");
        when(roleRepository.findAllById(List.of("USER"))).thenReturn(List.of(UserFixtures.role("USER")));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));
    }

    @Test
    void createsAccountWithNormalisedEmailEncodedPasswordAndUserRole() {
        stubHappyPath();

        UserResponse response = service.createUserByAdmin(request("  A@X.com "));

        ArgumentCaptor<UserEntity> saved = ArgumentCaptor.forClass(UserEntity.class);
        verify(userRepository).save(saved.capture());
        UserEntity user = saved.getValue();
        assertEquals("a@x.com", user.getEmail());
        assertEquals("a", user.getUsername());
        assertEquals("HASH", user.getPassword());
        assertEquals(2, user.getStatus());
        assertTrue(user.isEmailVerified());
        assertEquals("Nguyễn Văn A", user.getProfile().getFullName());
        assertEquals("a@x.com", response.getEmail());
        assertEquals(Set.of("USER"),
                response.getRoles().stream().map(RoleResponse::getName).collect(Collectors.toSet()));
    }

    @Test
    void rejectsAnEmailThatIsAlreadyRegistered() {
        when(userRepository.existsByEmail("a@x.com")).thenReturn(true);

        AppException error = assertThrows(AppException.class, () -> service.createUserByAdmin(request("a@x.com")));

        assertEquals(ErrorCode.USER_EXISTED, error.getErrorCode());
        verify(userRepository, never()).save(any());
    }

    @Test
    void rejectsARoleOtherThanUserOrAdmin() {
        when(userRepository.existsByEmail("a@x.com")).thenReturn(false);
        when(userRepository.findByUsername("a")).thenReturn(Optional.empty());
        when(passwordEncoder.encode("secret1")).thenReturn("HASH");
        AdminCreateUserRequest request = request("a@x.com");
        request.setRoles(List.of("USER_PRO"));

        AppException error = assertThrows(AppException.class, () -> service.createUserByAdmin(request));

        assertEquals(ErrorCode.ROLE_NOT_FOUND, error.getErrorCode());
        verify(userRepository, never()).save(any());
    }

    @Test
    void anAdminGetsOnlyTheAdminRole() {
        when(userRepository.existsByEmail("a@x.com")).thenReturn(false);
        when(userRepository.findByUsername("a")).thenReturn(Optional.empty());
        when(passwordEncoder.encode("secret1")).thenReturn("HASH");
        when(roleRepository.findAllById(List.of("ADMIN"))).thenReturn(List.of(UserFixtures.role("ADMIN")));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));
        AdminCreateUserRequest request = request("a@x.com");
        request.setRoles(List.of("USER", "ADMIN"));

        UserResponse response = service.createUserByAdmin(request);

        assertEquals(Set.of("ADMIN"),
                response.getRoles().stream().map(RoleResponse::getName).collect(Collectors.toSet()));
    }

    @Test
    void mapsARaceOnTheUniqueIndexToUserExisted() {
        when(userRepository.existsByEmail("a@x.com")).thenReturn(false);
        when(userRepository.findByUsername("a")).thenReturn(Optional.empty());
        when(passwordEncoder.encode("secret1")).thenReturn("HASH");
        when(roleRepository.findAllById(List.of("USER"))).thenReturn(List.of(UserFixtures.role("USER")));
        when(userRepository.save(any(UserEntity.class))).thenThrow(new DataIntegrityViolationException("dup"));

        AppException error = assertThrows(AppException.class, () -> service.createUserByAdmin(request("a@x.com")));

        assertEquals(ErrorCode.USER_EXISTED, error.getErrorCode());
    }

    @Test
    void addsASuffixWhenTheUsernameIsTaken() {
        when(userRepository.existsByEmail("a@x.com")).thenReturn(false);
        when(userRepository.findByUsername("a")).thenReturn(Optional.of(UserFixtures.user(null, "a@y.com")));
        when(userRepository.findByUsername("a_1")).thenReturn(Optional.empty());
        when(passwordEncoder.encode("secret1")).thenReturn("HASH");
        when(roleRepository.findAllById(List.of("USER"))).thenReturn(List.of(UserFixtures.role("USER")));
        when(userRepository.save(any(UserEntity.class))).thenAnswer(call -> call.getArgument(0));

        service.createUserByAdmin(request("a@x.com"));

        ArgumentCaptor<UserEntity> saved = ArgumentCaptor.forClass(UserEntity.class);
        verify(userRepository).save(saved.capture());
        assertEquals("a_1", saved.getValue().getUsername());
    }

    @Test
    void keepsTheEmailUnverifiedWhenTheAdminAsksFor() {
        stubHappyPath();
        AdminCreateUserRequest request = request("a@x.com");
        request.setEmailVerified(false);

        service.createUserByAdmin(request);

        ArgumentCaptor<UserEntity> saved = ArgumentCaptor.forClass(UserEntity.class);
        verify(userRepository).save(saved.capture());
        assertFalse(saved.getValue().isEmailVerified());
    }
}
