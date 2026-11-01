package com.backend.subscriptionservice.client;

import com.backend.subscriptionservice.dto.request.PaymentCreateRequest;
import com.backend.subscriptionservice.dto.response.ApiResponse;
import com.backend.subscriptionservice.dto.response.PaymentCreateResponse;
import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import java.util.Map;

@FeignClient(
        name = "payment-service",
        url = "${app.payment-service.url:http://localhost:8085/api/payment}"
)
public interface PaymentClient {

    @PostMapping("/create")
    ApiResponse<PaymentCreateResponse> createPaymentLink(@RequestBody PaymentCreateRequest request);

    @GetMapping("/{paymentCode}")
    ApiResponse<Map<String, Object>> getPaymentLinkInformation(
            @PathVariable("paymentCode") Long paymentCode,
            @RequestParam("provider") String provider,
            @RequestHeader("Authorization") String authorization);

    @GetMapping("/internal/{paymentCode}")
    ApiResponse<Map<String, Object>> getPaymentLinkInformationInternal(
            @PathVariable("paymentCode") Long paymentCode,
            @RequestParam("provider") String provider,
            @RequestHeader("X-Payment-Callback-Secret") String callbackSecret);
}
