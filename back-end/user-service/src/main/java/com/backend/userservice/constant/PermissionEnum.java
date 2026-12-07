package com.backend.userservice.constant;

/**
 * Quyền hạn gán cho vai trò qua bảng role_permission. Tên quyền được ghi vào claim scope của JWT
 * (không có tiền tố) để các service kiểm bằng hasAuthority('...').
 */
public enum PermissionEnum {
    USER_MANAGE("Quản lý thành viên"),
    ROLE_MANAGE("Quản lý vai trò và quyền hạn"),
    PACKAGE_MANAGE("Quản lý gói dịch vụ"),
    STATISTIC_VIEW("Xem thống kê quản trị");

    private final String description;

    PermissionEnum(String description) {
        this.description = description;
    }

    public String getDescription() {
        return description;
    }
}
