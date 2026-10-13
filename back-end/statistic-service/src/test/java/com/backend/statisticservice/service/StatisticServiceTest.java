package com.backend.statisticservice.service;

import com.backend.statisticservice.client.DocumentClient;
import com.backend.statisticservice.client.SubscriptionClient;
import com.backend.statisticservice.client.UserClient;
import com.backend.statisticservice.dto.response.ApiResponse;
import org.junit.jupiter.api.Test;

import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

class StatisticServiceTest {

    @Test
    void usersDashboardCountsProjectsAsSlidesAndIncludesWholeEndDate() {
        Map<String, Object> projectData = Map.of(
                "range_count", Map.of("previous_value", 1L, "current_value", 3L, "total_value", 4L),
                "distinct_owners_count", 2L,
                "owner_range_count", Map.of("previous_value", 1L, "current_value", 2L),
                "monthly_counts", Collections.emptyList(),
                "top_users_stats", Collections.emptyMap(),
                "daily_counts", List.of(List.of("2026-10-13", 3))
        );
        Map<String, Object> userData = Map.of(
                "range_count", Map.of("previous_value", 1L, "current_value", 2L, "total_value", 20L),
                "unverified_emails_count", 1L,
                "user_emails", Collections.emptyMap()
        );
        Map<String, Object> subscriptionData = Map.of(
                "expiring_subscriptions_count", 0L,
                "package_codes", Collections.emptyMap()
        );

        AtomicReference<List<String>> requestedDocumentRange = new AtomicReference<>();
        DocumentClient documentClient = (start, end, year, limit) -> {
            requestedDocumentRange.set(List.of(start, end, String.valueOf(year), String.valueOf(limit)));
            return response(projectData);
        };
        UserClient userClient = (start, end, ids) -> response(userData);
        SubscriptionClient subscriptionClient = (start, end, ids) -> response(subscriptionData);
        StatisticService service = new StatisticService(userClient, subscriptionClient, documentClient);

        Map<String, Object> result = service.getUsersDashboard("2026-10-13", "2026-10-13");

        Map<?, ?> summary = (Map<?, ?>) result.get("summary");
        Map<?, ?> slides = (Map<?, ?>) summary.get("slides_generated");
        assertEquals(3L, slides.get("current_value"));

        List<?> dailyChart = (List<?>) result.get("daily_slides_chart");
        assertEquals(1, dailyChart.size());
        assertEquals(3L, ((Map<?, ?>) dailyChart.getFirst()).get("total_slides"));
        assertEquals(List.of("2026-10-13T00:00:00Z", "2026-10-14T00:00:00Z", "2026", "15"),
                requestedDocumentRange.get());
    }

    @Test
    void usersDashboardDoesNotTurnDocumentServiceFailureIntoFakeZeros() {
        DocumentClient failingDocumentClient = (start, end, year, limit) -> {
            throw new RuntimeException("document-service unavailable");
        };
        UserClient unusedUserClient = (start, end, ids) -> response(Collections.emptyMap());
        SubscriptionClient unusedSubscriptionClient = (start, end, ids) -> response(Collections.emptyMap());
        StatisticService service = new StatisticService(
                unusedUserClient, unusedSubscriptionClient, failingDocumentClient);

        assertThrows(IllegalStateException.class,
                () -> service.getUsersDashboard("2026-10-13", "2026-10-13"));
    }

    @Test
    void revenueDashboardUsesEndExclusiveRange() {
        Map<String, Object> data = Map.of(
                "active_subscriptions", Map.of("previous_value", 1L, "current_value", 2L),
                "revenue_vnd", Map.of("previous_value", 0, "current_value", 499000),
                "revenue_usd", Map.of("previous_value", 10, "current_value", 20),
                "package_distribution", Collections.emptyList(),
                "transaction_status_distribution", Collections.emptyList()
        );
        AtomicReference<List<String>> requestedRange = new AtomicReference<>();
        SubscriptionClient subscriptionClient = (start, end, ids) -> {
            requestedRange.set(List.of(start, end));
            return response(data);
        };
        UserClient unusedUserClient = (start, end, ids) -> response(Collections.emptyMap());
        DocumentClient unusedDocumentClient = (start, end, year, limit) -> response(Collections.emptyMap());
        StatisticService service = new StatisticService(
                unusedUserClient, subscriptionClient, unusedDocumentClient);

        Map<String, Object> result = service.getRevenueDashboard("2026-09-13", "2026-10-13");

        Map<?, ?> summary = (Map<?, ?>) result.get("summary");
        assertEquals(499000L, ((Map<?, ?>) summary.get("total_revenue_vnd")).get("current_value"));
        assertEquals(List.of("2026-09-13T00:00:00Z", "2026-10-14T00:00:00Z"), requestedRange.get());
    }

    private static ApiResponse<Map<String, Object>> response(Map<String, Object> data) {
        return ApiResponse.<Map<String, Object>>builder().data(data).build();
    }
}
