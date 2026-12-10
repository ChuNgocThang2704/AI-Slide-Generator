package com.backend.subscriptionservice.dto.request;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.math.BigDecimal;
import java.util.Map;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class UpdatePackageRequest {
    private String name;
    private String description;
    private BigDecimal priceVnd;
    private BigDecimal priceUsd;
    private Integer billingCycle;
    /** Optional new limit values by feature key; applied to every billing cycle of the same plan. */
    private Map<String, Integer> features;
}
