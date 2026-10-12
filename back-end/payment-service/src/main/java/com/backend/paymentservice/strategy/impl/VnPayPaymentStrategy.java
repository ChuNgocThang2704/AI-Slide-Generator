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

import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

@Component
@RequiredArgsConstructor
@Slf4j
public class VnPayPaymentStrategy implements PaymentStrategy {

    private static final String PROVIDER = "VNPAY";
    private static final DateTimeFormatter VNPAY_TIME = DateTimeFormatter.ofPattern("yyyyMMddHHmmss");

    private final RestTemplate restTemplate;
    private final ObjectMapper objectMapper;
    private final SubscriptionClient subscriptionClient;

    @Value("${vnpay.payment-url:${VNPAY_PAYMENT_URL:https://sandbox.vnpayment.vn/paymentv2/vpcpay.html}}")
    private String paymentUrl;

    @Value("${vnpay.query-url:${VNPAY_QUERY_URL:https://sandbox.vnpayment.vn/merchant_webapi/api/transaction}}")
    private String queryUrl;

    @Value("${vnpay.tmn-code:${VNPAY_TMN_CODE:}}")
    private String terminalCode;

    @Value("${vnpay.hash-secret:${VNPAY_HASH_SECRET:}}")
    private String hashSecret;

    @Value("${vnpay.locale:vn}")
    private String locale;

    @Override
    public String getProviderName() {
        return PROVIDER;
    }

    @Override
    public PaymentResponse createPaymentLink(PaymentRequest request) {
        requireConfigured();
        ZonedDateTime now = ZonedDateTime.now(java.time.ZoneId.of("Asia/Ho_Chi_Minh"));
        Map<String, Object> parameters = new LinkedHashMap<>();
        parameters.put("vnp_Amount", request.getAmount() * 100L);
        parameters.put("vnp_Command", "pay");
        parameters.put("vnp_CreateDate", VNPAY_TIME.format(now));
        parameters.put("vnp_CurrCode", "VND");
        parameters.put("vnp_ExpireDate", VNPAY_TIME.format(now.plusMinutes(15)));
        parameters.put("vnp_IpAddr", "127.0.0.1");
        parameters.put("vnp_Locale", locale);
        parameters.put("vnp_OrderInfo", request.getDescription());
        parameters.put("vnp_OrderType", "other");
        parameters.put("vnp_ReturnUrl", request.getReturnUrl());
        parameters.put("vnp_TmnCode", terminalCode);
        parameters.put("vnp_TxnRef", request.getPaymentCode());
        parameters.put("vnp_Version", "2.1.0");

        String canonical = PaymentSignatureUtils.canonicalQuery(parameters, true);
        String secureHash = PaymentSignatureUtils.hmacSha512(hashSecret, canonical);
        return PaymentResponse.builder()
                .paymentCode(request.getPaymentCode())
                .paymentUrl(paymentUrl + "?" + canonical + "&vnp_SecureHash=" + secureHash)
                .paymentLinkId(String.valueOf(request.getPaymentCode()))
                .status("PENDING")
                .build();
    }

    @Override
    public Map<String, Object> verifyWebhook(String payload, String sigHeader) {
        requireConfigured();
        try {
            Map<String, Object> callback = objectMapper.readValue(payload, new TypeReference<>() {});
            String suppliedHash = firstNonBlank(
                    sigHeader,
                    string(callback.remove("vnp_SecureHash"))
            );
            callback.remove("vnp_SecureHashType");
            String expectedHash = PaymentSignatureUtils.hmacSha512(
                    hashSecret, PaymentSignatureUtils.canonicalQuery(callback, true));
            if (!PaymentSignatureUtils.constantTimeEquals(expectedHash, suppliedHash)) {
                throw new AppException(ErrorCode.INVALID_WEBHOOK_SIGNATURE, "Chữ ký webhook VNPay không hợp lệ");
            }

            Long paymentCode = Long.valueOf(string(callback.get("vnp_TxnRef")));
            boolean success = "00".equals(string(callback.get("vnp_ResponseCode")))
                    && "00".equals(string(callback.get("vnp_TransactionStatus")));
            if (success) notifySubscription(paymentCode);

            Map<String, Object> result = new LinkedHashMap<>();
            result.put("success", success);
            result.put("paymentCode", paymentCode);
            result.put("transactionNo", callback.get("vnp_TransactionNo"));
            result.put("provider", PROVIDER);
            return result;
        } catch (AppException exception) {
            throw exception;
        } catch (Exception exception) {
            throw new AppException(ErrorCode.INVALID_WEBHOOK_SIGNATURE, "Webhook VNPay không hợp lệ");
        }
    }

    @Override
    public Map<String, Object> getPaymentLinkInformation(Long paymentCode) {
        requireConfigured();
        ZonedDateTime now = ZonedDateTime.now(java.time.ZoneId.of("Asia/Ho_Chi_Minh"));
        String requestId = UUID.randomUUID().toString().replace("-", "");
        String createDate = VNPAY_TIME.format(now);
        String transactionDate = String.valueOf(paymentCode);
        String orderInfo = "Tra cuu giao dich " + paymentCode;

        String signatureData = String.join("|", requestId, "2.1.0", "querydr", terminalCode,
                String.valueOf(paymentCode), transactionDate, createDate, "127.0.0.1", orderInfo);

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("vnp_RequestId", requestId);
        body.put("vnp_Version", "2.1.0");
        body.put("vnp_Command", "querydr");
        body.put("vnp_TmnCode", terminalCode);
        body.put("vnp_TxnRef", paymentCode);
        body.put("vnp_OrderInfo", orderInfo);
        body.put("vnp_TransactionDate", transactionDate);
        body.put("vnp_CreateDate", createDate);
        body.put("vnp_IpAddr", "127.0.0.1");
        body.put("vnp_SecureHash", PaymentSignatureUtils.hmacSha512(hashSecret, signatureData));

        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            String json = restTemplate.postForObject(queryUrl, new HttpEntity<>(body, headers), String.class);
            Map<String, Object> response = objectMapper.readValue(json, new TypeReference<>() {});
            response.put("provider", PROVIDER);
            response.put("paymentCode", paymentCode);
            return response;
        } catch (Exception exception) {
            log.error("[vnpay-strategy] Không thể tra cứu giao dịch {}", paymentCode, exception);
            throw new AppException(ErrorCode.PAYMENT_NOT_FOUND, exception.getMessage());
        }
    }

    @Override
    public Map<String, Object> cancelPaymentLink(Long paymentCode, String reason) {
        return Map.of(
                "provider", PROVIDER,
                "paymentCode", paymentCode,
                "status", "CANCEL_NOT_SUPPORTED",
                "reason", reason == null ? "VNPay không hỗ trợ hủy payment URL đã tạo" : reason
        );
    }

    private void notifySubscription(Long paymentCode) {
        try {
            subscriptionClient.notifyPaymentSuccess(paymentCode);
        } catch (Exception exception) {
            log.error("[vnpay-strategy] Thanh toán thành công nhưng chưa đồng bộ được order {}", paymentCode, exception);
        }
    }

    private void requireConfigured() {
        if (terminalCode == null || terminalCode.isBlank() || hashSecret == null || hashSecret.isBlank()) {
            throw new AppException(ErrorCode.PAYMENT_LINK_CREATION_FAILED, "VNPay sandbox credentials chưa được cấu hình");
        }
    }

    private String firstNonBlank(String first, String second) {
        return first != null && !first.isBlank() ? first : second;
    }

    private String string(Object value) {
        return value == null ? "" : String.valueOf(value);
    }
}
