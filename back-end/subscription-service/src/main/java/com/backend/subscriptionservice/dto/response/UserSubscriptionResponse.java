package com.backend.subscriptionservice.dto.response;

import lombok.*;
import java.time.LocalDateTime;
import java.util.Map;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class UserSubscriptionResponse {
    private UUID id;
    private UUID userId;
    private UUID packageId;
    private String packageCode;
    private String packageName;
    private Integer billingCycle;
    private LocalDateTime startDate;
    private LocalDateTime expireDate;
    private Integer status;
    // The plan's features (featureKey -> value, e.g. ALLOW_CUSTOM_TEMPLATE = 1), so the app can show only what the
    // plan includes. Filled for the user's own GET /subscription/users only.
    private Map<String, Integer> features;
}
