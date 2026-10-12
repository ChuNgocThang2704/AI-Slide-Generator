package com.backend.paymentservice.strategy.impl;

import com.backend.paymentservice.client.SubscriptionClient;
import com.backend.paymentservice.dto.request.PaymentRequest;
import com.backend.paymentservice.dto.response.PaymentResponse;
import com.backend.paymentservice.exception.AppException;
import com.backend.paymentservice.exception.ErrorCode;
import com.backend.paymentservice.security.PaymentSignatureUtils;
import com.backend.paymentservice.strategy.PaymentStrategy;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestTemplate;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

@Component
@RequiredArgsConstructor
@Slf4j
public class MomoPaymentStrategy implements PaymentStrategy {

    private static final String PROVIDER = "MOMO";
    private static final String CREATE_PATH = "/v2/gateway/api/create";
    private static final String QUERY_PATH = "/v2/gateway/api/query";

    private final RestTemplate restTemplate;
    private final ObjectMapper objectMapper;
    private final SubscriptionClient subscriptionClient;

    @Value("${momo.endpoint:${MOMO_ENDPOINT:https://test-payment.momo.vn}}")
    private String endpoint;

    @Value("${momo.partner-code:${MOMO_PARTNER_CODE:}}")
    private String partnerCode;

    @Value("${momo.access-key:${MOMO_ACCESS_KEY:}}")
    private String accessKey;

    @Value("${momo.secret-key:${MOMO_SECRET_KEY:}}")
    private String secretKey;

    @Value("${momo.ipn-url:${MOMO_IPN_URL:}}")
    private String defaultIpnUrl;

    @Override
    public String getProviderName() {
        return PROVIDER;
    }

    @Override
    public PaymentResponse createPaymentLink(PaymentRequest request) {
        requireConfigured();
        String requestId = request.getPaymentCode() + "-" + UUID.randomUUID();
        String orderId = String.valueOf(request.getPaymentCode());
        String ipnUrl = defaultIpnUrl == null || defaultIpnUrl.isBlank()
                ? request.getReturnUrl() : defaultIpnUrl;

        Map<String, Object> signed = new LinkedHashMap<>();
        signed.put("accessKey", accessKey);
        signed.put("amount", String.valueOf(request.getAmount()));
        signed.put("extraData", "");
        signed.put("ipnUrl", ipnUrl);
        signed.put("orderId", orderId);
        signed.put("orderInfo", request.getDescription());
        signed.put("partnerCode", partnerCode);
        signed.put("redirectUrl", request.getReturnUrl());
        signed.put("requestId", requestId);
        signed.put("requestType", "captureWallet");

        Map<String, Object> body = new LinkedHashMap<>(signed);
        body.remove("accessKey");
        body.put("lang", "vi");
        body.put("signature", PaymentSignatureUtils.hmacSha256(
                secretKey, PaymentSignatureUtils.canonicalQuery(signed, false)));

        try {
            Map<String, Object> response = post(CREATE_PATH, body);
            int resultCode = number(response.get("resultCode")).intValue();
            if (resultCode != 0) {
                throw new AppException(ErrorCode.PAYMENT_LINK_CREATION_FAILED,
                        "MoMo từ chối giao dịch: " + response.getOrDefault("message", resultCode));
            }
            return PaymentResponse.builder()
                    .paymentCode(request.getPaymentCode())
                    .paymentUrl(string(response.get("payUrl")))
                    .paymentLinkId(string(response.get("requestId")))
                    .clientSecret(string(response.get("deeplink")))
                    .status("PENDING")
                    .build();
        } catch (AppException exception) {
            throw exception;
        } catch (Exception exception) {
            log.error("[momo-strategy] Không thể tạo giao dịch {}", orderId, exception);
            throw new AppException(ErrorCode.PAYMENT_LINK_CREATION_FAILED, exception.getMessage());
        }
    }

    @Override
    public Map<String, Object> verifyWebhook(String payload, String sigHeader) {
        requireConfigured();
        try {
            Map<String, Object> webhook = objectMapper.readValue(payload, new TypeReference<>() {});
            String suppliedSignature = string(webhook.get("signature"));
            Map<String, Object> signed = new LinkedHashMap<>();
            for (String key : new String[]{"accessKey", "amount", "extraData", "message", "orderId",
                    "orderInfo", "orderType", "partnerCode", "payType", "requestId", "responseTime",
                    "resultCode", "transId"}) {
                signed.put(key, "accessKey".equals(key) ? accessKey : webhook.getOrDefault(key, ""));
            }
            String expected = PaymentSignatureUtils.hmacSha256(
                    secretKey, PaymentSignatureUtils.canonicalQuery(signed, false));
            if (!PaymentSignatureUtils.constantTimeEquals(expected, suppliedSignature)) {
                throw new AppException(ErrorCode.INVALID_WEBHOOK_SIGNATURE, "Chữ ký webhook MoMo không hợp lệ");
            }

            Long paymentCode = Long.valueOf(string(webhook.get("orderId")));
            boolean success = number(webhook.get("resultCode")).intValue() == 0;
            if (success) notifySubscription(paymentCode);
            return Map.of("success", success, "paymentCode", paymentCode, "provider", PROVIDER);
        } catch (AppException exception) {
            throw exception;
        } catch (Exception exception) {
            throw new AppException(ErrorCode.INVALID_WEBHOOK_SIGNATURE, "Webhook MoMo không hợp lệ");
        }
    }

    @Override
    public Map<String, Object> getPaymentLinkInformation(Long paymentCode) {
        requireConfigured();
        String requestId = paymentCode + "-query-" + UUID.randomUUID();
        Map<String, Object> signed = new LinkedHashMap<>();
        signed.put("accessKey", accessKey);
        signed.put("orderId", String.valueOf(paymentCode));
        signed.put("partnerCode", partnerCode);
        signed.put("requestId", requestId);

        Map<String, Object> body = new LinkedHashMap<>(signed);
        body.remove("accessKey");
        body.put("lang", "vi");
        body.put("signature", PaymentSignatureUtils.hmacSha256(
                secretKey, PaymentSignatureUtils.canonicalQuery(signed, false)));
        try {
            Map<String, Object> response = post(QUERY_PATH, body);
            response.put("provider", PROVIDER);
            response.put("paymentCode", paymentCode);
            return response;
        } catch (Exception exception) {
            throw new AppException(ErrorCode.PAYMENT_NOT_FOUND, exception.getMessage());
        }
    }

    @Override
    public Map<String, Object> cancelPaymentLink(Long paymentCode, String reason) {
        return Map.of(
                "provider", PROVIDER,
                "paymentCode", paymentCode,
                "status", "CANCEL_NOT_SUPPORTED",
                "reason", reason == null ? "MoMo không hỗ trợ hủy payment URL đã tạo" : reason
        );
    }

    private Map<String, Object> post(String path, Map<String, Object> body) throws Exception {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        String json = restTemplate.postForObject(endpoint + path, new HttpEntity<>(body, headers), String.class);
        return objectMapper.readValue(json, new TypeReference<>() {});
    }

    private void notifySubscription(Long paymentCode) {
        try {
            subscriptionClient.notifyPaymentSuccess(paymentCode);
        } catch (Exception exception) {
            log.error("[momo-strategy] Thanh toán thành công nhưng chưa đồng bộ được order {}", paymentCode, exception);
        }
    }

    private void requireConfigured() {
        if (partnerCode == null || partnerCode.isBlank()
                || accessKey == null || accessKey.isBlank()
                || secretKey == null || secretKey.isBlank()) {
            throw new AppException(ErrorCode.PAYMENT_LINK_CREATION_FAILED, "MoMo sandbox credentials chưa được cấu hình");
        }
    }

    private Number number(Object value) {
        if (value instanceof Number number) return number;
        try {
            return Long.parseLong(string(value));
        } catch (Exception exception) {
            return -1;
        }
    }

    private String string(Object value) {
        return value == null ? "" : String.valueOf(value);
    }
}
