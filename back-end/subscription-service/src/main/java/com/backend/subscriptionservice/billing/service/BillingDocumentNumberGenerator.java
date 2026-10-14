package com.backend.subscriptionservice.billing.service;

import org.springframework.stereotype.Component;

import java.time.Clock;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.UUID;

@Component
public class BillingDocumentNumberGenerator {

    private static final DateTimeFormatter DATE_FORMAT = DateTimeFormatter.BASIC_ISO_DATE;

    private final Clock clock;

    public BillingDocumentNumberGenerator() {
        this(Clock.systemUTC());
    }

    BillingDocumentNumberGenerator(Clock clock) {
        this.clock = clock;
    }

    public String nextInvoiceNumber() {
        return generate("INV");
    }

    public String nextReceiptNumber() {
        return generate("RCT");
    }

    private String generate(String prefix) {
        String date = LocalDate.now(clock).format(DATE_FORMAT);
        String timestamp = Long.toUnsignedString(clock.millis(), 36).toUpperCase();
        String entropy = UUID.randomUUID().toString().replace("-", "").substring(0, 8).toUpperCase();
        return prefix + "-" + date + "-" + timestamp + "-" + entropy;
    }
}
