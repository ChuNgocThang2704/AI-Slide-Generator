package com.backend.paymentservice.controller;

import com.backend.paymentservice.dto.response.PaymentWebhookResult;
import com.backend.paymentservice.exception.AppException;
import com.backend.paymentservice.exception.ErrorCode;
import com.backend.paymentservice.service.ReliablePaymentWebhookService;
import org.junit.jupiter.api.Test;
import org.springframework.http.ResponseEntity;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;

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

    @Test
    void returnsAlreadyConfirmedForDuplicateVnPayEvent() {
        Map<String, String> parameters = new LinkedHashMap<>();
        parameters.put("vnp_TxnRef", "1001");
        when(service.processVnPay(parameters)).thenReturn(result(true));

        ResponseEntity<Map<String, String>> response = controller.receiveVnPay(parameters);

        assertEquals("00", response.getBody().get("RspCode"));
        assertEquals("Order already confirmed", response.getBody().get("Message"));
    }

    @Test
    void usesVnPaySignatureErrorProtocol() {
        Map<String, String> parameters = Map.of("vnp_TxnRef", "1001");
        when(service.processVnPay(parameters)).thenThrow(
                new AppException(ErrorCode.INVALID_WEBHOOK_SIGNATURE)
        );

        ResponseEntity<Map<String, String>> response = controller.receiveVnPay(parameters);

        assertEquals(200, response.getStatusCode().value());
        assertEquals("97", response.getBody().get("RspCode"));
        assertEquals("Invalid Signature", response.getBody().get("Message"));
    }

    private PaymentWebhookResult result(boolean duplicate) {
        return new PaymentWebhookResult(
                "VNPAY",
                "transaction-1",
                1001L,
                "SUCCESS",
                duplicate,
                true,
                Instant.parse("2026-10-12T10:15:30Z")
        );
    }
}
