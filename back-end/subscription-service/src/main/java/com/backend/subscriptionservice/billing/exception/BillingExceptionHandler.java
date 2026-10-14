package com.backend.subscriptionservice.billing.exception;

import com.backend.subscriptionservice.dto.response.ApiResponse;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

@RestControllerAdvice(basePackages = "com.backend.subscriptionservice.billing")
@Order(0)
public class BillingExceptionHandler {

    @ExceptionHandler(BillingDocumentNotFoundException.class)
    public ResponseEntity<ApiResponse<Void>> notFound(BillingDocumentNotFoundException exception) {
        return response(HttpStatus.NOT_FOUND, 2404, exception.getMessage());
    }

    @ExceptionHandler(BillingConflictException.class)
    public ResponseEntity<ApiResponse<Void>> conflict(BillingConflictException exception) {
        return response(HttpStatus.CONFLICT, 2409, exception.getMessage());
    }

    @ExceptionHandler({IllegalArgumentException.class, MethodArgumentNotValidException.class})
    public ResponseEntity<ApiResponse<Void>> invalidRequest(Exception exception) {
        return response(HttpStatus.BAD_REQUEST, 2400, exception.getMessage());
    }

    @ExceptionHandler(IllegalStateException.class)
    public ResponseEntity<ApiResponse<Void>> invalidState(IllegalStateException exception) {
        return response(HttpStatus.UNPROCESSABLE_ENTITY, 2422, exception.getMessage());
    }

    private ResponseEntity<ApiResponse<Void>> response(HttpStatus status, int code, String message) {
        return ResponseEntity.status(status)
                .body(ApiResponse.<Void>builder().code(code).message(message).build());
    }
}
