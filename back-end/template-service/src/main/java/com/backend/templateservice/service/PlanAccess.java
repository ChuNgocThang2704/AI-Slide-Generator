package com.backend.templateservice.service;

import com.backend.templateservice.exception.CustomException;
import com.backend.templateservice.exception.ErrorCode;
import com.fasterxml.jackson.databind.JsonNode;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

/**
 * Asks subscription-service whether the user's plan includes a feature. A plan grants a feature with the value 1
 * (ALLOW_CUSTOM_TEMPLATE: only Ultra); 0 means not included. When the answer cannot be read the upload is refused,
 * the same way document-service refuses a deck it cannot check the quota for.
 */
@Slf4j
@Component
public class PlanAccess {

    public static final String CUSTOM_TEMPLATE = "ALLOW_CUSTOM_TEMPLATE";

    private final RestClient client;

    public PlanAccess(@Value("${app.subscription-service-url:http://localhost:8084/api/subscription}") String baseUrl) {
        this.client = RestClient.builder().baseUrl(baseUrl).build();
    }

    /** Refuses with `whenMissing` unless the signed-in user's plan includes `featureKey`. */
    public void ensureIncluded(String featureKey, ErrorCode whenMissing) {
        String userId = currentUserId();
        if (userId == null || !isIncluded(userId, featureKey)) {
            throw new CustomException(whenMissing);
        }
    }

    /** The user id is the token's subject; the auditor used for created_by is the email, which subscription-service does not know. */
    static String currentUserId() {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        return authentication != null && authentication.getPrincipal() instanceof Jwt jwt ? jwt.getSubject() : null;
    }

    boolean isIncluded(String userId, String featureKey) {
        try {
            JsonNode body = client.get()
                    .uri(uri -> uri.path("/internal/quota/check")
                            .queryParam("userId", userId)
                            .queryParam("featureKey", featureKey)
                            .build())
                    .retrieve()
                    .body(JsonNode.class);
            return body != null && body.path("data").path("allowed").asBoolean(false);
        } catch (RuntimeException exception) {
            log.warn("[template-service] cannot check {} for user {}: {}", featureKey, userId, exception.getMessage());
            return false;
        }
    }
}
