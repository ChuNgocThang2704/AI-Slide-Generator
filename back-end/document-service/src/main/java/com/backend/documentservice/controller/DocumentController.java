package com.backend.documentservice.controller;

import com.backend.documentservice.dto.request.OutlineReviseRequest;
import com.backend.documentservice.dto.request.ProjectCreateRequest;
import com.backend.documentservice.dto.request.ProjectImportRequest;
import com.backend.documentservice.dto.request.ProjectReviseRequest;
import com.backend.documentservice.dto.request.ProjectUpdateRequest;
import com.backend.documentservice.dto.request.SlidePageUpdateRequest;
import com.backend.documentservice.dto.response.ApiResponse;
import com.backend.documentservice.dto.response.AITaskLogResponse;
import com.backend.documentservice.dto.response.ProjectResponse;
import com.backend.documentservice.dto.response.ProjectProgressResponse;
import com.backend.documentservice.dto.response.SlidePageResponse;
import com.backend.documentservice.dto.response.SourceDocumentResponse;
import com.backend.documentservice.dto.response.PageResponse;
import com.backend.documentservice.service.ProjectImageProxyService;
import com.backend.documentservice.service.ProjectService;
import com.backend.documentservice.service.ProjectStatisticsService;
import com.backend.documentservice.service.SlidePageService;
import com.backend.documentservice.service.SlideRevisionService;
import com.backend.documentservice.service.SourceDocumentService;
import com.backend.documentservice.util.Constants;
import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import java.util.concurrent.locks.ReentrantLock;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * API của document-service, nhận qua API Gateway với tiền tố /api/document.
 *
 * Nhóm chính: lập dàn ý và tạo bài (/outline, /projects), quản lý bài trình chiếu, chỉnh sửa trang slide
 * (/projects/{id}/pages), nhờ AI sửa bài (/projects/{id}/revise), tài liệu nguồn (/source-documents).
 * Các đường /internal/... chỉ cho dịch vụ khác gọi; Gateway chặn chúng từ bên ngoài.
 * Mã người dùng luôn lấy từ JWT (currentUserId), không lấy từ tham số, nên không thao tác được bài của người khác.
 */
@RestController
@RequestMapping
@RequiredArgsConstructor
@Slf4j
public class DocumentController {

    /** Khóa theo người dùng để các lần tạo bài của cùng một người chạy lần lượt (xem createProject). */
    private static final ReentrantLock[] CREATE_LOCKS = java.util.stream.Stream
            .generate(ReentrantLock::new).limit(64).toArray(ReentrantLock[]::new);

    private final ProjectService projectService;
    private final ProjectImageProxyService projectImageProxyService;
    private final ProjectStatisticsService projectStatisticsService;
    private final SlidePageService slidePageService;
    private final SlideRevisionService slideRevisionService;
    private final SourceDocumentService sourceDocumentService;

    /** Mã người dùng đang đăng nhập, đọc từ JWT mà Spring Security đã kiểm. */
    private UUID currentUserId() {
        return UUID.fromString(SecurityContextHolder.getContext().getAuthentication().getName());
    }

    /** Vai trò trong JWT (USER hoặc ADMIN), bỏ tiền tố ROLE_; chỉ dùng khi không hỏi được gói từ subscription-service. */
    private String currentUserRole() {
        return SecurityContextHolder.getContext().getAuthentication().getAuthorities().stream()
                .map(GrantedAuthority::getAuthority)
                .map(role -> role.startsWith("ROLE_") ? role.substring(5) : role)
                .findFirst()
                .orElse(Constants.USER_ROLES.USER_FREE);
    }

    /**
     * Sinh slide theo dàn ý đã duyệt (Bảng 4.2, Hình 4.6a). Lưu project rồi trả id ngay; phần sinh bài
     * chạy nền trong generateSlidesAsync, giao diện hỏi tiến độ qua GET /projects/{id}/progress.
     */
    @PostMapping("/projects")
    public ApiResponse<ProjectResponse> createProject(@RequestBody @Valid ProjectCreateRequest request) {
        request.setOwnerId(currentUserId());
        ProjectResponse response;
        // Các lần tạo bài của cùng một người chạy lần lượt: bước kiểm hạn mức phải thấy bài của lần trước
        // đã được lưu xong. Transaction của service kết thúc trước khi nhả khóa.
        ReentrantLock creating = CREATE_LOCKS[Math.floorMod(request.getOwnerId().hashCode(), CREATE_LOCKS.length)];
        creating.lock();
        try {
            response = projectService.createProject(request, currentUserRole());
        } finally {
            creating.unlock();
        }
        JsonNode reviewedOutline = request.getOutline();
        projectService.generateSlidesAsync(response.getId(), currentUserRole(),
                request.getPresentationMode(), request.getOutlineTaskId(),
                reviewedOutline == null || reviewedOutline.isNull() ? null : reviewedOutline.toString());
        return ApiResponse.<ProjectResponse>builder()
                .data(response)
                .build();
    }

    /**
     * Lập dàn ý (Bảng 4.1, Hình 4.4): chỉ nhờ AI lập dàn ý, chưa lưu bài và chưa trừ lượt.
     * Trả về {taskId} để giao diện hỏi lại bằng GET /outline/{taskId}.
     */
    @PostMapping("/outline")
    public ApiResponse<Map<String, String>> planOutline(@RequestBody ProjectCreateRequest request)
            throws com.fasterxml.jackson.core.JsonProcessingException {
        request.setOwnerId(currentUserId());
        String taskId = projectService.planOutline(request, currentUserRole());
        return ApiResponse.<Map<String, String>>builder()
                .data(Map.of("taskId", taskId))
                .build();
    }

    /** Trạng thái và kết quả của task lập dàn ý; chỉ chủ task xem được. */
    @GetMapping("/outline/{taskId}")
    public ApiResponse<JsonNode> getOutline(@PathVariable String taskId) {
        return ApiResponse.<JsonNode>builder()
                .data(projectService.getOutlineStatus(taskId, currentUserId()))
                .build();
    }

    /** Nhờ AI sửa dàn ý đang duyệt theo lời nhắn của người dùng; trả về {outline, deckTitle}. */
    @PostMapping("/outline/{taskId}/revise")
    public ApiResponse<JsonNode> reviseOutline(@PathVariable String taskId, @RequestBody OutlineReviseRequest request) {
        return ApiResponse.<JsonNode>builder()
                .data(projectService.reviseOutline(taskId, currentUserId(), request, currentUserRole()))
                .build();
    }

    /** Tạo bài rỗng không qua AI; giao diện dùng khi nhân bản một bài, rồi gửi các trang qua syncSlidePages. */
    @PostMapping("/projects/import")
    public ApiResponse<ProjectResponse> createImportedProject(@RequestBody ProjectImportRequest request) {
        return ApiResponse.<ProjectResponse>builder()
                .data(projectService.createImportedProject(currentUserId(), request))
                .build();
    }

    /** Danh sách bài của người dùng (Bảng 4.5): tìm theo tên, lọc trạng thái, sắp xếp và chia trang ở máy chủ. */
    @GetMapping("/projects")
    public ApiResponse<PageResponse<ProjectResponse>> getAllProjects(
            @RequestParam(required = false) String search,
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String sortBy,
            @RequestParam(required = false) String sortDirection,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "10") int size
    ) {
        return ApiResponse.<PageResponse<ProjectResponse>>builder()
                .data(projectService.getProjectsByUser(currentUserId(), search, status, sortBy, sortDirection, page, size))
                .build();
    }

    /** Thông tin một bài; chỉ chủ bài xem được. */
    @GetMapping("/projects/{id}")
    public ApiResponse<ProjectResponse> getProjectById(@PathVariable UUID id) {
        return ApiResponse.<ProjectResponse>builder()
                .data(projectService.getProjectDetail(id, currentUserId()))
                .build();
    }

    /** Tiến độ sinh bài (phần trăm, chặng đang chạy, dàn ý và bản nháp) để giao diện hiện trong lúc chờ. */
    @GetMapping("/projects/{id}/progress")
    public ApiResponse<ProjectProgressResponse> getProjectProgress(@PathVariable UUID id) {
        return ApiResponse.<ProjectProgressResponse>builder()
                .data(projectService.getProjectProgress(id, currentUserId()))
                .build();
    }

    /** Nhờ AI gợi ý giao diện (màu, phong cách) theo chủ đề khi người dùng chưa chọn mẫu. */
    @PostMapping("/theme-brief")
    public ApiResponse<JsonNode> themeBrief(@RequestBody Map<String, String> body) {
        return ApiResponse.<JsonNode>builder()
                .data(projectService.requestThemeBrief(body.get("subject")))
                .build();
    }

    /** Nhờ AI sửa bài đã có theo lời nhắn: giữ chỗ một lượt rồi chạy nền; lỗi thì hoàn lượt. */
    @PostMapping("/projects/{id}/revise")
    public ApiResponse<ProjectResponse> reviseProjectSlides(
            @PathVariable UUID id,
            @RequestBody @Valid ProjectReviseRequest request) {
        String sourceTaskId = slideRevisionService.getCurrentAiTaskId(id, currentUserId());
        ProjectResponse response = slideRevisionService.requestSlideRevision(id, currentUserId(), request, currentUserRole());
        slideRevisionService.reviseSlidesAsync(id, currentUserId(), sourceTaskId, request, currentUserRole());
        return ApiResponse.<ProjectResponse>builder()
                .data(response)
                .build();
    }

    /** Hủy tác vụ AI đang tạo bài. */
    @PostMapping("/projects/{id}/cancel")
    public ApiResponse<String> cancelProjectTask(@PathVariable UUID id) {
        projectService.cancelProjectTask(id, currentUserId());
        return ApiResponse.<String>builder()
                .data("Hủy tác vụ thành công")
                .build();
    }

    /** Cập nhật thông tin bài (Bảng 4.6): đổi tên, đổi mẫu, lưu trạng thái; trường nào gửi lên mới được đổi. */
    @PostMapping("/projects/{id}")
    public ApiResponse<ProjectResponse> updateProject(@PathVariable UUID id, @RequestBody ProjectUpdateRequest request) {
        return ApiResponse.<ProjectResponse>builder()
                .data(projectService.updateProject(id, currentUserId(), request))
                .build();
    }

    /** Toàn bộ trang slide của một bài, theo thứ tự. */
    @GetMapping("/projects/{id}/pages")
    public ApiResponse<List<SlidePageResponse>> getSlidePages(@PathVariable UUID id) {
        return ApiResponse.<List<SlidePageResponse>>builder()
                .data(slidePageService.getSlidePages(id, currentUserId()))
                .build();
    }

    /** Lưu thay đổi của một trang slide. */
    @PostMapping("/projects/{projectId}/pages/{pageId}")
    public ApiResponse<SlidePageResponse> updateSlidePage(
            @PathVariable UUID projectId,
            @PathVariable UUID pageId,
            @RequestBody SlidePageUpdateRequest request) {
        return ApiResponse.<SlidePageResponse>builder()
                .data(slidePageService.updateSlidePage(projectId, pageId, currentUserId(), request))
                .build();
    }

    /** Lưu cả danh sách trang một lần (Bảng 4.3): máy chủ thêm, sửa, xóa cho khớp với danh sách gửi lên. */
    @PostMapping("/projects/{id}/pages/sync")
    public ApiResponse<List<SlidePageResponse>> syncSlidePages(
            @PathVariable UUID id,
            @RequestBody List<SlidePageUpdateRequest> requests) {
        return ApiResponse.<List<SlidePageResponse>>builder()
                .data(slidePageService.syncSlidePages(id, currentUserId(), requests))
                .build();
    }

    /** Nhật ký các lần chạy AI của một bài. */
    @GetMapping("/projects/{id}/task-logs")
    public ApiResponse<List<AITaskLogResponse>> getProjectTaskLogs(@PathVariable UUID id) {
        return ApiResponse.<List<AITaskLogResponse>>builder()
                .data(projectService.getTaskLogs(id, currentUserId()))
                .build();
    }

    /** Xóa một hoặc nhiều bài (Bảng 4.7): kiểm chủ sở hữu của tất cả trước, hủy tác vụ AI đang chạy, rồi xóa mềm. */
    @DeleteMapping("/projects")
    public ApiResponse<String> deleteProjects(@RequestBody List<UUID> ids) {
        projectService.deleteProjects(ids, currentUserId());
        return ApiResponse.<String>builder()
                .data("Projects deleted successfully")
                .build();
    }

    /** Tải tài liệu nguồn PDF hoặc DOCX lên S3 và lưu thông tin file. */
    @PostMapping(value = "/source-documents/upload", consumes = "multipart/form-data")
    public ApiResponse<Map<String, Object>> uploadFile(@RequestParam("file") MultipartFile file) {
        return ApiResponse.<Map<String, Object>>builder()
                .data(sourceDocumentService.uploadFileOnly(currentUserId(), file))
                .build();
    }

    /** Danh sách tài liệu nguồn của người dùng, có tìm kiếm và chia trang. */
    @GetMapping("/source-documents")
    public ApiResponse<PageResponse<SourceDocumentResponse>> getAllDocuments(
            @RequestParam(required = false) String search,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "10") int size,
            @RequestParam(defaultValue = "createdAt") String sortBy,
            @RequestParam(defaultValue = "desc") String sortDirection
    ) {
        return ApiResponse.<PageResponse<SourceDocumentResponse>>builder()
                .data(sourceDocumentService.getDocumentsByUser(
                        currentUserId(), search, page, size, sortBy, sortDirection))
                .build();
    }

    /** Thông tin một tài liệu nguồn. */
    @GetMapping("/source-documents/{id}")
    public ApiResponse<SourceDocumentResponse> getDocumentById(@PathVariable UUID id) {
        return ApiResponse.<SourceDocumentResponse>builder()
                .data(sourceDocumentService.getDocument(id, currentUserId()))
                .build();
    }

    /** Đường dẫn xem tài liệu có chữ ký, sống 120 phút (bucket S3 không công khai). */
    @GetMapping("/source-documents/{id}/view")
    public ApiResponse<String> getPresignedViewUrl(@PathVariable UUID id) {
        return ApiResponse.<String>builder()
                .data(sourceDocumentService.generatePresignedViewUrl(id, currentUserId()))
                .build();
    }

    /** Tải ảnh của bài qua document-service; chỉ cho địa chỉ ảnh thuộc đúng bài của người gọi. */
    @GetMapping("/projects/{id}/image-proxy")
    public ResponseEntity<byte[]> proxyProjectImage(@PathVariable UUID id, @RequestParam String url) {
        ProjectImageProxyService.ProxiedImage image = projectImageProxyService.proxyProjectImage(id, currentUserId(), url);
        return ResponseEntity.ok()
                .cacheControl(CacheControl.noStore())
                .contentType(image.contentType())
                .body(image.bytes());
    }

    /** Như /source-documents/{id}/view nhưng tìm tài liệu theo địa chỉ lưu trữ. */
    @GetMapping("/source-documents/view-url")
    public ApiResponse<String> getPresignedViewUrlByStorageUrl(@RequestParam String url) {
        return ApiResponse.<String>builder()
                .data(sourceDocumentService.generatePresignedViewUrl(url, currentUserId()))
                .build();
    }

    /** Xóa nhiều tài liệu nguồn: kiểm chủ sở hữu, xóa trên S3 rồi xóa bản ghi. */
    @DeleteMapping("/source-documents")
    public ApiResponse<String> deleteDocuments(@RequestBody List<UUID> ids) {
        sourceDocumentService.deleteDocuments(ids, currentUserId());
        return ApiResponse.<String>builder()
                .data("Documents deleted successfully")
                .build();
    }

    /**
     * Nội bộ, cho statistic-service: số liệu bài trình chiếu của trang "Thống kê hoạt động" (Bảng A.2).
     * startDate và endDate theo ISO-8601, ví dụ 2026-11-01T00:00:00Z.
     */
    @GetMapping("/internal/projects/dashboard-stats")
    public ApiResponse<Map<String, Object>> getProjectDashboardStats(
            @RequestParam("startDate") String startDateStr,
            @RequestParam("endDate") String endDateStr,
            @RequestParam("year") int year,
            @RequestParam(value = "topUsersLimit", defaultValue = "10") int topUsersLimit) {
        log.info("[document-service] Nhận yêu cầu nội bộ tính toán dashboard stats tổng hợp...");
        Instant start = Instant.parse(startDateStr);
        Instant end = Instant.parse(endDateStr);
        return ApiResponse.<Map<String, Object>>builder()
                .data(projectStatisticsService.getProjectDashboardStats(start, end, year, topUsersLimit))
                .build();
    }

    /** Nội bộ, cho statistic-service: số liệu của một người cho trang thống kê cá nhân (Bảng A.5). */
    @GetMapping("/internal/projects/user-stats")
    public ApiResponse<Map<String, Object>> getUserProjectStats(
            @RequestParam("userId") UUID userId,
            @RequestParam("startDate") String startDateStr,
            @RequestParam("endDate") String endDateStr) {
        return ApiResponse.<Map<String, Object>>builder()
                .data(projectStatisticsService.getUserProjectStats(userId, Instant.parse(startDateStr), Instant.parse(endDateStr)))
                .build();
    }
}
