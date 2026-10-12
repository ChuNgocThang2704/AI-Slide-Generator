package com.backend.paymentservice.service;

import com.backend.paymentservice.dto.response.PaymentProviderReadinessResponse;
import com.backend.paymentservice.strategy.PaymentStrategy;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Service;

import java.time.Clock;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

@Service
public class PaymentProviderReadinessService {

    private static final Map<String, List<Requirement>> REQUIREMENTS = requirements();

    private final Environment environment;
    private final Clock clock;
    private final Map<String, PaymentStrategy> strategies;

    public PaymentProviderReadinessService(Environment environment, List<PaymentStrategy> strategies) {
        this(environment, strategies, Clock.systemUTC());
    }

    PaymentProviderReadinessService(
            Environment environment,
            List<PaymentStrategy> strategies,
            Clock clock) {
        this.environment = environment;
        this.clock = clock;
        this.strategies = strategies.stream().collect(Collectors.toUnmodifiableMap(
                strategy -> normalize(strategy.getProviderName()),
                Function.identity()
        ));
    }

    public List<PaymentProviderReadinessResponse> getAll() {
        Set<String> providers = new java.util.TreeSet<>(REQUIREMENTS.keySet());
        providers.addAll(strategies.keySet());
        return providers.stream()
                .map(this::getOne)
                .sorted(Comparator.comparing(PaymentProviderReadinessResponse::getProvider))
                .toList();
    }

    public PaymentProviderReadinessResponse getOne(String provider) {
        String code = normalize(provider);
        boolean registered = strategies.containsKey(code);
        List<Requirement> requirements = REQUIREMENTS.getOrDefault(code, List.of());
        List<String> missing = requirements.stream()
                .filter(requirement -> !hasMeaningfulValue(requirement))
                .map(Requirement::displayName)
                .toList();

        List<String> warnings = new ArrayList<>();
        if (!registered) warnings.add("Provider strategy chưa được đăng ký trong Spring context");
        if (requirements.isEmpty()) warnings.add("Chưa có policy kiểm tra cấu hình cho provider này");
        if ("MOMO".equals(code) && hasMeaningfulValue(requirement("momo.ipn-url", "MOMO_IPN_URL", "MOMO_IPN_URL"))) {
            String ipnUrl = firstValue("momo.ipn-url", "MOMO_IPN_URL");
            if (ipnUrl != null && !ipnUrl.toLowerCase(Locale.ROOT).startsWith("https://")) {
                warnings.add("MOMO_IPN_URL nên sử dụng HTTPS");
            }
        }

        return PaymentProviderReadinessResponse.builder()
                .provider(code)
                .registered(registered)
                .configured(registered && missing.isEmpty() && !requirements.isEmpty())
                .environment(detectEnvironment(code))
                .missingConfiguration(List.copyOf(missing))
                .warnings(List.copyOf(warnings))
                .checkedAt(Instant.now(clock))
                .build();
    }

    private String detectEnvironment(String provider) {
        String endpoint = switch (provider) {
            case "MOMO" -> firstValue("momo.endpoint", "MOMO_ENDPOINT");
            case "VNPAY" -> firstValue("vnpay.payment-url", "VNPAY_PAYMENT_URL");
            case "STRIPE" -> firstValue("stripe.secret-key", "STRIPE_SECRET_KEY");
            case "PAYOS" -> firstValue("payos.client-id", "PAYOS_CLIENT_ID");
            default -> null;
        };
        if (endpoint == null || endpoint.isBlank()) return "UNKNOWN";
        String normalized = endpoint.toLowerCase(Locale.ROOT);
        if (normalized.contains("test") || normalized.contains("sandbox") || normalized.startsWith("sk_test_")) {
            return "SANDBOX";
        }
        if (normalized.contains("mock") || normalized.contains("placeholder")) return "INVALID";
        return "PRODUCTION";
    }

    private boolean hasMeaningfulValue(Requirement requirement) {
        String value = firstValue(requirement.propertyName(), requirement.environmentName());
        if (value == null || value.isBlank()) return false;
        String normalized = value.trim().toLowerCase(Locale.ROOT);
        return !normalized.startsWith("mock_")
                && !normalized.contains("placeholder")
                && !normalized.startsWith("<")
                && !normalized.equals("changeme");
    }

    private String firstValue(String propertyName, String environmentName) {
        String value = environment.getProperty(propertyName);
        return value == null || value.isBlank() ? environment.getProperty(environmentName) : value;
    }

    private String normalize(String provider) {
        return provider == null ? "" : provider.trim().toUpperCase(Locale.ROOT);
    }

    private static Map<String, List<Requirement>> requirements() {
        Map<String, List<Requirement>> result = new LinkedHashMap<>();
        result.put("STRIPE", List.of(
                requirement("stripe.secret-key", "STRIPE_SECRET_KEY", "STRIPE_SECRET_KEY"),
                requirement("stripe.webhook-secret", "STRIPE_WEBHOOK_SECRET", "STRIPE_WEBHOOK_SECRET")
        ));
        result.put("PAYOS", List.of(
                requirement("payos.client-id", "PAYOS_CLIENT_ID", "PAYOS_CLIENT_ID"),
                requirement("payos.api-key", "PAYOS_API_KEY", "PAYOS_API_KEY"),
                requirement("payos.checksum-key", "PAYOS_CHECKSUM_KEY", "PAYOS_CHECKSUM_KEY")
        ));
        result.put("MOMO", List.of(
                requirement("momo.partner-code", "MOMO_PARTNER_CODE", "MOMO_PARTNER_CODE"),
                requirement("momo.access-key", "MOMO_ACCESS_KEY", "MOMO_ACCESS_KEY"),
                requirement("momo.secret-key", "MOMO_SECRET_KEY", "MOMO_SECRET_KEY"),
                requirement("momo.ipn-url", "MOMO_IPN_URL", "MOMO_IPN_URL")
        ));
        result.put("VNPAY", List.of(
                requirement("vnpay.tmn-code", "VNPAY_TMN_CODE", "VNPAY_TMN_CODE"),
                requirement("vnpay.hash-secret", "VNPAY_HASH_SECRET", "VNPAY_HASH_SECRET")
        ));
        return Map.copyOf(result);
    }

    private static Requirement requirement(String propertyName, String environmentName, String displayName) {
        return new Requirement(propertyName, environmentName, displayName);
    }

    private record Requirement(String propertyName, String environmentName, String displayName) {
    }
}
