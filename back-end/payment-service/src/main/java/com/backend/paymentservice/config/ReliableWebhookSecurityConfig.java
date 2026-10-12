package com.backend.paymentservice.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.annotation.Order;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.web.SecurityFilterChain;

@Configuration
public class ReliableWebhookSecurityConfig {

    @Bean
    @Order(-1)
    SecurityFilterChain reliableWebhookFilterChain(HttpSecurity http) throws Exception {
        return http
                .securityMatcher("/v2/webhook-events/**")
                .authorizeHttpRequests(request -> request.anyRequest().permitAll())
                .csrf(AbstractHttpConfigurer::disable)
                .build();
    }
}
