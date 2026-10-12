package com.backend.paymentservice.controller;

import com.backend.paymentservice.dto.response.PaymentWebhookResult;
import com.backend.paymentservice.exception.AppException;
import com.backend.paymentservice.service.ReliablePaymentWebhookService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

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

    @GetMapping("/vnpay")
    public ResponseEntity<Map<String, String>> receiveVnPay(
            @RequestParam Map<String, String> parameters) {
        try {
            PaymentWebhookResult result = webhookService.processVnPay(parameters);
            return ResponseEntity.ok(Map.of(
                    "RspCode", "00",
                    "Message", result.duplicate() ? "Order already confirmed" : "Confirm Success"
            ));
        } catch (AppException exception) {
            return ResponseEntity.ok(Map.of(
                    "RspCode", "97",
                    "Message", "Invalid Signature"
            ));
        } catch (Exception exception) {
            return ResponseEntity.ok(Map.of(
                    "RspCode", "99",
                    "Message", "Unknown Error"
            ));
        }
    }
}
