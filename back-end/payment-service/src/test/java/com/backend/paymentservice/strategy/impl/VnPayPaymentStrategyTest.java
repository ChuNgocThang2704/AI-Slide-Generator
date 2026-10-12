package com.backend.paymentservice.strategy.impl;

import com.backend.paymentservice.client.SubscriptionClient;
import com.backend.paymentservice.dto.request.PaymentRequest;
import com.backend.paymentservice.dto.response.ApiResponse;
import com.backend.paymentservice.dto.response.PaymentResponse;
import com.backend.paymentservice.exception.AppException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.web.client.RestTemplate;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class VnPayPaymentStrategyTest {

    private VnPayPaymentStrategy strategy;

    @BeforeEach
    void setUp() {
        SubscriptionClient subscriptionClient = orderCode -> ApiResponse.<Void>builder().build();
        strategy = new VnPayPaymentStrategy(new RestTemplate(), new ObjectMapper(), subscriptionClient);
        ReflectionTestUtils.setField(strategy, "paymentUrl", "https://vnpay.test/pay");
        ReflectionTestUtils.setField(strategy, "queryUrl", "https://vnpay.test/query");
        ReflectionTestUtils.setField(strategy, "terminalCode", "TMNCODE");
        ReflectionTestUtils.setField(strategy, "hashSecret", "HASH_SECRET");
        ReflectionTestUtils.setField(strategy, "locale", "vn");
    }

    @Test
    void createsAStandardsCompliantSignedPaymentUrl() {
        PaymentResponse response = strategy.createPaymentLink(PaymentRequest.builder()
                .paymentCode(2026101201L)
                .amount(499000L)
                .description("Nâng cấp Ultra")
                .returnUrl("https://merchant.test/payment/result")
                .cancelUrl("https://merchant.test/payment/cancel")
                .build());

        assertEquals("VNPAY", strategy.getProviderName());
        assertEquals("PENDING", response.getStatus());
        assertTrue(response.getPaymentUrl().startsWith("https://vnpay.test/pay?"));
        assertTrue(response.getPaymentUrl().contains("vnp_Amount=49900000"));
        assertTrue(response.getPaymentUrl().contains("vnp_TxnRef=2026101201"));
        assertTrue(response.getPaymentUrl().matches(".*vnp_SecureHash=[0-9a-f]{128}$"));
    }

    @Test
    void rejectsCallbackWithInvalidSignature() {
        assertThrows(AppException.class, () -> strategy.verifyWebhook(
                "{\"vnp_TxnRef\":\"2026101201\",\"vnp_ResponseCode\":\"00\",\"vnp_TransactionStatus\":\"00\",\"vnp_SecureHash\":\"invalid\"}",
                null));
    }
}
