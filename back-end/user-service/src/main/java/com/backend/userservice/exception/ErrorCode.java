package com.backend.userservice.exception;

import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;

import lombok.Getter;

@Getter
public enum ErrorCode {
    UNCATEGORIZED_EXCEPTION(1500, "Internal server error", HttpStatus.INTERNAL_SERVER_ERROR),
    ROLE_NOT_FOUND(1501, "Role not found", HttpStatus.BAD_REQUEST),
    USER_EXISTED(1502, "User existed", HttpStatus.BAD_REQUEST),
    USERNAME_OR_PASSWORD_INCORRECT(1503, "Email or password incorrect", HttpStatus.BAD_REQUEST),
    USER_NOT_EXISTED(1505, "User not existed", HttpStatus.NOT_FOUND),
    UNAUTHENTICATED(1506, "Unauthenticated", HttpStatus.UNAUTHORIZED),
    UNAUTHORIZED(1507, "You do not have permission", HttpStatus.FORBIDDEN),
    INVALID_DOB(1508, "Your age must be at least {min}", HttpStatus.BAD_REQUEST),
    INVALID_EMAIL(1509, "Invalid email address", HttpStatus.BAD_REQUEST),
    EMAIL_IS_REQUIRED(1509, "Email is required", HttpStatus.BAD_REQUEST),
    USER_IS_NOT_ACTIVE(1510, "User is inactive", HttpStatus.BAD_REQUEST),
    GOOGLE_AUTH_FAILED(1511, "Google authentication failed", HttpStatus.BAD_REQUEST),
    INVALID_CODE_OR_EXPIRED(1512,"Invalid code or expired" ,HttpStatus.BAD_REQUEST ),
    PASSWORD_NOT_MATCH(1513, "Password not match", HttpStatus.BAD_REQUEST),
    RESET_SESSION_NOT_VERIFIED(1514, "Reset password session not verified", HttpStatus.BAD_REQUEST),
    CURRENT_PASSWORD_INCORRECT(1515, "Current password incorrect", HttpStatus.BAD_REQUEST),
    INVALID_AVATAR(1516, "Avatar must be a JPG, PNG or WebP image up to 2MB", HttpStatus.BAD_REQUEST),
    AVATAR_UPLOAD_FAILED(1517, "Could not save the avatar", HttpStatus.INTERNAL_SERVER_ERROR),
    ACCOUNT_DEACTIVATED(1518, "Account has been deactivated", HttpStatus.FORBIDDEN),
    SUBSCRIPTION_SERVICE_UNAVAILABLE(1519, "Cannot end the user's subscription, please try again", HttpStatus.SERVICE_UNAVAILABLE);

    ErrorCode(int code, String message, HttpStatusCode statusCode) {
        this.code = code;
        this.message = message;
        this.statusCode = statusCode;
    }

    private final int code;
    private final String message;
    private final HttpStatusCode statusCode;
}
