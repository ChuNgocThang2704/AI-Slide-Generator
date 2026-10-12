package com.backend.paymentservice.service;

import com.backend.paymentservice.dto.request.PaymentRequest;
import com.backend.paymentservice.dto.response.PaymentProviderReadinessResponse;
import com.backend.paymentservice.dto.response.PaymentResponse;
import com.backend.paymentservice.strategy.PaymentStrategy;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class PaymentProviderReadinessServiceTest {

    private static final Instant CHECKED_AT = Instant.parse("2026-10-12T12:00:00Z");

    @Test
    void marksMomoReadyOnlyWhenAllRequiredConfigurationExists() {
        MockEnvironment environment = new MockEnvironment()
                .withProperty("momo.endpoint", "https://test-payment.momo.vn")
                .withProperty("momo.partner-code", "PARTNER")
                .withProperty("momo.access-key", "ACCESS")
                .withProperty("momo.secret-key", "SECRET")
                .withProperty("momo.ipn-url", "https://merchant.test/api/payment/v2/webhooks/momo");
        PaymentProviderReadinessService service = service(environment, List.of(strategy("MOMO")));

        PaymentProviderReadinessResponse result = service.getOne("momo");

        assertTrue(result.isRegistered());
        assertTrue(result.isConfigured());
        assertEquals("SANDBOX", result.getEnvironment());
        assertEquals(List.of(), result.getMissingConfiguration());
        assertEquals(CHECKED_AT, result.getCheckedAt());
    }

    @Test
    void reportsMissingVariablesWithoutReturningConfiguredValues() {
        MockEnvironment environment = new MockEnvironment()
                .withProperty("vnpay.payment-url", "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html")
                .withProperty("vnpay.tmn-code", "TMNCODE")
                .withProperty("vnpay.hash-secret", "<placeholder>");
        PaymentProviderReadinessService service = service(environment, List.of(strategy("VNPAY")));

        PaymentProviderReadinessResponse result = service.getOne("VNPAY");

        assertFalse(result.isConfigured());
        assertEquals(List.of("VNPAY_HASH_SECRET"), result.getMissingConfiguration());
        assertFalse(result.toString().contains("TMNCODE"));
        assertFalse(result.toString().contains("placeholder"));
    }

    @Test
    void distinguishesUnregisteredAndUnknownProviders() {
        PaymentProviderReadinessService service = service(new MockEnvironment(), List.of(strategy("STRIPE")));

        PaymentProviderReadinessResponse payos = service.getOne("PAYOS");
        PaymentProviderReadinessResponse unknown = service.getOne("BANK_X");

        assertFalse(payos.isRegistered());
        assertFalse(payos.isConfigured());
        assertTrue(payos.getWarnings().getFirst().contains("chưa được đăng ký"));
        assertFalse(unknown.isRegistered());
        assertTrue(unknown.getWarnings().stream().anyMatch(item -> item.contains("policy")));
    }

    @Test
    void returnsKnownProvidersInStableAlphabeticalOrder() {
        PaymentProviderReadinessService service = service(
                new MockEnvironment(), List.of(strategy("VNPAY"), strategy("MOMO")));

        assertEquals(
                List.of("MOMO", "PAYOS", "STRIPE", "VNPAY"),
                service.getAll().stream().map(PaymentProviderReadinessResponse::getProvider).toList()
        );
    }

    private PaymentProviderReadinessService service(
            MockEnvironment environment,
            List<PaymentStrategy> strategies) {
        return new PaymentProviderReadinessService(
                environment,
                strategies,
                Clock.fixed(CHECKED_AT, ZoneOffset.UTC)
        );
    }

    private PaymentStrategy strategy(String provider) {
        return new PaymentStrategy() {
            @Override
            public PaymentResponse createPaymentLink(PaymentRequest request) {
                throw new UnsupportedOperationException();
            }

            @Override
            public Map<String, Object> verifyWebhook(String payload, String sigHeader) {
                throw new UnsupportedOperationException();
            }

            @Override
            public Map<String, Object> getPaymentLinkInformation(Long paymentCode) {
                throw new UnsupportedOperationException();
            }

            @Override
            public Map<String, Object> cancelPaymentLink(Long paymentCode, String reason) {
                throw new UnsupportedOperationException();
            }

            @Override
            public String getProviderName() {
                return provider;
            }
        };
    }
}
