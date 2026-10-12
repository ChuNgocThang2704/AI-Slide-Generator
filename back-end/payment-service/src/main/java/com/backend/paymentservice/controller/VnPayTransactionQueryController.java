package com.backend.paymentservice.controller;

import com.backend.paymentservice.dto.response.ApiResponse;
import com.backend.paymentservice.service.VnPayTransactionQueryService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.constraints.Pattern;
import lombok.RequiredArgsConstructor;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/v2/providers/vnpay/payments")
@RequiredArgsConstructor
@Validated
public class VnPayTransactionQueryController {

    private final VnPayTransactionQueryService queryService;

    @GetMapping("/{paymentCode}/query")
    public ApiResponse<Map<String, Object>> query(
            @PathVariable Long paymentCode,
            @RequestParam
            @Pattern(regexp = "\\d{14}", message = "transactionDate phải có định dạng yyyyMMddHHmmss")
            String transactionDate,
            HttpServletRequest request) {
        return ApiResponse.<Map<String, Object>>builder()
                .data(queryService.query(paymentCode, transactionDate, request.getRemoteAddr()))
                .build();
    }
}
