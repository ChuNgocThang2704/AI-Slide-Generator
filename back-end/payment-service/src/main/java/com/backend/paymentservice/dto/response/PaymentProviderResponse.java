package com.backend.paymentservice.dto.response;

import lombok.Builder;
import lombok.Value;

@Value
@Builder
public class PaymentProviderResponse {
    String code;
    String displayName;
    String currency;
    boolean createSupported;
    boolean querySupported;
    boolean cancelSupported;
    String webhookMethod;
    String webhookPath;
}
