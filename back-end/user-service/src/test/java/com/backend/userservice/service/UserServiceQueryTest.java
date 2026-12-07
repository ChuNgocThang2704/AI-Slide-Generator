package com.backend.userservice.service;

import com.backend.userservice.client.SubscriptionClient;
import com.backend.userservice.dto.request.UserSearchRequest;
import com.backend.userservice.dto.response.UserPagination;
import com.backend.userservice.dto.response.UserResponse;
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
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class UserServiceQueryTest {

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
        lenient().when(redisTemplate.opsForValue()).thenReturn(valueOperations);
    }

    @AfterEach
    void clearSecurityContext() {
        SecurityContextHolder.clearContext();
    }

    @Test
    void listClampsPageAndSizeAndPrepareTheSearchTerms() {
        UserSearchRequest request = new UserSearchRequest();
        request.setPage(-3);
        request.setSize(500);
        request.setSearch("  Thắng ");
        request.setRole("admin");
        request.setStatus(2);
        when(userRepository.searchUsers(any(), any(), any(), any(Pageable.class)))
                .thenReturn(new PageImpl<UserEntity>(List.of()));

        service.getAllUsers(request);

        ArgumentCaptor<Pageable> pageable = ArgumentCaptor.forClass(Pageable.class);
        verify(userRepository).searchUsers(eq("%thắng%"), eq(2), eq("ADMIN"), pageable.capture());
        assertEquals(0, pageable.getValue().getPageNumber());
        assertEquals(100, pageable.getValue().getPageSize());
    }

    @Test
    void listTreatsBlankFiltersAsNoFilter() {
        UserSearchRequest request = new UserSearchRequest();
        request.setSearch("   ");
        request.setRole(" ");
        request.setSize(0);
        when(userRepository.searchUsers(any(), any(), any(), any(Pageable.class)))
                .thenReturn(new PageImpl<UserEntity>(List.of()));

        service.getAllUsers(request);

        ArgumentCaptor<Pageable> pageable = ArgumentCaptor.forClass(Pageable.class);
        verify(userRepository).searchUsers(eq(null), eq(null), eq(null), pageable.capture());
        assertEquals(1, pageable.getValue().getPageSize());
    }

    @Test
    void listReturnsPagingInformationWithMappedUsers() {
        UserEntity user = UserFixtures.user(UUID.randomUUID(), "a@x.com", UserFixtures.role("USER"));
        Page<UserEntity> page = new PageImpl<>(List.of(user), org.springframework.data.domain.PageRequest.of(0, 10), 1);
        when(userRepository.searchUsers(any(), any(), any(), any(Pageable.class))).thenReturn(page);

        UserPagination result = service.getAllUsers(new UserSearchRequest());

        assertEquals(1, result.getTotalElements());
        assertEquals(1, result.getTotalPages());
        assertEquals("a@x.com", result.getContent().get(0).getEmail());
    }

    @Test
    void anAccountMadeThroughGoogleReportsNoPassword() {
        UserEntity google = UserFixtures.user(UUID.randomUUID(), "g@x.com", UserFixtures.role("USER"));
        google.setPasswordSet(null);
        google.setGoogleId("g-123");
        UserEntity local = UserFixtures.user(UUID.randomUUID(), "l@x.com", UserFixtures.role("USER"));
        local.setPasswordSet(null);

        assertFalse(service.toUserResponse(google).isHasPassword());
        assertTrue(service.toUserResponse(local).isHasPassword());
    }

    @Test
    void getMyInfoReadsTheIdFromTheAuthentication() {
        UUID id = UUID.randomUUID();
        SecurityContextHolder.getContext().setAuthentication(
                new UsernamePasswordAuthenticationToken(id.toString(), null, List.of()));
        when(userRepository.findById(id))
                .thenReturn(Optional.of(UserFixtures.user(id, "me@x.com", UserFixtures.role("USER"))));

        UserResponse response = service.getMyInfo();

        assertEquals(id, response.getId());
        assertEquals("me@x.com", response.getEmail());
    }

    @Test
    void getUserFailsForAnUnknownId() {
        UUID id = UUID.randomUUID();
        when(userRepository.findById(id)).thenReturn(Optional.empty());

        AppException error = assertThrows(AppException.class, () -> service.getUser(id.toString()));

        assertEquals(ErrorCode.USER_NOT_EXISTED, error.getErrorCode());
    }

    @Test
    void deleteGoesThroughTheRepositorySoItStaysASoftDelete() {
        UUID id = UUID.randomUUID();
        UserEntity user = UserFixtures.user(id, "a@x.com", UserFixtures.role("USER"));
        when(userRepository.findById(id)).thenReturn(Optional.of(user));

        service.deleteUser(id);

        verify(userRepository).delete(user);
    }

    @Test
    void deleteFailsForAnUnknownUser() {
        UUID id = UUID.randomUUID();
        when(userRepository.findById(id)).thenReturn(Optional.empty());

        AppException error = assertThrows(AppException.class, () -> service.deleteUser(id));

        assertEquals(ErrorCode.USER_NOT_EXISTED, error.getErrorCode());
    }

    @Test
    void emailMapIsKeyedByUserId() {
        UUID first = UUID.randomUUID();
        UUID second = UUID.randomUUID();
        when(userRepository.findAllById(List.of(first, second))).thenReturn(List.of(
                UserFixtures.user(first, "a@x.com", UserFixtures.role("USER")),
                UserFixtures.user(second, "b@x.com", UserFixtures.role("USER"))));

        Map<String, String> emails = service.getUserEmailsMap(List.of(first, second));

        assertEquals("a@x.com", emails.get(first.toString()));
        assertEquals("b@x.com", emails.get(second.toString()));
        assertNull(emails.get(UUID.randomUUID().toString()));
    }
}
