package com.backend.gateway.configs;

import com.backend.gateway.filters.AuthenticationFilter;
import org.springframework.cloud.gateway.filter.ratelimit.KeyResolver;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

@Configuration
public class RateLimitConfig {

    /** Per client IP: for routes used before login, such as /api/auth/**. */
    @Bean
    @Primary
    public KeyResolver ipKeyResolver() {
        return exchange -> Mono.just(clientIp(exchange));
    }

    /**
     * Per signed-in user: the user id is put on the exchange by AuthenticationFilter, which runs before
     * route filters. Falls back to the IP if it is missing, so a request is never let through unlimited.
     */
    @Bean
    public KeyResolver userKeyResolver() {
        return exchange -> {
            Object userId = exchange.getAttribute(AuthenticationFilter.USER_ID_ATTRIBUTE);
            return Mono.just(userId != null ? "user:" + userId : "ip:" + clientIp(exchange));
        };
    }

    private static String clientIp(ServerWebExchange exchange) {
        return exchange.getRequest().getRemoteAddress() != null
                ? exchange.getRequest().getRemoteAddress().getAddress().getHostAddress()
                : "unknown_ip";
    }
}
