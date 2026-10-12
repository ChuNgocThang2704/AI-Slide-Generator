package com.backend.paymentservice.service;

import com.backend.paymentservice.dto.response.PaymentWebhookResult;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Comparator;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Supplier;

@Component
public class PaymentWebhookEventRegistry {

    private final Map<String, CompletedEvent> completed = new ConcurrentHashMap<>();
    private final Map<String, CompletableFuture<PaymentWebhookResult>> inFlight = new ConcurrentHashMap<>();
    private final Clock clock;
    private final Duration retention;
    private final int maximumEntries;

    public PaymentWebhookEventRegistry(
            @Value("${payment.webhook.idempotency-retention:PT24H}") Duration retention,
            @Value("${payment.webhook.idempotency-max-entries:10000}") int maximumEntries) {
        this(Clock.systemUTC(), retention, maximumEntries);
    }

    PaymentWebhookEventRegistry(Clock clock, Duration retention, int maximumEntries) {
        if (retention == null || retention.isZero() || retention.isNegative()) {
            throw new IllegalArgumentException("Webhook retention must be positive");
        }
        if (maximumEntries < 1) {
            throw new IllegalArgumentException("Webhook maximum entries must be positive");
        }
        this.clock = clock;
        this.retention = retention;
        this.maximumEntries = maximumEntries;
    }

    public PaymentWebhookResult processOnce(
            String eventKey,
            Supplier<PaymentWebhookResult> processor) {
        Instant now = clock.instant();
        CompletedEvent previous = completed.get(eventKey);
        if (previous != null && previous.expiresAt().isAfter(now)) {
            return previous.result().asDuplicate();
        }
        if (previous != null) {
            completed.remove(eventKey, previous);
        }

        CompletableFuture<PaymentWebhookResult> mine = new CompletableFuture<>();
        CompletableFuture<PaymentWebhookResult> current = inFlight.putIfAbsent(eventKey, mine);
        if (current != null) {
            return await(current).asDuplicate();
        }

        try {
            PaymentWebhookResult result = processor.get();
            completed.put(eventKey, new CompletedEvent(result, now.plus(retention)));
            mine.complete(result);
            evictExpiredAndOverflow(now);
            return result;
        } catch (RuntimeException exception) {
            mine.completeExceptionally(exception);
            throw exception;
        } finally {
            inFlight.remove(eventKey, mine);
        }
    }

    private PaymentWebhookResult await(CompletableFuture<PaymentWebhookResult> future) {
        try {
            return future.join();
        } catch (CompletionException exception) {
            if (exception.getCause() instanceof RuntimeException runtimeException) {
                throw runtimeException;
            }
            throw exception;
        }
    }

    private void evictExpiredAndOverflow(Instant now) {
        completed.entrySet().removeIf(entry -> !entry.getValue().expiresAt().isAfter(now));
        int overflow = completed.size() - maximumEntries;
        if (overflow <= 0) {
            return;
        }
        completed.entrySet().stream()
                .sorted(Comparator.comparing(entry -> entry.getValue().expiresAt()))
                .limit(overflow)
                .map(Map.Entry::getKey)
                .toList()
                .forEach(completed::remove);
    }

    private record CompletedEvent(PaymentWebhookResult result, Instant expiresAt) {
    }
}
