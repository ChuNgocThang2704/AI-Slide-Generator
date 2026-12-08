package com.backend.gateway.filters;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.backend.gateway.dtos.ApiResponse;
import com.backend.gateway.utils.JwtUtil;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.core.Ordered;
import org.springframework.core.io.buffer.DataBuffer;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.server.reactive.ServerHttpRequest;
import org.springframework.http.server.reactive.ServerHttpResponse;
import org.springframework.stereotype.Component;
import org.springframework.util.CollectionUtils;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

import java.util.Date;
import java.util.List;

@Component
@RequiredArgsConstructor
@Slf4j
public class AuthenticationFilter implements GlobalFilter, Ordered {

    private final JwtUtil jwtUtil;
    private final ObjectMapper objectMapper;
    private final ReactiveStringRedisTemplate redisTemplate;

    // Written by the user-service (UserService.SESSION_REVOKED_PREFIX).
    private static final String SESSION_REVOKED_PREFIX = "USER_REVOKED_";

    /** Exchange attribute holding the signed-in user's id, read by the per-user rate limiter. */
    public static final String USER_ID_ATTRIBUTE = "authenticatedUserId";

    private static final String[] PUBLIC_ENDPOINTS = {
            "/api/auth/login",
            "/api/auth/google/login",
            "/api/auth/google/redirect",
            "/api/auth/register",
            "/api/auth/resend-verification",
            "/api/auth/verify-code",
            "/api/auth/refresh",
            "/api/auth/forgot-password",
            "/api/auth/reset-password",
            "/api/auth/verify-reset-code",
            "/api/payment/webhook/",
            // Pictures of an uploaded template are loaded by <img> tags, which cannot send a token.
            // The ids in the path are unguessable UUIDs.
            "/api/template/public/assets/",
            // Same for avatars; the file names are random UUIDs.
            "/api/users/public/avatars/"
    };

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {
        ServerHttpRequest request = exchange.getRequest();
        String path = request.getURI().getPath();

        log.info("Gateway solve request: {}", path);

        // Service-to-service endpoints take a user id from the caller and trust it; the services
        // reach each other directly, so nothing from outside may get to them through here.
        if (path.contains("/internal/")) {
            return reject(exchange.getResponse(), HttpStatus.NOT_FOUND, "Not found");
        }

        if (isPublicEndpoint(path)) {
            return chain.filter(exchange);
        }

        List<String> authHeader = request.getHeaders().get(HttpHeaders.AUTHORIZATION);
        if (CollectionUtils.isEmpty(authHeader)) {
            return unauthenticated(exchange.getResponse(), "Token not found in request!");
        }


        String token = authHeader.get(0).replace("Bearer ", "").trim();

        boolean isValid = jwtUtil.isTokenValid(token);
        if (!isValid) {
            return unauthenticated(exchange.getResponse(), "Token invalid or expired!");
        }

        var claims = jwtUtil.getClaims(token);
        if (claims == null) {
            return unauthenticated(exchange.getResponse(), "Cannot parse token claims!");
        }

        String userId = claims.getSubject();
        String jti = claims.getJWTID();

        String redisKey = "TOKEN_BLACK_LIST_" + userId + "_" + jti;
        log.info("Redis key logout {} :", redisKey);
        return redisTemplate.hasKey(redisKey)
                .flatMap(isBlacklisted -> {
                    if (Boolean.TRUE.equals(isBlacklisted)) {
                        log.warn("Token user {} is logout (blacklist)!", userId);
                        return unauthenticated(exchange.getResponse(), "Token has been logged out!");
                    }
                    // The user-service marks an account whose sessions ended (deleted or deactivated):
                    // every token issued at or before that moment is refused, even if still unexpired.
                    return redisTemplate.opsForValue().get(SESSION_REVOKED_PREFIX + userId)
                            .map(revokedAt -> isIssuedBeforeRevocation(claims.getIssueTime(), revokedAt))
                            .defaultIfEmpty(false)
                            .flatMap(revoked -> {
                                if (revoked) {
                                    log.warn("Token user {} was issued before the account's sessions ended!", userId);
                                    return unauthenticated(exchange.getResponse(), "Account is no longer active!");
                                }
                                exchange.getAttributes().put(USER_ID_ATTRIBUTE, userId);
                                return chain.filter(exchange);
                            });
                });
    }

    /** Fails closed: a token without an issue time, or a mark that cannot be read, counts as revoked. */
    static boolean isIssuedBeforeRevocation(Date issuedAt, String revokedAtSeconds) {
        if (issuedAt == null) {
            return true;
        }
        try {
            return issuedAt.getTime() / 1000 <= Long.parseLong(revokedAtSeconds.trim());
        } catch (NumberFormatException exception) {
            return true;
        }
    }

    @Override
    public int getOrder() {
        return -1;
    }

    private boolean isPublicEndpoint(String path) {
        for (String endpoint : PUBLIC_ENDPOINTS) {
            if (path.startsWith(endpoint)) {
                return true;
            }
        }
        return false;
    }

    private Mono<Void> unauthenticated(ServerHttpResponse response, String message) {
        return reject(response, HttpStatus.UNAUTHORIZED, message);
    }

    private Mono<Void> reject(ServerHttpResponse response, HttpStatus status, String message) {
        ApiResponse<?> apiResponse = ApiResponse.builder()
                .code(status.value())
                .message(message)
                .build();

        String body = "";
        try {
            body = objectMapper.writeValueAsString(apiResponse);
        } catch (JsonProcessingException e) {
            body = "{\"code\":" + status.value() + ", \"message\":\"" + message + "\"}";
        }

        response.setStatusCode(status);
        response.getHeaders().setContentType(MediaType.APPLICATION_JSON);

        DataBuffer buffer = response.bufferFactory().wrap(body.getBytes());
        return response.writeWith(Mono.just(buffer));
    }
}
