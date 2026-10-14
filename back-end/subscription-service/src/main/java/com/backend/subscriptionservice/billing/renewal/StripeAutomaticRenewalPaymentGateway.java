package com.backend.subscriptionservice.billing.renewal;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.*;
import org.springframework.stereotype.Component;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.HttpStatusCodeException;
import org.springframework.web.client.RestTemplate;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Locale;

@Component
@RequiredArgsConstructor
@Slf4j
public class StripeAutomaticRenewalPaymentGateway implements AutomaticRenewalPaymentGateway {

    private static final String STRIPE_PAYMENT_INTENTS_URL = "https://api.stripe.com/v1/payment_intents";

    private final ObjectMapper objectMapper;
    private final RestTemplate restTemplate = new RestTemplate();

    @Value("${stripe.secret-key:${STRIPE_SECRET_KEY:}}")
    private String stripeSecretKey;

    @Override
    public boolean supports(String provider) {
        return "STRIPE".equalsIgnoreCase(provider);
    }

    @Override
    public RenewalChargeResult charge(RenewalChargeCommand command) {
        if (stripeSecretKey == null || stripeSecretKey.isBlank() || stripeSecretKey.contains("mock")) {
            return RenewalChargeResult.failure(
                    "STRIPE_NOT_CONFIGURED",
                    "Stripe secret key is not configured",
                    false
            );
        }
        if (command.customerReference() == null || command.customerReference().isBlank()) {
            return RenewalChargeResult.failure(
                    "CUSTOMER_REFERENCE_MISSING",
                    "Stripe customer reference is required for off-session renewal",
                    false
            );
        }

        HttpHeaders headers = new HttpHeaders();
        headers.setBearerAuth(stripeSecretKey.trim());
        headers.setContentType(MediaType.APPLICATION_FORM_URLENCODED);
        headers.set("Idempotency-Key", command.idempotencyKey());

        MultiValueMap<String, String> body = new LinkedMultiValueMap<>();
        body.add("amount", toMinorUnits(command).toPlainString());
        body.add("currency", command.currency().toLowerCase(Locale.ROOT));
        body.add("customer", command.customerReference());
        body.add("payment_method", command.paymentMethodReference());
        body.add("confirm", "true");
        body.add("off_session", "true");
        body.add("description", command.description());
        body.add("metadata[agreementId]", command.agreementId().toString());
        body.add("metadata[invoiceId]", command.invoiceId().toString());

        try {
            ResponseEntity<String> response = restTemplate.exchange(
                    STRIPE_PAYMENT_INTENTS_URL,
                    HttpMethod.POST,
                    new HttpEntity<>(body, headers),
                    String.class
            );
            JsonNode payload = objectMapper.readTree(response.getBody());
            String status = payload.path("status").asText("");
            String transactionId = payload.path("id").asText("");
            if ("succeeded".equalsIgnoreCase(status) && !transactionId.isBlank()) {
                return RenewalChargeResult.success(transactionId);
            }
            boolean retryable = !"requires_payment_method".equalsIgnoreCase(status)
                    && !"requires_action".equalsIgnoreCase(status);
            return RenewalChargeResult.failure(
                    "STRIPE_" + status.toUpperCase(Locale.ROOT),
                    "Stripe payment intent ended with status " + status,
                    retryable
            );
        } catch (HttpStatusCodeException exception) {
            return stripeFailure(exception);
        } catch (Exception exception) {
            log.error("[billing-renewal] Stripe renewal request failed", exception);
            return RenewalChargeResult.failure("STRIPE_TRANSPORT_ERROR", exception.getMessage(), true);
        }
    }

    private BigDecimal toMinorUnits(RenewalChargeCommand command) {
        if ("USD".equalsIgnoreCase(command.currency())) {
            return command.amount().movePointRight(2).setScale(0, RoundingMode.HALF_UP);
        }
        return command.amount().setScale(0, RoundingMode.HALF_UP);
    }

    private RenewalChargeResult stripeFailure(HttpStatusCodeException exception) {
        String code = "STRIPE_HTTP_" + exception.getStatusCode().value();
        String message = exception.getResponseBodyAsString();
        try {
            JsonNode error = objectMapper.readTree(message).path("error");
            code = error.path("code").asText(code);
            message = error.path("message").asText(message);
        } catch (Exception ignored) {
            // Keep the HTTP fallback details.
        }
        boolean retryable = exception.getStatusCode().is5xxServerError()
                || exception.getStatusCode().value() == 429;
        return RenewalChargeResult.failure(code, message, retryable);
    }
}
