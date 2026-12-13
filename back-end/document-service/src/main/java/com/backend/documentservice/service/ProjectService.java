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

/**
 * Nghiệp vụ bài trình chiếu (project) của document-service.
 *
 * Luồng tạo bài gồm hai bước, đều đi qua đây:
 * 1. planOutline: kiểm yêu cầu và hạn mức, nhờ ai-service lập dàn ý. Chưa lưu gì, chưa trừ lượt.
 * 2. createProject + generateSlidesAsync: người dùng duyệt dàn ý thì lưu project (trạng thái CREATE), rồi chạy
 *    nền: gửi dàn ý sang ai-service, chờ kết quả, lưu các trang slide, đổi sang DONE và trừ lượt.
 * Trong lúc chờ, giao diện hỏi getProjectProgress. Lỗi ở bất kỳ bước nào thì project thành FAILED, không trừ lượt.
 *
 * Ngoài ra là quản lý bài trình chiếu: danh sách (getProjectsByUser), cập nhật, xóa, hủy tác vụ.
 * Danh sách được cache theo người dùng; mọi thao tác thay đổi bài đều xóa cache (@CacheEvict).
 */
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
    /** Ai đã lập dàn ý nào (mã task AI → người dùng), để chỉ người đó xem, sửa hoặc tạo bài từ dàn ý. */
    private final Map<String, UUID> outlineOwners = new java.util.concurrent.ConcurrentHashMap<>();

    @Value("${app.ai.url}")
    private String aiUrl;

    /**
     * Tạo bài sau khi người dùng duyệt dàn ý (Hình 4.6a). Kiểm lời nhắn, quyền với dàn ý và hạn mức; có file mới thì
     * lưu SourceDocument; rồi lưu Project trạng thái CREATE với tên tạm suy ra từ lời nhắn hoặc tên file.
     * Chưa gọi AI ở đây: controller gọi tiếp generateSlidesAsync.
     */
    @Transactional
    @CacheEvict(allEntries = true)
    public ProjectResponse createProject(ProjectCreateRequest request, String userRole) {
        log.info("[document-service] tạo project mới cho user: {}, role: {}", request.getOwnerId(), userRole);
        validateGenerationPrompt(request);
        if (request.getOutlineTaskId() != null && !request.getOutlineTaskId().isBlank()
                && !request.getOwnerId().equals(outlineOwners.get(request.getOutlineTaskId()))) {
            // Chỉ người đã lập dàn ý mới được tạo bài từ dàn ý đó.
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
     * Báo lỗi khi người dùng đã hết lượt tạo bài, tính cả bài đang tạo dở. Gói giới hạn số bài mỗi ngày
     * (MAX_SLIDES_PER_DAY, Pro và Ultra), tổng số bài của tài khoản (MAX_SLIDES_TOTAL, gói Free), hoặc cả hai.
     * Khóa nào gói không đặt thì subscription-service trả "được phép", nên luôn hỏi cả hai.
     */
    private void ensureDeckQuotaLeft(UUID ownerId) {
        // Lượt chỉ bị trừ khi bài xong, nên bài đang tạo chưa nằm trong số đã dùng. Phải trừ chúng khỏi số
        // lượt còn lại, nếu không người dùng bấm tạo nhiều bài cùng lúc sẽ qua được bước kiểm này.
        // Chỉ đếm bài tạo trong 50 phút gần nhất (lâu hơn thời gian chờ task 45 phút: bài 50 slide lúc máy đông quá 20 phút): bài bị bỏ dở vì máy chủ khởi động lại không chặn người dùng mãi.
        long inProgress = projectRepository.countByOwnerIdAndStatusAndCreatedAtAfter(
                ownerId, Constants.PROJECT_STATUS.CREATE, Instant.now().minus(Duration.ofMinutes(50)));
        ensureDeckLeft(ownerId, Constants.QUOTA_KEY.DECKS_PER_DAY, inProgress, ErrorCode.QUOTA_EXCEEDED);
        ensureDeckLeft(ownerId, Constants.QUOTA_KEY.DECKS_TOTAL, inProgress, ErrorCode.TRIAL_QUOTA_EXCEEDED);
    }

    /** Hỏi subscription-service còn lượt của một khóa hạn mức không; hết (sau khi trừ bài đang tạo) thì báo lỗi whenUsedUp. */
    private void ensureDeckLeft(UUID ownerId, String featureKey, long inProgress, ErrorCode whenUsedUp) {
        ApiResponse<QuotaCheckResponse> response = subscriptionClient.checkQuota(ownerId, featureKey);
        QuotaCheckResponse quota = response == null ? null : response.getData();
        if (quota == null || !quota.isAllowed() || inProgress >= quota.getRemaining()) {
            throw new AppException(whenUsedUp);
        }
    }

    /**
     * Bước một (Bảng 4.1, Hình 4.4): kiểm lời nhắn và hạn mức, lấy tài liệu nguồn nếu có, rồi nhờ ai-service lập
     * dàn ý và trả về mã task AI. Không lưu gì và không trừ lượt; bài chỉ được tạo và tính lượt khi người dùng duyệt.
     */
    public String planOutline(ProjectCreateRequest request, String userRole) throws JsonProcessingException {
        validateGenerationPrompt(request);
        // Hết lượt thì không lập dàn ý, vì người dùng sẽ không tạo được bài từ nó.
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
            outlineOwners.clear();  // chỉ để giới hạn bộ nhớ: dàn ý thường được dùng trong vài phút sau khi lập
        }
        outlineOwners.put(taskId, request.getOwnerId());
        return taskId;
    }

    /** Tiến độ lập dàn ý, và dàn ý khi đã xong: {status, progress, outline, deckTitle, presentationMode} hoặc errorMessage. */
    public JsonNode getOutlineStatus(String taskId, UUID ownerId) {
        if (!ownerId.equals(outlineOwners.get(taskId))) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }
        JsonNode aiStatus = aiService.checkAiTaskStatus(taskId);
        String status = progressStatus(aiStatus.path("status").asText(""));
        ObjectNode response = objectMapper.createObjectNode();
        response.put("status", status);
        response.put("progress", aiStatus.path("progress").asInt(0));
        JsonNode result = aiStatus.path("result");
        if ("completed".equals(status)) {
            response.set("outline", result.path("outline"));
            response.put("deckTitle", result.path("deck_title").asText(""));
            response.put("presentationMode", result.path("presentation_mode").asText(""));
            // Số slide người dùng xin khi tài liệu chỉ đủ cho ít hơn (0 khi không giảm), để giao diện báo lý do.
            response.put("reducedFromSlides", result.path("reduced_from_slides").asInt(0));
            // Tin nhắn của AI kèm dàn ý: {intro, overview, source_notes, suggestions}, hoặc null khi không viết được.
            JsonNode message = result.path("assistant_message");
            if (message.isObject()) {
                response.set("assistantMessage", message);
            }
        } else if ("failed".equals(status)) {
            response.put("errorMessage", result.path("error").asText("Không lập được dàn ý."));
        }
        return response;
    }

    /**
     * Nhờ AI sửa dàn ý đang duyệt theo lời nhắn (3 đến 1000 ký tự). Chỉ người lập dàn ý được sửa; không trừ lượt
     * tạo bài, nhưng ai-service giới hạn 10 lần sửa cho một dàn ý (revisionsLeft).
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
     * Tạo bài rỗng không qua AI, dùng khi nhân bản một bài; các trang được gửi ngay sau đó qua syncSlidePages.
     * Xóa cache để bài mới hiện ngay trong danh sách.
     */
    @CacheEvict(allEntries = true)
    public ProjectResponse createImportedProject(UUID ownerId, ProjectImportRequest request) {
        log.info("[document-service] tạo project rỗng cho user: {}", ownerId);
        Project project = Project.builder()
                .name(firstNonBlank(request.getName(), "Bài trình chiếu"))
                .ownerId(ownerId)
                .templateId(request.getTemplateId())
                .status(Constants.PROJECT_STATUS.DONE)
                .build();
        project = projectRepository.save(project);
        return projectMapper.toDto(project);
    }

    /** Trả value nếu có chữ, không thì fallback. */
    private static String firstNonBlank(String value, String fallback) {
        return value == null || value.isBlank() ? fallback : value;
    }

    /**
     * Từ chối lời nhắn quá ngắn trước khi tốn lời gọi AI: dưới 10 ký tự hoặc dưới 3 từ có nghĩa (từ 2 chữ cái trở lên).
     * Khi có tài liệu, từ chối thêm các câu quá chung như "tạo slide từ tài liệu" (so sau khi bỏ dấu).
     */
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

    /**
     * Chạy nền sau createProject (Hình 4.6b–4.6d), không có request nào đang chờ.
     * Lấy gói hiện tại và tài liệu nguồn, ghi nhật ký task, gửi dàn ý đã duyệt sang ai-service rồi chờ kết quả
     * (aiService.generateSlides, tối đa 20 phút). Xong thì đặt tên bài theo tiêu đề bìa, lưu từng slide vào slide_pages,
     * đổi project sang DONE và trừ một lượt ở cả hai bộ đếm. Lỗi thì đánh dấu FAILED và không trừ lượt.
     */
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

            // Ghi nhật ký task (ai_task_logs) trạng thái đang xử lý; thống kê dùng bảng này để tính tỉ lệ thành công.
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
                    // Có mã task AI thì lưu ngay vào project để getProjectProgress hỏi được tiến độ.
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

                // Mỗi slide trong kết quả của AI thành một dòng slide_pages; bảng, biểu đồ, gạch đầu dòng lưu dạng JSON.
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

                    // Ảnh do ai-service tạo có đường dẫn tương đối; ghép địa chỉ ai-service để tải được.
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

                // Trừ lượt ở cả hai bộ đếm dù đang dùng gói nào: tổng tài khoản là lượt dùng thử của gói Free,
                // và người từng trả phí rồi quay về Free đã dùng nhiều hơn lượt dùng thử.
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

    /** Nhờ AI gợi ý giao diện (màu, phong cách) theo chủ đề, tối đa 1500 ký tự; chủ đề quá ngắn thì trả {ok: false}. */
    public JsonNode requestThemeBrief(String subject) {
        String text = subject == null ? "" : subject.trim();
        if (text.length() < 3) {
            return objectMapper.createObjectNode().put("ok", false);
        }
        return aiService.themeBrief(text.length() > 1500 ? text.substring(0, 1500) : text);
    }

    /**
     * Tiến độ của một bài cho giao diện (Hình 4.6e). Bài đã DONE hoặc FAILED thì trả ngay từ cơ sở dữ liệu;
     * đang tạo thì hỏi ai-service trạng thái task, đồng bộ vào ai_task_logs và trả kèm kết quả trung gian (dàn ý,
     * bản nháp) để giao diện hiện slide mờ. Không gọi được ai-service thì vẫn trả "processing", không làm hỏng bài.
     */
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
            String aiStatus = progressStatus(aiStatusResponse.path("status").asText("processing"));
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

            if ("completed".equals(aiStatus)) {
                responseBuilder.projectStatus(Constants.PROJECT_STATUS.CREATE);
            } else if ("failed".equals(aiStatus)) {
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

    /**
     * Trạng thái task của ai-service (pending, processing, completed, error, cancelled) theo cách gọi của
     * document-service: lỗi gọi là "failed", như ở bộ lọc danh sách bài và khi chính document-service báo lỗi.
     */
    static String progressStatus(String aiStatus) {
        return "error".equals(aiStatus) ? "failed" : aiStatus;
    }

    /** Thông báo lỗi gần nhất trong nhật ký task của bài, để hiện cho người dùng. */
    private String findProjectFailureMessage(UUID projectId) {
        return aiTaskLogRepository.findByProjectIdOrderByStartedAtDesc(projectId).stream()
                .filter(taskLog -> taskLog.getErrorMessage() != null
                        && !taskLog.getErrorMessage().isBlank())
                .findFirst()
                .map(AITaskLog::getErrorMessage)
                .orElse("Lỗi từ AI Engine");
    }

    /** Lần chạy AI gần nhất của bài, hoặc null. */
    private AITaskLog findLatestProjectTask(UUID projectId) {
        return aiTaskLogRepository.findByProjectIdOrderByStartedAtDesc(projectId).stream()
                .findFirst()
                .orElse(null);
    }

    /**
     * Gói đang dùng của người dùng, hỏi subscription-service; không hỏi được thì dùng vai trò trong JWT.
     * Lý do: người vừa nâng cấp vẫn cầm JWT cũ ghi gói cũ, còn subscription-service luôn có gói mới nhất.
     */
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

    /**
     * Đồng bộ ai_task_logs theo trạng thái task bên ai-service. Mỗi bài có hai dòng nhật ký: viết chữ (EXTRACT_TEXT) và
     * làm ảnh (GEN_IMAGE). Xong thì cả hai SUCCESS; lỗi thì dòng đang chạy thành FAILED kèm thông báo; đang chạy thì
     * chuyển dòng theo chặng (có "images" nghĩa là đã sang làm ảnh). Lỗi ở đây chỉ ghi log, không làm hỏng bài.
     */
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

            if ("completed".equals(aiStatus)) {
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

            if ("failed".equals(aiStatus)) {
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

    /** Hủy bài đang tạo: báo ai-service hủy task (lỗi cũng bỏ qua) rồi đánh dấu FAILED. Bài không còn đang tạo thì bỏ qua. */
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

    /** Thông tin một bài; không phải chủ bài thì ACCESS_DENIED. */
    public ProjectResponse getProjectDetail(UUID id, UUID userId) {
        log.info("[document-service] lấy chi tiết project id: {} của user: {}", id, userId);
        Project entity = projectRepository.findById(id)
                .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));

        if (!entity.getOwnerId().equals(userId)) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        return projectMapper.toDto(entity);
    }

    /** Cập nhật thông tin bài (Bảng 4.6): chỉ đổi những trường được gửi lên (tên, mẫu, trạng thái, slideUrl, deckMaster). */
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

    /** Nhật ký các lần chạy AI của một bài; kiểm chủ bài trước. */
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

    /**
     * Xóa một hoặc nhiều bài (Bảng 4.7, Hình 4.16). Kiểm chủ sở hữu của tất cả trước: chỉ một bài không phải của
     * người gọi là cả lệnh bị từ chối. Bài đang tạo thì báo ai-service hủy task; sau đó xóa mềm (is_active = false).
     */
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
                    // Task bên ai-service có thể đã kết thúc; vẫn xóa bài bình thường.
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

    /** Loại tài liệu theo đuôi file: PDF, DOCX, còn lại coi là lời nhắn chữ. */
    private Integer determineFileType(String fileName) {
        if (fileName == null) return Constants.DOCUMENT_TYPE.TEXT_PROMPT;
        String lower = fileName.toLowerCase();
        if (lower.endsWith(".pdf")) return Constants.DOCUMENT_TYPE.PDF;
        if (lower.endsWith(".docx")) return Constants.DOCUMENT_TYPE.DOCX;
        return Constants.DOCUMENT_TYPE.TEXT_PROMPT;
    }
}
