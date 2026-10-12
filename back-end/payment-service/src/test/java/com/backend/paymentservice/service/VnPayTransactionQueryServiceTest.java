package com.backend.paymentservice.service;

import com.backend.paymentservice.exception.AppException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestTemplate;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

class VnPayTransactionQueryServiceTest {

    private VnPayTransactionQueryService service;
    private MockRestServiceServer server;

    @BeforeEach
    void setUp() {
        RestTemplate restTemplate = new RestTemplate();
        server = MockRestServiceServer.createServer(restTemplate);
        service = new VnPayTransactionQueryService(
                restTemplate,
                new ObjectMapper(),
                Clock.fixed(Instant.parse("2026-10-12T12:00:00Z"), ZoneOffset.UTC)
        );
        ReflectionTestUtils.setField(service, "queryUrl", "https://vnpay.test/query");
        ReflectionTestUtils.setField(service, "terminalCode", "TMNCODE");
        ReflectionTestUtils.setField(service, "hashSecret", "HASH_SECRET");
    }

    @Test
    void sendsOriginalTransactionDateAndClientIpToVnPay() {
        server.expect(requestTo("https://vnpay.test/query"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(content().string(org.hamcrest.Matchers.containsString(
                        "\"vnp_TransactionDate\":\"20261012183045\"")))
                .andExpect(content().string(org.hamcrest.Matchers.containsString(
                        "\"vnp_IpAddr\":\"203.0.113.10\"")))
                .andExpect(content().string(org.hamcrest.Matchers.matchesPattern(
                        ".*\\\"vnp_SecureHash\\\":\\\"[0-9a-f]{128}\\\".*")))
                .andRespond(withSuccess(
                        "{\"vnp_ResponseCode\":\"00\",\"vnp_TransactionStatus\":\"00\"}",
                        org.springframework.http.MediaType.APPLICATION_JSON
                ));

        Map<String, Object> response = service.query(202610120001L, "20261012183045", "203.0.113.10");

        assertEquals("VNPAY", response.get("provider"));
        assertEquals(202610120001L, response.get("paymentCode"));
        assertEquals("20261012183045", response.get("queriedTransactionDate"));
        server.verify();
    }

    @Test
    void rejectsMalformedOrImpossibleTransactionDatesBeforeCallingProvider() {
        assertThrows(IllegalArgumentException.class,
                () -> service.query(1L, "2026-10-12", "127.0.0.1"));
        assertThrows(IllegalArgumentException.class,
                () -> service.query(1L, "20260230010101", "127.0.0.1"));
    }

    @Test
    void rejectsMissingCredentialsWithoutCallingProvider() {
        ReflectionTestUtils.setField(service, "hashSecret", "");

        assertThrows(AppException.class,
                () -> service.query(1L, "20261012183045", "127.0.0.1"));
    }
}
