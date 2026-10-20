package com.backend.userservice.dto.request;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDate;
import java.util.List;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class AdminCreateUserRequest {

    @NotBlank(message = "FULL_NAME_IS_REQUIRED")
    @Size(max = 100, message = "INVALID_FULL_NAME")
    private String fullName;

    @NotBlank(message = "EMAIL_IS_REQUIRED")
    @Email(message = "INVALID_EMAIL")
    private String email;

    @NotBlank(message = "PASSWORD_IS_REQUIRED")
    @Size(min = 6, message = "INVALID_PASSWORD")
    private String password;

    private LocalDate dateOfBirth;
    private String phoneNumber;
    private String avatarUrl;

    @Min(value = 0, message = "INVALID_USER_STATUS")
    @Max(value = 3, message = "INVALID_USER_STATUS")
    private Integer status;

    private Boolean emailVerified;
    private List<String> roles;
}
