package com.backend.paymentservice.controller;

import com.backend.paymentservice.dto.request.PaymentRequest;
import com.backend.paymentservice.dto.response.ApiResponse;
import com.backend.paymentservice.dto.response.PaymentProviderResponse;
import com.backend.paymentservice.dto.response.PaymentResponse;
import com.backend.paymentservice.exception.AppException;
import com.backend.paymentservice.strategy.PaymentStrategy;
import com.backend.paymentservice.strategy.PaymentStrategyFactory;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

@RestController
@RequestMapping("/v2")
@RequiredArgsConstructor
public class PaymentProviderController {

    private final PaymentStrategyFactory strategyFactory;
    private final List<PaymentStrategy> strategies;
    private final ObjectMapper objectMapper;

    @GetMapping("/providers")
    public ApiResponse<List<PaymentProviderResponse>> getProviders() {
        List<PaymentProviderResponse> providers = strategies.stream()
                .map(this::describe)
                .sorted(Comparator.comparing(PaymentProviderResponse::getCode))
                .toList();
        return ApiResponse.<List<PaymentProviderResponse>>builder().data(providers).build();
    }

    @PostMapping("/providers/{provider}/payments")
    public ApiResponse<PaymentResponse> createPayment(
            @PathVariable String provider,
            @Valid @RequestBody PaymentRequest request) {
        PaymentResponse payment = strategyFactory.getStrategy(provider).createPaymentLink(request);
        return ApiResponse.<PaymentResponse>builder().data(payment).build();
    }

    @GetMapping("/providers/{provider}/payments/{paymentCode}")
    public ApiResponse<Map<String, Object>> getPayment(
            @PathVariable String provider,
            @PathVariable Long paymentCode) {
        Map<String, Object> payment = strategyFactory.getStrategy(provider)
                .getPaymentLinkInformation(paymentCode);
        return ApiResponse.<Map<String, Object>>builder().data(payment).build();
    }

    @PostMapping("/providers/{provider}/payments/{paymentCode}/cancel")
    public ApiResponse<Map<String, Object>> cancelPayment(
            @PathVariable String provider,
            @PathVariable Long paymentCode,
            @RequestParam(required = false) String reason) {
        Map<String, Object> result = strategyFactory.getStrategy(provider)
                .cancelPaymentLink(paymentCode, reason);
        return ApiResponse.<Map<String, Object>>builder().data(result).build();
    }

    @PostMapping("/webhooks/{provider}")
    public ResponseEntity<Map<String, Object>> receiveWebhook(
            @PathVariable String provider,
            @RequestBody String payload,
            @RequestHeader Map<String, String> headers) {
        String signature = signatureHeader(provider, headers);
        return ResponseEntity.ok(strategyFactory.getStrategy(provider).verifyWebhook(payload, signature));
    }

    @GetMapping("/webhooks/vnpay")
    public ResponseEntity<Map<String, String>> receiveVnPayIpn(
            @RequestParam Map<String, String> parameters) {
        try {
            String payload = objectMapper.writeValueAsString(parameters);
            strategyFactory.getStrategy("VNPAY").verifyWebhook(payload, parameters.get("vnp_SecureHash"));
            return ResponseEntity.ok(Map.of("RspCode", "00", "Message", "Confirm Success"));
        } catch (AppException exception) {
            return ResponseEntity.ok(Map.of("RspCode", "97", "Message", "Invalid Signature"));
        } catch (Exception exception) {
            return ResponseEntity.ok(Map.of("RspCode", "99", "Message", "Unknown Error"));
        }
    }

    private PaymentProviderResponse describe(PaymentStrategy strategy) {
        String code = strategy.getProviderName().toUpperCase(Locale.ROOT);
        return switch (code) {
            case "MOMO" -> descriptor(code, "MoMo", "VND", true, true, false, "POST");
            case "VNPAY" -> descriptor(code, "VNPay", "VND", true, true, false, "GET");
            case "PAYOS" -> descriptor(code, "PayOS", "VND", true, true, true, "POST");
            case "STRIPE" -> descriptor(code, "Stripe", "USD/VND", true, true, true, "POST");
            default -> descriptor(code, code, "UNKNOWN", true, true, false, "POST");
        };
    }

    private PaymentProviderResponse descriptor(
            String code,
            String displayName,
            String currency,
            boolean createSupported,
            boolean querySupported,
            boolean cancelSupported,
            String webhookMethod) {
        return PaymentProviderResponse.builder()
                .code(code)
                .displayName(displayName)
                .currency(currency)
                .createSupported(createSupported)
                .querySupported(querySupported)
                .cancelSupported(cancelSupported)
                .webhookMethod(webhookMethod)
                .webhookPath("/api/payment/v2/webhooks/" + code.toLowerCase(Locale.ROOT))
                .build();
    }

    private String signatureHeader(String provider, Map<String, String> headers) {
        Map<String, String> normalized = new LinkedHashMap<>();
        headers.forEach((key, value) -> normalized.put(key.toLowerCase(Locale.ROOT), value));
        return switch (provider.toUpperCase(Locale.ROOT)) {
            case "STRIPE" -> normalized.get("stripe-signature");
            case "PAYOS" -> normalized.get("x-payos-signature");
            case "MOMO" -> normalized.get("x-momo-signature");
            case "VNPAY" -> normalized.get("x-vnpay-signature");
            default -> normalized.get("x-payment-signature");
        };
    }
}
