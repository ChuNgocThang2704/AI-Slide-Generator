package com.backend.paymentservice.controller;

import com.backend.paymentservice.dto.response.PaymentWebhookResult;
import com.backend.paymentservice.service.ReliablePaymentWebhookService;
import org.junit.jupiter.api.Test;
import org.springframework.http.ResponseEntity;

import java.time.Instant;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class ReliablePaymentWebhookControllerTest {

    private final ReliablePaymentWebhookService service = mock(ReliablePaymentWebhookService.class);
    private final ReliablePaymentWebhookController controller = new ReliablePaymentWebhookController(service);

    @Test
    void forwardsMomoPayloadAndSignatureHeader() {
        PaymentWebhookResult result = result(false);
        when(service.processMomo("payload", "signature")).thenReturn(result);

        ResponseEntity<PaymentWebhookResult> response = controller.receiveMomo("payload", "signature");

        assertEquals(200, response.getStatusCode().value());
        assertEquals(result, response.getBody());
    }

    private PaymentWebhookResult result(boolean duplicate) {
        return new PaymentWebhookResult(
                "MOMO",
                "transaction-1",
                1001L,
                "SUCCESS",
                duplicate,
                true,
                Instant.parse("2026-10-12T10:15:30Z")
        );
    }
}
