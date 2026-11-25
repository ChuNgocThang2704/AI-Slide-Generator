package com.backend.documentservice.exception;

import lombok.Getter;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;

@Getter
public enum ErrorCode {
    UNCATEGORIZED_EXCEPTION(500, "Uncategorized error", HttpStatus.INTERNAL_SERVER_ERROR),
    INVALID_KEY(400, "Invalid key", HttpStatus.BAD_REQUEST),
    USER_EXISTED(400, "User already exists", HttpStatus.BAD_REQUEST),
    USERNAME_INVALID(400, "Username must be at least {min} characters", HttpStatus.BAD_REQUEST),
    INVALID_PASSWORD(400, "Password must be at least {min} characters", HttpStatus.BAD_REQUEST),
    USER_NOT_EXISTED(404, "User not found", HttpStatus.NOT_FOUND),
    UNAUTHENTICATED(401, "Unauthenticated", HttpStatus.UNAUTHORIZED),
    UNAUTHORIZED(403, "You do not have permission", HttpStatus.FORBIDDEN),
    ACCESS_DENIED(403, "You do not have permission to access this resource", HttpStatus.FORBIDDEN),
    PROJECT_NOT_FOUND(404, "Project not found", HttpStatus.NOT_FOUND),
    DOCUMENT_NOT_FOUND(404, "Document not found", HttpStatus.NOT_FOUND),
    INVALID_GENERATION_PROMPT(400, "Yêu cầu tạo slide chưa đủ rõ", HttpStatus.BAD_REQUEST),
    CONFIG_NOT_FOUND(404, "AI Configuration not found", HttpStatus.NOT_FOUND),
    QUOTA_EXCEEDED(400, "Daily slide generation limit reached", HttpStatus.BAD_REQUEST),
    TRIAL_QUOTA_EXCEEDED(400, "Free plan presentation limit reached", HttpStatus.BAD_REQUEST),
    AI_API_ERROR(400, "Lỗi từ AI Engine", HttpStatus.BAD_REQUEST),
    ;

    ErrorCode(int code, String message, HttpStatusCode statusCode) {
        this.code = code;
        this.message = message;
        this.statusCode = statusCode;
    }

    private final int code;
    private final String message;
    private final HttpStatusCode statusCode;
}
