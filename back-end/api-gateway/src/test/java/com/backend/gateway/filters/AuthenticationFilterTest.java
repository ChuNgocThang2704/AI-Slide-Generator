package com.backend.gateway.filters;

import com.backend.gateway.utils.JwtUtil;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.nimbusds.jwt.JWTClaimsSet;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.data.redis.core.ReactiveValueOperations;
import org.springframework.http.HttpStatus;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import reactor.core.publisher.Mono;

import java.util.Date;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class AuthenticationFilterTest {

    static final String USER_ID = "42a4f487-3dfb-4932-86dc-e0513caf6a7d";

    JwtUtil jwtUtil = mock(JwtUtil.class);
    ReactiveStringRedisTemplate redis = mock(ReactiveStringRedisTemplate.class);
    @SuppressWarnings("unchecked")
    ReactiveValueOperations<String, String> values = mock(ReactiveValueOperations.class);
    GatewayFilterChain chain = mock(GatewayFilterChain.class);
    AuthenticationFilter filter;

    @BeforeEach
    void setUp() {
        filter = new AuthenticationFilter(jwtUtil, new ObjectMapper(), redis);
        when(redis.opsForValue()).thenReturn(values);
        when(chain.filter(any())).thenReturn(Mono.empty());
    }

    private MockServerWebExchange exchange() {
        return MockServerWebExchange.from(MockServerHttpRequest.get("/api/document/projects")
                .header("Authorization", "Bearer token").build());
    }

    private void tokenIssuedAt(Date issuedAt) {
        when(jwtUtil.isTokenValid("token")).thenReturn(true);
        when(jwtUtil.getClaims("token")).thenReturn(new JWTClaimsSet.Builder()
                .subject(USER_ID).jwtID("jti-1").issueTime(issuedAt).build());
        when(redis.hasKey("TOKEN_BLACK_LIST_" + USER_ID + "_jti-1")).thenReturn(Mono.just(false));
    }

    @Test
    void aTokenWithNoRevocationMarkPasses() {
        tokenIssuedAt(new Date());
        when(values.get("USER_REVOKED_" + USER_ID)).thenReturn(Mono.empty());
        MockServerWebExchange exchange = exchange();

        filter.filter(exchange, chain).block();

        verify(chain).filter(exchange);
        assertNull(exchange.getResponse().getStatusCode());
    }

    @Test
    void aTokenIssuedBeforeTheSessionsEndedIsRefused() {
        long revokedAt = System.currentTimeMillis() / 1000;
        tokenIssuedAt(new Date((revokedAt - 600) * 1000));
        when(values.get("USER_REVOKED_" + USER_ID)).thenReturn(Mono.just(String.valueOf(revokedAt)));
        MockServerWebExchange exchange = exchange();

        filter.filter(exchange, chain).block();

        verify(chain, never()).filter(any());
        assertEquals(HttpStatus.UNAUTHORIZED, exchange.getResponse().getStatusCode());
    }

    @Test
    void aTokenIssuedAfterTheMarkPassesSoTheUserCanLogInAgain() {
        long revokedAt = System.currentTimeMillis() / 1000 - 600;
        tokenIssuedAt(new Date());
        when(values.get("USER_REVOKED_" + USER_ID)).thenReturn(Mono.just(String.valueOf(revokedAt)));
        MockServerWebExchange exchange = exchange();

        filter.filter(exchange, chain).block();

        verify(chain).filter(exchange);
    }

    @Test
    void aTokenFromTheSameSecondAsTheMarkIsRefused() {
        long revokedAt = System.currentTimeMillis() / 1000;
        tokenIssuedAt(new Date(revokedAt * 1000 + 500));
        when(values.get("USER_REVOKED_" + USER_ID)).thenReturn(Mono.just(String.valueOf(revokedAt)));
        MockServerWebExchange exchange = exchange();

        filter.filter(exchange, chain).block();

        verify(chain, never()).filter(any());
        assertEquals(HttpStatus.UNAUTHORIZED, exchange.getResponse().getStatusCode());
    }

    @Test
    void aLoggedOutTokenIsStillRefusedWithoutLookingAtTheMark() {
        when(jwtUtil.isTokenValid("token")).thenReturn(true);
        when(jwtUtil.getClaims("token")).thenReturn(new JWTClaimsSet.Builder()
                .subject(USER_ID).jwtID("jti-1").issueTime(new Date()).build());
        when(redis.hasKey("TOKEN_BLACK_LIST_" + USER_ID + "_jti-1")).thenReturn(Mono.just(true));
        MockServerWebExchange exchange = exchange();

        filter.filter(exchange, chain).block();

        verify(values, never()).get(anyString());
        verify(chain, never()).filter(any());
        assertEquals(HttpStatus.UNAUTHORIZED, exchange.getResponse().getStatusCode());
    }

    @Test
    void failsClosedForATokenWithoutAnIssueTimeOrAnUnreadableMark() {
        assertTrue(AuthenticationFilter.isIssuedBeforeRevocation(null, "100"));
        assertTrue(AuthenticationFilter.isIssuedBeforeRevocation(new Date(), "not-a-number"));
        assertFalse(AuthenticationFilter.isIssuedBeforeRevocation(new Date(2_000_000_000_000L), "100"));
    }
}
