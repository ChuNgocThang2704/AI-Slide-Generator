package com.backend.subscriptionservice.billing.renewal;

public interface AutomaticRenewalPaymentGateway {

    boolean supports(String provider);

    RenewalChargeResult charge(RenewalChargeCommand command);
}
