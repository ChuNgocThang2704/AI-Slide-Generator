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
 * Ảnh đại diện: lưu trên S3 ở avatars/{userId}/{tên ngẫu nhiên}.{đuôi} và trả về qua
 * GET /users/public/avatars/{userId}/{file}, nên avatarUrl đã lưu không hết hạn như link S3 có chữ ký.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class AvatarService {

    /** Ảnh tối đa 2 MB; chỉ nhận JPG, PNG, WebP. */
    static final long MAX_BYTES = 2L * 1024 * 1024;
    static final String PUBLIC_PATH = "/api/users/public/avatars/";
    private static final Pattern FILE_NAME = Pattern.compile("[0-9a-f-]{36}\\.(jpg|png|webp)");

    private final S3Client s3Client;
    private final UserRepository userRepository;
    private final UserService userService;

    @Value("${aws.s3.bucket}")
    private String bucket;

    @Transactional
    /**
     * Nhận ảnh mới: kiểm kích thước và loại ảnh, đưa lên S3, lưu đường dẫn vào hồ sơ rồi xóa ảnh cũ
     * (nếu ảnh cũ cũng do service này lưu). Trả về thông tin người dùng đã cập nhật.
     */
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

    /** Nội dung ảnh, hoặc null nếu tên file không đúng dạng service này đặt hay ảnh không còn trên S3. */
    public byte[] read(UUID userId, String fileName) {
        if (!FILE_NAME.matcher(fileName).matches()) return null;
        try {
            return s3Client.getObjectAsBytes(GetObjectRequest.builder().bucket(bucket).key(key(userId, fileName)).build())
                    .asByteArray();
        } catch (Exception exception) {
            return null;
        }
    }

    /** Kiểu MIME theo đuôi file. */
    public static String contentType(String fileName) {
        String extension = fileName.substring(fileName.lastIndexOf('.') + 1);
        return switch (extension) {
            case "png" -> "image/png";
            case "webp" -> "image/webp";
            default -> "image/jpeg";
        };
    }

    /** Đọc file tải lên; rỗng hoặc quá 2 MB thì báo INVALID_AVATAR. */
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

    /** Nhận loại ảnh từ chữ ký đầu file (magic bytes), không tin tên file hay content type trình duyệt gửi. */
    static String imageExtension(byte[] b) {
        if (b.length >= 3 && (b[0] & 0xFF) == 0xFF && (b[1] & 0xFF) == 0xD8 && (b[2] & 0xFF) == 0xFF) return "jpg";
        if (b.length >= 8 && (b[0] & 0xFF) == 0x89 && b[1] == 'P' && b[2] == 'N' && b[3] == 'G') return "png";
        if (b.length >= 12 && b[0] == 'R' && b[1] == 'I' && b[2] == 'F' && b[3] == 'F'
                && b[8] == 'W' && b[9] == 'E' && b[10] == 'B' && b[11] == 'P') return "webp";
        return null;
    }

    /** Xóa ảnh cũ trên S3; lỗi thì chỉ ghi log, vì ảnh mới đã lưu xong. */
    private void deletePrevious(UUID userId, String previousUrl) {
        String prefix = PUBLIC_PATH + userId + "/";
        if (previousUrl == null || !previousUrl.startsWith(prefix)) return; // ảnh từ Google hoặc link dán vào: không phải file của mình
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
