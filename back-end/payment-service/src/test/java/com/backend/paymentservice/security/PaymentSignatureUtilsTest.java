package com.backend.paymentservice.security;

import org.junit.jupiter.api.Test;

import java.util.LinkedHashMap;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class PaymentSignatureUtilsTest {

    @Test
    void producesKnownHmacVectors() {
        assertEquals(
                "f7bc83f430538424b13298e6aa6fb143ef4d59a14946175997479dbc2d1a3cd8",
                PaymentSignatureUtils.hmacSha256("key", "The quick brown fox jumps over the lazy dog")
        );
        assertEquals(
                "b42af09057bac1e2d41708e48a902e09b5ff7f12ab428a4fe86653c73dd248fb82f948a549f7b791a5b41915ee4d1ec3935357e4e2317250d0372afa2ebeeb3a",
                PaymentSignatureUtils.hmacSha512("key", "The quick brown fox jumps over the lazy dog")
        );
    }

    @Test
    void canonicalQuerySortsKeysAndUsesRfc3986Encoding() {
        Map<String, Object> values = new LinkedHashMap<>();
        values.put("z", "last");
        values.put("amount", 10000);
        values.put("message", "Thanh toán & nâng cấp");
        values.put("ignored", null);

        assertEquals(
                "amount=10000&message=Thanh%20to%C3%A1n%20%26%20n%C3%A2ng%20c%E1%BA%A5p&z=last",
                PaymentSignatureUtils.canonicalQuery(values, true)
        );
    }

    @Test
    void comparesSignaturesSafelyAndRejectsMissingSecrets() {
        assertTrue(PaymentSignatureUtils.constantTimeEquals("ABC123", "abc123"));
        assertFalse(PaymentSignatureUtils.constantTimeEquals("abc", "abd"));
        assertFalse(PaymentSignatureUtils.constantTimeEquals(null, "abc"));
        assertThrows(IllegalArgumentException.class, () -> PaymentSignatureUtils.hmacSha256(" ", "payload"));
    }
}
