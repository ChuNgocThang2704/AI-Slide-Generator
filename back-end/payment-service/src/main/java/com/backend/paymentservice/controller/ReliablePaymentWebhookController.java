package com.backend.paymentservice.controller;

import com.backend.paymentservice.dto.response.PaymentWebhookResult;
import com.backend.paymentservice.service.ReliablePaymentWebhookService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/v2/webhook-events")
@RequiredArgsConstructor
public class ReliablePaymentWebhookController {

    private final ReliablePaymentWebhookService webhookService;

    @PostMapping("/momo")
    public ResponseEntity<PaymentWebhookResult> receiveMomo(
            @RequestBody String payload,
            @RequestHeader(value = "X-Momo-Signature", required = false) String signature) {
        return ResponseEntity.ok(webhookService.processMomo(payload, signature));
    }
}
