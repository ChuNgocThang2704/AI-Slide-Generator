package com.backend.paymentservice.service;

import com.backend.paymentservice.client.SubscriptionClient;
import com.backend.paymentservice.dto.response.PaymentWebhookResult;
import com.backend.paymentservice.exception.AppException;
import com.backend.paymentservice.exception.ErrorCode;
import com.backend.paymentservice.security.PaymentSignatureUtils;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.time.Clock;
import java.util.LinkedHashMap;
import java.util.Map;

@Service
public class ReliablePaymentWebhookService {

    private static final String SUCCESS = "SUCCESS";
    private static final String FAILED = "FAILED";
    private static final String PENDING = "PENDING";

    private final ObjectMapper objectMapper;
    private final SubscriptionClient subscriptionClient;
    private final PaymentWebhookEventRegistry eventRegistry;
    private final Clock clock;

    @Value("${momo.access-key:${MOMO_ACCESS_KEY:}}")
    private String momoAccessKey;

    @Value("${momo.secret-key:${MOMO_SECRET_KEY:}}")
    private String momoSecretKey;

    @Value("${vnpay.hash-secret:${VNPAY_HASH_SECRET:}}")
    private String vnPayHashSecret;

    public ReliablePaymentWebhookService(
            ObjectMapper objectMapper,
            SubscriptionClient subscriptionClient,
            PaymentWebhookEventRegistry eventRegistry) {
        this(objectMapper, subscriptionClient, eventRegistry, Clock.systemUTC());
    }

    ReliablePaymentWebhookService(
            ObjectMapper objectMapper,
            SubscriptionClient subscriptionClient,
            PaymentWebhookEventRegistry eventRegistry,
            Clock clock) {
        this.objectMapper = objectMapper;
        this.subscriptionClient = subscriptionClient;
        this.eventRegistry = eventRegistry;
        this.clock = clock;
    }

    public PaymentWebhookResult processMomo(String payload, String signatureHeader) {
        requireSecret(momoAccessKey, "MoMo access key");
        requireSecret(momoSecretKey, "MoMo secret key");
        try {
            Map<String, Object> callback = objectMapper.readValue(payload, new TypeReference<>() {});
            String suppliedSignature = firstNonBlank(signatureHeader, text(callback.get("signature")));
            Map<String, Object> signedValues = new LinkedHashMap<>();
            for (String key : new String[]{"accessKey", "amount", "extraData", "message", "orderId",
                    "orderInfo", "orderType", "partnerCode", "payType", "requestId", "responseTime",
                    "resultCode", "transId"}) {
                signedValues.put(key, "accessKey".equals(key)
                        ? momoAccessKey : callback.getOrDefault(key, ""));
            }
            String expected = PaymentSignatureUtils.hmacSha256(
                    momoSecretKey,
                    PaymentSignatureUtils.canonicalQuery(signedValues, false)
            );
            verifySignature(expected, suppliedSignature, "MoMo");

            Long paymentCode = positiveLong(callback.get("orderId"), "orderId");
            String eventId = firstNonBlank(text(callback.get("transId")), text(callback.get("requestId")));
            if (eventId == null || eventId.isBlank()) {
                throw invalid("Webhook MoMo thiếu transId và requestId");
            }
            String status = integer(callback.get("resultCode")) == 0 ? SUCCESS : FAILED;
            return processVerified("MOMO", eventId, paymentCode, status);
        } catch (AppException exception) {
            throw exception;
        } catch (Exception exception) {
            throw invalid("Webhook MoMo không hợp lệ");
        }
    }

    public PaymentWebhookResult processVnPay(Map<String, String> parameters) {
        requireSecret(vnPayHashSecret, "VNPay hash secret");
        if (parameters == null || parameters.isEmpty()) {
            throw invalid("Webhook VNPay không có dữ liệu");
        }
        Map<String, Object> signedValues = new LinkedHashMap<>(parameters);
        String suppliedHash = text(signedValues.remove("vnp_SecureHash"));
        signedValues.remove("vnp_SecureHashType");
        String expected = PaymentSignatureUtils.hmacSha512(
                vnPayHashSecret,
                PaymentSignatureUtils.canonicalQuery(signedValues, true)
        );
        verifySignature(expected, suppliedHash, "VNPay");

        Long paymentCode = positiveLong(parameters.get("vnp_TxnRef"), "vnp_TxnRef");
        String eventId = firstNonBlank(
                parameters.get("vnp_TransactionNo"),
                parameters.get("vnp_BankTranNo")
        );
        if (eventId == null || eventId.isBlank()) {
            throw invalid("Webhook VNPay thiếu mã giao dịch");
        }
        String status = vnPayStatus(parameters);
        return processVerified("VNPAY", eventId, paymentCode, status);
    }

    private PaymentWebhookResult processVerified(
            String provider,
            String eventId,
            Long paymentCode,
            String status) {
        String eventKey = provider + ":" + eventId;
        return eventRegistry.processOnce(eventKey, () -> {
            boolean notified = SUCCESS.equals(status);
            if (notified) {
                subscriptionClient.notifyPaymentSuccess(paymentCode);
            }
            return new PaymentWebhookResult(
                    provider,
                    eventId,
                    paymentCode,
                    status,
                    false,
                    notified,
                    clock.instant()
            );
        });
    }

    private String vnPayStatus(Map<String, String> parameters) {
        String responseCode = parameters.get("vnp_ResponseCode");
        String transactionStatus = parameters.get("vnp_TransactionStatus");
        if ("00".equals(responseCode) && "00".equals(transactionStatus)) {
            return SUCCESS;
        }
        if (transactionStatus == null || transactionStatus.isBlank()
                || "01".equals(transactionStatus) || "02".equals(transactionStatus)) {
            return PENDING;
        }
        return FAILED;
    }

    private void verifySignature(String expected, String actual, String provider) {
        if (!PaymentSignatureUtils.constantTimeEquals(expected, actual)) {
            throw invalid("Chữ ký webhook " + provider + " không hợp lệ");
        }
    }

    private void requireSecret(String value, String name) {
        if (value == null || value.isBlank()) {
            throw invalid(name + " chưa được cấu hình");
        }
    }

    private Long positiveLong(Object value, String field) {
        try {
            long parsed = Long.parseLong(text(value));
            if (parsed < 1) {
                throw new NumberFormatException("not positive");
            }
            return parsed;
        } catch (NumberFormatException exception) {
            throw invalid(field + " phải là số nguyên dương");
        }
    }

    private int integer(Object value) {
        try {
            return Integer.parseInt(text(value));
        } catch (NumberFormatException exception) {
            throw invalid("resultCode không hợp lệ");
        }
    }

    private String firstNonBlank(String first, String second) {
        return first != null && !first.isBlank() ? first : second;
    }

    private String text(Object value) {
        return value == null ? "" : String.valueOf(value);
    }

    private AppException invalid(String message) {
        return new AppException(ErrorCode.INVALID_WEBHOOK_SIGNATURE, message);
    }
}
