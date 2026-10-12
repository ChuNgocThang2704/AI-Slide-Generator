package com.backend.paymentservice.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.annotation.Order;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.web.SecurityFilterChain;

@Configuration
public class PaymentProviderSecurityConfig {

    @Bean
    @Order(0)
    SecurityFilterChain paymentProviderWebhookFilterChain(HttpSecurity http) throws Exception {
        return http
                .securityMatcher("/v2/webhooks/**")
                .authorizeHttpRequests(request -> request.anyRequest().permitAll())
                .csrf(AbstractHttpConfigurer::disable)
                .build();
    }
}
