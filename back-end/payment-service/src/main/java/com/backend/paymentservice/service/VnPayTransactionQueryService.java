package com.backend.paymentservice.service;

import com.backend.paymentservice.exception.AppException;
import com.backend.paymentservice.exception.ErrorCode;
import com.backend.paymentservice.security.PaymentSignatureUtils;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;

import java.time.Clock;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.format.ResolverStyle;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

@Service
public class VnPayTransactionQueryService {

    private static final DateTimeFormatter VNPAY_TIME = DateTimeFormatter.ofPattern("uuuuMMddHHmmss")
            .withResolverStyle(ResolverStyle.STRICT);
    private static final ZoneId VNPAY_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");

    private final RestTemplate restTemplate;
    private final ObjectMapper objectMapper;
    private final Clock clock;

    @Value("${vnpay.query-url:${VNPAY_QUERY_URL:https://sandbox.vnpayment.vn/merchant_webapi/api/transaction}}")
    private String queryUrl;

    @Value("${vnpay.tmn-code:${VNPAY_TMN_CODE:}}")
    private String terminalCode;

    @Value("${vnpay.hash-secret:${VNPAY_HASH_SECRET:}}")
    private String hashSecret;

    public VnPayTransactionQueryService(RestTemplate restTemplate, ObjectMapper objectMapper) {
        this(restTemplate, objectMapper, Clock.systemUTC());
    }

    VnPayTransactionQueryService(RestTemplate restTemplate, ObjectMapper objectMapper, Clock clock) {
        this.restTemplate = restTemplate;
        this.objectMapper = objectMapper;
        this.clock = clock;
    }

    public Map<String, Object> query(Long paymentCode, String transactionDate, String clientIp) {
        validate(paymentCode, transactionDate);
        requireConfigured();

        String requestId = UUID.randomUUID().toString().replace("-", "");
        String createDate = VNPAY_TIME.format(LocalDateTime.now(clock.withZone(VNPAY_ZONE)));
        String normalizedIp = clientIp == null || clientIp.isBlank() ? "127.0.0.1" : clientIp;
        String orderInfo = "Tra cuu giao dich " + paymentCode;
        String signatureData = String.join("|",
                requestId,
                "2.1.0",
                "querydr",
                terminalCode,
                String.valueOf(paymentCode),
                transactionDate,
                createDate,
                normalizedIp,
                orderInfo
        );

        Map<String, Object> request = new LinkedHashMap<>();
        request.put("vnp_RequestId", requestId);
        request.put("vnp_Version", "2.1.0");
        request.put("vnp_Command", "querydr");
        request.put("vnp_TmnCode", terminalCode);
        request.put("vnp_TxnRef", paymentCode);
        request.put("vnp_OrderInfo", orderInfo);
        request.put("vnp_TransactionDate", transactionDate);
        request.put("vnp_CreateDate", createDate);
        request.put("vnp_IpAddr", normalizedIp);
        request.put("vnp_SecureHash", PaymentSignatureUtils.hmacSha512(hashSecret, signatureData));

        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            String json = restTemplate.postForObject(
                    queryUrl,
                    new HttpEntity<>(request, headers),
                    String.class
            );
            Map<String, Object> response = objectMapper.readValue(json, new TypeReference<>() {});
            response.put("provider", "VNPAY");
            response.put("paymentCode", paymentCode);
            response.put("queriedTransactionDate", transactionDate);
            return response;
        } catch (Exception exception) {
            throw new AppException(ErrorCode.PAYMENT_NOT_FOUND, "Không thể tra cứu giao dịch VNPay");
        }
    }

    private void validate(Long paymentCode, String transactionDate) {
        if (paymentCode == null || paymentCode <= 0) {
            throw new IllegalArgumentException("paymentCode phải là số dương");
        }
        if (transactionDate == null || !transactionDate.matches("\\d{14}")) {
            throw new IllegalArgumentException("transactionDate phải có định dạng yyyyMMddHHmmss");
        }
        try {
            LocalDateTime.parse(transactionDate, VNPAY_TIME);
        } catch (DateTimeParseException exception) {
            throw new IllegalArgumentException("transactionDate không phải ngày giờ hợp lệ");
        }
    }

    private void requireConfigured() {
        if (terminalCode == null || terminalCode.isBlank() || hashSecret == null || hashSecret.isBlank()) {
            throw new AppException(
                    ErrorCode.PAYMENT_LINK_CREATION_FAILED,
                    "VNPay sandbox credentials chưa được cấu hình"
            );
        }
    }
}
