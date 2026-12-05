package com.backend.statisticservice.service;

import lombok.RequiredArgsConstructor;
import org.apache.poi.ss.usermodel.BorderStyle;
import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.CellStyle;
import org.apache.poi.ss.usermodel.FillPatternType;
import org.apache.poi.ss.usermodel.Font;
import org.apache.poi.ss.usermodel.IndexedColors;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.springframework.stereotype.Service;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/**
 * Báo cáo Excel của hai màn thống kê quản trị: dùng lại đúng số liệu mà màn hình hiển thị
 * (cùng StatisticService, cùng khoảng ngày) nên file tải về luôn khớp với dashboard.
 */
@Service
@RequiredArgsConstructor
public class StatisticExportService {

    /** Báo cáo doanh thu hoặc báo cáo người dùng. */
    public enum Report { REVENUE, USERS }

    private final StatisticService statisticService;

    /** Tạo file .xlsx cho khoảng ngày đã chọn (mặc định 30 ngày gần nhất) và trả về nội dung file. */
    public byte[] export(Report report, String startDate, String endDate) {
        LocalDate from = startDate == null || startDate.isBlank() ? LocalDate.now().minusDays(30) : LocalDate.parse(startDate);
        LocalDate to = endDate == null || endDate.isBlank() ? LocalDate.now() : LocalDate.parse(endDate);
        String range = "Từ " + from + " đến " + to;

        try (XSSFWorkbook workbook = new XSSFWorkbook(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            Styles styles = new Styles(workbook);
            if (report == Report.REVENUE) {
                writeRevenue(workbook, styles, range, statisticService.getRevenueDashboard(from.toString(), to.toString()));
            } else {
                writeUsers(workbook, styles, range, statisticService.getUsersDashboard(from.toString(), to.toString()));
            }
            workbook.write(out);
            return out.toByteArray();
        } catch (IOException exception) {
            throw new IllegalStateException("Không tạo được file báo cáo", exception);
        }
    }

    /** Báo cáo doanh thu: ba trang tính Tổng quan, Phân bổ gói, Giao dịch. */
    private void writeRevenue(XSSFWorkbook workbook, Styles styles, String range, Map<String, Object> data) {
        Sheet summary = sheet(workbook, styles, "Tổng quan", "Báo cáo doanh thu & giao dịch", range,
                "Chỉ số", "Kỳ này", "Kỳ trước", "Tăng trưởng");
        Map<?, ?> s = map(data.get("summary"));
        int r = 3;
        r = growthRow(summary, styles, r, "Doanh thu VNĐ (PayOS)", map(s.get("total_revenue_vnd")));
        r = growthRow(summary, styles, r, "Doanh thu USD (Stripe)", map(s.get("total_revenue_usd")));
        growthRow(summary, styles, r, "Gói cước đang hoạt động", map(s.get("active_subscriptions")));
        autosize(summary, 4);

        Sheet packages = sheet(workbook, styles, "Phân bổ gói", "Phân bổ gói dịch vụ", range, "Gói", "Số đăng ký", "Tỷ lệ (%)");
        r = 3;
        for (Map<?, ?> row : list(data.get("package_distribution"))) {
            r = row(packages, styles, r, row.get("package_name"), row.get("count"), row.get("percent"));
        }
        autosize(packages, 3);

        Sheet statuses = sheet(workbook, styles, "Giao dịch", "Trạng thái giao dịch", range, "Trạng thái", "Số giao dịch", "Tỷ lệ (%)");
        r = 3;
        for (Map<?, ?> row : list(data.get("transaction_status_distribution"))) {
            r = row(statuses, styles, r, row.get("package_name"), row.get("count"), row.get("percent"));
        }
        autosize(statuses, 3);
    }

    /** Báo cáo người dùng: ba trang tính Tổng quan (kèm cảnh báo), Theo ngày, Người dùng tích cực. */
    private void writeUsers(XSSFWorkbook workbook, Styles styles, String range, Map<String, Object> data) {
        Sheet summary = sheet(workbook, styles, "Tổng quan", "Báo cáo hoạt động người dùng & AI", range,
                "Chỉ số", "Kỳ này", "Kỳ trước", "Tăng trưởng");
        Map<?, ?> s = map(data.get("summary"));
        int r = 3;
        r = growthRow(summary, styles, r, "Người dùng mới", map(s.get("total_users")));
        r = growthRow(summary, styles, r, "Bài tạo bằng AI", map(s.get("slides_generated")));
        r = growthRow(summary, styles, r, "Trung bình bài / người dùng", map(s.get("average_slides_per_user")));
        Map<?, ?> warnings = map(data.get("user_warnings"));
        r = row(summary, styles, r + 1, "Cảnh báo", null, null, null);
        r = row(summary, styles, r, "Người dùng không tạo bài trong kỳ", warnings.get("inactive_users_30d"), null, null);
        r = row(summary, styles, r, "Gói cước sắp hết hạn trong 3 ngày", warnings.get("package_expiring_3d"), null, null);
        row(summary, styles, r, "Tài khoản chưa xác thực email", warnings.get("unverified_emails"), null, null);
        autosize(summary, 4);

        Sheet daily = sheet(workbook, styles, "Theo ngày", "Số bài tạo theo ngày", range, "Ngày", "Số bài");
        r = 3;
        for (Map<?, ?> row : list(data.get("daily_slides_chart"))) {
            r = row(daily, styles, r, row.get("date"), row.get("total_slides"));
        }
        autosize(daily, 2);

        Sheet top = sheet(workbook, styles, "Người dùng tích cực", "Người dùng hoạt động nhiều nhất", range,
                "Email", "Gói", "Số bài", "Tăng trưởng");
        r = 3;
        for (Map<?, ?> row : list(data.get("top_active_users"))) {
            r = row(top, styles, r, row.get("email"), row.get("package_tier"), row.get("slides_count"), growthText(row.get("growth"), row.get("slides_count")));
        }
        autosize(top, 4);
    }

    /** Tạo trang tính có tiêu đề (dòng 1), khoảng ngày (dòng 2), dòng tiêu đề cột (dòng 3, cố định khi cuộn). */
    private Sheet sheet(XSSFWorkbook workbook, Styles styles, String name, String title, String range, String... headers) {
        Sheet sheet = workbook.createSheet(name);
        Cell titleCell = sheet.createRow(0).createCell(0);
        titleCell.setCellValue(title);
        titleCell.setCellStyle(styles.title);
        sheet.createRow(1).createCell(0).setCellValue(range);
        Row header = sheet.createRow(2);
        for (int i = 0; i < headers.length; i++) {
            Cell cell = header.createCell(i);
            cell.setCellValue(headers[i]);
            cell.setCellStyle(styles.header);
        }
        sheet.createFreezePane(0, 3);
        return sheet;
    }

    /** Ghi một dòng chỉ số: kỳ này, kỳ trước, tăng trưởng. Trả về chỉ số dòng kế tiếp. */
    private int growthRow(Sheet sheet, Styles styles, int r, String label, Map<?, ?> metric) {
        return row(sheet, styles, r, label, metric.get("current_value"), metric.get("previous_value"),
                growthText(metric.get("growth"), metric.get("current_value")));
    }

    /** Kỳ trước bằng 0 thì không có phần trăm (growth = null): ghi "Mới" như trên dashboard. */
    private static String growthText(Object growth, Object current) {
        if (growth instanceof Number number) {
            double value = number.doubleValue();
            return (value > 0 ? "+" : "") + value + "%";
        }
        return current instanceof Number n && n.doubleValue() > 0 ? "Mới" : "—";
    }

    /** Ghi một dòng; số ghi thành ô số (định dạng #,##0.##), còn lại ghi chữ, null bỏ trống. Trả về chỉ số dòng kế tiếp. */
    private int row(Sheet sheet, Styles styles, int r, Object... values) {
        Row row = sheet.createRow(r);
        for (int i = 0; i < values.length; i++) {
            Object value = values[i];
            if (value == null) continue;
            Cell cell = row.createCell(i);
            if (value instanceof Number number) {
                cell.setCellValue(number.doubleValue());
                cell.setCellStyle(styles.number);
            } else {
                cell.setCellValue(value.toString());
                cell.setCellStyle(styles.text);
            }
        }
        return r + 1;
    }

    /** Giãn cột theo nội dung, thêm chút lề, tối đa 60 ký tự. */
    private static void autosize(Sheet sheet, int columns) {
        for (int i = 0; i < columns; i++) {
            sheet.autoSizeColumn(i);
            sheet.setColumnWidth(i, Math.min(sheet.getColumnWidth(i) + 512, 60 * 256));
        }
    }

    private static Map<?, ?> map(Object value) {
        return value instanceof Map<?, ?> m ? m : Map.of();
    }

    private static List<Map<?, ?>> list(Object value) {
        if (!(value instanceof List<?> items)) return List.of();
        return items.stream().filter(Map.class::isInstance).<Map<?, ?>>map(Map.class::cast).toList();
    }

    private static final class Styles {
        final CellStyle title;
        final CellStyle header;
        final CellStyle text;
        final CellStyle number;

        Styles(XSSFWorkbook workbook) {
            Font bold = workbook.createFont();
            bold.setBold(true);
            Font big = workbook.createFont();
            big.setBold(true);
            big.setFontHeightInPoints((short) 14);

            title = workbook.createCellStyle();
            title.setFont(big);

            header = bordered(workbook.createCellStyle());
            header.setFont(bold);
            header.setFillForegroundColor(IndexedColors.LAVENDER.getIndex());
            header.setFillPattern(FillPatternType.SOLID_FOREGROUND);

            text = bordered(workbook.createCellStyle());
            number = bordered(workbook.createCellStyle());
            number.setDataFormat(workbook.createDataFormat().getFormat("#,##0.##"));
        }

        private static CellStyle bordered(CellStyle style) {
            style.setBorderTop(BorderStyle.THIN);
            style.setBorderBottom(BorderStyle.THIN);
            style.setBorderLeft(BorderStyle.THIN);
            style.setBorderRight(BorderStyle.THIN);
            return style;
        }
    }
}
