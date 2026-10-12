package com.backend.paymentservice.controller;

import com.backend.paymentservice.dto.request.PaymentRequest;
import com.backend.paymentservice.dto.response.PaymentProviderResponse;
import com.backend.paymentservice.dto.response.PaymentResponse;
import com.backend.paymentservice.strategy.PaymentStrategy;
import com.backend.paymentservice.strategy.PaymentStrategyFactory;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class PaymentProviderControllerTest {

    @Test
    void listsProvidersWithStableCapabilities() {
        PaymentStrategy momo = strategy("MOMO");
        PaymentStrategy vnpay = strategy("VNPAY");
        PaymentProviderController controller = controller(List.of(vnpay, momo));

        List<PaymentProviderResponse> providers = controller.getProviders().getData();

        assertEquals(List.of("MOMO", "VNPAY"), providers.stream().map(PaymentProviderResponse::getCode).toList());
        assertTrue(providers.get(0).isCreateSupported());
        assertEquals("POST", providers.get(0).getWebhookMethod());
        assertEquals("GET", providers.get(1).getWebhookMethod());
    }

    @Test
    void routesCreateQueryCancelAndWebhookToRequestedProvider() {
        RecordingStrategy momo = new RecordingStrategy("MOMO");
        PaymentProviderController controller = controller(List.of(momo));

        PaymentRequest request = PaymentRequest.builder()
                .paymentCode(42L)
                .amount(10000L)
                .description("Test payment")
                .returnUrl("https://example.test/return")
                .cancelUrl("https://example.test/cancel")
                .build();

        assertEquals(42L, controller.createPayment("momo", request).getData().getPaymentCode());
        assertEquals("QUERY", controller.getPayment("MOMO", 42L).getData().get("operation"));
        assertEquals("CANCEL", controller.cancelPayment("momo", 42L, "test").getData().get("operation"));
        assertEquals("WEBHOOK", controller.receiveWebhook("momo", "{}", Map.of()).getBody().get("operation"));
    }

    private PaymentProviderController controller(List<PaymentStrategy> strategies) {
        return new PaymentProviderController(new PaymentStrategyFactory(strategies), strategies, new ObjectMapper());
    }

    private PaymentStrategy strategy(String provider) {
        return new RecordingStrategy(provider);
    }

    private static class RecordingStrategy implements PaymentStrategy {
        private final String provider;

        private RecordingStrategy(String provider) {
            this.provider = provider;
        }

        @Override
        public PaymentResponse createPaymentLink(PaymentRequest request) {
            return PaymentResponse.builder().paymentCode(request.getPaymentCode()).status("PENDING").build();
        }

        @Override
        public Map<String, Object> verifyWebhook(String payload, String sigHeader) {
            return Map.of("operation", "WEBHOOK");
        }

        @Override
        public Map<String, Object> getPaymentLinkInformation(Long paymentCode) {
            return Map.of("operation", "QUERY", "paymentCode", paymentCode);
        }

        @Override
        public Map<String, Object> cancelPaymentLink(Long paymentCode, String reason) {
            return Map.of("operation", "CANCEL", "paymentCode", paymentCode);
        }

        @Override
        public String getProviderName() {
            return provider;
        }
    }
}
