package com.backend.userservice.configuration;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

/**
 * Chuyển dữ liệu vai trò cũ sang mô hình hai vai trò USER và ADMIN.
 * Trước đây gói cước (USER_FREE, USER_PRO, USER_ULTRA) cũng được lưu thành vai trò; nay gói chỉ do
 * subscription-service quản lý. Chạy lại nhiều lần không đổi kết quả. Yêu cầu vai trò USER và ADMIN đã tồn tại.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class RoleMigration {

    static final String LEGACY_ROLES = "'USER_FREE', 'USER_PRO', 'USER_ULTRA'";
    static final String LEGACY_PERMISSIONS = "'GENERATE_SLIDE_BASIC', 'GENERATE_SLIDE_PRO', 'GENERATE_SLIDE_ULTRA', "
            + "'GENERATE_IMAGE_SD', 'GENERATE_IMAGE_HD', 'GENERATE_IMAGE_ULTRA', "
            + "'EXPORT_PDF', 'CUSTOM_TEMPLATE', 'VIEW_HISTORY'";

    private final JdbcTemplate jdbcTemplate;

    @Transactional
    public void migrate() {
        // 1. Tài khoản chưa có USER hay ADMIN (đang mang vai trò gói cũ hoặc không có vai trò nào) nhận USER.
        //    Phải gán trước khi bỏ vai trò cũ, nếu không tài khoản sẽ không còn vai trò nào.
        int granted = jdbcTemplate.update("""
                INSERT INTO user_roles (user_id, role_name)
                SELECT u.id, 'USER' FROM users u
                WHERE NOT EXISTS (
                    SELECT 1 FROM user_roles ur
                    WHERE ur.user_id = u.id AND ur.role_name IN ('USER', 'ADMIN'))
                """);

        // 2. Mỗi tài khoản đúng một vai trò: quản trị viên chỉ giữ ADMIN.
        int adminsCleaned = jdbcTemplate.update("""
                DELETE FROM user_roles
                WHERE role_name IN ('USER', %s)
                  AND user_id IN (SELECT a.user_id FROM user_roles a WHERE a.role_name = 'ADMIN')
                """.formatted(LEGACY_ROLES));

        // 3. Bỏ vai trò gói cũ khỏi mọi tài khoản.
        int legacyAssignments = jdbcTemplate.update(
                "DELETE FROM user_roles WHERE role_name IN (" + LEGACY_ROLES + ")");

        // 4. Gỡ quyền cũ khỏi mọi vai trò, rồi vô hiệu vai trò và quyền cũ (xóa mềm).
        jdbcTemplate.update("DELETE FROM role_permission WHERE role_name IN (" + LEGACY_ROLES + ")"
                + " OR permission_name IN (" + LEGACY_PERMISSIONS + ")");
        int rolesDisabled = jdbcTemplate.update(
                "UPDATE roles SET is_active = false WHERE is_active = true AND name IN (" + LEGACY_ROLES + ")");
        int permissionsDisabled = jdbcTemplate.update(
                "UPDATE permissions SET is_active = false WHERE is_active = true AND name IN (" + LEGACY_PERMISSIONS + ")");

        if (granted + adminsCleaned + legacyAssignments + rolesDisabled + permissionsDisabled > 0) {
            log.info("Role migration: {} account(s) given USER, {} admin role row(s) cleaned, {} legacy role row(s) removed, "
                            + "{} legacy role(s) and {} legacy permission(s) disabled.",
                    granted, adminsCleaned, legacyAssignments, rolesDisabled, permissionsDisabled);
        }
    }
}
