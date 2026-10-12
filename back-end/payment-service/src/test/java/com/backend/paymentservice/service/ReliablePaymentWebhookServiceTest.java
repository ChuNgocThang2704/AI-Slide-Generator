package com.backend.paymentservice.service;

import com.backend.paymentservice.client.SubscriptionClient;
import com.backend.paymentservice.dto.response.PaymentWebhookResult;
import com.backend.paymentservice.exception.AppException;
import com.backend.paymentservice.security.PaymentSignatureUtils;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.LinkedHashMap;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

class ReliablePaymentWebhookServiceTest {

    private static final String MOMO_ACCESS_KEY = "momo-access";
    private static final String MOMO_SECRET = "momo-secret";
    private static final String VNPAY_SECRET = "vnpay-secret";
    private static final Instant NOW = Instant.parse("2026-10-12T10:15:30Z");

    private SubscriptionClient subscriptionClient;
    private ReliablePaymentWebhookService service;

    @BeforeEach
    void setUp() {
        subscriptionClient = mock(SubscriptionClient.class);
        Clock clock = Clock.fixed(NOW, ZoneOffset.UTC);
        PaymentWebhookEventRegistry registry = new PaymentWebhookEventRegistry(
                clock,
                Duration.ofHours(24),
                100
        );
        service = new ReliablePaymentWebhookService(
                new ObjectMapper(),
                subscriptionClient,
                registry,
                clock
        );
        ReflectionTestUtils.setField(service, "momoAccessKey", MOMO_ACCESS_KEY);
        ReflectionTestUtils.setField(service, "momoSecretKey", MOMO_SECRET);
        ReflectionTestUtils.setField(service, "vnPayHashSecret", VNPAY_SECRET);
    }

    @Test
    void processesSuccessfulMomoEventOnlyOnce() throws Exception {
        Map<String, Object> callback = momoCallback(0, "momo-transaction-1");
        String signature = momoSignature(callback);
        String payload = new ObjectMapper().writeValueAsString(callback);

        PaymentWebhookResult first = service.processMomo(payload, signature);
        PaymentWebhookResult repeated = service.processMomo(payload, signature);

        assertEquals("SUCCESS", first.status());
        assertTrue(first.subscriptionNotified());
        assertFalse(first.duplicate());
        assertTrue(repeated.duplicate());
        verify(subscriptionClient, times(1)).notifyPaymentSuccess(202610120001L);
    }

    @Test
    void rejectsMomoEventWithInvalidSignature() throws Exception {
        String payload = new ObjectMapper().writeValueAsString(momoCallback(0, "momo-transaction-2"));

        assertThrows(AppException.class, () -> service.processMomo(payload, "invalid"));

        verify(subscriptionClient, never()).notifyPaymentSuccess(202610120001L);
    }

    @Test
    void recordsFailedMomoEventWithoutNotifyingSubscription() throws Exception {
        Map<String, Object> callback = momoCallback(1006, "momo-transaction-3");
        String payload = new ObjectMapper().writeValueAsString(callback);

        PaymentWebhookResult result = service.processMomo(payload, momoSignature(callback));

        assertEquals("FAILED", result.status());
        assertFalse(result.subscriptionNotified());
        verify(subscriptionClient, never()).notifyPaymentSuccess(202610120001L);
    }

    @Test
    void processesSuccessfulVnPayEventOnlyOnce() {
        Map<String, String> callback = vnPayCallback("00", "00", "vnp-transaction-1");
        signVnPay(callback);

        PaymentWebhookResult first = service.processVnPay(callback);
        PaymentWebhookResult repeated = service.processVnPay(callback);

        assertEquals("SUCCESS", first.status());
        assertTrue(repeated.duplicate());
        verify(subscriptionClient, times(1)).notifyPaymentSuccess(202610120001L);
    }

    @Test
    void mapsUnfinishedVnPayTransactionToPending() {
        Map<String, String> callback = vnPayCallback("00", "01", "vnp-transaction-2");
        signVnPay(callback);

        PaymentWebhookResult result = service.processVnPay(callback);

        assertEquals("PENDING", result.status());
        assertFalse(result.subscriptionNotified());
        verify(subscriptionClient, never()).notifyPaymentSuccess(202610120001L);
    }

    @Test
    void rejectsVnPayEventWithInvalidSignature() {
        Map<String, String> callback = vnPayCallback("00", "00", "vnp-transaction-3");
        callback.put("vnp_SecureHash", "invalid");

        assertThrows(AppException.class, () -> service.processVnPay(callback));

        verify(subscriptionClient, never()).notifyPaymentSuccess(202610120001L);
    }

    private Map<String, Object> momoCallback(int resultCode, String transactionId) {
        Map<String, Object> callback = new LinkedHashMap<>();
        callback.put("amount", "99000");
        callback.put("extraData", "");
        callback.put("message", resultCode == 0 ? "Successful." : "Transaction failed");
        callback.put("orderId", "202610120001");
        callback.put("orderInfo", "Premium subscription");
        callback.put("orderType", "momo_wallet");
        callback.put("partnerCode", "MOMO_TEST");
        callback.put("payType", "qr");
        callback.put("requestId", "request-1");
        callback.put("responseTime", "1791800130000");
        callback.put("resultCode", resultCode);
        callback.put("transId", transactionId);
        return callback;
    }

    private String momoSignature(Map<String, Object> callback) {
        Map<String, Object> signed = new LinkedHashMap<>();
        for (String key : new String[]{"accessKey", "amount", "extraData", "message", "orderId",
                "orderInfo", "orderType", "partnerCode", "payType", "requestId", "responseTime",
                "resultCode", "transId"}) {
            signed.put(key, "accessKey".equals(key)
                    ? MOMO_ACCESS_KEY : callback.getOrDefault(key, ""));
        }
        return PaymentSignatureUtils.hmacSha256(
                MOMO_SECRET,
                PaymentSignatureUtils.canonicalQuery(signed, false)
        );
    }

    private Map<String, String> vnPayCallback(
            String responseCode,
            String transactionStatus,
            String transactionNumber) {
        Map<String, String> callback = new LinkedHashMap<>();
        callback.put("vnp_Amount", "9900000");
        callback.put("vnp_BankCode", "NCB");
        callback.put("vnp_ResponseCode", responseCode);
        callback.put("vnp_TransactionNo", transactionNumber);
        callback.put("vnp_TransactionStatus", transactionStatus);
        callback.put("vnp_TxnRef", "202610120001");
        return callback;
    }

    private void signVnPay(Map<String, String> callback) {
        callback.put("vnp_SecureHash", PaymentSignatureUtils.hmacSha512(
                VNPAY_SECRET,
                PaymentSignatureUtils.canonicalQuery(new LinkedHashMap<>(callback), true)
        ));
    }
}
