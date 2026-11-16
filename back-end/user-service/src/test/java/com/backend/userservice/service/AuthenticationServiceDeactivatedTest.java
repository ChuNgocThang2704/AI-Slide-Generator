package com.backend.userservice.service;

import com.backend.userservice.dto.request.AuthenticationRequest;
import com.backend.userservice.dto.request.CheckTokenRequest;
import com.backend.userservice.dto.response.AuthenticationResponse;
import com.backend.userservice.dto.response.GoogleUserInfoResponse;
import com.backend.userservice.entity.UserEntity;
import com.backend.userservice.exception.AppException;
import com.backend.userservice.exception.ErrorCode;
import com.backend.userservice.repository.RoleRepository;
import com.backend.userservice.repository.UserRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.data.redis.core.RedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.Optional;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** Tài khoản bị khóa (status = 3) không được đăng nhập hay làm mới token. */
@ExtendWith(MockitoExtension.class)
class AuthenticationServiceDeactivatedTest {

    private static final int DEACTIVATED = 3;
    private static final int ACTIVE = 2;

    @Mock UserRepository userRepository;
    @Mock RabbitTemplate rabbitTemplate;
    @Mock RoleRepository roleRepository;
    @Mock RedisTemplate<String, Object> redisTemplate;
    @Mock ValueOperations<String, Object> valueOperations;
    @Mock PasswordEncoder passwordEncoder;

    AuthenticationService service;
    UserEntity user;
    final UUID userId = UUID.randomUUID();

    @BeforeEach
    void setUp() {
        service = new AuthenticationService(userRepository, rabbitTemplate, new ObjectMapper(), roleRepository,
                redisTemplate, passwordEncoder);
        ReflectionTestUtils.setField(service, "SIGNER_KEY", "0123456789012345678901234567890123456789012345678901234567890123");
        ReflectionTestUtils.setField(service, "VALID_DURATION", 3600L);
        ReflectionTestUtils.setField(service, "REFRESHABLE_DURATION", 86400L);
        user = UserFixtures.user(userId, "me@x.com", UserFixtures.role("USER_FREE"));
        lenient().when(redisTemplate.opsForValue()).thenReturn(valueOperations);
    }

    private AuthenticationRequest loginRequest() {
        AuthenticationRequest request = new AuthenticationRequest();
        request.setEmail("me@x.com");
        request.setPassword("secret1");
        return request;
    }

    @Test
    void aDeactivatedAccountCannotLogIn() {
        user.setStatus(DEACTIVATED);
        when(userRepository.findByEmail("me@x.com")).thenReturn(Optional.of(user));
        when(passwordEncoder.matches("secret1", "encoded")).thenReturn(true);

        AppException error = assertThrows(AppException.class, () -> service.authenticate(loginRequest()));

        assertEquals(ErrorCode.ACCOUNT_DEACTIVATED, error.getErrorCode());
        assertEquals(DEACTIVATED, user.getStatus());
        verify(userRepository, never()).save(any());
    }

    @Test
    void aWrongPasswordIsReportedBeforeTheAccountState() {
        user.setStatus(DEACTIVATED);
        when(userRepository.findByEmail("me@x.com")).thenReturn(Optional.of(user));
        when(passwordEncoder.matches("secret1", "encoded")).thenReturn(false);

        AppException error = assertThrows(AppException.class, () -> service.authenticate(loginRequest()));

        assertEquals(ErrorCode.USERNAME_OR_PASSWORD_INCORRECT, error.getErrorCode());
    }

    @Test
    void aNormalAccountStillLogsInAndBecomesActive() {
        user.setStatus(1);
        when(userRepository.findByEmail("me@x.com")).thenReturn(Optional.of(user));
        when(passwordEncoder.matches("secret1", "encoded")).thenReturn(true);

        AuthenticationResponse response = service.authenticate(loginRequest());

        assertNotNull(response.getToken());
        assertEquals(ACTIVE, user.getStatus());
        verify(userRepository).save(user);
    }

    @Test
    void anAccountDeactivatedAfterLoginCannotRefreshItsToken() throws Exception {
        user.setStatus(ACTIVE);
        when(userRepository.findByEmail("me@x.com")).thenReturn(Optional.of(user));
        when(passwordEncoder.matches("secret1", "encoded")).thenReturn(true);
        String refreshToken = service.authenticate(loginRequest()).getRefreshToken();

        user.setStatus(DEACTIVATED);
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        CheckTokenRequest refresh = new CheckTokenRequest();
        refresh.setToken(refreshToken);

        AppException error = assertThrows(AppException.class, () -> service.refreshToken(refresh));

        assertEquals(ErrorCode.ACCOUNT_DEACTIVATED, error.getErrorCode());
    }

    @Test
    void anActiveAccountCanRefreshItsToken() throws Exception {
        user.setStatus(ACTIVE);
        when(userRepository.findByEmail("me@x.com")).thenReturn(Optional.of(user));
        when(passwordEncoder.matches("secret1", "encoded")).thenReturn(true);
        String refreshToken = service.authenticate(loginRequest()).getRefreshToken();
        when(userRepository.findById(userId)).thenReturn(Optional.of(user));
        CheckTokenRequest refresh = new CheckTokenRequest();
        refresh.setToken(refreshToken);

        AuthenticationResponse response = service.refreshToken(refresh);

        assertNotNull(response.getToken());
    }

    @Test
    void aDeactivatedAccountCannotLogInWithGoogle() {
        user.setStatus(DEACTIVATED);
        user.setGoogleId("g-1");
        when(userRepository.findByGoogleId("g-1")).thenReturn(Optional.of(user));
        GoogleUserInfoResponse info = GoogleUserInfoResponse.builder()
                .sub("g-1").email("me@x.com").name("Tên Mới").build();

        AppException error = assertThrows(AppException.class,
                () -> ReflectionTestUtils.invokeMethod(service, "upsertGoogleUser", info));

        assertEquals(ErrorCode.ACCOUNT_DEACTIVATED, error.getErrorCode());
        // Không ghi đè thông tin của tài khoản đã bị khóa.
        assertEquals("Người Dùng", user.getProfile().getFullName());
        verify(userRepository, never()).save(any());
    }
}
