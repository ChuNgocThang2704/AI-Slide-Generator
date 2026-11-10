package com.backend.userservice.service;

import com.backend.userservice.dto.response.UserResponse;
import com.backend.userservice.entity.UserEntity;
import com.backend.userservice.entity.UserProfileEntity;
import com.backend.userservice.exception.AppException;
import com.backend.userservice.exception.ErrorCode;
import com.backend.userservice.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.DeleteObjectRequest;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.model.PutObjectRequest;

import java.io.IOException;
import java.util.UUID;
import java.util.regex.Pattern;

/**
 * Avatar pictures: kept in S3 under avatars/{userId}/{random}.{ext} and served back through
 * GET /users/public/avatars/{userId}/{file}, so the stored avatarUrl never expires like a presigned link.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class AvatarService {

    static final long MAX_BYTES = 2L * 1024 * 1024;
    static final String PUBLIC_PATH = "/api/users/public/avatars/";
    private static final Pattern FILE_NAME = Pattern.compile("[0-9a-f-]{36}\\.(jpg|png|webp)");

    private final S3Client s3Client;
    private final UserRepository userRepository;
    private final UserService userService;

    @Value("${aws.s3.bucket}")
    private String bucket;

    @Transactional
    public UserResponse upload(UUID userId, MultipartFile file) {
        byte[] bytes = readChecked(file);
        String extension = imageExtension(bytes);
        if (extension == null) {
            throw new AppException(ErrorCode.INVALID_AVATAR);
        }

        UserEntity user = userRepository.findById(userId)
                .orElseThrow(() -> new AppException(ErrorCode.USER_NOT_EXISTED));
        UserProfileEntity profile = user.getProfile();
        if (profile == null) {
            profile = UserProfileEntity.builder().build();
            user.setProfile(profile);
        }

        String fileName = UUID.randomUUID() + "." + extension;
        try {
            s3Client.putObject(PutObjectRequest.builder()
                            .bucket(bucket)
                            .key(key(userId, fileName))
                            .contentType(contentType(extension))
                            .build(),
                    RequestBody.fromBytes(bytes));
        } catch (Exception exception) {
            log.error("[user-service] không lưu được ảnh đại diện của {}: {}", userId, exception.getMessage());
            throw new AppException(ErrorCode.AVATAR_UPLOAD_FAILED);
        }

        String previous = profile.getAvatarUrl();
        profile.setAvatarUrl(PUBLIC_PATH + userId + "/" + fileName);
        userRepository.save(user);
        deletePrevious(userId, previous);
        return userService.toUserResponse(user);
    }

    /** The picture's bytes, or null when the name is not one this service writes or the object is gone. */
    public byte[] read(UUID userId, String fileName) {
        if (!FILE_NAME.matcher(fileName).matches()) return null;
        try {
            return s3Client.getObjectAsBytes(GetObjectRequest.builder().bucket(bucket).key(key(userId, fileName)).build())
                    .asByteArray();
        } catch (Exception exception) {
            return null;
        }
    }

    public static String contentType(String fileName) {
        String extension = fileName.substring(fileName.lastIndexOf('.') + 1);
        return switch (extension) {
            case "png" -> "image/png";
            case "webp" -> "image/webp";
            default -> "image/jpeg";
        };
    }

    private byte[] readChecked(MultipartFile file) {
        if (file == null || file.isEmpty() || file.getSize() > MAX_BYTES) {
            throw new AppException(ErrorCode.INVALID_AVATAR);
        }
        try {
            return file.getBytes();
        } catch (IOException exception) {
            throw new AppException(ErrorCode.INVALID_AVATAR);
        }
    }

    /** Decides the type from the file's own signature, not from its name or the declared content type. */
    static String imageExtension(byte[] b) {
        if (b.length >= 3 && (b[0] & 0xFF) == 0xFF && (b[1] & 0xFF) == 0xD8 && (b[2] & 0xFF) == 0xFF) return "jpg";
        if (b.length >= 8 && (b[0] & 0xFF) == 0x89 && b[1] == 'P' && b[2] == 'N' && b[3] == 'G') return "png";
        if (b.length >= 12 && b[0] == 'R' && b[1] == 'I' && b[2] == 'F' && b[3] == 'F'
                && b[8] == 'W' && b[9] == 'E' && b[10] == 'B' && b[11] == 'P') return "webp";
        return null;
    }

    private void deletePrevious(UUID userId, String previousUrl) {
        String prefix = PUBLIC_PATH + userId + "/";
        if (previousUrl == null || !previousUrl.startsWith(prefix)) return; // a Google picture or a pasted link
        try {
            s3Client.deleteObject(DeleteObjectRequest.builder()
                    .bucket(bucket).key(key(userId, previousUrl.substring(prefix.length()))).build());
        } catch (Exception exception) {
            log.warn("[user-service] không xoá được ảnh đại diện cũ {}: {}", previousUrl, exception.getMessage());
        }
    }

    private static String key(UUID userId, String fileName) {
        return "avatars/" + userId + "/" + fileName;
    }
}
