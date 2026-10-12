package com.backend.paymentservice.security;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.Map;
import java.util.stream.Collectors;

public final class PaymentSignatureUtils {

    private PaymentSignatureUtils() {
    }

    public static String hmacSha256(String secret, String data) {
        return hmac("HmacSHA256", secret, data);
    }

    public static String hmacSha512(String secret, String data) {
        return hmac("HmacSHA512", secret, data);
    }

    public static String canonicalQuery(Map<String, ?> values, boolean urlEncode) {
        return values.entrySet().stream()
                .filter(entry -> entry.getKey() != null && entry.getValue() != null)
                .sorted(Map.Entry.comparingByKey(Comparator.naturalOrder()))
                .map(entry -> format(entry.getKey(), String.valueOf(entry.getValue()), urlEncode))
                .collect(Collectors.joining("&"));
    }

    public static boolean constantTimeEquals(String expected, String actual) {
        if (expected == null || actual == null) return false;
        return MessageDigest.isEqual(
                expected.toLowerCase().getBytes(StandardCharsets.US_ASCII),
                actual.toLowerCase().getBytes(StandardCharsets.US_ASCII)
        );
    }

    public static String urlEncode(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8)
                .replace("+", "%20")
                .replace("*", "%2A")
                .replace("%7E", "~");
    }

    private static String format(String key, String value, boolean urlEncode) {
        if (!urlEncode) return key + "=" + value;
        return urlEncode(key) + "=" + urlEncode(value);
    }

    private static String hmac(String algorithm, String secret, String data) {
        if (secret == null || secret.isBlank()) {
            throw new IllegalArgumentException("Payment signing secret must not be blank");
        }
        try {
            Mac mac = Mac.getInstance(algorithm);
            mac.init(new SecretKeySpec(secret.getBytes(StandardCharsets.UTF_8), algorithm));
            return HexFormat.of().formatHex(mac.doFinal(data.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception exception) {
            throw new IllegalStateException("Unable to sign payment payload", exception);
        }
    }
}
