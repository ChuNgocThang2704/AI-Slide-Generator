package com.backend.subscriptionservice.billing.service;

import org.junit.jupiter.api.Test;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.HashSet;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;

class BillingDocumentNumberGeneratorTest {

    @Test
    void producesReadableUniqueDocumentNumbers() {
        Clock clock = Clock.fixed(Instant.parse("2026-10-14T12:00:00Z"), ZoneOffset.UTC);
        BillingDocumentNumberGenerator generator = new BillingDocumentNumberGenerator(clock);
        Set<String> numbers = new HashSet<>();

        for (int index = 0; index < 1_000; index++) {
            numbers.add(generator.nextInvoiceNumber());
        }

        assertThat(numbers).hasSize(1_000);
        assertThat(numbers).allMatch(number -> number.startsWith("INV-20261014-"));
        assertThat(generator.nextReceiptNumber()).startsWith("RCT-20261014-");
    }
}
