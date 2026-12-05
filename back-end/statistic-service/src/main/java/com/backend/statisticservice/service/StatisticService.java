package com.backend.statisticservice.service;

import com.backend.statisticservice.client.DocumentClient;
import com.backend.statisticservice.client.SubscriptionClient;
import com.backend.statisticservice.client.UserClient;
import com.backend.statisticservice.dto.response.ApiResponse;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.Month;
import java.time.ZoneId;
import java.util.*;

/**
 * Gom số liệu cho các màn thống kê. Service này không có bảng riêng: nó gọi các service khác qua Feign
 * (document-service cho bài giảng, user-service cho người dùng, subscription-service cho gói và doanh thu)
 * rồi ghép lại thành dữ liệu mà giao diện vẽ thẳng được.
 *
 * Mỗi chỉ số đều so kỳ đang lọc với kỳ trước dài bằng nó (previous_value, current_value, growth %).
 * Ngày nhận vào dạng yyyy-MM-dd, mặc định 30 ngày gần nhất.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class StatisticService {

    private final UserClient userClient;
    private final SubscriptionClient subscriptionClient;
    private final DocumentClient documentClient;

    /**
     * Màn thống kê doanh thu và giao dịch (quản trị): doanh thu VNĐ (PayOS) và USD (Stripe), số gói đang hoạt động,
     * phân bổ theo gói và theo trạng thái giao dịch. Toàn bộ lấy từ subscription-service; lỗi thì báo lỗi luôn
     * vì màn này không có gì để hiện khi thiếu số liệu đó.
     */
    public Map<String, Object> getRevenueDashboard(String startDate, String endDate) {
        log.info("[statistic-service] Đang lấy thống kê Doanh Thu & Giao Dịch từ database...");

        String startStr = toInstantString(startDate, LocalDate.now().minusDays(30), false);
        String endStr = toInstantString(endDate, LocalDate.now(), true);

        // Lấy dữ liệu cước & doanh thu từ subscription-service
        Map<String, Object> stats = new HashMap<>();
        try {
            ApiResponse<Map<String, Object>> res = subscriptionClient.getSubscriptionDashboardStats(startStr, endStr, Collections.emptyList());
            if (res != null && res.getData() != null) stats = res.getData();
        } catch (Exception e) {
            log.error("[statistic-service] Lỗi gọi subscription-service: {}", e.getMessage());
            throw new IllegalStateException("Không thể lấy dữ liệu doanh thu từ subscription-service", e);
        }

        Map<String, Object> activeSubData = getMapValue(stats, "active_subscriptions");
        Map<String, Object> revVndData = getMapValue(stats, "revenue_vnd");
        Map<String, Object> revUsdData = getMapValue(stats, "revenue_usd");

        double currentRevVnd = getDoubleValue(revVndData, "current_value");
        double prevRevVnd = getDoubleValue(revVndData, "previous_value");

        double currentRevUsd = getDoubleValue(revUsdData, "current_value");
        double prevRevUsd = getDoubleValue(revUsdData, "previous_value");

        long currentActiveSubs = getLongValue(activeSubData, "current_value");
        long prevActiveSubs = getLongValue(activeSubData, "previous_value");

        Map<String, Object> data = new LinkedHashMap<>();

        // 1. summary
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("total_revenue_vnd", buildGrowthMap(prevRevVnd, currentRevVnd));
        summary.put("total_revenue_usd", buildGrowthMap(prevRevUsd, currentRevUsd));
        summary.put("active_subscriptions", buildGrowthMap(prevActiveSubs, currentActiveSubs));
        data.put("summary", summary);

        // 2. package_distribution (Từ DB thật)
        data.put("package_distribution", getListMapValue(stats, "package_distribution"));

        // 3. transaction_status_distribution (Từ DB thật)
        data.put("transaction_status_distribution", getListMapValue(stats, "transaction_status_distribution"));
        data.put("unclassified_payment_records", getLongValue(stats, "unclassified_payment_records"));

        return data;
    }

    /**
     * Màn thống kê hoạt động người dùng (quản trị). Gọi lần lượt ba service:
     * document-service (số bài, người tạo bài, top người dùng, biểu đồ tháng và ngày) là bắt buộc;
     * user-service (người dùng mới, email chưa xác thực, email của top) và subscription-service
     * (gói sắp hết hạn, gói của top) lỗi thì phần đó để trống, màn hình vẫn hiện.
     */
    public Map<String, Object> getUsersDashboard(String startDate, String endDate) {
        log.info("[statistic-service] Đang lấy thống kê Hoạt Động Người Dùng từ database...");

        String startStr = toInstantString(startDate, LocalDate.now().minusDays(30), false);
        String endStr = toInstantString(endDate, LocalDate.now(), true);
        int currentYear = parseLocalDate(startDate, LocalDate.now().minusDays(30)).getYear();

        // 1. Gọi gộp sang document-service lấy số liệu slide, top users và biểu đồ tháng
        Map<String, Object> projectStats = new HashMap<>();
        try {
            ApiResponse<Map<String, Object>> res = documentClient.getProjectDashboardStats(startStr, endStr, currentYear, 15);
            if (res != null && res.getData() != null) projectStats = res.getData();
        } catch (Exception e) {
            log.error("[statistic-service] Lỗi gọi document-service: {}", e.getMessage());
            throw new IllegalStateException("Không thể lấy dữ liệu project từ document-service", e);
        }

        Map<String, Long> projectRangeMap = getMapStringLong(projectStats, "range_count");
        long distinctOwners = getLongValue(projectStats, "distinct_owners_count");
        Map<String, Long> ownerRangeMap = getMapStringLong(projectStats, "owner_range_count");
        List<Object[]> rawMonthlyCounts = getListObjects(projectStats, "monthly_counts");
        Map<String, Map<String, Long>> topUsersStats = getMapStringMapLong(projectStats, "top_users_stats");

        List<UUID> topUserIds = new ArrayList<>();
        for (String idStr : topUsersStats.keySet()) {
            try {
                topUserIds.add(UUID.fromString(idStr));
            } catch (Exception e) {
                // id không phải UUID (dữ liệu cũ) thì bỏ qua
            }
        }

        // 2. Gọi gộp sang user-service lấy số lượng user đăng ký, số email chưa verify và phân giải email cho top users
        Map<String, Object> userStats = new HashMap<>();
        try {
            ApiResponse<Map<String, Object>> res = userClient.getUserDashboardStats(startStr, endStr, topUserIds);
            if (res != null && res.getData() != null) userStats = res.getData();
        } catch (Exception e) {
            log.error("[statistic-service] Lỗi gọi user-service: {}", e.getMessage());
        }

        Map<String, Long> userRangeMap = getMapStringLong(userStats, "range_count");
        long unverifiedCount = getLongValue(userStats, "unverified_emails_count");
        Map<String, String> emailMap = getMapStringString(userStats, "user_emails");

        // 3. Gọi gộp sang subscription-service lấy số gói sắp hết hạn và phân giải gói cước hoạt động cho top users
        Map<String, Object> subscriptionStats = new HashMap<>();
        try {
            ApiResponse<Map<String, Object>> res = subscriptionClient.getSubscriptionDashboardStats(startStr, endStr, topUserIds);
            if (res != null && res.getData() != null) subscriptionStats = res.getData();
        } catch (Exception e) {
            log.error("[statistic-service] Lỗi gọi subscription-service: {}", e.getMessage());
        }

        long expiringSubs = getLongValue(subscriptionStats, "expiring_subscriptions_count");
        Map<String, String> packageMap = getMapStringString(subscriptionStats, "package_codes");

        double currentUsers = userRangeMap.getOrDefault("current_value", 0L);
        double prevUsers = userRangeMap.getOrDefault("previous_value", 0L);
        long totalUsersCount = userRangeMap.getOrDefault("total_value", 0L);

        double currentSlides = projectRangeMap.getOrDefault("current_value", 0L);
        double prevSlides = projectRangeMap.getOrDefault("previous_value", 0L);

        Map<String, Object> data = new LinkedHashMap<>();

        // 1. summary
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("total_users", buildGrowthMap(prevUsers, currentUsers));
        summary.put("slides_generated", buildGrowthMap(prevSlides, currentSlides));

        double currentProjectOwners = ownerRangeMap.getOrDefault("current_value", distinctOwners);
        double previousProjectOwners = ownerRangeMap.getOrDefault("previous_value", 0L);
        double avgSlidesCurrent = currentProjectOwners > 0 ? currentSlides / currentProjectOwners : 0.0;
        double avgSlidesPrev = previousProjectOwners > 0 ? prevSlides / previousProjectOwners : 0.0;
        // Một chữ số thập phân: làm tròn về số nguyên thì 2,4 so với 3,0 hiện thành "2 so với 3, giảm 20%".
        Map<String, Object> average = buildGrowthMap(avgSlidesPrev, avgSlidesCurrent);
        average.put("previous_value", Math.round(avgSlidesPrev * 10.0) / 10.0);
        average.put("current_value", Math.round(avgSlidesCurrent * 10.0) / 10.0);
        summary.put("average_slides_per_user", average);
        data.put("summary", summary);

        // 2. Lắp ráp danh sách xếp hạng người dùng từ dữ liệu thật
        List<Map<String, Object>> allTopUsers = buildTopUsersList(topUsersStats, emailMap, packageMap);

        // Phân loại xếp hạng
        data.put("top_active_users", filterAndSortTopUsers(allTopUsers, "active", 5));
        data.put("top_increasers", filterAndSortTopUsers(allTopUsers, "increaser", 3));
        data.put("top_decreasers", filterAndSortTopUsers(allTopUsers, "decreaser", 3));

        // 3. Cảnh báo: người không tạo bài nào trong kỳ = tổng người dùng trừ số người có tạo bài
        long inactiveUsers = Math.max(0, totalUsersCount - distinctOwners);

        Map<String, Object> warnings = new HashMap<>();
        warnings.put("inactive_users_30d", inactiveUsers); 
        warnings.put("package_expiring_3d", expiringSubs);  
        warnings.put("unverified_emails", unverifiedCount);    
        data.put("user_warnings", warnings);

        // 4. yearly_slides_chart (Biểu đồ cột theo tháng từ DB)
        List<Map<String, Object>> yearlySlidesChart = new ArrayList<>();
        int currentMonth = LocalDate.now().getMonthValue();
        Map<Integer, Long> monthlyCountsMap = parseMonthlyCounts(rawMonthlyCounts);

        for (int m = 1; m <= currentMonth; m++) {
            long total = monthlyCountsMap.getOrDefault(m, 0L);
            Map<String, Object> item = new HashMap<>();
            item.put("month", (double) m);
            item.put("total_slides", total);
            yearlySlidesChart.add(item);
        }
        data.put("yearly_slides_chart", yearlySlidesChart);

        // 5. daily_slides_chart (Biểu đồ các ngày trong khoảng lọc từ DB thật)
        List<Object[]> rawDailyCounts = getListObjects(projectStats, "daily_counts");
        LocalDate startLocalDate = parseLocalDate(startDate, LocalDate.now().minusDays(30));
        LocalDate endLocalDate = parseLocalDate(endDate, LocalDate.now());
        data.put("daily_slides_chart", buildDailySlidesChart(rawDailyCounts, startLocalDate, endLocalDate));

        return data;
    }

    /**
     * Thống kê cá nhân: số bài, slide và kết quả các lượt sinh AI (document-service).
     * Gói và hạn mức đã có ở trang Bảng giá nên không lặp lại ở đây.
     */
    public Map<String, Object> getMyDashboard(UUID userId, String startDate, String endDate) {
        String startStr = toInstantString(startDate, LocalDate.now().minusDays(30), false);
        String endStr = toInstantString(endDate, LocalDate.now(), true);

        Map<String, Object> projectStats;
        try {
            ApiResponse<Map<String, Object>> res = documentClient.getUserProjectStats(userId, startStr, endStr);
            projectStats = res != null && res.getData() != null ? res.getData() : new HashMap<>();
        } catch (Exception e) {
            log.error("[statistic-service] Lỗi gọi document-service: {}", e.getMessage());
            throw new IllegalStateException("Không thể lấy dữ liệu bài giảng từ document-service", e);
        }

        Map<String, Long> range = getMapStringLong(projectStats, "range_count");
        Map<String, Object> aiRuns = getMapValue(projectStats, "ai_runs");
        long succeeded = getLongValue(aiRuns, "succeeded");
        long failed = getLongValue(aiRuns, "failed");

        Map<String, Object> data = new LinkedHashMap<>();
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("projects_created", buildGrowthMap(range.getOrDefault("previous_value", 0L), range.getOrDefault("current_value", 0L)));
        summary.put("total_projects", range.getOrDefault("total_value", 0L));
        summary.put("total_slides", getLongValue(projectStats, "total_slides"));
        data.put("summary", summary);

        Map<String, Object> ai = new LinkedHashMap<>();
        ai.put("succeeded", succeeded);
        ai.put("failed", failed);
        ai.put("success_rate", succeeded + failed > 0 ? Math.round(succeeded * 1000.0 / (succeeded + failed)) / 10.0 : null);
        ai.put("average_seconds", getLongValue(aiRuns, "average_seconds"));
        data.put("ai_runs", ai);

        data.put("status_counts", getMapStringLong(projectStats, "status_counts"));
        data.put("mode_counts", getMapStringLong(projectStats, "mode_counts"));
        data.put("daily_projects_chart", renameDailyCount(buildDailySlidesChart(
                getListObjects(projectStats, "daily_counts"),
                parseLocalDate(startDate, LocalDate.now().minusDays(30)),
                parseLocalDate(endDate, LocalDate.now()))));

        return data;
    }

    /** Biểu đồ ngày của trang cá nhân đếm số bài nên đổi tên trường total_slides thành projects. */
    private List<Map<String, Object>> renameDailyCount(List<Map<String, Object>> chart) {
        for (Map<String, Object> item : chart) {
            item.put("projects", item.remove("total_slides"));
        }
        return chart;
    }

    // --- Đọc an toàn dữ liệu Feign trả về ---
    // Feign giải JSON thành Map/List không kiểu, số có thể là Integer hoặc Long. Các hàm dưới đây đọc một khóa,
    // kiểm kiểu từng phần tử và trả rỗng hoặc 0 khi thiếu, để một service trả thiếu trường không làm lỗi cả màn.

    /** Danh sách các đối tượng JSON tại khóa key. */
    private List<Map<String, Object>> getListMapValue(Map<String, Object> map, String key) {
        List<Map<String, Object>> result = new ArrayList<>();
        if (map == null) return result;
        Object val = map.get(key);
        if (val instanceof List) {
            for (Object item : (List<?>) val) {
                if (item instanceof Map) {
                    Map<?, ?> m = (Map<?, ?>) item;
                    Map<String, Object> typedMap = new HashMap<>();
                    for (Map.Entry<?, ?> entry : m.entrySet()) {
                        if (entry.getKey() != null) {
                            typedMap.put(entry.getKey().toString(), entry.getValue());
                        }
                    }
                    result.add(typedMap);
                }
            }
        }
        return result;
    }

    /** Đối tượng JSON tại khóa key, chỉ giữ các giá trị là số. */
    private Map<String, Long> getMapStringLong(Map<String, Object> map, String key) {
        Map<String, Long> result = new HashMap<>();
        if (map == null) return result;
        Object val = map.get(key);
        if (val instanceof Map) {
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) val).entrySet()) {
                if (entry.getKey() != null && entry.getValue() instanceof Number) {
                    result.put(entry.getKey().toString(), ((Number) entry.getValue()).longValue());
                }
            }
        }
        return result;
    }

    /** Đối tượng JSON tại khóa key, giá trị đổi thành chuỗi (ví dụ id → email). */
    private Map<String, String> getMapStringString(Map<String, Object> map, String key) {
        Map<String, String> result = new HashMap<>();
        if (map == null) return result;
        Object val = map.get(key);
        if (val instanceof Map) {
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) val).entrySet()) {
                if (entry.getKey() != null && entry.getValue() != null) {
                    result.put(entry.getKey().toString(), entry.getValue().toString());
                }
            }
        }
        return result;
    }

    /** Đối tượng lồng hai tầng tại khóa key (ví dụ id người dùng → {current_value, previous_value}). */
    private Map<String, Map<String, Long>> getMapStringMapLong(Map<String, Object> map, String key) {
        Map<String, Map<String, Long>> result = new HashMap<>();
        if (map == null) return result;
        Object val = map.get(key);
        if (val instanceof Map) {
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) val).entrySet()) {
                if (entry.getKey() != null && entry.getValue() instanceof Map) {
                    Map<String, Long> innerMap = new HashMap<>();
                    for (Map.Entry<?, ?> innerEntry : ((Map<?, ?>) entry.getValue()).entrySet()) {
                        if (innerEntry.getKey() != null && innerEntry.getValue() instanceof Number) {
                            innerMap.put(innerEntry.getKey().toString(), ((Number) innerEntry.getValue()).longValue());
                        }
                    }
                    result.put(entry.getKey().toString(), innerMap);
                }
            }
        }
        return result;
    }

    /** Danh sách các dòng [nhãn, số đếm] tại khóa key (kết quả GROUP BY bên document-service). */
    private List<Object[]> getListObjects(Map<String, Object> map, String key) {
        List<Object[]> result = new ArrayList<>();
        if (map == null) return result;
        Object val = map.get(key);
        if (val instanceof List) {
            for (Object item : (List<?>) val) {
                if (item instanceof List) {
                    result.add(((List<?>) item).toArray());
                }
            }
        }
        return result;
    }

    /** Đối tượng JSON tại khóa key, rỗng nếu không có. */
    private Map<String, Object> getMapValue(Map<String, Object> map, String key) {
        if (map == null) return Collections.emptyMap();
        Object val = map.get(key);
        if (val instanceof Map) {
            Map<String, Object> typedMap = new HashMap<>();
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) val).entrySet()) {
                if (entry.getKey() != null) {
                    typedMap.put(entry.getKey().toString(), entry.getValue());
                }
            }
            return typedMap;
        }
        return Collections.emptyMap();
    }

    /** Số thực tại khóa key, 0 nếu thiếu. */
    private double getDoubleValue(Map<String, Object> map, String key) {
        if (map == null) return 0.0;
        Object val = map.get(key);
        return val instanceof Number ? ((Number) val).doubleValue() : 0.0;
    }

    /** Số nguyên tại khóa key, 0 nếu thiếu. */
    private long getLongValue(Map<String, Object> map, String key) {
        if (map == null) return 0L;
        Object val = map.get(key);
        return val instanceof Number ? ((Number) val).longValue() : 0L;
    }

    // --- Dựng dữ liệu cho biểu đồ và bảng xếp hạng ---

    /** Một điểm cho mỗi ngày từ startLocalDate tới endLocalDate; ngày không có bài vẫn có điểm 0 để biểu đồ liền mạch. */
    private List<Map<String, Object>> buildDailySlidesChart(
            List<Object[]> rawDailyCounts, 
            LocalDate startLocalDate, 
            LocalDate endLocalDate) {
        
        Map<String, Long> dailyCountsMap = new HashMap<>();
        if (rawDailyCounts != null) {
            for (Object[] row : rawDailyCounts) {
                if (row.length >= 2) {
                    try {
                        String dateStr = row[0].toString();
                        long count = ((Number) row[1]).longValue();
                        dailyCountsMap.put(dateStr, count);
                    } catch (Exception e) {
                        // dòng sai định dạng thì bỏ qua
                    }
                }
            }
        }

        List<Map<String, Object>> chart = new ArrayList<>();
        LocalDate current = startLocalDate;
        
        while (!current.isAfter(endLocalDate)) {
            String dateStr = current.toString();
            long total = dailyCountsMap.getOrDefault(dateStr, 0L);

            Map<String, Object> item = new LinkedHashMap<>();
            item.put("date", dateStr);
            item.put("total_slides", total);
            chart.add(item);

            current = current.plusDays(1);
        }
        return chart;
    }

    /** Ghép số bài từng người (document-service) với email (user-service) và gói (subscription-service). */
    private List<Map<String, Object>> buildTopUsersList(
            Map<String, Map<String, Long>> topUsersStats, 
            Map<String, String> emailMap, 
            Map<String, String> packageMap) {
        
        List<Map<String, Object>> list = new ArrayList<>();
        if (topUsersStats == null) return list;
        
        for (Map.Entry<String, Map<String, Long>> entry : topUsersStats.entrySet()) {
            String userId = entry.getKey();
            Map<String, Long> range = entry.getValue();
            if (range == null) continue;

            long current = range.getOrDefault("current_value", 0L);
            long previous = range.getOrDefault("previous_value", 0L);

            Map<String, Object> userMap = new HashMap<>();
            userMap.put("email", emailMap.getOrDefault(userId, "Tài khoản đã xóa"));
            userMap.put("package_tier", packageMap.getOrDefault(userId, "FREE"));
            userMap.put("slides_count", current);
            userMap.put("previous_count", previous);
            userMap.put("growth", growthPercent(previous, current));
            list.add(userMap);
        }
        return list;
    }

    /**
     * Lọc và xếp top người dùng: "active" theo số bài giảm dần, "increaser" chỉ người tăng (tăng nhiều nhất trước),
     * "decreaser" chỉ người giảm (giảm nhiều nhất trước); lấy tối đa limit người.
     */
    private List<Map<String, Object>> filterAndSortTopUsers(List<Map<String, Object>> users, String type, int limit) {
        List<Map<String, Object>> filtered = new ArrayList<>();
        for (Map<String, Object> u : users) {
            double growth = rankGrowth(u);
            if ("increaser".equals(type) && growth <= 0) continue;
            if ("decreaser".equals(type) && growth >= 0) continue;
            filtered.add(u);
        }

        filtered.sort((a, b) -> {
            if ("decreaser".equals(type)) {
                return Double.compare(rankGrowth(a), rankGrowth(b));
            } else if ("increaser".equals(type)) {
                return Double.compare(rankGrowth(b), rankGrowth(a));
            } else {
                return Long.compare(
                        ((Number) b.get("slides_count")).longValue(),
                        ((Number) a.get("slides_count")).longValue()
                );
            }
        });

        return filtered.size() > limit ? filtered.subList(0, limit) : filtered;
    }

    /** Đổi các dòng [tháng, số bài] thành bảng tháng → số bài. */
    private Map<Integer, Long> parseMonthlyCounts(List<Object[]> rawCounts) {
        Map<Integer, Long> map = new HashMap<>();
        if (rawCounts == null) return map;
        for (Object[] row : rawCounts) {
            if (row.length >= 2) {
                try {
                    int month = ((Number) row[0]).intValue();
                    long count = ((Number) row[1]).longValue();
                    map.put(month, count);
                } catch (Exception e) {
                    // dòng sai định dạng thì bỏ qua
                }
            }
        }
        return map;
    }

    /** Đọc ngày dạng yyyy-MM-dd hoặc dd/MM/yyyy; không đọc được thì dùng defaultVal. */
    private LocalDate parseLocalDate(String dateStr, LocalDate defaultVal) {
        if (dateStr == null || dateStr.isBlank()) return defaultVal;
        try {
            return LocalDate.parse(dateStr);
        } catch (Exception e) {
            try {
                String[] parts = dateStr.split("/");
                return LocalDate.of(Integer.parseInt(parts[2]), Integer.parseInt(parts[1]), Integer.parseInt(parts[0]));
            } catch (Exception ex) {
                try {
                    String[] parts = dateStr.split("-");
                    return LocalDate.of(Integer.parseInt(parts[0]), Integer.parseInt(parts[1]), Integer.parseInt(parts[2]));
                } catch (Exception exc) {
                    log.warn("[statistic-service] Không thể parse LocalDate {}, dùng mặc định {}", dateStr, defaultVal);
                }
            }
        }
        return defaultVal;
    }

    /** Một chỉ số so sánh hai kỳ: {previous_value, current_value, growth}. */
    private Map<String, Object> buildGrowthMap(double prev, double curr) {
        Map<String, Object> item = new HashMap<>();
        item.put("previous_value", Math.round(prev));
        item.put("growth", growthPercent(prev, curr));
        item.put("current_value", Math.round(curr));
        return item;
    }

    /**
     * Phần trăm thay đổi so với kỳ trước, làm tròn 1 chữ số. Kỳ trước bằng 0 thì không có phần trăm
     * nào đúng (từ 0 lên 5 không phải "0%" cũng không phải "vô cực"), nên trả null để giao diện ghi "Mới".
     */
    private static Double growthPercent(double prev, double curr) {
        if (prev <= 0) return null;
        return Math.round((curr - prev) / prev * 1000.0) / 10.0;
    }

    /** Thứ tự xếp hạng tăng/giảm: người mới hoạt động (kỳ trước 0) đứng đầu nhóm tăng. */
    private static double rankGrowth(Map<String, Object> user) {
        Object growth = user.get("growth");
        if (growth instanceof Number number) return number.doubleValue();
        long current = user.get("slides_count") instanceof Number n ? n.longValue() : 0L;
        return current > 0 ? Double.POSITIVE_INFINITY : 0.0;
    }

    /**
     * Đổi ngày người dùng chọn thành mốc thời gian UTC (ISO-8601) để gửi sang service khác.
     * Với ngày kết thúc (endExclusive) lấy đầu ngày hôm sau, để truy vấn "< end" gồm trọn ngày cuối.
     */
    private String toInstantString(String dateStr, LocalDate defaultVal, boolean endExclusive) {
        LocalDate localDate = defaultVal;
        if (dateStr != null && !dateStr.isBlank()) {
            try {
                localDate = LocalDate.parse(dateStr);
            } catch (Exception e) {
                try {
                    String[] parts = dateStr.split("/");
                    localDate = LocalDate.of(Integer.parseInt(parts[2]), Month.valueOf(parts[1].toUpperCase()).getValue(), Integer.parseInt(parts[0]));
                } catch (Exception ex) {
                    try {
                        String[] parts = dateStr.split("/");
                        localDate = LocalDate.of(Integer.parseInt(parts[2]), Integer.parseInt(parts[1]), Integer.parseInt(parts[0]));
                    } catch (Exception exc) {
                        log.warn("[statistic-service] Không thể parse ngày {}, dùng giá trị mặc định {}", dateStr, defaultVal);
                    }
                }
            }
        }
        if (endExclusive) {
            localDate = localDate.plusDays(1);
        }
        return localDate.atStartOfDay(ZoneId.of("UTC")).toInstant().toString();
    }
}
