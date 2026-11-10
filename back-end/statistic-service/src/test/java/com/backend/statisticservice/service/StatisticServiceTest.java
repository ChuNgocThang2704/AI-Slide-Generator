package com.backend.statisticservice.service;

import com.backend.statisticservice.client.DocumentClient;
import com.backend.statisticservice.client.SubscriptionClient;
import com.backend.statisticservice.client.UserClient;
import com.backend.statisticservice.dto.response.ApiResponse;
import org.junit.jupiter.api.Test;

import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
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
        AdminDocumentClient documentClient = (start, end, year, limit) -> {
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
        AdminDocumentClient failingDocumentClient = (start, end, year, limit) -> {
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
        AdminDocumentClient unusedDocumentClient = (start, end, year, limit) -> response(Collections.emptyMap());
        StatisticService service = new StatisticService(
                unusedUserClient, subscriptionClient, unusedDocumentClient);

        Map<String, Object> result = service.getRevenueDashboard("2026-09-13", "2026-10-13");

        Map<?, ?> summary = (Map<?, ?>) result.get("summary");
        assertEquals(499000L, ((Map<?, ?>) summary.get("total_revenue_vnd")).get("current_value"));
        // Kỳ trước 0 ₫: không có phần trăm hợp lệ, giao diện hiển thị "Mới" thay vì "0%".
        assertNull(((Map<?, ?>) summary.get("total_revenue_vnd")).get("growth"));
        assertEquals(100.0, ((Map<?, ?>) summary.get("total_revenue_usd")).get("growth"));
        assertEquals(List.of("2026-09-13T00:00:00Z", "2026-10-14T00:00:00Z"), requestedRange.get());
    }

    @Test
    void myDashboardUsesCallerIdAndComputesRates() {
        UUID me = UUID.randomUUID();
        AtomicReference<UUID> requestedUser = new AtomicReference<>();
        Map<String, Object> projectData = Map.of(
                "range_count", Map.of("previous_value", 2L, "current_value", 3L, "total_value", 7L),
                "total_slides", 64L,
                "status_counts", Map.of("done", 6L, "failed", 1L),
                "mode_counts", Map.of("lecture", 7L),
                "ai_runs", Map.of("succeeded", 3L, "failed", 1L, "average_seconds", 90L),
                "daily_counts", List.of(List.of("2026-10-12", 2))
        );
        DocumentClient documentClient = new AdminDocumentClient() {
            public ApiResponse<Map<String, Object>> getProjectDashboardStats(String s, String e, int y, int l) {
                throw new AssertionError("admin stats not expected");
            }
            @Override
            public ApiResponse<Map<String, Object>> getUserProjectStats(UUID userId, String s, String e) {
                requestedUser.set(userId);
                return response(projectData);
            }
        };
        SubscriptionClient unusedSubscriptionClient = (start, end, ids) -> {
            throw new AssertionError("subscription-service not expected");
        };
        UserClient unusedUserClient = (start, end, ids) -> response(Collections.emptyMap());
        StatisticService service = new StatisticService(unusedUserClient, unusedSubscriptionClient, documentClient);

        Map<String, Object> result = service.getMyDashboard(me, "2026-10-11", "2026-10-13");

        assertEquals(me, requestedUser.get());
        Map<?, ?> ai = (Map<?, ?>) result.get("ai_runs");
        assertEquals(75.0, ai.get("success_rate"));
        Map<?, ?> created = (Map<?, ?>) ((Map<?, ?>) result.get("summary")).get("projects_created");
        assertEquals(50.0, created.get("growth"));
        List<?> chart = (List<?>) result.get("daily_projects_chart");
        assertEquals(3, chart.size());
        assertEquals(2L, ((Map<?, ?>) chart.get(1)).get("projects"));
    }

    /** The admin dashboards only use the first call of DocumentClient, so the tests write it as a lambda. */
    private interface AdminDocumentClient extends DocumentClient {
        @Override
        default ApiResponse<Map<String, Object>> getUserProjectStats(UUID userId, String startDate, String endDate) {
            throw new UnsupportedOperationException();
        }
    }

    private static ApiResponse<Map<String, Object>> response(Map<String, Object> data) {
        return ApiResponse.<Map<String, Object>>builder().data(data).build();
    }
}
