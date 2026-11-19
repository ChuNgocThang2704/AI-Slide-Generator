package com.backend.paymentservice.service;

import com.backend.paymentservice.dto.request.PaymentRequest;
import com.backend.paymentservice.dto.response.PaymentResponse;
import com.backend.paymentservice.strategy.PaymentStrategy;
import com.backend.paymentservice.strategy.PaymentStrategyFactory;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class PaymentServiceTest {

    @Mock PaymentStrategyFactory factory;
    @Mock PaymentStrategy stripe;
    @Mock PaymentStrategy payos;

    PaymentService service;

    @BeforeEach
    void setUp() {
        service = new PaymentService(factory);
    }

    @Test
    void createsTheLinkWithTheStrategyOfTheRequestedProvider() {
        PaymentRequest request = PaymentRequest.builder().paymentCode(1L).amount(50000L).paymentProvider("PAYOS").build();
        PaymentResponse expected = PaymentResponse.builder().build();
        when(factory.getStrategy("PAYOS")).thenReturn(payos);
        when(payos.createPaymentLink(request)).thenReturn(expected);

        assertSame(expected, service.createPaymentLink(request));
    }

    @Test
    void readsPaymentInformationFromTheGivenProvider() {
        when(factory.getStrategy("STRIPE")).thenReturn(stripe);
        when(stripe.getPaymentLinkInformation(7L)).thenReturn(Map.of("status", "PAID"));

        assertEquals("PAID", service.getPaymentLinkInformation(7L, "STRIPE").get("status"));
    }

    @Test
    void cancelTriesStripeFirst() {
        when(factory.getStrategy("STRIPE")).thenReturn(stripe);
        when(stripe.cancelPaymentLink(9L, "user")).thenReturn(Map.of("cancelled", true));

        assertEquals(true, service.cancelPaymentLink(9L, "user").get("cancelled"));

        verify(factory, never()).getStrategy("PAYOS");
    }

    @Test
    void cancelFallsBackToPayOsWhenStripeCannotFindTheOrder() {
        when(factory.getStrategy("STRIPE")).thenReturn(stripe);
        when(factory.getStrategy("PAYOS")).thenReturn(payos);
        when(stripe.cancelPaymentLink(9L, "user")).thenThrow(new RuntimeException("not a stripe order"));
        when(payos.cancelPaymentLink(9L, "user")).thenReturn(Map.of("cancelled", true));

        assertEquals(true, service.cancelPaymentLink(9L, "user").get("cancelled"));
    }

    @Test
    void stripeWebhooksGoToTheStripeStrategy() {
        when(factory.getStrategy("STRIPE")).thenReturn(stripe);
        when(stripe.verifyWebhook("{}", "sig")).thenReturn(Map.of("orderCode", 5L));

        assertEquals(5L, service.verifyStripeWebhook("{}", "sig").get("orderCode"));
        verify(factory, never()).getStrategy("PAYOS");
    }

    @Test
    void payOsWebhooksGoToThePayOsStrategy() {
        when(factory.getStrategy("PAYOS")).thenReturn(payos);
        when(payos.verifyWebhook("{}", "sig")).thenReturn(Map.of("orderCode", 6L));

        assertEquals(6L, service.verifyPayOSWebhook("{}", "sig").get("orderCode"));
    }
}
