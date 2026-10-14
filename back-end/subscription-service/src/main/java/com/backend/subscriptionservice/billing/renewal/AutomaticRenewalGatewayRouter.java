package com.backend.subscriptionservice.billing.renewal;

import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.List;

@Component
@RequiredArgsConstructor
public class AutomaticRenewalGatewayRouter {

    private final List<AutomaticRenewalPaymentGateway> gateways;

    public AutomaticRenewalPaymentGateway resolve(String provider) {
        return gateways.stream()
                .filter(gateway -> gateway.supports(provider))
                .findFirst()
                .orElseThrow(() -> new IllegalArgumentException(
                        "Automatic renewal is not supported for provider " + provider
                ));
    }
}
