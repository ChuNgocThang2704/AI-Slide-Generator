package com.backend.paymentservice.strategy;

import com.backend.paymentservice.exception.AppException;
import com.backend.paymentservice.exception.ErrorCode;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class PaymentStrategyFactoryTest {

    PaymentStrategy stripe;
    PaymentStrategy payos;
    PaymentStrategyFactory factory;

    @BeforeEach
    void setUp() {
        stripe = mock(PaymentStrategy.class);
        payos = mock(PaymentStrategy.class);
        when(stripe.getProviderName()).thenReturn("STRIPE");
        when(payos.getProviderName()).thenReturn("PAYOS");
        factory = new PaymentStrategyFactory(List.of(stripe, payos));
    }

    @Test
    void picksTheStrategyByProviderName() {
        assertSame(payos, factory.getStrategy("PAYOS"));
        assertSame(stripe, factory.getStrategy("STRIPE"));
    }

    @Test
    void providerNamesAreCaseInsensitive() {
        assertSame(payos, factory.getStrategy("payos"));
        assertSame(stripe, factory.getStrategy("Stripe"));
    }

    @Test
    void fallsBackToStripeWhenNoProviderIsGiven() {
        assertSame(stripe, factory.getStrategy(null));
        assertSame(stripe, factory.getStrategy("   "));
    }

    @Test
    void rejectsAProviderThatIsNotSupported() {
        AppException error = assertThrows(AppException.class, () -> factory.getStrategy("PAYPAL"));

        assertEquals(ErrorCode.PAYMENT_LINK_CREATION_FAILED, error.getErrorCode());
        assertEquals("Cổng thanh toán không được hỗ trợ: PAYPAL", error.getMessage());
    }
}
