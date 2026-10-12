package com.backend.paymentservice.controller;

import com.backend.paymentservice.dto.response.ApiResponse;
import com.backend.paymentservice.dto.response.PaymentProviderReadinessResponse;
import com.backend.paymentservice.service.PaymentProviderReadinessService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/v2/readiness")
@RequiredArgsConstructor
public class PaymentReadinessController {

    private final PaymentProviderReadinessService readinessService;

    @GetMapping
    public ApiResponse<List<PaymentProviderReadinessResponse>> getAll() {
        return ApiResponse.<List<PaymentProviderReadinessResponse>>builder()
                .data(readinessService.getAll())
                .build();
    }

    @GetMapping("/{provider}")
    public ApiResponse<PaymentProviderReadinessResponse> getOne(@PathVariable String provider) {
        return ApiResponse.<PaymentProviderReadinessResponse>builder()
                .data(readinessService.getOne(provider))
                .build();
    }
}
