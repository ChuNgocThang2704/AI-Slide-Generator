package com.backend.documentservice.service;

import com.backend.documentservice.dto.request.OutlineReviseRequest;
import com.backend.documentservice.dto.request.ProjectCreateRequest;
import com.backend.documentservice.dto.request.ProjectImportRequest;
import com.backend.documentservice.dto.request.ProjectUpdateRequest;
import com.backend.documentservice.dto.response.ProjectResponse;
import com.backend.documentservice.dto.response.ProjectProgressResponse;
import com.backend.documentservice.dto.response.PageResponse;
import com.backend.documentservice.entity.Project;
import com.backend.documentservice.entity.SourceDocument;
import com.backend.documentservice.exception.AppException;
import com.backend.documentservice.exception.ErrorCode;
import com.backend.documentservice.dto.response.AITaskLogResponse;
import com.backend.documentservice.entity.AITaskLog;
import com.backend.documentservice.entity.SlidePage;
import com.backend.documentservice.repository.SlidePageRepository;
import com.backend.documentservice.repository.AITaskLogRepository;
import com.backend.documentservice.client.SubscriptionClient;
import com.backend.documentservice.dto.request.InternalQuotaRequest;
import com.backend.documentservice.dto.response.ApiResponse;
import com.backend.documentservice.dto.response.InternalUserStatusResponse;
import com.backend.documentservice.dto.response.QuotaCheckResponse;
import com.backend.documentservice.mapper.ProjectMapper;
import com.backend.documentservice.repository.ProjectRepository;
import com.backend.documentservice.repository.SourceDocumentRepository;
import com.backend.documentservice.util.Constants;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.cache.annotation.CacheConfig;
import org.springframework.cache.annotation.CacheEvict;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.scheduling.annotation.Async;

import java.text.Normalizer;
import java.time.Duration;
import java.time.Instant;
import java.util.*;
import java.util.stream.Collectors;

@Service
@RequiredArgsConstructor
@Slf4j
@CacheConfig(cacheNames = "projects")
public class ProjectService {

    private final ProjectRepository projectRepository;
    private final SourceDocumentRepository sourceDocumentRepository;
    private final AITaskLogRepository aiTaskLogRepository;
    private final SlidePageRepository slidePageRepository;
    private final ProjectMapper projectMapper;
    private final AiService aiService;
    private final ObjectMapper objectMapper;
    private final SlideDeckService slideDeckService;
    private final SubscriptionClient subscriptionClient;
    /** Who planned each outline (AI task id → user), so only they can read it or write a deck from it. */
    private final Map<String, UUID> outlineOwners = new java.util.concurrent.ConcurrentHashMap<>();

    @Value("${app.ai.url}")
    private String aiUrl;

    @Transactional
    @CacheEvict(allEntries = true)
    public ProjectResponse createProject(ProjectCreateRequest request, String userRole) {
        log.info("[document-service] tạo project mới cho user: {}, role: {}", request.getOwnerId(), userRole);
        validateGenerationPrompt(request);
        if (request.getOutlineTaskId() != null && !request.getOutlineTaskId().isBlank()
                && !request.getOwnerId().equals(outlineOwners.get(request.getOutlineTaskId()))) {
            // Only the user who planned an outline may write a deck from it.
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        // 1. Kiểm tra hạn mức (Quota) của user trước khi tạo project
        ensureDeckQuotaLeft(request.getOwnerId());

        String fileNameForName = null;

        if (request.getFileUrl() != null && !request.getFileUrl().isBlank()) {
            SourceDocument doc = SourceDocument.builder()
                    .userId(request.getOwnerId())
                    .fileName(request.getFileName())
                    .url(request.getFileUrl())
                    .fileSize(request.getFileSize())
                    .fileType(determineFileType(request.getFileName()))
                    .build();
            doc = sourceDocumentRepository.save(doc);
            request.setSourceDocId(doc.getId());
            fileNameForName = request.getFileName();
        } 
        else if (request.getSourceDocId() != null) {
            SourceDocument doc = sourceDocumentRepository.findById(request.getSourceDocId())
                    .orElseThrow(() -> new AppException(ErrorCode.DOCUMENT_NOT_FOUND));
            
            if (!doc.getUserId().equals(request.getOwnerId())) {
                log.warn("[document-service] user {} sử dụng tài liệu {} của người khác", request.getOwnerId(), request.getSourceDocId());
                throw new AppException(ErrorCode.ACCESS_DENIED);
            }
            fileNameForName = doc.getFileName();
        }

        String generatedName = ProjectNameGenerator.generateProjectName(request.getPrompt(), fileNameForName);

        Project project = Project.builder()
                .name(generatedName)
                .ownerId(request.getOwnerId())
                .sourceDocId(request.getSourceDocId())
                .templateId(request.getTemplateId())
                .initialPrompt(request.getPrompt())
                .status(Constants.PROJECT_STATUS.CREATE)
                .build();

        project = projectRepository.save(project);
        log.info("[document-service] lưu project thành công, id: {}, tên: {}", project.getId(), project.getName());

        return projectMapper.toDto(project);
    }

    /**
     * Throws when the user has no deck left, counting decks still being built. A plan limits decks per day
     * (MAX_SLIDES_PER_DAY), for the whole account (MAX_SLIDES_TOTAL, the Free trial), or both; a key the plan
     * does not set comes back as allowed, so both are always asked.
     */
    private void ensureDeckQuotaLeft(UUID ownerId) {
        // A deck is charged when it finishes, so decks still being built are not in the usage yet.
        // They count against what is left, or several created together would all pass this check.
        // Only recent ones: a deck left unfinished by a restart must not block the user for good.
        long inProgress = projectRepository.countByOwnerIdAndStatusAndCreatedAtAfter(
                ownerId, Constants.PROJECT_STATUS.CREATE, Instant.now().minus(Duration.ofMinutes(25)));
        ensureDeckLeft(ownerId, Constants.QUOTA_KEY.DECKS_PER_DAY, inProgress, ErrorCode.QUOTA_EXCEEDED);
        ensureDeckLeft(ownerId, Constants.QUOTA_KEY.DECKS_TOTAL, inProgress, ErrorCode.TRIAL_QUOTA_EXCEEDED);
    }

    private void ensureDeckLeft(UUID ownerId, String featureKey, long inProgress, ErrorCode whenUsedUp) {
        ApiResponse<QuotaCheckResponse> response = subscriptionClient.checkQuota(ownerId, featureKey);
        QuotaCheckResponse quota = response == null ? null : response.getData();
        if (quota == null || !quota.isAllowed() || inProgress >= quota.getRemaining()) {
            throw new AppException(whenUsedUp);
        }
    }

    /**
     * Step one of a reviewed deck: asks the AI for the outline only and returns the AI task id.
     * Nothing is saved and no quota is used; the deck is created (and charged) once the user approves.
     */
    public String planOutline(ProjectCreateRequest request, String userRole) throws JsonProcessingException {
        validateGenerationPrompt(request);
        // No outline for a user who could not create the deck afterwards.
        ensureDeckQuotaLeft(request.getOwnerId());

        String documentUrl = "";
        String fileName = "";
        if (request.getFileUrl() != null && !request.getFileUrl().isBlank()) {
            documentUrl = request.getFileUrl();
            fileName = request.getFileName();
        } else if (request.getSourceDocId() != null) {
            SourceDocument doc = sourceDocumentRepository.findById(request.getSourceDocId())
                    .orElseThrow(() -> new AppException(ErrorCode.DOCUMENT_NOT_FOUND));
            if (!doc.getUserId().equals(request.getOwnerId())) {
                throw new AppException(ErrorCode.ACCESS_DENIED);
            }
            documentUrl = doc.getUrl();
            fileName = doc.getFileName();
        }

        String taskId = aiService.planOutline(request.getPrompt(), documentUrl, fileName,
                resolveUserRole(request.getOwnerId(), userRole), request.getPresentationMode());
        if (outlineOwners.size() > 10_000) {
            outlineOwners.clear();  // only a bound: an outline is used within minutes of being planned
        }
        outlineOwners.put(taskId, request.getOwnerId());
        return taskId;
    }

    /** Progress of an outline being planned, and the outline once it is ready: {status, progress, outline, ...}. */
    public JsonNode getOutlineStatus(String taskId, UUID ownerId) {
        if (!ownerId.equals(outlineOwners.get(taskId))) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }
        JsonNode aiStatus = aiService.checkAiTaskStatus(taskId);
        String status = aiStatus.path("status").asText("");
        ObjectNode response = objectMapper.createObjectNode();
        response.put("status", status);
        response.put("progress", aiStatus.path("progress").asInt(0));
        JsonNode result = aiStatus.path("result");
        if ("completed".equalsIgnoreCase(status)) {
            response.set("outline", result.path("outline"));
            response.put("deckTitle", result.path("deck_title").asText(""));
            response.put("presentationMode", result.path("presentation_mode").asText(""));
        } else if ("error".equalsIgnoreCase(status) || "failed".equalsIgnoreCase(status)) {
            response.put("errorMessage", result.path("error").asText("Không lập được dàn ý."));
        }
        return response;
    }

    /**
     * The AI changes the outline under review at the user's request. Only the user who planned the outline may change
     * it; nothing is charged, since the deck is charged only when it is created.
     */
    public JsonNode reviseOutline(String taskId, UUID ownerId, OutlineReviseRequest request, String userRole) {
        if (!ownerId.equals(outlineOwners.get(taskId))) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }
        String instruction = request.getInstruction() == null ? "" : request.getInstruction().trim();
        if (instruction.length() < 3) {
            throw new AppException(ErrorCode.AI_API_ERROR, "Hãy nhập yêu cầu sửa dàn ý.");
        }
        if (instruction.length() > 1000) {
            instruction = instruction.substring(0, 1000);
        }
        String outlineJson = request.getOutline() == null || request.getOutline().isNull()
                ? "" : request.getOutline().toString();
        JsonNode revised = aiService.reviseOutline(taskId, outlineJson, instruction,
                resolveUserRole(ownerId, userRole));
        ObjectNode response = objectMapper.createObjectNode();
        response.set("outline", revised.path("outline"));
        response.put("deckTitle", revised.path("deck_title").asText(""));
        response.put("revisionsLeft", revised.path("revisions_left").asInt(0));
        return response;
    }

    /**
     * Creates a project straight from a file the caller already parsed (see step 5: opening a
     * real .pptx to edit), skipping the AI generation pipeline entirely — its slides come right
     * after from syncSlidePages, not from generateSlidesAsync.
     */
    // The dashboard's project list is cached per user/page: without this the new project
    // would not appear there until that cache expired.
    @CacheEvict(allEntries = true)
    public ProjectResponse createImportedProject(UUID ownerId, ProjectImportRequest request) {
        log.info("[document-service] tạo project từ file đã import cho user: {}", ownerId);
        Project project = Project.builder()
                .name(firstNonBlank(request.getName(), "Bài trình chiếu đã mở"))
                .ownerId(ownerId)
                .templateId(request.getTemplateId())
                .status(Constants.PROJECT_STATUS.DONE)
                .build();
        project = projectRepository.save(project);
        return projectMapper.toDto(project);
    }

    private static String firstNonBlank(String value, String fallback) {
        return value == null || value.isBlank() ? fallback : value;
    }

    private void validateGenerationPrompt(ProjectCreateRequest request) {
        String prompt = request.getPrompt() == null ? "" : request.getPrompt().trim();
        long meaningfulWords = Arrays.stream(prompt.split("\\s+"))
                .map(word -> word.replaceAll("[^\\p{L}\\p{N}]", ""))
                .filter(word -> word.length() >= 2)
                .count();
        boolean hasDocument = (request.getFileUrl() != null && !request.getFileUrl().isBlank())
                || request.getSourceDocId() != null;

        if (prompt.length() < 10 || meaningfulWords < 3) {
            throw new AppException(
                    ErrorCode.INVALID_GENERATION_PROMPT,
                    hasDocument
                            ? "Vui lòng mô tả mục đích và phạm vi nội dung cần tạo từ tài liệu."
                            : "Vui lòng mô tả rõ chủ đề hoặc mục tiêu của bài trình chiếu."
            );
        }

        String folded = Normalizer.normalize(prompt, Normalizer.Form.NFD)
                .replaceAll("\\p{M}", "")
                .toLowerCase(Locale.ROOT)
                .replaceAll("\\s+", " ")
                .trim();
        if (hasDocument && folded.matches(
                "^(?:hay )?(?:tao|lam|create|make)\\s+(?:slide|slides|presentation)"
                        + "(?:\\s+(?:tu|from)\\s+(?:file|tep|tai lieu).*)?$"
        )) {
            throw new AppException(
                    ErrorCode.INVALID_GENERATION_PROMPT,
                    "Yêu cầu còn quá chung chung. Hãy nêu mục đích và phạm vi như toàn bộ tài liệu hoặc chương cụ thể."
            );
        }
    }

    @Async
    public void generateSlidesAsync(UUID projectId, String userRole, String presentationMode,
                                    String outlineTaskId, String outlineJson) {
        try {
            Project project = projectRepository.findById(projectId)
                    .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));
            String effectiveUserRole = resolveUserRole(project.getOwnerId(), userRole);

            String documentUrl = "";
            String fileName = "";
            if (project.getSourceDocId() != null) {
                SourceDocument doc = sourceDocumentRepository.findById(project.getSourceDocId())
                        .orElseThrow(() -> new AppException(ErrorCode.DOCUMENT_NOT_FOUND));
                documentUrl = doc.getUrl();
                fileName = doc.getFileName();
            }

            // Khởi tạo Task Log EXTRACT_TEXT ban đầu
            AITaskLog textTaskLog = AITaskLog.builder()
                    .projectId(projectId)
                    .taskType(Constants.TASK_TYPE.EXTRACT_TEXT)
                    .status(Constants.TASK_STATUS.PROCESSING)
                    .startedAt(Instant.now())
                    .build();
            aiTaskLogRepository.save(textTaskLog);

            final String finalDocumentUrl = documentUrl;
            final String finalFileName = fileName;

            try {
                JsonNode aiResponse = aiService.generateSlides(
                    project.getInitialPrompt(), 
                    finalDocumentUrl, 
                    finalFileName, 
                    effectiveUserRole, presentationMode, outlineTaskId, outlineJson,
                    taskId -> {
                        Project proj = projectRepository.findById(projectId).orElse(project);
                        proj.setAiTaskId(taskId);
                        projectRepository.save(proj);
                    }
                );

                JsonNode parsedResponse = TextEncodingFixer.fixJsonNodeEncoding(aiResponse);
                
                Project proj = projectRepository.findById(projectId).orElse(project);
                
                String deckTitle = parsedResponse.path("deck").path("title").asText("");
                slideDeckService.applyDeckMetadata(proj, parsedResponse.path("deck"));

                // Cập nhật cả 2 task log sang SUCCESS khi hoàn thành
                updateAiTaskLogsFromProgress(proj.getId(), "completed", null);

                JsonNode generatedSlides = parsedResponse.path("deck").path("slides");
                String coverTitle = generatedSlides.isArray() && !generatedSlides.isEmpty()
                        ? generatedSlides.get(0).path("title").asText("").trim()
                        : "";
                if (ProjectNameGenerator.isUsableGeneratedProjectName(coverTitle)) {
                    proj.setName(coverTitle);
                } else if (ProjectNameGenerator.isUsableGeneratedProjectName(deckTitle)) {
                    proj.setName(deckTitle.trim());
                }
                log.info("[document-service] AI sinh thành công {} slide cho project ID: {}", generatedSlides.size(), proj.getId());

                ObjectMapper mapper = new ObjectMapper();
                List<SlidePage> slidePagesToSave = new ArrayList<>();

                for (int i = 0; i < generatedSlides.size(); i++) {
                    JsonNode slideNode = generatedSlides.get(i);
                    
                    int index = slideNode.path("index").asInt(i);
                    String title = slideNode.path("title").asText("");
                    String notes = slideNode.path("notes").asText("");
                    String layout = slideNode.path("layout").asText("text_only");
                    String primaryVisual = slideNode.path("primary_visual").asText("");
                    boolean likelyMulti = slideNode.path("likely_multi_pptx_slides").asBoolean(false);
                    String pedagogicalRole = slideNode.path("pedagogical_role").asText("");

                    String imageUrl = "";
                    JsonNode imageNode = slideNode.path("image");
                    if (imageNode.isObject()) {
                        imageUrl = imageNode.path("url").asText("");
                    }

                    if (imageUrl != null && imageUrl.startsWith("/")) {
                        imageUrl = aiUrl + imageUrl;
                    }

                    String bulletsJson = mapper.writeValueAsString(slideNode.path("bullets"));
                    String chartJson = slideNode.hasNonNull("chart") && !slideNode.path("chart").isNull() 
                            ? mapper.writeValueAsString(slideNode.path("chart")) : null;
                    String tableJson = slideNode.hasNonNull("table") && !slideNode.path("table").isNull() 
                            ? mapper.writeValueAsString(slideNode.path("table")) : null;
                    String sourcePagesJson = slideNode.hasNonNull("source_pages")
                            ? mapper.writeValueAsString(slideNode.path("source_pages")) : null;

                    SlidePage slidePage = SlidePage.builder()
                            .projectId(proj.getId())
                            .pageIndex(index)
                            .title(title)
                            .bullets(bulletsJson)
                            .notes(notes)
                            .chart(chartJson)
                            .table(tableJson)
                            .imageUrl(imageUrl)
                            .layout(layout)
                            .primaryVisual(primaryVisual)
                            .likelyMultiPptxSlides(likelyMulti)
                            .pedagogicalRole(pedagogicalRole)
                            .sourcePages(sourcePagesJson)
                            .build();
                    slidePagesToSave.add(slidePage);
                }
                slidePageRepository.saveAll(slidePagesToSave);
                proj.setStatus(Constants.PROJECT_STATUS.DONE);
                projectRepository.save(proj);
                log.info("[document-service] Đã lưu thành công các slide.");

                // Both counters move whatever the plan: the account total is what a Free trial spends,
                // and a paid user who drops back to Free has already had more than the trial.
                for (String deckKey : List.of(Constants.QUOTA_KEY.DECKS_PER_DAY, Constants.QUOTA_KEY.DECKS_TOTAL)) {
                    try {
                        subscriptionClient.consumeQuota(InternalQuotaRequest.builder()
                                .userId(proj.getOwnerId())
                                .featureKey(deckKey)
                                .amount(1)
                                .build());
                    } catch (Exception ex) {
                        log.error("[document-service] Lỗi khi trừ hạn mức {} của user {}", deckKey, proj.getOwnerId(), ex);
                    }
                }
            } catch (AppException e) {
                log.error("[document-service] Lỗi ứng dụng khi sinh slide từ AI cho project ID: {}", projectId, e);
                updateAiTaskLogsFromProgress(
                        projectId,
                        "failed",
                        objectMapper.createObjectNode().put("error", e.getMessage()));
                Project proj = projectRepository.findById(projectId).orElse(project);
                proj.setStatus(Constants.PROJECT_STATUS.FAILED);
                projectRepository.save(proj);
            } catch (Exception e) {
                log.error("[document-service] Thất bại khi sinh slide từ AI cho project ID: {}", projectId, e);
                String errorMessage = e.getMessage() == null || e.getMessage().isBlank()
                        ? "Unknown error while generating slides"
                        : e.getMessage();
                updateAiTaskLogsFromProgress(
                        projectId,
                        "failed",
                        objectMapper.createObjectNode().put("error", errorMessage));
                Project proj = projectRepository.findById(projectId).orElse(project);
                proj.setStatus(Constants.PROJECT_STATUS.FAILED);
                projectRepository.save(proj);
            }
        } catch (Exception e) {
            log.error("[document-service] Lỗi nghiêm trọng trong luồng xử lý bất đồng bộ project ID: {}", projectId, e);
            String errorMessage = e.getMessage() == null || e.getMessage().isBlank()
                    ? "Unexpected error while preparing slide generation"
                    : e.getMessage();
            updateAiTaskLogsFromProgress(
                    projectId,
                    "failed",
                    objectMapper.createObjectNode().put("error", errorMessage));
            projectRepository.findById(projectId).ifPresent(project -> {
                project.setStatus(Constants.PROJECT_STATUS.FAILED);
                projectRepository.save(project);
            });
        }
    }

    public JsonNode requestThemeBrief(String subject) {
        String text = subject == null ? "" : subject.trim();
        if (text.length() < 3) {
            return objectMapper.createObjectNode().put("ok", false);
        }
        return aiService.themeBrief(text.length() > 1500 ? text.substring(0, 1500) : text);
    }

    @Transactional
    public ProjectProgressResponse getProjectProgress(UUID projectId, UUID userId) {
        log.info("[document-service] Lấy tiến trình project id: {} của user: {}", projectId, userId);
        Project project = projectRepository.findById(projectId)
                .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));

        if (!project.getOwnerId().equals(userId)) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        if (project.getStatus() == Constants.PROJECT_STATUS.DONE) {
            AITaskLog latestTask = findLatestProjectTask(projectId);
            if (latestTask != null && latestTask.getStatus() == Constants.TASK_STATUS.FAILED) {
                return ProjectProgressResponse.builder()
                        .projectId(projectId)
                        .aiTaskId(project.getAiTaskId())
                        .projectStatus(project.getStatus())
                        .aiStatus("failed")
                        .progress(0)
                        .errorMessage(latestTask.getErrorMessage())
                        .build();
            }
            return ProjectProgressResponse.builder()
                    .projectId(projectId)
                    .aiTaskId(project.getAiTaskId())
                    .projectStatus(project.getStatus())
                    .aiStatus("completed")
                    .progress(100)
                    .build();
        }

        if (project.getStatus() == Constants.PROJECT_STATUS.FAILED) {
            return ProjectProgressResponse.builder()
                    .projectId(projectId)
                    .aiTaskId(project.getAiTaskId())
                    .projectStatus(project.getStatus())
                    .aiStatus("failed")
                    .progress(0)
                    .errorMessage(findProjectFailureMessage(projectId))
                    .build();
        }

        if (project.getAiTaskId() == null || project.getAiTaskId().isBlank()) {
            return ProjectProgressResponse.builder()
                    .projectId(projectId)
                    .projectStatus(project.getStatus())
                    .aiStatus("processing")
                    .progress(0)
                    .build();
        }

        try {
            JsonNode aiStatusResponse = aiService.checkAiTaskStatus(project.getAiTaskId());
            String aiStatus = aiStatusResponse.path("status").asText("processing");
            int progress = aiStatusResponse.path("progress").asInt(0);
            JsonNode resultNode = aiStatusResponse.path("result");

            // Đồng bộ trạng thái vào bảng ai_task_logs thực tế theo tiến trình AI
            updateAiTaskLogsFromProgress(projectId, aiStatus, resultNode);

            ProjectProgressResponse.ProjectProgressResponseBuilder responseBuilder = ProjectProgressResponse.builder()
                    .projectId(projectId)
                    .aiTaskId(project.getAiTaskId())
                    .aiStatus(aiStatus)
                    .progress(progress);

            if (resultNode != null && !resultNode.isNull()) {
                try {
                    Object resultObj = objectMapper.treeToValue(resultNode, Object.class);
                    responseBuilder.result(resultObj);
                } catch (Exception ex) {
                    log.warn("[document-service] Lỗi khi parse result node từ AI status", ex);
                }
            }

            if ("completed".equalsIgnoreCase(aiStatus)) {
                responseBuilder.projectStatus(Constants.PROJECT_STATUS.CREATE);
            } else if ("error".equalsIgnoreCase(aiStatus) || "failed".equalsIgnoreCase(aiStatus)) {
                String errorMsg = resultNode.path("error").asText("Lỗi từ AI Engine");
                project.setStatus(Constants.PROJECT_STATUS.FAILED);
                projectRepository.save(project);

                responseBuilder.projectStatus(Constants.PROJECT_STATUS.FAILED);
                responseBuilder.errorMessage(errorMsg);
            } else {
                responseBuilder.projectStatus(Constants.PROJECT_STATUS.CREATE);
            }

            return responseBuilder.build();
        } catch (Exception e) {
            log.error("[document-service] Lỗi gọi AI Engine check status cho project: {}", projectId, e);
            return ProjectProgressResponse.builder()
                    .projectId(projectId)
                    .aiTaskId(project.getAiTaskId())
                    .projectStatus(project.getStatus())
                    .aiStatus("processing")
                    .progress(0)
                    .errorMessage("Lỗi kết nối AI Engine: " + e.getMessage())
                    .build();
        }
    }

    private String findProjectFailureMessage(UUID projectId) {
        return aiTaskLogRepository.findByProjectIdOrderByStartedAtDesc(projectId).stream()
                .filter(taskLog -> taskLog.getErrorMessage() != null
                        && !taskLog.getErrorMessage().isBlank())
                .findFirst()
                .map(AITaskLog::getErrorMessage)
                .orElse("Lỗi từ AI Engine");
    }

    private AITaskLog findLatestProjectTask(UUID projectId) {
        return aiTaskLogRepository.findByProjectIdOrderByStartedAtDesc(projectId).stream()
                .findFirst()
                .orElse(null);
    }

    String resolveUserRole(UUID userId, String fallbackRole) {
        try {
            ApiResponse<InternalUserStatusResponse> response =
                    subscriptionClient.getUserStatus(userId);
            String roleName = response != null && response.getData() != null
                    ? response.getData().getRoleName()
                    : null;
            if (roleName != null && !roleName.isBlank()) {
                log.info("[document-service] Resolved active subscription role {} for user {}", roleName, userId);
                return roleName;
            }
        } catch (Exception e) {
            log.warn(
                    "[document-service] Cannot resolve active subscription for user {}; using token role {}",
                    userId,
                    fallbackRole,
                    e);
        }
        return fallbackRole == null || fallbackRole.isBlank()
                ? Constants.USER_ROLES.USER_FREE
                : fallbackRole;
    }

    void updateAiTaskLogsFromProgress(UUID projectId, String aiStatus, JsonNode resultNode) {
        try {
            List<AITaskLog> taskLogs = aiTaskLogRepository.findByProjectIdOrderByStartedAtDesc(projectId);
            
            AITaskLog textLog = taskLogs.stream()
                    .filter(l -> l.getTaskType() != null && l.getTaskType() == Constants.TASK_TYPE.EXTRACT_TEXT)
                    .findFirst()
                    .orElseGet(() -> {
                        AITaskLog log = AITaskLog.builder()
                                .projectId(projectId)
                                .taskType(Constants.TASK_TYPE.EXTRACT_TEXT)
                                .status(Constants.TASK_STATUS.PROCESSING)
                                .startedAt(Instant.now())
                                .build();
                        return aiTaskLogRepository.save(log);
                    });

            AITaskLog imageLog = taskLogs.stream()
                    .filter(l -> l.getTaskType() != null && l.getTaskType() == Constants.TASK_TYPE.GEN_IMAGE)
                    .findFirst()
                    .orElse(null);

            if ("completed".equalsIgnoreCase(aiStatus)) {
                if (textLog.getStatus() != Constants.TASK_STATUS.SUCCESS) {
                    textLog.setStatus(Constants.TASK_STATUS.SUCCESS);
                    if (textLog.getCompletedAt() == null) textLog.setCompletedAt(Instant.now());
                    aiTaskLogRepository.save(textLog);
                }
                if (imageLog == null) {
                    imageLog = AITaskLog.builder()
                            .projectId(projectId)
                            .taskType(Constants.TASK_TYPE.GEN_IMAGE)
                            .status(Constants.TASK_STATUS.SUCCESS)
                            .startedAt(Instant.now())
                            .completedAt(Instant.now())
                            .build();
                    aiTaskLogRepository.save(imageLog);
                } else if (imageLog.getStatus() != Constants.TASK_STATUS.SUCCESS) {
                    imageLog.setStatus(Constants.TASK_STATUS.SUCCESS);
                    if (imageLog.getCompletedAt() == null) imageLog.setCompletedAt(Instant.now());
                    aiTaskLogRepository.save(imageLog);
                }
                return;
            }

            if ("error".equalsIgnoreCase(aiStatus) || "failed".equalsIgnoreCase(aiStatus)) {
                String errorMsg = resultNode != null && resultNode.hasNonNull("error") ? resultNode.path("error").asText() : "Lỗi từ AI Engine";
                if (textLog.getStatus() == Constants.TASK_STATUS.PROCESSING) {
                    textLog.setStatus(Constants.TASK_STATUS.FAILED);
                    textLog.setErrorMessage(errorMsg);
                    textLog.setCompletedAt(Instant.now());
                    aiTaskLogRepository.save(textLog);
                }
                if (imageLog != null && imageLog.getStatus() == Constants.TASK_STATUS.PROCESSING) {
                    imageLog.setStatus(Constants.TASK_STATUS.FAILED);
                    imageLog.setErrorMessage(errorMsg);
                    imageLog.setCompletedAt(Instant.now());
                    aiTaskLogRepository.save(imageLog);
                }
                return;
            }

            if (resultNode != null && !resultNode.isNull() && resultNode.isObject()) {
                if (resultNode.has("images")) {
                    if (textLog.getStatus() != Constants.TASK_STATUS.SUCCESS) {
                        textLog.setStatus(Constants.TASK_STATUS.SUCCESS);
                        if (textLog.getCompletedAt() == null) textLog.setCompletedAt(Instant.now());
                        aiTaskLogRepository.save(textLog);
                    }
                    if (imageLog == null) {
                        imageLog = AITaskLog.builder()
                                .projectId(projectId)
                                .taskType(Constants.TASK_TYPE.GEN_IMAGE)
                                .status(Constants.TASK_STATUS.PROCESSING)
                                .startedAt(Instant.now())
                                .build();
                        aiTaskLogRepository.save(imageLog);
                    } else if (imageLog.getStatus() == Constants.TASK_STATUS.PENDING) {
                        imageLog.setStatus(Constants.TASK_STATUS.PROCESSING);
                        if (imageLog.getStartedAt() == null) imageLog.setStartedAt(Instant.now());
                        aiTaskLogRepository.save(imageLog);
                    }
                } else if (resultNode.has("chunks")) {
                    if (textLog.getStatus() == Constants.TASK_STATUS.PENDING) {
                        textLog.setStatus(Constants.TASK_STATUS.PROCESSING);
                        aiTaskLogRepository.save(textLog);
                    }
                }
            }
        } catch (Exception e) {
            log.warn("[document-service] Lỗi khi cập nhật ai_task_logs từ tiến trình AI", e);
        }
    }

    @Transactional
    public void cancelProjectTask(UUID projectId, UUID userId) {
        log.info("[document-service] Hủy tác vụ project id: {} cho user: {}", projectId, userId);
        Project project = projectRepository.findById(projectId)
                .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));

        if (!project.getOwnerId().equals(userId)) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        if (project.getStatus() != Constants.PROJECT_STATUS.CREATE) {
            log.warn("[document-service] Project {} không ở trạng thái PROCESSING, không thể hủy", projectId);
            return;
        }

        if (project.getAiTaskId() != null && !project.getAiTaskId().isBlank()) {
            try {
                aiService.cancelAiTask(project.getAiTaskId());
                log.info("[document-service] Đã gửi yêu cầu hủy AI task thành công: {}", project.getAiTaskId());
            } catch (Exception e) {
                log.error("[document-service] Lỗi khi gọi hủy AI task: {}", project.getAiTaskId(), e);
            }
        }

        project.setStatus(Constants.PROJECT_STATUS.FAILED);
        projectRepository.save(project);
    }

    /**
     * Danh sách phân trang của user. Lọc theo trạng thái và sắp xếp được thực hiện ở cơ sở dữ liệu
     * để áp dụng cho cả danh sách, không chỉ riêng trang đang xem.
     *
     * @param status        all (hoặc rỗng) | processing | completed | failed
     * @param sortBy        name | createdAt | updatedAt (khác thì dùng createdAt)
     * @param sortDirection asc | desc (khác thì dùng desc)
     */
    @Cacheable(key = "#userId.toString() + '|' + #search + '|' + #status + '|' + #sortBy + '|' + #sortDirection + '|' + #page + '|' + #size")
    public PageResponse<ProjectResponse> getProjectsByUser(
            UUID userId, String search, String status, String sortBy, String sortDirection, int page, int size) {
        log.info("[document-service] lấy danh sách project phân trang cho user: {}, search: {}, status: {}, sort: {} {}, page: {}, size: {}",
                userId, search, status, sortBy, sortDirection, page, size);
        Pageable pageable = PageRequest.of(Math.max(0, page), Math.max(1, Math.min(size, 100)),
                projectListSort(sortBy, sortDirection));
        String namePattern = nameLikePattern(search);
        Integer statusCode = projectStatusCode(status);

        Page<Project> projectPage = (namePattern == null && statusCode == null)
                ? projectRepository.findByOwnerId(userId, pageable)
                : projectRepository.findByOwnerIdAndFilters(userId, namePattern, statusCode, pageable);

        return PageResponse.<ProjectResponse>builder()
                .page(projectPage.getNumber())
                .size(projectPage.getSize())
                .totalElements(projectPage.getTotalElements())
                .totalPages(projectPage.getTotalPages())
                .items(projectPage.getContent().stream().map(projectMapper::toDto).collect(Collectors.toList()))
                .build();
    }

    /** Mẫu LIKE "chứa từ khóa"; % và _ người dùng gõ được coi là ký tự thường. Rỗng thì không lọc theo tên. */
    static String nameLikePattern(String search) {
        if (search == null || search.isBlank()) {
            return null;
        }
        String escaped = search.trim().replace("!", "!!").replace("%", "!%").replace("_", "!_");
        return "%" + escaped + "%";
    }

    /** Chỉ cho sắp xếp theo các cột đã biết; tên không phân biệt hoa thường, cùng giá trị thì mới tạo trước. */
    static Sort projectListSort(String sortBy, String sortDirection) {
        String field = switch (sortBy == null ? "" : sortBy) {
            case "name", "updatedAt", "createdAt" -> sortBy;
            default -> "createdAt";
        };
        Sort.Direction direction = "asc".equalsIgnoreCase(sortDirection) ? Sort.Direction.ASC : Sort.Direction.DESC;
        Sort.Order main = new Sort.Order(direction, field);
        if ("name".equals(field)) {
            main = main.ignoreCase();
        }
        return "createdAt".equals(field)
                ? Sort.by(main)
                : Sort.by(main, Sort.Order.desc("createdAt"));
    }

    /** processing = đang tạo (CREATE), completed = DONE, failed = FAILED; giá trị khác hoặc rỗng = không lọc. */
    static Integer projectStatusCode(String status) {
        if (status == null) {
            return null;
        }
        return switch (status.trim().toLowerCase()) {
            case "processing" -> Constants.PROJECT_STATUS.CREATE;
            case "completed" -> Constants.PROJECT_STATUS.DONE;
            case "failed" -> Constants.PROJECT_STATUS.FAILED;
            default -> null;
        };
    }

    public ProjectResponse getProjectDetail(UUID id, UUID userId) {
        log.info("[document-service] lấy chi tiết project id: {} của user: {}", id, userId);
        Project entity = projectRepository.findById(id)
                .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));

        if (!entity.getOwnerId().equals(userId)) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        return projectMapper.toDto(entity);
    }

    @Transactional
    @CacheEvict(allEntries = true)
    public ProjectResponse updateProject(UUID id, UUID userId, ProjectUpdateRequest request) {
        log.info("[document-service] cập nhật project id: {} cho user: {}", id, userId);
        Project project = projectRepository.findById(id)
                .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));

        if (!project.getOwnerId().equals(userId)) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        if (request.getName() != null) project.setName(request.getName());
        if (request.getTemplateId() != null) project.setTemplateId(request.getTemplateId());
        if (request.getStatus() != null) project.setStatus(request.getStatus());
        if (request.getSlideUrl() != null) project.setSlideUrl(request.getSlideUrl());
        if (request.getDeckMaster() != null) project.setDeckMaster(request.getDeckMaster());

        project = projectRepository.save(project);
        return projectMapper.toDto(project);
    }

    public List<AITaskLogResponse> getTaskLogs(UUID id, UUID userId) {
        log.info("[document-service] lấy danh sách task log của project id: {} cho user: {}", id, userId);
        getProjectDetail(id, userId);
        
        return aiTaskLogRepository.findByProjectId(id).stream().map(logEntity -> AITaskLogResponse.builder()
                .id(logEntity.getId())
                .projectId(logEntity.getProjectId())
                .taskType(logEntity.getTaskType())
                .status(logEntity.getStatus())
                .errorMessage(logEntity.getErrorMessage())
                .startedAt(logEntity.getStartedAt())
                .completedAt(logEntity.getCompletedAt())
                .createdAt(logEntity.getCreatedAt())
                .build()).collect(Collectors.toList());
    }

    @Transactional
    @CacheEvict(allEntries = true)
    public void deleteProjects(List<UUID> ids, UUID userId) {
        log.info("[document-service] xóa {} project của user: {}", ids.size(), userId);
        List<Project> projects = projectRepository.findAllById(ids);

        for (Project project : projects) {
            if (!project.getOwnerId().equals(userId)) {
                throw new AppException(ErrorCode.ACCESS_DENIED);
            }
        }

        for (Project project : projects) {
            if (
                    project.getStatus() == Constants.PROJECT_STATUS.CREATE
                    && project.getAiTaskId() != null
                    && !project.getAiTaskId().isBlank()
            ) {
                try {
                    aiService.cancelAiTask(project.getAiTaskId());
                    log.info(
                            "[document-service] hủy AI task {} trước khi xóa project {}",
                            project.getAiTaskId(),
                            project.getId()
                    );
                } catch (Exception e) {
                    // Project deletion remains available even if the remote task already ended.
                    log.warn(
                            "[document-service] không thể hủy AI task {} trước khi xóa project {}: {}",
                            project.getAiTaskId(),
                            project.getId(),
                            e.getMessage()
                    );
                }
            }
        }

        projectRepository.deleteAllById(ids);
        log.info("[document-service] xóa project thành công, ids: {}", ids);
    }

    private Integer determineFileType(String fileName) {
        if (fileName == null) return Constants.DOCUMENT_TYPE.TEXT_PROMPT;
        String lower = fileName.toLowerCase();
        if (lower.endsWith(".pdf")) return Constants.DOCUMENT_TYPE.PDF;
        if (lower.endsWith(".docx")) return Constants.DOCUMENT_TYPE.DOCX;
        return Constants.DOCUMENT_TYPE.TEXT_PROMPT;
    }
}
