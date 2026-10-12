package com.backend.paymentservice.strategy.impl;

import com.backend.paymentservice.client.SubscriptionClient;
import com.backend.paymentservice.dto.request.PaymentRequest;
import com.backend.paymentservice.dto.response.ApiResponse;
import com.backend.paymentservice.dto.response.PaymentResponse;
import com.backend.paymentservice.exception.AppException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestTemplate;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

class MomoPaymentStrategyTest {

    private MomoPaymentStrategy strategy;
    private MockRestServiceServer server;

    @BeforeEach
    void setUp() {
        RestTemplate restTemplate = new RestTemplate();
        server = MockRestServiceServer.createServer(restTemplate);
        SubscriptionClient subscriptionClient = orderCode -> ApiResponse.<Void>builder().build();
        strategy = new MomoPaymentStrategy(restTemplate, new ObjectMapper(), subscriptionClient);
        ReflectionTestUtils.setField(strategy, "endpoint", "https://momo.test");
        ReflectionTestUtils.setField(strategy, "partnerCode", "PARTNER");
        ReflectionTestUtils.setField(strategy, "accessKey", "ACCESS");
        ReflectionTestUtils.setField(strategy, "secretKey", "SECRET");
        ReflectionTestUtils.setField(strategy, "defaultIpnUrl", "https://merchant.test/webhook/momo");
    }

    @Test
    void createsSandboxPaymentUrlFromSuccessfulMomoResponse() {
        server.expect(requestTo("https://momo.test/v2/gateway/api/create"))
                .andExpect(method(HttpMethod.POST))
                .andRespond(withSuccess(
                        "{\"resultCode\":0,\"requestId\":\"req-1\",\"payUrl\":\"https://pay.momo.vn/test\",\"deeplink\":\"momo://test\"}",
                        org.springframework.http.MediaType.APPLICATION_JSON));

        PaymentResponse response = strategy.createPaymentLink(PaymentRequest.builder()
                .paymentCode(1001L)
                .amount(199000L)
                .description("Gói Pro")
                .returnUrl("https://merchant.test/success")
                .cancelUrl("https://merchant.test/cancel")
                .build());

        assertEquals("MOMO", strategy.getProviderName());
        assertEquals("https://pay.momo.vn/test", response.getPaymentUrl());
        assertEquals("req-1", response.getPaymentLinkId());
        assertEquals("PENDING", response.getStatus());
        server.verify();
    }

    @Test
    void rejectsUnsignedWebhook() {
        assertThrows(AppException.class, () -> strategy.verifyWebhook(
                "{\"orderId\":\"1001\",\"resultCode\":0,\"signature\":\"invalid\"}", null));
    }
}
