package com.backend.documentservice.service;

import com.backend.documentservice.dto.request.OutlineReviseRequest;
import com.backend.documentservice.dto.request.ProjectCreateRequest;
import com.backend.documentservice.dto.request.ProjectImportRequest;
import com.backend.documentservice.dto.request.ProjectReviseRequest;
import com.backend.documentservice.dto.request.ProjectUpdateRequest;
import com.backend.documentservice.dto.response.ProjectResponse;
import com.backend.documentservice.dto.response.ProjectProgressResponse;
import com.backend.documentservice.dto.response.PageResponse;
import com.backend.documentservice.entity.Project;
import com.backend.documentservice.entity.SourceDocument;
import com.backend.documentservice.exception.AppException;
import com.backend.documentservice.exception.ErrorCode;
import com.backend.documentservice.dto.response.AITaskLogResponse;
import com.backend.documentservice.dto.response.ProjectExportResponse;
import com.backend.documentservice.entity.AITaskLog;
import com.backend.documentservice.dto.request.SlidePageUpdateRequest;
import com.backend.documentservice.dto.response.SlidePageResponse;
import com.backend.documentservice.entity.SlidePage;
import com.backend.documentservice.repository.SlidePageRepository;
import com.backend.documentservice.repository.AITaskLogRepository;
import com.backend.documentservice.repository.ProjectExportRepository;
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
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.fasterxml.jackson.databind.node.TextNode;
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
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.scheduling.annotation.Async;
import org.springframework.web.client.RestTemplate;

import java.net.URI;
import java.nio.ByteBuffer;
import java.nio.CharBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CharsetDecoder;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

@Service
@RequiredArgsConstructor
@Slf4j
@CacheConfig(cacheNames = "projects")
public class ProjectService {

    private final ProjectRepository projectRepository;
    private final SourceDocumentRepository sourceDocumentRepository;
    private final AITaskLogRepository aiTaskLogRepository;
    private final ProjectExportRepository projectExportRepository;
    private final SlidePageRepository slidePageRepository;
    private final ProjectMapper projectMapper;
    private final AiService aiService;
    private final ObjectMapper objectMapper;
    private final SubscriptionClient subscriptionClient;
    private final RestTemplate imageProxyClient = new RestTemplate();
    /** Who planned each outline (AI task id → user), so only they can read it or write a deck from it. */
    private final Map<String, UUID> outlineOwners = new java.util.concurrent.ConcurrentHashMap<>();

    @Value("${app.template-service.url:http://template-service:8083}")
    private String templateServiceUrl;

    @Value("${app.ai.url}")
    private String aiUrl;

    public record ProxiedImage(byte[] bytes, MediaType contentType) {}

    public ProxiedImage proxyProjectImage(UUID projectId, UUID userId, String requestedUrl) {
        Project project = projectRepository.findById(projectId)
                .orElseThrow(() -> new AppException(ErrorCode.PROJECT_NOT_FOUND));
        if (!project.getOwnerId().equals(userId)) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        String normalizedRequestedUrl = normalizeImageUrl(requestedUrl);
        if (normalizedRequestedUrl == null && !TEMPLATE_ASSET_PATH.matcher(templateAssetPathOf(requestedUrl)).matches()) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        Set<String> allowedUrls = new HashSet<>();
        for (SlidePage page : slidePageRepository.findByProjectIdOrderByPageIndexAsc(projectId)) {
            addAllowedImageUrl(allowedUrls, page.getImageUrl());
            collectImageUrls(allowedUrls, page.getElements());
            // A custom template's pictures (backdrop, gallery) live in the slide's rich text, not in
            // its elements; without them every PDF/image export of such a deck 403s.
            collectImageUrls(allowedUrls, page.getRichText());
        }
        // The deck-wide logo (Project.deckMaster) isn't part of any one slide's elements,
        // so it needs its own entry in the allowlist or every export/render of it 403s.
        collectImageUrls(allowedUrls, project.getDeckMaster());
        // A custom template's pictures are stored as "/template/public/assets/..." and requested with
        // the API prefix and the site's own host; they are read from the template service itself.
        URI proxyTarget;
        Matcher templateAsset = TEMPLATE_ASSET_PATH.matcher(templateAssetPathOf(requestedUrl));
        if (templateAsset.matches() && allowedUrls.contains("tpl:" + templateAsset.group(1))) {
            proxyTarget = URI.create(templateServiceUrl.replaceAll("/+$", "") + "/api" + templateAsset.group(1));
        } else {
            if (!allowedUrls.contains(normalizedRequestedUrl)) {
                throw new AppException(ErrorCode.ACCESS_DENIED);
            }
            proxyTarget = resolveImageProxyTarget(requestedUrl);
        }
        ResponseEntity<byte[]> response = imageProxyClient.getForEntity(proxyTarget, byte[].class);
        byte[] body = response.getBody();
        if (!response.getStatusCode().is2xxSuccessful() || body == null || body.length == 0) {
            throw new AppException(ErrorCode.DOCUMENT_NOT_FOUND);
        }
        MediaType contentType = response.getHeaders().getContentType();
        if (contentType == null || !"image".equalsIgnoreCase(contentType.getType())) {
            contentType = MediaType.APPLICATION_OCTET_STREAM;
        }
        return new ProxiedImage(body, contentType);
    }

    private URI resolveImageProxyTarget(String requestedUrl) {
        URI requested = URI.create(requestedUrl);
        String host = requested.getHost();
        String requestedPath = requested.getRawPath() == null ? "" : requested.getRawPath();
        boolean aiOutputImage = requestedPath.startsWith("/outputs/images/");
        boolean localAiAlias = host != null
                && ("localhost".equalsIgnoreCase(host)
                || "127.0.0.1".equals(host)
                || "host.docker.internal".equalsIgnoreCase(host)
                || "ai-service".equalsIgnoreCase(host)
                || "ai-slide-service".equalsIgnoreCase(host))
                && (requested.getPort() == 8000 || requested.getPort() == -1);
        if (!localAiAlias && !aiOutputImage) return requested;

        URI configuredAi = URI.create(aiUrl);
        String basePath = configuredAi.getPath() == null ? "" : configuredAi.getPath().replaceAll("/+$", "");
        return URI.create(new StringBuilder()
                .append(configuredAi.getScheme())
                .append("://")
                .append(configuredAi.getRawAuthority())
                .append(basePath)
                .append(requestedPath)
                .append(requested.getRawQuery() == null ? "" : "?" + requested.getRawQuery())
                .toString());
    }

    private void collectImageUrls(Set<String> urls, String elementsJson) {
        if (elementsJson == null || elementsJson.isBlank()) return;
        try {
            collectImageUrls(urls, objectMapper.readTree(elementsJson));
        } catch (Exception exception) {
            log.warn("Khong the doc elements khi proxy anh", exception);
        }
    }

    private void collectImageUrls(Set<String> urls, JsonNode node) {
        if (node == null || node.isNull()) return;
        if (node.isObject()) {
            node.fields().forEachRemaining(entry -> {
                String key = entry.getKey();
                JsonNode value = entry.getValue();
                if (value.isTextual() && ("src".equals(key) || "storageUrl".equals(key) || "imageUrl".equals(key)
                        || "logoUrl".equals(key) || "logoStorageUrl".equals(key))) {
                    addAllowedImageUrl(urls, value.asText());
                } else {
                    collectImageUrls(urls, value);
                }
            });
        } else if (node.isArray()) {
            node.forEach(child -> collectImageUrls(urls, child));
        }
    }

    private static final Pattern TEMPLATE_ASSET_PATH =
            Pattern.compile("^(?:/api)?(/template/public/assets/[A-Za-z0-9._/-]+)$");

    /** The path of a requested picture (without host and query), or an empty string when it is not a URL. */
    private String templateAssetPathOf(String value) {
        if (value == null) return "";
        try {
            String path = URI.create(value).getRawPath();
            return path == null ? "" : path;
        } catch (IllegalArgumentException exception) {
            return "";
        }
    }

    private void addAllowedImageUrl(Set<String> urls, String url) {
        if (url != null && url.startsWith("/template/public/assets/")) urls.add("tpl:" + url);
        String normalized = normalizeImageUrl(url);
        if (normalized == null && url != null && url.startsWith("/")) {
            normalized = normalizeImageUrl(aiUrl.replaceAll("/+$", "") + url);
        }
        if (normalized != null) urls.add(normalized);
    }

    private String normalizeImageUrl(String value) {
        if (value == null || value.isBlank()) return null;
        try {
            URI uri = URI.create(value);
            if (!"http".equalsIgnoreCase(uri.getScheme()) && !"https".equalsIgnoreCase(uri.getScheme())) return null;
            if (uri.getHost() == null) return null;
            String host = uri.getHost();
            String path = uri.getRawPath() == null ? "" : uri.getRawPath();
            boolean aiOutputImage = path.startsWith("/outputs/images/");
            boolean localAiAlias = ("localhost".equalsIgnoreCase(host)
                    || "127.0.0.1".equals(host)
                    || "host.docker.internal".equalsIgnoreCase(host)
                    || "ai-service".equalsIgnoreCase(host)
                    || "ai-slide-service".equalsIgnoreCase(host))
                    && (uri.getPort() == 8000 || uri.getPort() == -1);
            if (localAiAlias || aiOutputImage) {
                uri = resolveImageProxyTarget(value);
            }
            return new URI(
                    uri.getScheme().toLowerCase(),
                    uri.getUserInfo(),
                    uri.getHost().toLowerCase(),
                    uri.getPort(),
                    uri.getPath(),
                    null,
                    null
            ).toString();
        } catch (Exception exception) {
            return null;
        }
    }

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

        String generatedName = generateProjectName(request.getPrompt(), fileNameForName);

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

    /** Throws QUOTA_EXCEEDED when the user has no deck left today, counting decks still being built. */
    private void ensureDeckQuotaLeft(UUID ownerId) {
        ApiResponse<QuotaCheckResponse> quotaCheckResponse = subscriptionClient.checkQuota(ownerId, "MAX_SLIDES_PER_DAY");
        if (quotaCheckResponse == null || quotaCheckResponse.getData() == null || !quotaCheckResponse.getData().isAllowed()) {
            throw new AppException(ErrorCode.QUOTA_EXCEEDED);
        }
        // A deck is charged when it finishes, so decks still being built are not in the usage yet.
        // They count against what is left, or several created together would all pass this check.
        // Only recent ones: a deck left unfinished by a restart must not block the user for good.
        long inProgress = projectRepository.countByOwnerIdAndStatusAndCreatedAtAfter(
                ownerId, Constants.PROJECT_STATUS.CREATE, Instant.now().minus(Duration.ofMinutes(25)));
        if (inProgress >= quotaCheckResponse.getData().getRemaining()) {
            throw new AppException(ErrorCode.QUOTA_EXCEEDED);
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
    public void generateSlidesAsync(UUID projectId, String userRole, boolean fastMode, String presentationMode,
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
                    effectiveUserRole, fastMode, presentationMode, outlineTaskId, outlineJson,
                    taskId -> {
                        Project proj = projectRepository.findById(projectId).orElse(project);
                        proj.setAiTaskId(taskId);
                        projectRepository.save(proj);
                    }
                );

                JsonNode parsedResponse = fixJsonNodeEncoding(aiResponse);
                
                Project proj = projectRepository.findById(projectId).orElse(project);
                
                String deckTitle = parsedResponse.path("deck").path("title").asText("");
                applyDeckMetadata(proj, parsedResponse.path("deck"));

                // Cập nhật cả 2 task log sang SUCCESS khi hoàn thành
                updateAiTaskLogsFromProgress(proj.getId(), "completed", null);

                JsonNode generatedSlides = parsedResponse.path("deck").path("slides");
                String coverTitle = generatedSlides.isArray() && !generatedSlides.isEmpty()
                        ? generatedSlides.get(0).path("title").asText("").trim()
                        : "";
                if (isUsableGeneratedProjectName(coverTitle)) {
                    proj.setName(coverTitle);
                } else if (isUsableGeneratedProjectName(deckTitle)) {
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

                try {
                    InternalQuotaRequest quotaRequest = InternalQuotaRequest.builder()
                            .userId(proj.getOwnerId())
                            .featureKey("MAX_SLIDES_PER_DAY")
                            .amount(1)
                            .build();
                    subscriptionClient.consumeQuota(quotaRequest);
                } catch (Exception ex) {
                    log.error("[document-service] Lỗi khi trừ hạn mức của user {}", proj.getOwnerId(), ex);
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

    public JsonNode requestThemeBrief(String subject) {
        String text = subject == null ? "" : subject.trim();
        if (text.length() < 3) {
            return objectMapper.createObjectNode().put("ok", false);
        }
        return aiService.themeBrief(text.length() > 1500 ? text.substring(0, 1500) : text);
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
        List<SlidePage> backfilled = pages.stream().filter(this::fillTextFromElements).toList();
        if (!backfilled.isEmpty()) {
            slidePageRepository.saveAll(backfilled);
            log.info("[document-service] Da suy ra tieu de/noi dung tu element cho {} slide cua project {}",
                    backfilled.size(), projectId);
        }
        String currentSpecJson = pages.isEmpty() ? null : buildCurrentSpecJson(pages);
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

    /**
     * Give a slide the title and bullets its own text boxes already show.
     *
     * <p>A deck opened from a PPTX keeps each slide's text inside its elements; only text in a
     * PowerPoint title/body placeholder also reaches the title and bullets columns. The AI, the
     * dashboard and exports all read those columns, so a slide built from plain text boxes looked
     * empty to them. The elements themselves are left exactly as they are, so the slide still
     * looks like the file it came from.
     *
     * @return whether this page was changed and needs saving
     */
    private boolean fillTextFromElements(SlidePage page) {
        boolean hasTitle = page.getTitle() != null && !page.getTitle().isBlank();
        JsonNode storedBullets = readJsonOrNull(page.getBullets());
        boolean hasBullets = storedBullets != null && storedBullets.isArray() && storedBullets.size() > 0;
        if (hasTitle && hasBullets) return false;

        JsonNode elements = readJsonOrNull(page.getElements());
        if (elements == null || !elements.isArray()) return false;

        List<String> titleLines = new ArrayList<>();
        List<String> otherLines = new ArrayList<>();
        for (JsonNode element : elements) {
            if (!"text".equals(element.path("type").asText(""))) continue;
            if ("pageNumber".equals(element.path("role").asText(""))) continue;
            List<String> lines = plainTextLines(element.path("content").asText(""));
            if ("title".equals(element.path("role").asText(""))) {
                titleLines.addAll(lines);
            } else {
                otherLines.addAll(lines);
            }
        }
        // With no title box, the slide's first line of text is its heading, as it reads on screen.
        if (titleLines.isEmpty() && !otherLines.isEmpty()) {
            titleLines.add(otherLines.remove(0));
        }
        if (titleLines.isEmpty() && otherLines.isEmpty()) return false;

        boolean changed = false;
        if (!hasTitle && !titleLines.isEmpty()) {
            String title = String.join(" ", titleLines).trim();
            page.setTitle(title.length() > 240 ? title.substring(0, 240) : title);
            changed = true;
        }
        if (!hasBullets && !otherLines.isEmpty()) {
            try {
                page.setBullets(objectMapper.writeValueAsString(otherLines));
                changed = true;
            } catch (Exception e) {
                log.warn("[document-service] Khong the luu noi dung suy ra tu element: {}", e.getMessage());
            }
        }
        return changed;
    }

    /** The visible lines of an element's HTML, one per paragraph or list item. */
    private List<String> plainTextLines(String html) {
        if (html == null || html.isBlank()) return List.of();
        String separated = html
                .replaceAll("(?i)</(?:li|p|div|h[1-6])>", "\n")
                .replaceAll("(?i)<br\\s*/?>", "\n")
                .replaceAll("<[^>]+>", "");
        String text = separated
                .replaceAll("(?i)&nbsp;|&#160;", " ")
                .replaceAll("(?i)&lt;", "<")
                .replaceAll("(?i)&gt;", ">")
                .replaceAll("(?i)&quot;", "\"")
                .replaceAll("(?i)&#39;", "'")
                .replaceAll("(?i)&amp;", "&");
        return Arrays.stream(text.split("\\r?\\n"))
                .map(String::trim)
                .filter(line -> !line.isEmpty())
                .toList();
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
            String effectiveUserRole = resolveUserRole(project.getOwnerId(), userRole);
            List<SlidePage> pagesBeforeRevision = slidePageRepository.findByProjectIdOrderByPageIndexAsc(projectId);
            List<String> persistedImageUrls = pagesBeforeRevision
                    .stream()
                    .map(SlidePage::getImageUrl)
                    .collect(Collectors.toList());
            String currentSpecJson = buildCurrentSpecJson(pagesBeforeRevision);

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

            JsonNode parsedResponse = fixJsonNodeEncoding(aiResponse);
            preservePersistedImagesWhenRevisionDidNotChangeImages(parsedResponse, persistedImageUrls);
            Project proj = projectRepository.findById(projectId).orElse(project);

            String deckTitle = parsedResponse.path("deck").path("title").asText("");
            if (!deckTitle.isEmpty()) {
                proj.setName(deckTitle);
            }

            replaceSlidePagesFromDeck(proj, parsedResponse, pagesBeforeRevision);
            updateAiTaskLogsFromProgress(proj.getId(), "completed", null);
            proj.setStatus(Constants.PROJECT_STATUS.DONE);
            projectRepository.save(proj);
            log.info("[document-service] Da cap nhat slide sau khi revise, project ID: {}", projectId);
        } catch (AppException e) {
            revertRevisionQuota(userId);
            log.error("[document-service] Loi ung dung khi revise slide tu AI cho project ID: {}", projectId, e);
            updateAiTaskLogsFromProgress(projectId, "failed", objectMapper.createObjectNode().put("error", e.getMessage()));
            restoreRevisionSourceTask(projectId, sourceTaskId, submittedRevisionTaskId.get());
        } catch (Exception e) {
            revertRevisionQuota(userId);
            log.error("[document-service] That bai khi revise slide tu AI cho project ID: {}", projectId, e);
            updateAiTaskLogsFromProgress(projectId, "failed", objectMapper.createObjectNode().put("error", e.getMessage()));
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

    private String resolveUserRole(UUID userId, String fallbackRole) {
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

    private void updateAiTaskLogsFromProgress(UUID projectId, String aiStatus, JsonNode resultNode) {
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

    private void replaceSlidePagesFromDeck(Project project, JsonNode aiResponse) {
        replaceSlidePagesFromDeck(project, aiResponse, List.of());
    }

    private JsonNode readJsonOrNull(String json) {
        if (json == null || json.isBlank()) return null;
        try {
            JsonNode node = objectMapper.readTree(json);
            return node == null || node.isNull() ? null : node;
        } catch (Exception e) {
            return null;
        }
    }

    /** The live deck, in the shape the AI service uses for a generated deck. */
    private String buildCurrentSpecJson(List<SlidePage> pages) {
        if (pages == null || pages.isEmpty()) return null;
        try {
            ArrayNode slides = objectMapper.createArrayNode();
            for (int i = 0; i < pages.size(); i++) {
                SlidePage page = pages.get(i);
                ObjectNode slide = objectMapper.createObjectNode();
                slide.put("index", i);
                slide.put("title", page.getTitle() == null ? "" : page.getTitle());
                JsonNode bullets = readJsonOrNull(page.getBullets());
                slide.set("bullets", bullets != null && bullets.isArray() ? bullets : objectMapper.createArrayNode());
                slide.put("notes", page.getNotes() == null ? "" : page.getNotes());
                if (page.getLayout() != null && !page.getLayout().isBlank()) slide.put("layout", page.getLayout());
                if (page.getPrimaryVisual() != null && !page.getPrimaryVisual().isBlank()) slide.put("primary_visual", page.getPrimaryVisual());
                if (page.getPedagogicalRole() != null && !page.getPedagogicalRole().isBlank()) slide.put("pedagogical_role", page.getPedagogicalRole());
                JsonNode sourcePages = readJsonOrNull(page.getSourcePages());
                if (sourcePages != null && sourcePages.isArray()) slide.set("source_pages", sourcePages);
                JsonNode table = readJsonOrNull(page.getTable());
                if (table != null && table.isObject()) slide.set("table", table);
                JsonNode chart = readJsonOrNull(page.getChart());
                if (chart != null && chart.isObject()) slide.set("chart", chart);
                if (page.getImageUrl() != null && !page.getImageUrl().isBlank()) {
                    slide.set("image", objectMapper.createObjectNode().put("url", page.getImageUrl()));
                }
                slides.add(slide);
            }
            return objectMapper.writeValueAsString(slides);
        } catch (Exception e) {
            log.warn("[document-service] Khong the dung current_spec cho revise, dung ban goc cua AI: {}", e.getMessage());
            return null;
        }
    }

    private String textOf(JsonNode node) {
        return node == null || node.isMissingNode() || node.isNull() ? "" : node.asText("").trim();
    }

    /** Identity of a slide's visible content: title, bullet lines, table cells and chart data. */
    private String slideContentSignature(String title, JsonNode bullets, JsonNode table, JsonNode chart) {
        StringBuilder sb = new StringBuilder();
        sb.append(title == null ? "" : title.trim()).append('\u0001');
        if (bullets != null && bullets.isArray()) {
            for (JsonNode bullet : bullets) sb.append(textOf(bullet)).append('\u0002');
        }
        sb.append('\u0001');
        if (table != null && table.isObject()) {
            sb.append(table.path("headers").toString()).append(table.path("rows").toString());
        }
        sb.append('\u0001');
        if (chart != null && chart.isObject()) {
            JsonNode series = chart.hasNonNull("series") ? chart.path("series") : chart.path("datasets");
            sb.append(chart.path("labels").toString()).append(series.toString());
        }
        return sb.toString();
    }

    /**
     * A slide's signature reduced to its letters and digits, so text the AI service only re-typed
     * still counts as the same slide.
     *
     * <p>The AI service normalizes every slide's text on the way through, whether or not the
     * revision touched that slide: math italics become plain letters, tabs become spaces and
     * arrows such as "→" are dropped. A deck generated by the AI has already been through that, so
     * an untouched slide comes back identical. A deck opened from a PPTX has not, and every slide
     * containing such a character looked "changed" and was rebuilt from the normalized text, which
     * discarded its original layout and decoration.
     */
    private String foldSignature(String signature) {
        return Normalizer.normalize(signature, Normalizer.Form.NFKC)
                .replaceAll("[^\\p{L}\\p{N}]", "")
                .toLowerCase(Locale.ROOT);
    }

    /** Whether a revised slide's table is the table the previous page already has (both none counts). */
    private boolean sameTable(JsonNode revised, SlidePage previous) {
        JsonNode before = readJsonOrNull(previous.getTable());
        boolean hadTable = before != null && before.isObject();
        boolean hasTable = revised != null && revised.isObject();
        if (hadTable != hasTable) return false;
        if (!hasTable) return true;
        return foldSignature(slideContentSignature("", null, revised, null))
                .equals(foldSignature(slideContentSignature("", null, before, null)));
    }

    /** The previous page whose content equals {@code signature}; exact text first, then tolerant. */
    private SlidePage findPreviousPage(List<SlidePage> candidates, String signature, boolean tolerant) {
        String wanted = tolerant ? foldSignature(signature) : signature;
        if (tolerant && wanted.isEmpty()) return null;
        for (SlidePage candidate : candidates) {
            String candidateSignature = slideContentSignature(
                    candidate.getTitle(),
                    readJsonOrNull(candidate.getBullets()),
                    readJsonOrNull(candidate.getTable()),
                    readJsonOrNull(candidate.getChart()));
            if (wanted.equals(tolerant ? foldSignature(candidateSignature) : candidateSignature)) {
                return candidate;
            }
        }
        return null;
    }

    private void replaceSlidePagesFromDeck(Project project, JsonNode aiResponse, List<SlidePage> previousPages) {
        JsonNode deckNode = aiResponse.path("deck");
        JsonNode generatedSlides = deckNode.path("slides");
        if (!generatedSlides.isArray()) {
            throw new AppException(ErrorCode.AI_API_ERROR, "AI response khong co deck.slides hop le.");
        }
        applyDeckMetadata(project, deckNode);

        List<SlidePage> currentPages = slidePageRepository.findByProjectIdOrderByPageIndexAsc(project.getId());
        if (!currentPages.isEmpty()) {
            slidePageRepository.deleteAll(currentPages);
        }

        // Slides the revision left untouched keep their layout, formatting and
        // exact table/chart data; only slides whose content changed are rebuilt.
        List<SlidePage> unmatchedPrevious = new ArrayList<>(previousPages == null ? List.of() : previousPages);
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
                imageUrl = normalizeBaseUrl(aiUrl) + imageUrl;
            }

            try {
                String bulletsJson = objectMapper.writeValueAsString(slideNode.path("bullets"));
                String chartJson = slideNode.hasNonNull("chart") && !slideNode.path("chart").isNull()
                        ? objectMapper.writeValueAsString(slideNode.path("chart")) : null;
                String tableJson = slideNode.hasNonNull("table") && !slideNode.path("table").isNull()
                        ? objectMapper.writeValueAsString(slideNode.path("table")) : null;
                String sourcePagesJson = slideNode.hasNonNull("source_pages")
                        ? objectMapper.writeValueAsString(slideNode.path("source_pages")) : null;

                SlidePage unchanged = null;
                if (!unmatchedPrevious.isEmpty()) {
                    String signature = slideContentSignature(
                            title, slideNode.path("bullets"), slideNode.path("table"), slideNode.path("chart"));
                    unchanged = findPreviousPage(unmatchedPrevious, signature, false);
                    if (unchanged == null) unchanged = findPreviousPage(unmatchedPrevious, signature, true);
                    if (unchanged != null) unmatchedPrevious.remove(unchanged);
                }

                var builder = SlidePage.builder()
                        .projectId(project.getId())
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
                        .sourcePages(sourcePagesJson);
                if (unchanged != null) {
                    // The slide is the user's own, so its text stays exactly as they have it
                    // rather than the AI service's normalized copy of it.
                    if (unchanged.getTitle() != null) builder.title(unchanged.getTitle());
                    if (unchanged.getBullets() != null) builder.bullets(unchanged.getBullets());
                    builder.richText(unchanged.getRichText())
                            .elements(unchanged.getElements())
                            .table(unchanged.getTable())
                            .chart(unchanged.getChart())
                            .imageUrl(unchanged.getImageUrl())
                            .layout(unchanged.getLayout());
                } else if (previousPages != null && previousPages.size() == generatedSlides.size()
                        && chartJson == null && (imageUrl == null || imageUrl.isBlank())) {
                    // A rewritten slide of a deck opened from a PPTX: pour the new words into the
                    // slide's own boxes, so it still looks like the file rather than the template.
                    // Only when the revision left the slide's table as it was: a table the AI added,
                    // changed or removed needs the slide laid out afresh.
                    SlidePage previous = previousPages.get(i);
                    if (unmatchedPrevious.contains(previous) && sameTable(slideNode.path("table"), previous)) {
                        List<String> revisedBullets = new ArrayList<>();
                        slideNode.path("bullets").forEach(bullet -> revisedBullets.add(textOf(bullet)));
                        ImportedSlideReviser.Poured poured = new ImportedSlideReviser(objectMapper).pour(
                                previous.getRichText(), previous.getElements(), title, revisedBullets);
                        if (poured != null) {
                            builder.elements(poured.elementsJson())
                                    .table(previous.getTable())
                                    .richText(previous.getRichText())
                                    .layout(previous.getLayout())
                                    .bullets(objectMapper.writeValueAsString(poured.bullets()));
                            unmatchedPrevious.remove(previous);
                        }
                    }
                }
                slidePagesToSave.add(builder.build());
            } catch (Exception e) {
                throw new AppException(ErrorCode.AI_API_ERROR, "Khong the luu du lieu slide tu AI: " + e.getMessage());
            }
        }

        slidePageRepository.saveAll(slidePagesToSave);
        projectRepository.save(project);
    }

    private void applyDeckMetadata(Project project, JsonNode deckNode) {
        if (project == null || deckNode == null || !deckNode.isObject()) return;

        String presentationMode = deckNode.path("presentation_mode").asText("").trim();
        if (!presentationMode.isEmpty()) {
            project.setPresentationMode(presentationMode);
        }

        JsonNode objectivesNode = deckNode.path("learning_objectives");
        if (objectivesNode.isArray()) {
            List<String> objectives = new ArrayList<>();
            objectivesNode.forEach(item -> {
                String objective = item.asText("").trim();
                if (!objective.isEmpty()) objectives.add(objective);
            });
            project.setLearningObjectives(objectives);
        }
    }

    private String normalizeBaseUrl(String baseUrl) {
        String base = baseUrl == null || baseUrl.isBlank() ? "" : baseUrl.trim();
        while (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        return base;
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

    @Cacheable(key = "#userId.toString() + #search + #page + #size")
    public PageResponse<ProjectResponse> getProjectsByUser(UUID userId, String search, int page, int size) {
        log.info("[document-service] lấy danh sách project phân trang cho user: {}, search: {}, page: {}, size: {}", userId, search, page, size);
        Pageable pageable = PageRequest.of(page, size, Sort.by("createdAt").descending());
        
        Page<Project> projectPage;
        if (search != null && !search.isBlank()) {
            projectPage = projectRepository.findByOwnerIdAndNameContainingIgnoreCase(userId, search, pageable);
        } else {
            projectPage = projectRepository.findByOwnerId(userId, pageable);
        }
        
        return PageResponse.<ProjectResponse>builder()
                .page(projectPage.getNumber())
                .size(projectPage.getSize())
                .totalElements(projectPage.getTotalElements())
                .totalPages(projectPage.getTotalPages())
                .items(projectPage.getContent().stream().map(projectMapper::toDto).collect(Collectors.toList()))
                .build();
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

    public List<SlidePageResponse> getSlidePages(UUID projectId, UUID userId) {
        log.info("[document-service] lấy danh sách slide page của project id: {} cho user: {}", projectId, userId);
        getProjectDetail(projectId, userId);
        
        return slidePageRepository.findByProjectIdOrderByPageIndexAsc(projectId).stream()
                .map(page -> {
                    Object bulletsObj = null;
                    Object chartObj = null;
                    Object tableObj = null;
                    Object richTextObj = null;
                    Object elementsObj = null;
                    Object sourcePagesObj = null;
                    
                    try {
                        if (page.getBullets() != null && !page.getBullets().isEmpty()) {
                            bulletsObj = objectMapper.readTree(page.getBullets());
                        }
                        if (page.getChart() != null && !page.getChart().isEmpty()) {
                            chartObj = objectMapper.readTree(page.getChart());
                        }
                        if (page.getTable() != null && !page.getTable().isEmpty()) {
                            tableObj = objectMapper.readTree(page.getTable());
                        }
                        if (page.getRichText() != null && !page.getRichText().isEmpty()) {
                            richTextObj = objectMapper.readTree(page.getRichText());
                        }
                        if (page.getElements() != null && !page.getElements().isEmpty()) {
                            elementsObj = objectMapper.readTree(page.getElements());
                        }
                        if (page.getSourcePages() != null && !page.getSourcePages().isEmpty()) {
                            sourcePagesObj = objectMapper.readTree(page.getSourcePages());
                        }
                    } catch (Exception e) {
                        log.error("Lỗi khi parse các thuộc tính cho slide ID: {}", page.getId(), e);
                    }

                    return SlidePageResponse.builder()
                            .id(page.getId())
                            .projectId(page.getProjectId())
                            .pageIndex(page.getPageIndex())
                            .title(page.getTitle())
                            .bullets(bulletsObj)
                            .notes(page.getNotes())
                            .chart(chartObj)
                            .table(tableObj)
                            .richText(richTextObj)
                            .elements(elementsObj)
                            .imageUrl(page.getImageUrl())
                            .layout(page.getLayout())
                            .primaryVisual(page.getPrimaryVisual())
                            .likelyMultiPptxSlides(page.getLikelyMultiPptxSlides())
                            .pedagogicalRole(page.getPedagogicalRole())
                            .sourcePages(sourcePagesObj)
                            .createdAt(page.getCreatedAt())
                            .updatedAt(page.getUpdatedAt())
                            .build();
                })
                .collect(Collectors.toList());
    }

    @Transactional
    public SlidePageResponse updateSlidePage(UUID projectId, UUID pageId, UUID userId, SlidePageUpdateRequest request) {
        log.info("[document-service] cập nhật slide page id: {} của project id: {} cho user: {}", pageId, projectId, userId);
        getProjectDetail(projectId, userId);

        SlidePage page = slidePageRepository.findById(pageId)
                .orElseThrow(() -> new AppException(ErrorCode.DOCUMENT_NOT_FOUND));

        if (!page.getProjectId().equals(projectId)) {
            throw new AppException(ErrorCode.ACCESS_DENIED);
        }

        if (request.getTitle() != null) page.setTitle(request.getTitle());
        if (request.getNotes() != null) page.setNotes(request.getNotes());
        if (request.getLayout() != null) page.setLayout(request.getLayout());
        if (request.getPrimaryVisual() != null) page.setPrimaryVisual(request.getPrimaryVisual());
        if (request.getLikelyMultiPptxSlides() != null) page.setLikelyMultiPptxSlides(request.getLikelyMultiPptxSlides());
        if (request.getPedagogicalRole() != null) page.setPedagogicalRole(request.getPedagogicalRole());
        if (request.getImageUrl() != null) page.setImageUrl(request.getImageUrl());

        try {
            if (request.getBullets() != null) {
                page.setBullets(objectMapper.writeValueAsString(request.getBullets()));
            }
            if (request.getChart() != null) {
                page.setChart(objectMapper.writeValueAsString(request.getChart()));
            }
            if (request.getTable() != null) {
                page.setTable(objectMapper.writeValueAsString(request.getTable()));
            }
            if (request.getRichText() != null) {
                page.setRichText(objectMapper.writeValueAsString(request.getRichText()));
            }
            if (request.getElements() != null) {
                page.setElements(objectMapper.writeValueAsString(request.getElements()));
            }
            if (request.getSourcePages() != null) {
                page.setSourcePages(objectMapper.writeValueAsString(request.getSourcePages()));
            }
        } catch (Exception e) {
            log.error("Lỗi khi chuyển đổi các thuộc tính JSON sang chuỗi DB trong updateSlidePage", e);
            throw new AppException(ErrorCode.UNCATEGORIZED_EXCEPTION, "Không thể lưu dữ liệu chỉnh sửa slide");
        }

        page = slidePageRepository.save(page);
        
        Object bulletsObj = null;
        Object chartObj = null;
        Object tableObj = null;
        Object richTextObj = null;
        Object elementsObj = null;
        Object sourcePagesObj = null;
        try {
            if (page.getBullets() != null && !page.getBullets().isEmpty()) {
                bulletsObj = objectMapper.readTree(page.getBullets());
            }
            if (page.getChart() != null && !page.getChart().isEmpty()) {
                chartObj = objectMapper.readTree(page.getChart());
            }
            if (page.getTable() != null && !page.getTable().isEmpty()) {
                tableObj = objectMapper.readTree(page.getTable());
            }
            if (page.getRichText() != null && !page.getRichText().isEmpty()) {
                richTextObj = objectMapper.readTree(page.getRichText());
            }
            if (page.getElements() != null && !page.getElements().isEmpty()) {
                elementsObj = objectMapper.readTree(page.getElements());
            }
            if (page.getSourcePages() != null && !page.getSourcePages().isEmpty()) {
                sourcePagesObj = objectMapper.readTree(page.getSourcePages());
            }
        } catch (Exception e) {
            log.error("Lỗi khi parse các thuộc tính JSON cho response", e);
        }

        return SlidePageResponse.builder()
                .id(page.getId())
                .projectId(page.getProjectId())
                .pageIndex(page.getPageIndex())
                .title(page.getTitle())
                .bullets(bulletsObj)
                .notes(page.getNotes())
                .chart(chartObj)
                .table(tableObj)
                .richText(richTextObj)
                .elements(elementsObj)
                .imageUrl(page.getImageUrl())
                .layout(page.getLayout())
                .primaryVisual(page.getPrimaryVisual())
                .likelyMultiPptxSlides(page.getLikelyMultiPptxSlides())
                .pedagogicalRole(page.getPedagogicalRole())
                .sourcePages(sourcePagesObj)
                .createdAt(page.getCreatedAt())
                .updatedAt(page.getUpdatedAt())
                .build();
    }

    @Transactional
    public List<SlidePageResponse> syncSlidePages(UUID projectId, UUID userId, List<SlidePageUpdateRequest> requests) {
        log.info("[document-service] đồng bộ slide pages cho project id: {} cho user: {}", projectId, userId);
        getProjectDetail(projectId, userId);

        List<SlidePage> currentPages = slidePageRepository.findByProjectIdOrderByPageIndexAsc(projectId);
        Map<UUID, SlidePage> currentPagesMap = currentPages.stream()
                .collect(Collectors.toMap(SlidePage::getId, page -> page));

        List<UUID> requestIds = requests.stream()
                .filter(req -> req.getId() != null)
                .map(SlidePageUpdateRequest::getId)
                .collect(Collectors.toList());

        List<SlidePage> pagesToDelete = currentPages.stream()
                .filter(page -> !requestIds.contains(page.getId()))
                .collect(Collectors.toList());
        if (!pagesToDelete.isEmpty()) {
            slidePageRepository.deleteAll(pagesToDelete);
        }

        List<SlidePage> pagesToSave = new ArrayList<>();
        for (int i = 0; i < requests.size(); i++) {
            SlidePageUpdateRequest req = requests.get(i);
            SlidePage page;
            
            String bulletsJson = null;
            String chartJson = null;
            String tableJson = null;
            String richTextJson = null;
            String elementsJson = null;
            String sourcePagesJson = null;
            String imageUrl = null;
            
            try {
                if (req.getBullets() != null) {
                    bulletsJson = objectMapper.writeValueAsString(req.getBullets());
                }
                if (req.getChart() != null) {
                    chartJson = objectMapper.writeValueAsString(req.getChart());
                }
                if (req.getTable() != null) {
                    tableJson = objectMapper.writeValueAsString(req.getTable());
                }
                if (req.getRichText() != null) {
                    richTextJson = objectMapper.writeValueAsString(req.getRichText());
                }
                if (req.getElements() != null) {
                    elementsJson = objectMapper.writeValueAsString(req.getElements());
                }
                if (req.getSourcePages() != null) {
                    sourcePagesJson = objectMapper.writeValueAsString(req.getSourcePages());
                }
                if (req.getImageUrl() != null) {
                    imageUrl = req.getImageUrl();
                }
            } catch (Exception e) {
                log.error("Lỗi khi serialize thuộc tính JSON trong syncSlidePages", e);
                throw new AppException(ErrorCode.UNCATEGORIZED_EXCEPTION, "Không thể lưu dữ liệu chỉnh sửa slide");
            }

            if (req.getId() != null && currentPagesMap.containsKey(req.getId())) {
                page = currentPagesMap.get(req.getId());
                page.setTitle(req.getTitle());
                page.setBullets(bulletsJson);
                page.setNotes(req.getNotes());
                page.setChart(chartJson);
                page.setTable(tableJson);
                page.setRichText(richTextJson);
                page.setElements(elementsJson);
                if (req.getImageUrl() != null) {
                    page.setImageUrl(imageUrl);
                }
                page.setLayout(req.getLayout());
                page.setPrimaryVisual(req.getPrimaryVisual());
                page.setLikelyMultiPptxSlides(req.getLikelyMultiPptxSlides());
                page.setPedagogicalRole(req.getPedagogicalRole());
                page.setSourcePages(sourcePagesJson);
                page.setPageIndex(i);
            } else {
                page = SlidePage.builder()
                        .projectId(projectId)
                        .title(req.getTitle())
                        .bullets(bulletsJson)
                        .notes(req.getNotes())
                        .chart(chartJson)
                        .table(tableJson)
                        .richText(richTextJson)
                        .elements(elementsJson)
                        .imageUrl(imageUrl)
                        .layout(req.getLayout())
                        .primaryVisual(req.getPrimaryVisual())
                        .likelyMultiPptxSlides(req.getLikelyMultiPptxSlides())
                        .pedagogicalRole(req.getPedagogicalRole())
                        .sourcePages(sourcePagesJson)
                        .pageIndex(i)
                        .build();
            }
            pagesToSave.add(page);
        }

        List<SlidePage> updatedPages = slidePageRepository.saveAll(pagesToSave);

        return updatedPages.stream().map(page -> {
            Object bulletsObj = null;
            Object chartObj = null;
            Object tableObj = null;
            Object richTextObj = null;
            Object elementsObj = null;
            Object sourcePagesObj = null;
            try {
                if (page.getBullets() != null && !page.getBullets().isEmpty()) {
                    bulletsObj = objectMapper.readTree(page.getBullets());
                }
                if (page.getChart() != null && !page.getChart().isEmpty()) {
                    chartObj = objectMapper.readTree(page.getChart());
                }
                if (page.getTable() != null && !page.getTable().isEmpty()) {
                    tableObj = objectMapper.readTree(page.getTable());
                }
                if (page.getRichText() != null && !page.getRichText().isEmpty()) {
                    richTextObj = objectMapper.readTree(page.getRichText());
                }
                if (page.getElements() != null && !page.getElements().isEmpty()) {
                    elementsObj = objectMapper.readTree(page.getElements());
                }
                if (page.getSourcePages() != null && !page.getSourcePages().isEmpty()) {
                    sourcePagesObj = objectMapper.readTree(page.getSourcePages());
                }
            } catch (Exception e) {
                log.error("Lỗi khi parse JSON content cho response đồng bộ", e);
            }

            return SlidePageResponse.builder()
                    .id(page.getId())
                    .projectId(page.getProjectId())
                    .pageIndex(page.getPageIndex())
                    .title(page.getTitle())
                    .bullets(bulletsObj)
                    .notes(page.getNotes())
                    .chart(chartObj)
                    .table(tableObj)
                    .richText(richTextObj)
                    .elements(elementsObj)
                    .imageUrl(page.getImageUrl())
                    .layout(page.getLayout())
                    .primaryVisual(page.getPrimaryVisual())
                    .likelyMultiPptxSlides(page.getLikelyMultiPptxSlides())
                    .pedagogicalRole(page.getPedagogicalRole())
                    .sourcePages(sourcePagesObj)
                    .createdAt(page.getCreatedAt())
                    .updatedAt(page.getUpdatedAt())
                    .build();
        }).collect(Collectors.toList());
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

    public List<ProjectExportResponse> getExports(UUID id, UUID userId) {
        log.info("[document-service] lấy danh sách export của project id: {} cho user: {}", id, userId);
        getProjectDetail(id, userId);
        
        return projectExportRepository.findByProjectId(id).stream().map(export -> ProjectExportResponse.builder()
                .id(export.getId())
                .projectId(export.getProjectId())
                .exportType(export.getExportType())
                .s3Url(export.getS3Url())
                .createdAt(export.getCreatedAt())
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

    private String generateProjectName(String prompt, String fileName) {
        String conciseName = buildConciseProjectName(prompt, fileName);
        if (conciseName != null) {
            return conciseName;
        }

        if (prompt != null && !prompt.isBlank()) {
            String name = prompt.trim().replaceAll("\\s+", " ");
            
            String[] stopPhrases = {
                "tạo slide về", "tạo bài thuyết trình về", "làm slide về", 
                "hãy tạo slide về", "viết slide về", "thuyết trình về", 
                "bài thuyết trình về", "tạo slide", "tạo bài"
            };
            
            String lowerName = name.toLowerCase();
            for (String phrase : stopPhrases) {
                if (lowerName.startsWith(phrase)) {
                    name = name.substring(phrase.length()).trim();
                    break;
                }
            }
            
            if (!name.isEmpty()) {
                name = Character.toUpperCase(name.charAt(0)) + name.substring(1);
            }
            
            if (name.length() > 40) {
                int lastSpace = name.lastIndexOf(' ', 37);
                if (lastSpace != -1) {
                    name = name.substring(0, lastSpace) + "...";
                } else {
                    name = name.substring(0, 37) + "...";
                }
            }
            
            return name.isEmpty() ? "Dự án không tên" : name;
        }

        if (fileName != null && !fileName.isBlank()) {
            return "Dự án từ file: " + fileName;
        }

        return "Dự án slide mới (" + LocalDateTime.now().format(DateTimeFormatter.ofPattern("dd/MM HH:mm")) + ")";
    }

    static String buildConciseProjectName(String prompt, String fileName) {
        String name = prompt == null ? "" : prompt.trim().replaceAll("\\s+", " ");
        if (!name.isBlank()) {
            // Markdown emphasis around natural-language instructions must not
            // prevent the prompt prefix from being recognized.
            name = name.replaceAll("[*_`]+", "").trim();
            String explicitTopic = name.replaceFirst(
                    "(?iu)^.*?(?:(?:với|về)\\s+)?chủ\\s+đề\\s*:\\s*|^.*?topic\\s*:\\s*",
                    ""
            ).trim();
            if (!explicitTopic.equals(name) && !explicitTopic.isBlank()) {
                name = explicitTopic;
            }
            name = name
                    .replaceFirst("(?iu)^(?:(?:bạn|you)\\s+(?:là|are)\\s+.*?[.!?;:]\\s*)", "")
                    .replaceFirst("(?iu)^(?:hãy\\s+)?(?:tạo|làm|soạn|viết|thiết kế|create|make|prepare|generate)\\s+(?:đúng\\s+|exactly\\s+)?(?:\\d+\\s+)?(?:slide|slides|trang chiếu|bài thuyết trình|bài giảng|presentation|lecture)\\s*", "")
                    .replaceFirst("(?iu)^(?:bằng|in)\\s+(?:tiếng\\s+)?(?:việt|anh|vietnamese|english)\\s*", "")
                    .replaceFirst("(?iu)^(?:về|on|about|chủ đề|topic)\\s+", "");

            String[] instructionMarkers = {
                    "(?iu)[.!?;]\\s*(?=(?:bạn|you)\\s+(?:là|are)\\b)",
                    "(?iu)[.!?;]\\s*(?=(?:yêu cầu|requirements?|hãy|please|đối tượng|audience|phong cách|style|mục tiêu|goal)\\b)",
                    "(?iu)\\s+(?=(?:bạn|you)\\s+(?:là|are)\\s+(?:một\\s+)?(?:chuyên gia|expert)\\b)",
                    "(?iu)\\s+(?=(?:yêu cầu|requirements?|đối tượng|audience|phong cách|style)\\s*:)"
            };
            for (String marker : instructionMarkers) {
                name = name.split(marker, 2)[0].trim();
            }

            name = name
                    .replaceFirst("(?iu)\\s+(?:bằng|in)\\s+(?:tiếng\\s+)?(?:việt|anh|vietnamese|english)\\b.*$", "")
                    .replaceFirst("(?iu)[,;:]?\\s+(?:gồm|bao gồm|with|including)\\s+\\d+\\s+(?:slide|slides|trang).*$", "")
                    .replaceAll("^[\\s:,.\\-–—]+|[\\s:,.\\-–—]+$", "")
                    .trim();

            if (!name.isBlank() && !name.matches("(?iu)^(?:slide|slides|presentation|bài giảng|bài thuyết trình)$")) {
                name = Character.toUpperCase(name.charAt(0)) + name.substring(1);
                if (name.length() > 64) {
                    int lastSpace = name.lastIndexOf(' ', 61);
                    name = (lastSpace > 20 ? name.substring(0, lastSpace) : name.substring(0, 61)) + "...";
                }
                return name;
            }
        }

        if (fileName != null && !fileName.isBlank()) {
            String cleanFileName = fileName
                    .replaceFirst("(?i)\\.(pdf|docx?|pptx?|txt)$", "")
                    .replaceAll("[_-]+", " ")
                    .replaceAll("\\s+", " ")
                    .trim();
            if (!cleanFileName.isBlank()) {
                return Character.toUpperCase(cleanFileName.charAt(0)) + cleanFileName.substring(1);
            }
        }
        return null;
    }

    private static boolean isUsableGeneratedProjectName(String value) {
        String title = value == null ? "" : value.trim();
        if (title.length() < 3 || title.length() > 100) {
            return false;
        }
        return !title.matches(
                "(?iu)^(?:slide|slides|presentation|bài giảng|bài thuyết trình|nội dung|untitled)(?:\\s+\\d+)?$"
        );
    }

    private Integer determineFileType(String fileName) {
        if (fileName == null) return Constants.DOCUMENT_TYPE.TEXT_PROMPT;
        String lower = fileName.toLowerCase();
        if (lower.endsWith(".pdf")) return Constants.DOCUMENT_TYPE.PDF;
        if (lower.endsWith(".docx")) return Constants.DOCUMENT_TYPE.DOCX;
        return Constants.DOCUMENT_TYPE.TEXT_PROMPT;
    }

    private JsonNode fixJsonNodeEncoding(JsonNode node) {
        if (node == null) {
            return null;
        }
        if (node.isTextual()) {
            return new TextNode(fixDoubleEncoding(node.asText()));
        } else if (node.isObject()) {
            ObjectNode objectNode = (ObjectNode) node;
            Iterator<Map.Entry<String, JsonNode>> fields = objectNode.fields();
            while (fields.hasNext()) {
                Map.Entry<String, JsonNode> field = fields.next();
                field.setValue(fixJsonNodeEncoding(field.getValue()));
            }
            return objectNode;
        } else if (node.isArray()) {
            ArrayNode arrayNode = (ArrayNode) node;
            for (int i = 0; i < arrayNode.size(); i++) {
                arrayNode.set(i, fixJsonNodeEncoding(arrayNode.get(i)));
            }
            return arrayNode;
        }
        return node;
    }

    private String fixDoubleEncoding(String text) {
        if (text == null || text.isEmpty()) {
            return text;
        }
        if (!containsIsoMisinterpretedChars(text)) {
            return text;
        }
        try {
            byte[] bytes = text.getBytes(StandardCharsets.ISO_8859_1);
            CharsetDecoder decoder = StandardCharsets.UTF_8.newDecoder();
            decoder.onMalformedInput(CodingErrorAction.REPORT);
            decoder.onUnmappableCharacter(CodingErrorAction.REPORT);
            CharBuffer charBuffer = decoder.decode(ByteBuffer.wrap(bytes));
            String decoded = charBuffer.toString();
            if (isValidVietnamese(decoded) && !containsIsoMisinterpretedChars(decoded)) {
                return decoded;
            }
        } catch (CharacterCodingException e) {
            // Not double encoded
        }
        return text;
    }

    private boolean containsIsoMisinterpretedChars(String text) {
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if ((c >= 0x00C0 && c <= 0x00FF) || c == 0x00BF || c == 0x00BD) {
                return true;
            }
        }
        return false;
    }

    private boolean isValidVietnamese(String text) {
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if ((c >= 0x0100 && c <= 0x017F) || (c >= 0x1EA0 && c <= 0x1EF9)) {
                return true;
            }
        }
        return false;
    }

    public long countTotalProjects() {
        return projectRepository.count();
    }

    public long countProjectsBefore(Instant date) {
        return projectRepository.countProjectsBefore(date);
    }

    public long countProjectsBetween(Instant startDate, Instant endDate) {
        return projectRepository.countProjectsBetween(startDate, endDate);
    }

    public List<Object[]> getTopActiveUsers(int limit) {
        return projectRepository.findTopActiveUsersBetween(
                Instant.EPOCH,
                Instant.now().plusSeconds(1),
                PageRequest.of(0, limit));
    }

    public List<Object[]> getProjectsCountByMonth(int year, Instant startDate, Instant endDate) {
        return projectRepository.countProjectsByMonth(year, startDate, endDate);
    }

    public long countDistinctOwners() {
        return projectRepository.countDistinctOwners();
    }

    public long countUserProjectsBefore(UUID ownerId, Instant date) {
        return projectRepository.countByOwnerIdAndCreatedAtBefore(ownerId, date);
    }

    public long countUserProjectsBetween(UUID ownerId, Instant startDate, Instant endDate) {
        return projectRepository.countByOwnerIdAndCreatedAtBetween(ownerId, startDate, endDate);
    }

    public Map<String, Object> getProjectDashboardStats(Instant startDate, Instant endDate, int year, int topUsersLimit) {
        log.info("[document-service] Đang tính toán thống kê dashboard dự án slide tổng hợp...");

        Duration rangeDuration = Duration.between(startDate, endDate);
        Instant previousStart = startDate.minus(rangeDuration);

        long prevCount = projectRepository.countProjectsBetween(previousStart, startDate);
        long currentCount = projectRepository.countProjectsBetween(startDate, endDate);
        long totalCount = projectRepository.count();

        Map<String, Long> rangeCountMap = new HashMap<>();
        rangeCountMap.put("previous_value", prevCount);
        rangeCountMap.put("current_value", currentCount);
        rangeCountMap.put("total_value", totalCount);

        long currentDistinctOwners = projectRepository.countDistinctOwnersBetween(startDate, endDate);
        long previousDistinctOwners = projectRepository.countDistinctOwnersBetween(previousStart, startDate);
        Map<String, Long> ownerRangeCountMap = new HashMap<>();
        ownerRangeCountMap.put("previous_value", previousDistinctOwners);
        ownerRangeCountMap.put("current_value", currentDistinctOwners);

        List<Object[]> monthlyCounts = projectRepository.countProjectsByMonth(year, startDate, endDate);

        List<Object[]> rawTop = projectRepository.findTopActiveUsersBetween(
                startDate, endDate, PageRequest.of(0, topUsersLimit));
        List<UUID> topUserIds = new ArrayList<>();
        for (Object[] row : rawTop) {
            topUserIds.add((UUID) row[0]);
        }

        Map<String, Map<String, Long>> topUserStats = new HashMap<>();
        if (!topUserIds.isEmpty()) {
            List<Object[]> prevCountsList = projectRepository.countProjectsBetweenForUsers(topUserIds, previousStart, startDate);
            List<Object[]> currentCountsList = projectRepository.countProjectsBetweenForUsers(topUserIds, startDate, endDate);

            Map<String, Long> prevCountsMap = new HashMap<>();
            for (Object[] row : prevCountsList) {
                prevCountsMap.put(row[0].toString(), ((Number) row[1]).longValue());
            }

            Map<String, Long> currentCountsMap = new HashMap<>();
            for (Object[] row : currentCountsList) {
                currentCountsMap.put(row[0].toString(), ((Number) row[1]).longValue());
            }

            for (UUID uId : topUserIds) {
                String uIdStr = uId.toString();
                Map<String, Long> uMap = new HashMap<>();
                uMap.put("previous_value", prevCountsMap.getOrDefault(uIdStr, 0L));
                uMap.put("current_value", currentCountsMap.getOrDefault(uIdStr, 0L));
                topUserStats.put(uIdStr, uMap);
            }
        }

        List<Object[]> dailyCounts = projectRepository.countProjectsByDay(startDate, endDate);

        Map<String, Object> result = new HashMap<>();
        result.put("range_count", rangeCountMap);
        result.put("distinct_owners_count", currentDistinctOwners);
        result.put("owner_range_count", ownerRangeCountMap);
        result.put("monthly_counts", monthlyCounts);
        result.put("top_users_stats", topUserStats);
        result.put("daily_counts", dailyCounts);

        return result;
    }

    /** One user's own numbers for their statistics page: decks, slides and how their AI runs went. */
    public Map<String, Object> getUserProjectStats(UUID ownerId, Instant startDate, Instant endDate) {
        Instant previousStart = startDate.minus(Duration.between(startDate, endDate));

        Map<String, Long> rangeCount = new HashMap<>();
        rangeCount.put("previous_value", projectRepository.countByOwnerIdAndCreatedAtBetween(ownerId, previousStart, startDate));
        rangeCount.put("current_value", projectRepository.countByOwnerIdAndCreatedAtBetween(ownerId, startDate, endDate));
        rangeCount.put("total_value", projectRepository.countByOwnerId(ownerId));

        Map<String, Long> byStatus = new HashMap<>();
        for (Object[] row : projectRepository.countByStatusForOwner(ownerId)) {
            int status = row[0] == null ? Constants.PROJECT_STATUS.CREATE : ((Number) row[0]).intValue();
            String key = status == Constants.PROJECT_STATUS.DONE ? "done"
                    : status == Constants.PROJECT_STATUS.FAILED ? "failed" : "processing";
            byStatus.merge(key, ((Number) row[1]).longValue(), Long::sum);
        }

        Map<String, Long> byMode = new HashMap<>();
        for (Object[] row : projectRepository.countByModeForOwner(ownerId)) {
            String mode = row[0] == null || row[0].toString().isBlank() ? "unknown" : row[0].toString();
            byMode.merge(mode, ((Number) row[1]).longValue(), Long::sum);
        }

        // Runs still marked processing are left out of the rate: they have not finished either way.
        long succeeded = 0, failed = 0, timedRuns = 0, totalSeconds = 0;
        for (Object[] row : aiTaskLogRepository.findRunsForOwner(ownerId, Constants.TASK_TYPE.EXTRACT_TEXT, startDate, endDate)) {
            int status = row[0] == null ? Constants.TASK_STATUS.PENDING : ((Number) row[0]).intValue();
            if (status == Constants.TASK_STATUS.FAILED) {
                failed++;
            } else if (status == Constants.TASK_STATUS.SUCCESS) {
                succeeded++;
                if (row[1] instanceof Instant started && row[2] instanceof Instant completed && completed.isAfter(started)) {
                    timedRuns++;
                    totalSeconds += Duration.between(started, completed).getSeconds();
                }
            }
        }
        Map<String, Object> aiRuns = new HashMap<>();
        aiRuns.put("succeeded", succeeded);
        aiRuns.put("failed", failed);
        aiRuns.put("average_seconds", timedRuns > 0 ? totalSeconds / timedRuns : 0);

        Map<String, Object> result = new HashMap<>();
        result.put("range_count", rangeCount);
        result.put("total_slides", slidePageRepository.countForOwner(ownerId));
        result.put("status_counts", byStatus);
        result.put("mode_counts", byMode);
        result.put("ai_runs", aiRuns);
        result.put("daily_counts", projectRepository.countProjectsByDayForOwner(ownerId.toString(), startDate, endDate));
        return result;
    }
}
