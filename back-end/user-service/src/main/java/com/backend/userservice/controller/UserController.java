package com.backend.userservice.controller;

import com.backend.userservice.dto.request.CheckTokenRequest;
import com.backend.userservice.dto.request.AdminCreateUserRequest;
import com.backend.userservice.dto.request.AdminUpdateUserRequest;
import com.backend.userservice.dto.request.UpdateUserRequest;
import com.backend.userservice.dto.response.ApiResponse;
import com.backend.userservice.dto.response.AuthenticationResponse;
import com.backend.userservice.dto.response.UserPagination;
import com.backend.userservice.dto.response.UserResponse;
import com.backend.userservice.service.AuthenticationService;
import com.backend.userservice.service.UserService;
import com.nimbusds.jose.JOSEException;
import jakarta.validation.Valid;
import org.springframework.security.access.prepost.PreAuthorize;
import java.text.ParseException;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.*;

import java.util.UUID;

@RestController
@RequestMapping(value = "/users")
@Slf4j
@RequiredArgsConstructor
public class UserController {
    private final UserService userService;

    @GetMapping
    @PreAuthorize("hasRole('ADMIN')")
    ApiResponse<UserPagination> getUsers(@RequestParam(defaultValue = "0", required = false) int page,
                                         @RequestParam(defaultValue = "10", required = false) int size,
                                         @RequestParam(required = false) String search,
                                         @RequestParam(required = false) Integer status,
                                         @RequestParam(required = false) String role,
                                         @RequestParam(defaultValue = "username", required = false) String sortBy,
                                         @RequestParam(defaultValue = "asc", required = false) String sortDirection) {
        return ApiResponse.<UserPagination>builder()
                .data(userService.getAllUsers(page, size, search, status, role, sortBy, sortDirection))
                .build();
    }

    @PostMapping("/admin")
    @PreAuthorize("hasRole('ADMIN')")
    ApiResponse<UserResponse> createUserByAdmin(@RequestBody @Valid AdminCreateUserRequest request) {
        return ApiResponse.<UserResponse>builder()
                .data(userService.createUserByAdmin(request))
                .build();
    }

    @GetMapping("/admin/{userId}")
    @PreAuthorize("hasRole('ADMIN')")
    ApiResponse<UserResponse> getUserByAdmin(@PathVariable UUID userId) {
        return ApiResponse.<UserResponse>builder()
                .data(userService.getUser(userId.toString()))
                .build();
    }

    @PutMapping("/admin/{userId}")
    @PreAuthorize("hasRole('ADMIN')")
    ApiResponse<UserResponse> updateUserByAdmin(
            @PathVariable UUID userId,
            @RequestBody @Valid AdminUpdateUserRequest request) {
        return ApiResponse.<UserResponse>builder()
                .data(userService.updateUserByAdmin(userId, request))
                .build();
    }

    // The JWT subject is the user's id, so authentication.name is that id: an admin, or the user themselves.
    @GetMapping("/{userId}")
    @PreAuthorize("hasRole('ADMIN') or #userId == authentication.name")
    ApiResponse<UserResponse> getUser(@PathVariable("userId") String userId) {
        return ApiResponse.<UserResponse>builder()
                .data(userService.getUser(userId))
                .build();
    }

    @GetMapping("/my-info")
    ApiResponse<UserResponse> getMyInfo() {
        return ApiResponse.<UserResponse>builder()
                .data(userService.getMyInfo())
                .build();
    }

    @DeleteMapping("/{userId}")
    @PreAuthorize("hasRole('ADMIN')")
    ApiResponse<String> deleteUser(@PathVariable String userId) {
        userService.deleteUser(UUID.fromString(userId));
        return ApiResponse.<String>builder().data("User has been deleted").build();
    }

    @PostMapping("/{userId}")
    @PreAuthorize("hasRole('ADMIN') or #userId == authentication.name")
    ApiResponse<UserResponse> updateUser(@PathVariable String userId, @RequestBody UpdateUserRequest request) {
        return ApiResponse.<UserResponse>builder()
                .data(userService.updateUser(UUID.fromString(userId), request))
                .build();
    }
}
