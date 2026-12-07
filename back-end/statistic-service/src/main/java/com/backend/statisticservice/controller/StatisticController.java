package com.backend.statisticservice.controller;

import com.backend.statisticservice.dto.response.ApiResponse;
import com.backend.statisticservice.service.StatisticExportService;
import com.backend.statisticservice.service.StatisticService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/dashboard")
@RequiredArgsConstructor
@Slf4j
public class StatisticController {

    private final StatisticService statisticService;
    private final StatisticExportService statisticExportService;

    /**
     * Xuất báo cáo Excel của một màn thống kê quản trị (report = revenue | users) cho khoảng ngày đang lọc.
     * Nằm dưới /dashboard/** nên chỉ tài khoản có quyền STATISTIC_VIEW gọi được.
     */
    @GetMapping("/export")
    public ResponseEntity<byte[]> export(
            @RequestParam("report") String report,
            @RequestParam(value = "startDate", required = false) String startDate,
            @RequestParam(value = "endDate", required = false) String endDate) {
        StatisticExportService.Report kind = "users".equalsIgnoreCase(report)
                ? StatisticExportService.Report.USERS : StatisticExportService.Report.REVENUE;
        String name = (kind == StatisticExportService.Report.USERS ? "bao-cao-hoat-dong" : "bao-cao-doanh-thu")
                + "_" + (startDate == null ? "" : startDate) + "_" + (endDate == null ? "" : endDate) + ".xlsx";
        return ResponseEntity.ok()
                .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"" + name + "\"")
                .contentType(MediaType.parseMediaType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
                .body(statisticExportService.export(kind, startDate, endDate));
    }

    /**
     * API Màn hình 1: Dashboard Doanh Thu & Giao Dịch
     */
    @GetMapping("/revenue")
    public ApiResponse<Map<String, Object>> getRevenueDashboard(
            @RequestParam(value = "startDate", required = false) String startDate,
            @RequestParam(value = "endDate", required = false) String endDate) {
        log.info("[statistic-service] Yêu cầu lấy Dashboard Doanh Thu từ {} đến {}", startDate, endDate);
        return ApiResponse.<Map<String, Object>>builder()
                .data(statisticService.getRevenueDashboard(startDate, endDate))
                .build();
    }

    /**
     * Thống kê cá nhân của người đang đăng nhập (id lấy từ JWT, không nhận từ request)
     */
    @GetMapping("/me")
    public ApiResponse<Map<String, Object>> getMyDashboard(
            @RequestParam(value = "startDate", required = false) String startDate,
            @RequestParam(value = "endDate", required = false) String endDate) {
        UUID userId = UUID.fromString(SecurityContextHolder.getContext().getAuthentication().getName());
        return ApiResponse.<Map<String, Object>>builder()
                .data(statisticService.getMyDashboard(userId, startDate, endDate))
                .build();
    }

    /**
     * API Màn hình 2: Dashboard Hoạt Động Người Dùng & AI Usage
     */
    @GetMapping("/users")
    public ApiResponse<Map<String, Object>> getUsersDashboard(
            @RequestParam(value = "startDate", required = false) String startDate,
            @RequestParam(value = "endDate", required = false) String endDate) {
        log.info("[statistic-service] Yêu cầu lấy Dashboard Hoạt Động Người Dùng từ {} đến {}", startDate, endDate);
        return ApiResponse.<Map<String, Object>>builder()
                .data(statisticService.getUsersDashboard(startDate, endDate))
                .build();
    }
}
