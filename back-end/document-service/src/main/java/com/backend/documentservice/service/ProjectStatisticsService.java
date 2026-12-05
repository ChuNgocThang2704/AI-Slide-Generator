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

/** Số liệu thống kê về bài trình chiếu cho dashboard quản trị và trang cá nhân. */
@Service
@RequiredArgsConstructor
@Slf4j
public class ProjectStatisticsService {

    private final ProjectRepository projectRepository;
    private final AITaskLogRepository aiTaskLogRepository;
    private final SlidePageRepository slidePageRepository;

    public long countTotalProjects() {
        return projectRepository.count();
    }

    public long countProjectsBefore(Instant date) {
        return projectRepository.countProjectsBefore(date);
    }

    public long countProjectsBetween(Instant startDate, Instant endDate) {
        return projectRepository.countProjectsBetween(startDate, endDate);
    }

    public List<Object[]> getTopActiveUsers(int limit) {
        return projectRepository.findTopActiveUsersBetween(
                Instant.EPOCH,
                Instant.now().plusSeconds(1),
                PageRequest.of(0, limit));
    }

    public List<Object[]> getProjectsCountByMonth(int year, Instant startDate, Instant endDate) {
        return projectRepository.countProjectsByMonth(year, startDate, endDate);
    }

    public long countDistinctOwners() {
        return projectRepository.countDistinctOwners();
    }

    public long countUserProjectsBefore(UUID ownerId, Instant date) {
        return projectRepository.countByOwnerIdAndCreatedAtBefore(ownerId, date);
    }

    public long countUserProjectsBetween(UUID ownerId, Instant startDate, Instant endDate) {
        return projectRepository.countByOwnerIdAndCreatedAtBetween(ownerId, startDate, endDate);
    }

    public Map<String, Object> getProjectDashboardStats(Instant startDate, Instant endDate, int year, int topUsersLimit) {
        log.info("[document-service] Đang tính toán thống kê dashboard dự án slide tổng hợp...");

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

    /** One user's own numbers for their statistics page: decks, slides and how their AI runs went. */
    public Map<String, Object> getUserProjectStats(UUID ownerId, Instant startDate, Instant endDate) {
        Instant previousStart = startDate.minus(Duration.between(startDate, endDate));

        Map<String, Long> rangeCount = new HashMap<>();
        rangeCount.put("previous_value", projectRepository.countCreatedByOwnerBetweenIncludingDeleted(ownerId.toString(), previousStart, startDate));
        rangeCount.put("current_value", projectRepository.countCreatedByOwnerBetweenIncludingDeleted(ownerId.toString(), startDate, endDate));
        rangeCount.put("total_value", projectRepository.countByOwnerId(ownerId));

        Map<String, Long> byStatus = new HashMap<>();
        for (Object[] row : projectRepository.countByStatusForOwner(ownerId)) {
            int status = row[0] == null ? Constants.PROJECT_STATUS.CREATE : ((Number) row[0]).intValue();
            String key = status == Constants.PROJECT_STATUS.DONE ? "done"
                    : status == Constants.PROJECT_STATUS.FAILED ? "failed" : "processing";
            byStatus.merge(key, ((Number) row[1]).longValue(), Long::sum);
        }

        Map<String, Long> byMode = new HashMap<>();
        for (Object[] row : projectRepository.countByModeForOwner(ownerId)) {
            String mode = row[0] == null || row[0].toString().isBlank() ? "unknown" : row[0].toString();
            byMode.merge(mode, ((Number) row[1]).longValue(), Long::sum);
        }

        // Runs still marked processing are left out of the rate: they have not finished either way.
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
