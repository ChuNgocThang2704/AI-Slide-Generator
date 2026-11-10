package com.backend.statisticservice.service;

import com.backend.statisticservice.client.DocumentClient;
import com.backend.statisticservice.client.SubscriptionClient;
import com.backend.statisticservice.client.UserClient;
import com.backend.statisticservice.dto.response.ApiResponse;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;

import java.io.ByteArrayInputStream;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;

class StatisticExportServiceTest {

    @Test
    void revenueReportHasTheDashboardFiguresAndSaysNewWhenThePreviousPeriodWasZero() throws Exception {
        Map<String, Object> stats = Map.of(
                "active_subscriptions", Map.of("previous_value", 2L, "current_value", 3L),
                "revenue_vnd", Map.of("previous_value", 0, "current_value", 199000),
                "revenue_usd", Map.of("previous_value", 0, "current_value", 0),
                "package_distribution", List.of(Map.of("package_name", "Gói Chuyên Nghiệp", "count", 1, "percent", 50.0)),
                "transaction_status_distribution", List.of(Map.of("package_name", "Thành công (SUCCESS)", "count", 3, "percent", 100.0))
        );
        SubscriptionClient subscriptionClient = (start, end, ids) -> response(stats);
        UserClient unusedUserClient = (start, end, ids) -> response(Collections.emptyMap());
        DocumentClient unusedDocumentClient = new DocumentClient() {
            public ApiResponse<Map<String, Object>> getProjectDashboardStats(String s, String e, int y, int l) { throw new AssertionError(); }
            public ApiResponse<Map<String, Object>> getUserProjectStats(UUID u, String s, String e) { throw new AssertionError(); }
        };
        StatisticExportService exporter = new StatisticExportService(
                new StatisticService(unusedUserClient, subscriptionClient, unusedDocumentClient));

        byte[] file = exporter.export(StatisticExportService.Report.REVENUE, "2026-10-01", "2026-10-25");

        try (XSSFWorkbook workbook = new XSSFWorkbook(new ByteArrayInputStream(file))) {
            assertEquals(List.of("Tổng quan", "Phân bổ gói", "Giao dịch"),
                    List.of(workbook.getSheetName(0), workbook.getSheetName(1), workbook.getSheetName(2)));
            Sheet summary = workbook.getSheet("Tổng quan");
            assertEquals("Từ 2026-10-01 đến 2026-10-25", summary.getRow(1).getCell(0).getStringCellValue());
            assertEquals("Doanh thu VNĐ (PayOS)", summary.getRow(3).getCell(0).getStringCellValue());
            assertEquals(199000.0, summary.getRow(3).getCell(1).getNumericCellValue());
            assertEquals("Mới", summary.getRow(3).getCell(3).getStringCellValue());
            assertEquals("—", summary.getRow(4).getCell(3).getStringCellValue());
            assertEquals("+50.0%", summary.getRow(5).getCell(3).getStringCellValue());
            assertEquals("Gói Chuyên Nghiệp", workbook.getSheet("Phân bổ gói").getRow(3).getCell(0).getStringCellValue());
        }
    }

    private static ApiResponse<Map<String, Object>> response(Map<String, Object> data) {
        return ApiResponse.<Map<String, Object>>builder().data(data).build();
    }
}
