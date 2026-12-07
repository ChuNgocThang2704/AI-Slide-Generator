package com.backend.userservice.controller;

import com.backend.userservice.dto.request.CheckTokenRequest;
import com.backend.userservice.dto.request.AdminCreateUserRequest;
import com.backend.userservice.dto.request.AdminUpdateUserRequest;
import com.backend.userservice.dto.request.UpdateUserRequest;
import com.backend.userservice.dto.request.UserSearchRequest;
import com.backend.userservice.dto.response.ApiResponse;
import com.backend.userservice.dto.response.AuthenticationResponse;
import com.backend.userservice.dto.response.UserPagination;
import com.backend.userservice.dto.response.UserResponse;
import com.backend.userservice.service.AuthenticationService;
import com.backend.userservice.service.AvatarService;
import com.backend.userservice.service.UserService;
import com.nimbusds.jose.JOSEException;
import jakarta.validation.Valid;
import org.springframework.http.CacheControl;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.multipart.MultipartFile;
import java.text.ParseException;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.*;

import java.time.Duration;
import java.util.UUID;

@RestController
@RequestMapping(value = "/users")
@Slf4j
@RequiredArgsConstructor
public class UserController {
    private final UserService userService;
    private final AvatarService avatarService;

    // The owner is taken from the token, so a user can only ever replace their own picture.
    @PostMapping(value = "/me/avatar", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    ApiResponse<UserResponse> uploadAvatar(@RequestParam("file") MultipartFile file) {
        UUID userId = UUID.fromString(SecurityContextHolder.getContext().getAuthentication().getName());
        return ApiResponse.<UserResponse>builder()
                .data(avatarService.upload(userId, file))
                .build();
    }

    @GetMapping("/public/avatars/{userId}/{fileName}")
    ResponseEntity<byte[]> getAvatar(@PathVariable UUID userId, @PathVariable String fileName) {
        byte[] bytes = avatarService.read(userId, fileName);
        if (bytes == null) return ResponseEntity.notFound().build();
        // Each upload gets a new file name, so a cached copy never goes stale.
        return ResponseEntity.ok()
                .contentType(MediaType.parseMediaType(AvatarService.contentType(fileName)))
                .cacheControl(CacheControl.maxAge(Duration.ofDays(30)).cachePublic())
                .body(bytes);
    }

    @GetMapping
    @PreAuthorize("hasAuthority('USER_MANAGE')")
    ApiResponse<UserPagination> getUsers(@ModelAttribute UserSearchRequest request) {
        return ApiResponse.<UserPagination>builder()
                .data(userService.getAllUsers(request))
                .build();
    }

    @PostMapping("/admin")
    @PreAuthorize("hasAuthority('USER_MANAGE')")
    ApiResponse<UserResponse> createUserByAdmin(@RequestBody @Valid AdminCreateUserRequest request) {
        return ApiResponse.<UserResponse>builder()
                .data(userService.createUserByAdmin(request))
                .build();
    }

    @GetMapping("/admin/{userId}")
    @PreAuthorize("hasAuthority('USER_MANAGE')")
    ApiResponse<UserResponse> getUserByAdmin(@PathVariable UUID userId) {
        return ApiResponse.<UserResponse>builder()
                .data(userService.getUser(userId.toString()))
                .build();
    }

    @PutMapping("/admin/{userId}")
    @PreAuthorize("hasAuthority('USER_MANAGE')")
    ApiResponse<UserResponse> updateUserByAdmin(
            @PathVariable UUID userId,
            @RequestBody @Valid AdminUpdateUserRequest request) {
        return ApiResponse.<UserResponse>builder()
                .data(userService.updateUserByAdmin(userId, request))
                .build();
    }

    // The JWT subject is the user's id, so authentication.name is that id: an admin, or the user themselves.
    @GetMapping("/{userId}")
    @PreAuthorize("hasAuthority('USER_MANAGE') or #userId == authentication.name")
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
    @PreAuthorize("hasAuthority('USER_MANAGE')")
    ApiResponse<String> deleteUser(@PathVariable String userId) {
        userService.deleteUser(UUID.fromString(userId));
        return ApiResponse.<String>builder().data("User has been deleted").build();
    }

    @PostMapping("/{userId}")
    @PreAuthorize("hasAuthority('USER_MANAGE') or #userId == authentication.name")
    ApiResponse<UserResponse> updateUser(@PathVariable String userId, @RequestBody UpdateUserRequest request) {
        return ApiResponse.<UserResponse>builder()
                .data(userService.updateUser(UUID.fromString(userId), request))
                .build();
    }
}
