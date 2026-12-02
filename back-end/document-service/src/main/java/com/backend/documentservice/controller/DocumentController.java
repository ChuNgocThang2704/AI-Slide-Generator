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

@RestController
@RequestMapping
@RequiredArgsConstructor
@Slf4j
public class DocumentController {

    private static final ReentrantLock[] CREATE_LOCKS = java.util.stream.Stream
            .generate(ReentrantLock::new).limit(64).toArray(ReentrantLock[]::new);

    private final ProjectService projectService;
    private final ProjectImageProxyService projectImageProxyService;
    private final ProjectStatisticsService projectStatisticsService;
    private final SlidePageService slidePageService;
    private final SlideRevisionService slideRevisionService;
    private final SourceDocumentService sourceDocumentService;

    private UUID currentUserId() {
        return UUID.fromString(SecurityContextHolder.getContext().getAuthentication().getName());
    }

    private String currentUserRole() {
        return SecurityContextHolder.getContext().getAuthentication().getAuthorities().stream()
                .map(GrantedAuthority::getAuthority)
                .map(role -> role.startsWith("ROLE_") ? role.substring(5) : role)
                .findFirst()
                .orElse(Constants.USER_ROLES.USER_FREE);
    }

    @PostMapping("/projects")
    public ApiResponse<ProjectResponse> createProject(@RequestBody @Valid ProjectCreateRequest request) {
        request.setOwnerId(currentUserId());
        ProjectResponse response;
        // One lecturer's creates go one at a time: the quota check reads what earlier ones saved, so it
        // must run after they have committed. The service's transaction ends before this lock is released.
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

    /** Step one of a reviewed deck: plan the outline only. Returns {taskId} to poll with GET /outline/{taskId}. */
    @PostMapping("/outline")
    public ApiResponse<Map<String, String>> planOutline(@RequestBody ProjectCreateRequest request)
            throws com.fasterxml.jackson.core.JsonProcessingException {
        request.setOwnerId(currentUserId());
        String taskId = projectService.planOutline(request, currentUserRole());
        return ApiResponse.<Map<String, String>>builder()
                .data(Map.of("taskId", taskId))
                .build();
    }

    @GetMapping("/outline/{taskId}")
    public ApiResponse<JsonNode> getOutline(@PathVariable String taskId) {
        return ApiResponse.<JsonNode>builder()
                .data(projectService.getOutlineStatus(taskId, currentUserId()))
                .build();
    }

    /** The AI changes the outline under review at the user's request; returns {outline, deckTitle}. */
    @PostMapping("/outline/{taskId}/revise")
    public ApiResponse<JsonNode> reviseOutline(@PathVariable String taskId, @RequestBody OutlineReviseRequest request) {
        return ApiResponse.<JsonNode>builder()
                .data(projectService.reviseOutline(taskId, currentUserId(), request, currentUserRole()))
                .build();
    }

    @PostMapping("/projects/import")
    public ApiResponse<ProjectResponse> createImportedProject(@RequestBody ProjectImportRequest request) {
        return ApiResponse.<ProjectResponse>builder()
                .data(projectService.createImportedProject(currentUserId(), request))
                .build();
    }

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

    @GetMapping("/projects/{id}")
    public ApiResponse<ProjectResponse> getProjectById(@PathVariable UUID id) {
        return ApiResponse.<ProjectResponse>builder()
                .data(projectService.getProjectDetail(id, currentUserId()))
                .build();
    }

    @GetMapping("/projects/{id}/progress")
    public ApiResponse<ProjectProgressResponse> getProjectProgress(@PathVariable UUID id) {
        return ApiResponse.<ProjectProgressResponse>builder()
                .data(projectService.getProjectProgress(id, currentUserId()))
                .build();
    }

    @PostMapping("/theme-brief")
    public ApiResponse<JsonNode> themeBrief(@RequestBody Map<String, String> body) {
        return ApiResponse.<JsonNode>builder()
                .data(projectService.requestThemeBrief(body.get("subject")))
                .build();
    }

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

    @PostMapping("/projects/{id}/cancel")
    public ApiResponse<String> cancelProjectTask(@PathVariable UUID id) {
        projectService.cancelProjectTask(id, currentUserId());
        return ApiResponse.<String>builder()
                .data("Hủy tác vụ thành công")
                .build();
    }

    @PostMapping("/projects/{id}")
    public ApiResponse<ProjectResponse> updateProject(@PathVariable UUID id, @RequestBody ProjectUpdateRequest request) {
        return ApiResponse.<ProjectResponse>builder()
                .data(projectService.updateProject(id, currentUserId(), request))
                .build();
    }

    @GetMapping("/projects/{id}/pages")
    public ApiResponse<List<SlidePageResponse>> getSlidePages(@PathVariable UUID id) {
        return ApiResponse.<List<SlidePageResponse>>builder()
                .data(slidePageService.getSlidePages(id, currentUserId()))
                .build();
    }

    @PostMapping("/projects/{projectId}/pages/{pageId}")
    public ApiResponse<SlidePageResponse> updateSlidePage(
            @PathVariable UUID projectId,
            @PathVariable UUID pageId,
            @RequestBody SlidePageUpdateRequest request) {
        return ApiResponse.<SlidePageResponse>builder()
                .data(slidePageService.updateSlidePage(projectId, pageId, currentUserId(), request))
                .build();
    }

    @PostMapping("/projects/{id}/pages/sync")
    public ApiResponse<List<SlidePageResponse>> syncSlidePages(
            @PathVariable UUID id,
            @RequestBody List<SlidePageUpdateRequest> requests) {
        return ApiResponse.<List<SlidePageResponse>>builder()
                .data(slidePageService.syncSlidePages(id, currentUserId(), requests))
                .build();
    }

    @GetMapping("/projects/{id}/task-logs")
    public ApiResponse<List<AITaskLogResponse>> getProjectTaskLogs(@PathVariable UUID id) {
        return ApiResponse.<List<AITaskLogResponse>>builder()
                .data(projectService.getTaskLogs(id, currentUserId()))
                .build();
    }

    @DeleteMapping("/projects")
    public ApiResponse<String> deleteProjects(@RequestBody List<UUID> ids) {
        projectService.deleteProjects(ids, currentUserId());
        return ApiResponse.<String>builder()
                .data("Projects deleted successfully")
                .build();
    }

    @PostMapping(value = "/source-documents/upload", consumes = "multipart/form-data")
    public ApiResponse<Map<String, Object>> uploadFile(@RequestParam("file") MultipartFile file) {
        return ApiResponse.<Map<String, Object>>builder()
                .data(sourceDocumentService.uploadFileOnly(currentUserId(), file))
                .build();
    }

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

    @GetMapping("/source-documents/{id}")
    public ApiResponse<SourceDocumentResponse> getDocumentById(@PathVariable UUID id) {
        return ApiResponse.<SourceDocumentResponse>builder()
                .data(sourceDocumentService.getDocument(id, currentUserId()))
                .build();
    }

    @GetMapping("/source-documents/{id}/view")
    public ApiResponse<String> getPresignedViewUrl(@PathVariable UUID id) {
        return ApiResponse.<String>builder()
                .data(sourceDocumentService.generatePresignedViewUrl(id, currentUserId()))
                .build();
    }

    @GetMapping("/projects/{id}/image-proxy")
    public ResponseEntity<byte[]> proxyProjectImage(@PathVariable UUID id, @RequestParam String url) {
        ProjectImageProxyService.ProxiedImage image = projectImageProxyService.proxyProjectImage(id, currentUserId(), url);
        return ResponseEntity.ok()
                .cacheControl(CacheControl.noStore())
                .contentType(image.contentType())
                .body(image.bytes());
    }

    @GetMapping("/source-documents/view-url")
    public ApiResponse<String> getPresignedViewUrlByStorageUrl(@RequestParam String url) {
        return ApiResponse.<String>builder()
                .data(sourceDocumentService.generatePresignedViewUrl(url, currentUserId()))
                .build();
    }

    @DeleteMapping("/source-documents")
    public ApiResponse<String> deleteDocuments(@RequestBody List<UUID> ids) {
        sourceDocumentService.deleteDocuments(ids, currentUserId());
        return ApiResponse.<String>builder()
                .data("Documents deleted successfully")
                .build();
    }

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
