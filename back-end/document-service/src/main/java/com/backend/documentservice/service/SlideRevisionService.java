package com.backend.documentservice.service;

import com.backend.documentservice.client.SubscriptionClient;
import com.backend.documentservice.dto.request.InternalQuotaRequest;
import com.backend.documentservice.dto.request.ProjectReviseRequest;
import com.backend.documentservice.dto.response.ApiResponse;
import com.backend.documentservice.dto.response.ProjectResponse;
import com.backend.documentservice.dto.response.QuotaCheckResponse;
import com.backend.documentservice.entity.AITaskLog;
import com.backend.documentservice.entity.Project;
import com.backend.documentservice.entity.SlidePage;
import com.backend.documentservice.exception.AppException;
import com.backend.documentservice.exception.ErrorCode;
import com.backend.documentservice.mapper.ProjectMapper;
import com.backend.documentservice.repository.AITaskLogRepository;
import com.backend.documentservice.repository.ProjectRepository;
import com.backend.documentservice.repository.SlidePageRepository;
import com.backend.documentservice.util.Constants;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.cache.annotation.CacheConfig;
import org.springframework.cache.annotation.CacheEvict;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Chỉnh sửa bài trình chiếu bằng AI: giữ chỗ hạn mức, gửi yêu cầu sửa, lưu kết quả hoặc hoàn lại khi lỗi. */
@Service
@RequiredArgsConstructor
@Slf4j
@CacheConfig(cacheNames = "projects")
public class SlideRevisionService {

    private final ProjectService projectService;
    private final SlideDeckService slideDeckService;
    private final ProjectRepository projectRepository;
    private final AITaskLogRepository aiTaskLogRepository;
    private final SlidePageRepository slidePageRepository;
    private final ProjectMapper projectMapper;
    private final AiService aiService;
    private final ObjectMapper objectMapper;
    private final SubscriptionClient subscriptionClient;

    @Transactional
    @CacheEvict(allEntries = true)
    public ProjectResponse requestSlideRevision(UUID projectId, UUID userId, ProjectReviseRequest request, String userRole) {
        Project project = projectRepository.findById(projectId)
                .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));

        if (!project.getOwnerId().equals(userId)) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        if (project.getAiTaskId() == null || project.getAiTaskId().isBlank()) {
            throw new AppException(ErrorCode.AI_API_ERROR, "Project chua co AI task hoan thanh de sua.");
        }

        String revisionQuotaKey = "MAX_REVISIONS_PER_DAY";
        ApiResponse<QuotaCheckResponse> quotaResponse = subscriptionClient.checkQuota(userId, revisionQuotaKey);
        if (quotaResponse == null || quotaResponse.getData() == null || !quotaResponse.getData().isAllowed()) {
            throw new AppException(ErrorCode.QUOTA_EXCEEDED, "Da het luot sua slide trong ngay.");
        }
        subscriptionClient.consumeQuota(InternalQuotaRequest.builder()
                .userId(userId)
                .featureKey(revisionQuotaKey)
                .amount(1)
                .build());

        project.setStatus(Constants.PROJECT_STATUS.CREATE);
        project = projectRepository.save(project);

        AITaskLog reviseLog = AITaskLog.builder()
                .projectId(projectId)
                .taskType(Constants.TASK_TYPE.EXTRACT_TEXT)
                .status(Constants.TASK_STATUS.PROCESSING)
                .startedAt(Instant.now())
                .build();
        aiTaskLogRepository.save(reviseLog);

        return projectMapper.toDto(project);
    }

    /**
     * The completed AI task a revision starts from.
     *
     * <p>A deck opened from a PPTX file was never generated, and a generated deck's task expires
     * after the AI service's task TTL, so in both cases there is nothing to revise from. Rather
     * than refuse the edit, the deck as it currently stands is handed to the AI service, which
     * registers it as a completed task; the revision then proceeds like any other.
     */
    @Transactional
    public String getCurrentAiTaskId(UUID projectId, UUID userId) {
        Project project = projectRepository.findById(projectId)
                .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));

        if (!project.getOwnerId().equals(userId)) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        String taskId = project.getAiTaskId();
        if (taskId != null && !taskId.isBlank() && aiTaskCanBeRevised(taskId)) {
            return taskId;
        }

        List<SlidePage> pages = slidePageRepository.findByProjectIdOrderByPageIndexAsc(projectId);
        List<SlidePage> backfilled = pages.stream().filter(slideDeckService::fillTextFromElements).toList();
        if (!backfilled.isEmpty()) {
            slidePageRepository.saveAll(backfilled);
            log.info("[document-service] Da suy ra tieu de/noi dung tu element cho {} slide cua project {}",
                    backfilled.size(), projectId);
        }
        String currentSpecJson = pages.isEmpty() ? null : slideDeckService.buildCurrentSpecJson(pages);
        if (currentSpecJson == null) {
            throw new AppException(ErrorCode.AI_API_ERROR, "Project chua co slide de sua.");
        }

        String adoptedTaskId = aiService.adoptSlideSpec(currentSpecJson, project.getName());
        project.setAiTaskId(adoptedTaskId);
        projectRepository.save(project);
        log.info("[document-service] Da nhan deck hien tai lam nguon sua cho project {}: task {}",
                projectId, adoptedTaskId);
        return adoptedTaskId;
    }

    /** Whether the AI service still holds this task as a completed slide spec. */
    private boolean aiTaskCanBeRevised(String taskId) {
        try {
            JsonNode status = aiService.checkAiTaskStatus(taskId);
            return "completed".equalsIgnoreCase(status.path("status").asText(""))
                    && "json_spec".equals(status.path("result").path("mode").asText(""));
        } catch (Exception e) {
            log.warn("[document-service] Khong kiem tra duoc AI task {}: {}", taskId, e.getMessage());
            return false;
        }
    }

    @Async
    public void reviseSlidesAsync(UUID projectId, UUID userId, String sourceTaskId, ProjectReviseRequest request, String userRole) {
        AtomicReference<String> submittedRevisionTaskId = new AtomicReference<>();
        try {
            Project project = projectRepository.findById(projectId)
                    .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));
            String effectiveUserRole = projectService.resolveUserRole(project.getOwnerId(), userRole);
            List<SlidePage> pagesBeforeRevision = slidePageRepository.findByProjectIdOrderByPageIndexAsc(projectId);
            List<String> persistedImageUrls = pagesBeforeRevision
                    .stream()
                    .map(SlidePage::getImageUrl)
                    .collect(Collectors.toList());
            String currentSpecJson = slideDeckService.buildCurrentSpecJson(pagesBeforeRevision);

            JsonNode aiResponse = aiService.reviseSlides(
                    sourceTaskId,
                    request.getRevisionPrompt(),
                    effectiveUserRole,
                    request.getGenerateImages(),
                    request.getRevisionScope(),
                    request.getSlideIndex(),
                    request.getSlideNumber(),
                    request.getContextSlideNumber(),
                    request.getImageLimit(),
                    currentSpecJson,
                    taskId -> {
                        submittedRevisionTaskId.set(taskId);
                        Project proj = projectRepository.findById(projectId).orElse(project);
                        proj.setAiTaskId(taskId);
                        projectRepository.save(proj);
                    }
            );

            JsonNode parsedResponse = TextEncodingFixer.fixJsonNodeEncoding(aiResponse);
            preservePersistedImagesWhenRevisionDidNotChangeImages(parsedResponse, persistedImageUrls);
            Project proj = projectRepository.findById(projectId).orElse(project);

            String deckTitle = parsedResponse.path("deck").path("title").asText("");
            if (!deckTitle.isEmpty()) {
                proj.setName(deckTitle);
            }

            slideDeckService.replaceSlidePagesFromDeck(proj, parsedResponse, pagesBeforeRevision);
            projectService.updateAiTaskLogsFromProgress(proj.getId(), "completed", null);
            proj.setStatus(Constants.PROJECT_STATUS.DONE);
            projectRepository.save(proj);
            log.info("[document-service] Da cap nhat slide sau khi revise, project ID: {}", projectId);
        } catch (AppException e) {
            revertRevisionQuota(userId);
            log.error("[document-service] Loi ung dung khi revise slide tu AI cho project ID: {}", projectId, e);
            projectService.updateAiTaskLogsFromProgress(projectId, "failed", objectMapper.createObjectNode().put("error", e.getMessage()));
            restoreRevisionSourceTask(projectId, sourceTaskId, submittedRevisionTaskId.get());
        } catch (Exception e) {
            revertRevisionQuota(userId);
            log.error("[document-service] That bai khi revise slide tu AI cho project ID: {}", projectId, e);
            projectService.updateAiTaskLogsFromProgress(projectId, "failed", objectMapper.createObjectNode().put("error", e.getMessage()));
            restoreRevisionSourceTask(projectId, sourceTaskId, submittedRevisionTaskId.get());
        }
    }

    private void preservePersistedImagesWhenRevisionDidNotChangeImages(
            JsonNode parsedResponse,
            List<String> persistedImageUrls
    ) {
        if (!(parsedResponse instanceof ObjectNode) || persistedImageUrls == null) {
            return;
        }

        Set<String> changedFields = new HashSet<>();
        JsonNode changedFieldsNode = parsedResponse.path("changed_fields");
        if (changedFieldsNode.isArray()) {
            changedFieldsNode.forEach(item -> changedFields.add(item.asText("").trim().toLowerCase()));
        }
        if (changedFields.contains("image") || changedFields.contains("image_partial")) {
            return;
        }

        JsonNode slidesNode = parsedResponse.path("deck").path("slides");
        if (!(slidesNode instanceof ArrayNode slides)) {
            return;
        }

        int count = Math.min(slides.size(), persistedImageUrls.size());
        for (int i = 0; i < count; i++) {
            JsonNode slideNode = slides.get(i);
            if (!(slideNode instanceof ObjectNode slide)) {
                continue;
            }
            String persistedUrl = persistedImageUrls.get(i);
            if (persistedUrl == null || persistedUrl.isBlank()) {
                slide.remove("image");
                continue;
            }
            ObjectNode image = objectMapper.createObjectNode();
            image.put("url", persistedUrl);
            slide.set("image", image);
        }
    }

    private void restoreRevisionSourceTask(UUID projectId, String sourceTaskId, String failedRevisionTaskId) {
        Project project = projectRepository.findById(projectId).orElse(null);
        if (project == null) {
            return;
        }

        String currentTaskId = project.getAiTaskId();
        boolean stillOwnsProjectTask = failedRevisionTaskId == null
                ? sourceTaskId.equals(currentTaskId)
                : failedRevisionTaskId.equals(currentTaskId);
        if (!stillOwnsProjectTask) {
            log.warn(
                    "[document-service] Skip restoring source task for project {} because a newer task is active: {}",
                    projectId,
                    currentTaskId
            );
            return;
        }

        project.setAiTaskId(sourceTaskId);
        // A failed revision must not invalidate the last successfully generated deck.
        project.setStatus(Constants.PROJECT_STATUS.DONE);
        projectRepository.save(project);
        log.info(
                "[document-service] Restored last successful AI task {} after revision task {} failed for project {}",
                sourceTaskId,
                failedRevisionTaskId,
                projectId
        );
    }

    private void revertRevisionQuota(UUID userId) {
        try {
            subscriptionClient.revertQuota(InternalQuotaRequest.builder()
                    .userId(userId)
                    .featureKey("MAX_REVISIONS_PER_DAY")
                    .amount(1)
                    .build());
        } catch (Exception quotaError) {
            log.error("Khong the hoan lai quota sua slide cho user {}", userId, quotaError);
        }
    }
}
