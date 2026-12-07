package com.backend.userservice.client;

import com.backend.userservice.exception.AppException;
import com.backend.userservice.exception.ErrorCode;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.util.UUID;

/** Calls subscription-service's internal API. */
@Component
@Slf4j
public class SubscriptionClient {

    private final RestClient restClient;

    public SubscriptionClient(
            @Value("${app.subscription-service.url:http://localhost:8084/api/subscription}") String baseUrl) {
        SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
        requestFactory.setConnectTimeout(3000);
        requestFactory.setReadTimeout(5000);
        this.restClient = RestClient.builder().baseUrl(baseUrl).requestFactory(requestFactory).build();
    }

    /** Ends every subscription of a user being deleted. Throws when subscription-service cannot be reached. */
    public void deactivateUser(UUID userId) {
        try {
            restClient.post()
                    .uri("/internal/users/{userId}/deactivate", userId)
                    .retrieve()
                    .toBodilessEntity();
        } catch (RestClientException e) {
            log.error("[user-service] cannot end subscriptions of user {}: {}", userId, e.getMessage());
            throw new AppException(ErrorCode.SUBSCRIPTION_SERVICE_UNAVAILABLE);
        }
    }
}
