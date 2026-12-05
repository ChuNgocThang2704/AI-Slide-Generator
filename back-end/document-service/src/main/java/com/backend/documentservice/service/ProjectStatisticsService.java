package com.backend.documentservice.service;

import com.backend.documentservice.repository.AITaskLogRepository;
import com.backend.documentservice.repository.ProjectRepository;
import com.backend.documentservice.repository.SlidePageRepository;
import com.backend.documentservice.util.Constants;
import java.time.Duration;
import java.time.Instant;
import java.util.*;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;

/**
 * Đếm bài trình chiếu cho hai trang thống kê: trang "Thống kê hoạt động" của quản trị viên và trang
 * thống kê cá nhân trong Cài đặt. Service này chỉ đọc; statistic-service không có cơ sở dữ liệu riêng
 * nên hỏi document-service qua API nội bộ (/internal/projects/...).
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class ProjectStatisticsService {

    private final ProjectRepository projectRepository;
    private final AITaskLogRepository aiTaskLogRepository;
    private final SlidePageRepository slidePageRepository;

    /**
     * Số liệu bài trình chiếu cho trang "Thống kê hoạt động" của quản trị viên (Bảng A.2, Hình B.3–B.4).
     * statistic-service gọi qua GET /internal/projects/dashboard-stats rồi ghép với số liệu của user-service
     * và subscription-service.
     *
     * Kỳ trước là khoảng liền trước, dài bằng khoảng đang xem, để giao diện tính phần trăm tăng giảm.
     * Trả về: số bài trong kỳ và kỳ trước, tổng số bài, số người có tạo bài, số bài theo tháng và theo ngày,
     * và với mỗi người trong nhóm tạo nhiều bài nhất: số bài kỳ này và kỳ trước.
     */
    public Map<String, Object> getProjectDashboardStats(Instant startDate, Instant endDate, int year, int topUsersLimit) {
        log.info("[document-service] Đang tính toán thống kê dashboard dự án slide tổng hợp...");

        // Kỳ trước: cùng độ dài, kết thúc đúng lúc kỳ đang xem bắt đầu.
        Duration rangeDuration = Duration.between(startDate, endDate);
        Instant previousStart = startDate.minus(rangeDuration);

        long prevCount = projectRepository.countProjectsBetween(previousStart, startDate);
        long currentCount = projectRepository.countProjectsBetween(startDate, endDate);
        long totalCount = projectRepository.count();

        Map<String, Long> rangeCountMap = new HashMap<>();
        rangeCountMap.put("previous_value", prevCount);
        rangeCountMap.put("current_value", currentCount);
        rangeCountMap.put("total_value", totalCount);

        long currentDistinctOwners = projectRepository.countDistinctOwnersBetween(startDate, endDate);
        long previousDistinctOwners = projectRepository.countDistinctOwnersBetween(previousStart, startDate);
        Map<String, Long> ownerRangeCountMap = new HashMap<>();
        ownerRangeCountMap.put("previous_value", previousDistinctOwners);
        ownerRangeCountMap.put("current_value", currentDistinctOwners);

        List<Object[]> monthlyCounts = projectRepository.countProjectsByMonth(year, startDate, endDate);

        // Nhóm người tạo nhiều bài nhất trong kỳ; với từng người đếm thêm số bài kỳ trước để so sánh.
        List<Object[]> rawTop = projectRepository.findTopActiveUsersBetween(
                startDate, endDate, PageRequest.of(0, topUsersLimit));
        List<UUID> topUserIds = new ArrayList<>();
        for (Object[] row : rawTop) {
            topUserIds.add((UUID) row[0]);
        }

        Map<String, Map<String, Long>> topUserStats = new HashMap<>();
        if (!topUserIds.isEmpty()) {
            List<Object[]> prevCountsList = projectRepository.countProjectsBetweenForUsers(topUserIds, previousStart, startDate);
            List<Object[]> currentCountsList = projectRepository.countProjectsBetweenForUsers(topUserIds, startDate, endDate);

            Map<String, Long> prevCountsMap = new HashMap<>();
            for (Object[] row : prevCountsList) {
                prevCountsMap.put(row[0].toString(), ((Number) row[1]).longValue());
            }

            Map<String, Long> currentCountsMap = new HashMap<>();
            for (Object[] row : currentCountsList) {
                currentCountsMap.put(row[0].toString(), ((Number) row[1]).longValue());
            }

            for (UUID uId : topUserIds) {
                String uIdStr = uId.toString();
                Map<String, Long> uMap = new HashMap<>();
                uMap.put("previous_value", prevCountsMap.getOrDefault(uIdStr, 0L));
                uMap.put("current_value", currentCountsMap.getOrDefault(uIdStr, 0L));
                topUserStats.put(uIdStr, uMap);
            }
        }

        List<Object[]> dailyCounts = projectRepository.countProjectsByDay(startDate, endDate);

        Map<String, Object> result = new HashMap<>();
        result.put("range_count", rangeCountMap);
        result.put("distinct_owners_count", currentDistinctOwners);
        result.put("owner_range_count", ownerRangeCountMap);
        result.put("monthly_counts", monthlyCounts);
        result.put("top_users_stats", topUserStats);
        result.put("daily_counts", dailyCounts);

        return result;
    }

    /**
     * Số liệu của một người cho trang thống kê cá nhân (Bảng A.5, Hình B.9–B.10). ownerId lấy từ JWT ở
     * statistic-service, nên người dùng chỉ xem được số của chính mình.
     *
     * Số bài trong kỳ đếm cả bài đã xóa (vẫn là bài người đó đã tạo); tổng số bài chỉ đếm bài còn lại.
     * Trả về: số bài kỳ này và kỳ trước, tổng số bài và slide, số bài theo trạng thái và theo loại bài,
     * kết quả các lần AI tạo bài (thành công, thất bại, thời gian trung bình) và số bài theo ngày.
     */
    public Map<String, Object> getUserProjectStats(UUID ownerId, Instant startDate, Instant endDate) {
        Instant previousStart = startDate.minus(Duration.between(startDate, endDate));

        Map<String, Long> rangeCount = new HashMap<>();
        rangeCount.put("previous_value", projectRepository.countCreatedByOwnerBetweenIncludingDeleted(ownerId.toString(), previousStart, startDate));
        rangeCount.put("current_value", projectRepository.countCreatedByOwnerBetweenIncludingDeleted(ownerId.toString(), startDate, endDate));
        rangeCount.put("total_value", projectRepository.countByOwnerId(ownerId));

        // Gom trạng thái thành ba nhóm cho biểu đồ: xong, lỗi, đang tạo.
        Map<String, Long> byStatus = new HashMap<>();
        for (Object[] row : projectRepository.countByStatusForOwner(ownerId)) {
            int status = row[0] == null ? Constants.PROJECT_STATUS.CREATE : ((Number) row[0]).intValue();
            String key = status == Constants.PROJECT_STATUS.DONE ? "done"
                    : status == Constants.PROJECT_STATUS.FAILED ? "failed" : "processing";
            byStatus.merge(key, ((Number) row[1]).longValue(), Long::sum);
        }

        // Loại bài (bài giảng, thuyết trình); bài cũ chưa có loại thì ghi "unknown".
        Map<String, Long> byMode = new HashMap<>();
        for (Object[] row : projectRepository.countByModeForOwner(ownerId)) {
            String mode = row[0] == null || row[0].toString().isBlank() ? "unknown" : row[0].toString();
            byMode.merge(mode, ((Number) row[1]).longValue(), Long::sum);
        }

        // Lần chạy còn đang xử lý không tính vào tỉ lệ vì chưa biết thành công hay thất bại.
        // Thời gian trung bình chỉ tính trên lần thành công có đủ giờ bắt đầu và kết thúc.
        long succeeded = 0, failed = 0, timedRuns = 0, totalSeconds = 0;
        for (Object[] row : aiTaskLogRepository.findRunsForOwner(ownerId, Constants.TASK_TYPE.EXTRACT_TEXT, startDate, endDate)) {
            int status = row[0] == null ? Constants.TASK_STATUS.PENDING : ((Number) row[0]).intValue();
            if (status == Constants.TASK_STATUS.FAILED) {
                failed++;
            } else if (status == Constants.TASK_STATUS.SUCCESS) {
                succeeded++;
                if (row[1] instanceof Instant started && row[2] instanceof Instant completed && completed.isAfter(started)) {
                    timedRuns++;
                    totalSeconds += Duration.between(started, completed).getSeconds();
                }
            }
        }
        Map<String, Object> aiRuns = new HashMap<>();
        aiRuns.put("succeeded", succeeded);
        aiRuns.put("failed", failed);
        aiRuns.put("average_seconds", timedRuns > 0 ? totalSeconds / timedRuns : 0);

        Map<String, Object> result = new HashMap<>();
        result.put("range_count", rangeCount);
        result.put("total_slides", slidePageRepository.countForOwner(ownerId));
        result.put("status_counts", byStatus);
        result.put("mode_counts", byMode);
        result.put("ai_runs", aiRuns);
        result.put("daily_counts", projectRepository.countProjectsByDayForOwner(ownerId.toString(), startDate, endDate));
        return result;
    }
}
