package com.backend.userservice.service;

import com.backend.userservice.client.SubscriptionClient;
import com.backend.userservice.repository.RoleRepository;
import com.backend.userservice.repository.UserProfileRepository;
import com.backend.userservice.repository.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.util.ReflectionTestUtils;

import java.time.Instant;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.verify;

@ExtendWith(MockitoExtension.class)
class UserServiceRevokeSessionsTest {

    @Mock UserRepository userRepository;
    @Mock UserProfileRepository userProfileRepository;
    @Mock PasswordEncoder passwordEncoder;
    @Mock RoleRepository roleRepository;
    @Mock StringRedisTemplate redisTemplate;
    @Mock SubscriptionClient subscriptionClient;
    @Mock ValueOperations<String, String> valueOperations;

    UserService service;

    @BeforeEach
    void setUp() {
        service = new UserService(userRepository, userProfileRepository, passwordEncoder, roleRepository, redisTemplate, subscriptionClient);
        ReflectionTestUtils.setField(service, "sessionMarkTtlSeconds", 36000L);
        lenient().when(redisTemplate.opsForValue()).thenReturn(valueOperations);
    }

    @Test
    void storesTheMomentOfRevocationUnderTheUsersKey() {
        UUID userId = UUID.randomUUID();
        long before = Instant.now().getEpochSecond();

        service.revokeSessions(userId);

        ArgumentCaptor<String> value = ArgumentCaptor.forClass(String.class);
        verify(valueOperations).set(eq("USER_REVOKED_" + userId), value.capture(), eq(36000L), eq(TimeUnit.SECONDS));
        long stored = Long.parseLong(value.getValue());
        assertTrue(stored >= before && stored <= Instant.now().getEpochSecond());
    }

    @Test
    void theMarkLivesAsLongAsTheLongestToken() {
        UUID userId = UUID.randomUUID();
        ReflectionTestUtils.setField(service, "sessionMarkTtlSeconds", 7200L);

        service.revokeSessions(userId);

        verify(valueOperations).set(eq("USER_REVOKED_" + userId), org.mockito.ArgumentMatchers.anyString(),
                eq(7200L), eq(TimeUnit.SECONDS));
    }

    @Test
    void theKeyPrefixMatchesWhatTheGatewayReads() {
        assertEquals("USER_REVOKED_", UserService.SESSION_REVOKED_PREFIX);
    }
}
