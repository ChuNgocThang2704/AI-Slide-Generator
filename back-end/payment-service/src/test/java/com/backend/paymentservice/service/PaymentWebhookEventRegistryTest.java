package com.backend.paymentservice.service;

import com.backend.paymentservice.dto.response.PaymentWebhookResult;
import org.junit.jupiter.api.Test;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class PaymentWebhookEventRegistryTest {

    private static final Instant NOW = Instant.parse("2026-10-12T10:00:00Z");

    @Test
    void returnsCachedResultAndDoesNotRunProcessorTwice() {
        PaymentWebhookEventRegistry registry = registry();
        AtomicInteger calls = new AtomicInteger();

        PaymentWebhookResult first = registry.processOnce("MOMO:TX-1", () -> {
            calls.incrementAndGet();
            return result("TX-1");
        });
        PaymentWebhookResult repeated = registry.processOnce("MOMO:TX-1", () -> {
            calls.incrementAndGet();
            return result("TX-1");
        });

        assertEquals(1, calls.get());
        assertFalse(first.duplicate());
        assertTrue(repeated.duplicate());
        assertEquals(first.eventId(), repeated.eventId());
    }

    @Test
    void failureIsNotCachedSoProviderCanRetry() {
        PaymentWebhookEventRegistry registry = registry();
        AtomicInteger calls = new AtomicInteger();

        assertThrows(IllegalStateException.class, () -> registry.processOnce("VNPAY:TX-2", () -> {
            calls.incrementAndGet();
            throw new IllegalStateException("subscription service unavailable");
        }));

        PaymentWebhookResult retried = registry.processOnce("VNPAY:TX-2", () -> {
            calls.incrementAndGet();
            return result("TX-2");
        });

        assertEquals(2, calls.get());
        assertFalse(retried.duplicate());
    }

    @Test
    void rejectsInvalidCapacityConfiguration() {
        Clock clock = Clock.fixed(NOW, ZoneOffset.UTC);
        assertThrows(IllegalArgumentException.class,
                () -> new PaymentWebhookEventRegistry(clock, Duration.ZERO, 10));
        assertThrows(IllegalArgumentException.class,
                () -> new PaymentWebhookEventRegistry(clock, Duration.ofHours(1), 0));
    }

    private PaymentWebhookEventRegistry registry() {
        return new PaymentWebhookEventRegistry(
                Clock.fixed(NOW, ZoneOffset.UTC),
                Duration.ofHours(24),
                100
        );
    }

    private PaymentWebhookResult result(String eventId) {
        return new PaymentWebhookResult(
                "TEST",
                eventId,
                1001L,
                "SUCCESS",
                false,
                true,
                NOW
        );
    }
}
