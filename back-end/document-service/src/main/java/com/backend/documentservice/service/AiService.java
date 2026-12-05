package com.backend.documentservice.service;

import com.backend.documentservice.exception.AppException;
import com.backend.documentservice.exception.ErrorCode;
import com.backend.documentservice.util.Constants;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.FileSystemResource;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.http.converter.StringHttpMessageConverter;
import org.springframework.stereotype.Service;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.HttpStatusCodeException;
import org.springframework.web.client.RestTemplate;
import software.amazon.awssdk.core.ResponseInputStream;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.model.GetObjectResponse;

import java.io.File;
import java.net.URL;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.Consumer;

/**
 * Cầu nối từ document-service sang ai-service (FastAPI) qua HTTP. Mọi yêu cầu gửi dạng form multipart; ai-service
 * trả mã task ngay, còn việc viết bài chạy ở ai-worker, nên các hàm ở đây gửi yêu cầu rồi hỏi trạng thái
 * GET /api/status/{taskId} mỗi 2 giây, tối đa 20 phút.
 *
 * Tài liệu nguồn nằm trên S3 riêng tư: tải về file tạm, gửi kèm yêu cầu, rồi xóa file tạm.
 * Địa chỉ ai-service lấy từ app.ai.url (biến môi trường AI_URL; trong Docker là http://ai-service:8000).
 */
@Service
@Slf4j
public class AiService {

    /** Khoảng cách giữa hai lần hỏi trạng thái, và thời gian chờ tối đa một task (cũng là read timeout của HTTP). */
    private static final Duration AI_POLL_INTERVAL = Duration.ofSeconds(2);
    private static final Duration AI_MAX_WAIT = Duration.ofMinutes(20);

    private final ObjectMapper objectMapper;
    private final S3Client s3Client;
    private final RestTemplate restTemplate;

    @Value("${aws.s3.bucket}")
    private String bucketName;

    @Value("${app.ai.url}")
    private String aiUrl;

    public AiService(ObjectMapper objectMapper, S3Client s3Client) {
        this.objectMapper = objectMapper;
        this.s3Client = s3Client;

        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(5000);
        factory.setReadTimeout((int) AI_MAX_WAIT.toMillis());

        this.restTemplate = new RestTemplate(factory);
        this.restTemplate.getMessageConverters().removeIf(c -> c instanceof StringHttpMessageConverter);
        this.restTemplate.getMessageConverters().add(0, new StringHttpMessageConverter(StandardCharsets.UTF_8));
    }

    /**
     * Sinh bài theo dàn ý đã duyệt (Hình 4.6c): gửi lời nhắn, tài liệu, gói, loại bài và dàn ý sang
     * /api/generate-slide-spec, báo mã task cho người gọi qua taskIdConsumer (để lưu vào project), rồi chờ tới khi
     * task xong và trả về kết quả có "deck".
     */
    public JsonNode generateSlides(String prompt, String documentUrl, String fileName, String userRole,
                                   String presentationMode, String outlineTaskId, String outlineJson,
                                   Consumer<String> taskIdConsumer) throws JsonProcessingException {
        Map<String, String> extraFields = new LinkedHashMap<>();
        // Viết bài theo dàn ý người dùng đã duyệt (xem ai-service deck/outline_review.py).
        if (outlineTaskId != null && !outlineTaskId.isBlank()) {
            extraFields.put("outline_task_id", outlineTaskId);
            if (outlineJson != null && !outlineJson.isBlank()) {
                extraFields.put("outline", outlineJson);
            }
        }
        JsonNode submitResponse = submitGeneration(prompt, documentUrl, fileName, userRole, presentationMode, extraFields);
        if (submitResponse.hasNonNull("deck")) {
            return submitResponse;
        }

        String taskId = submitResponse.path("task_id").asText("");
        if (taskId.isBlank()) {
            throw new RuntimeException("AI submit response does not contain task_id: " + submitResponse);
        }

        if (taskIdConsumer != null) {
            try {
                taskIdConsumer.accept(taskId);
            } catch (Exception e) {
                log.warn("[document-service] Error invoking taskIdConsumer", e);
            }
        }

        log.info("[document-service] AI task submitted, task_id={}", taskId);
        return waitForCompletedSpec(taskId);
    }

    /**
     * Nhờ ai-service chỉ lập dàn ý (outline_only=true) để người dùng duyệt trước khi viết slide.
     * Trả về mã task; khi task xong, kết quả trạng thái chứa dàn ý.
     */
    public String planOutline(String prompt, String documentUrl, String fileName, String userRole,
                              String presentationMode) throws JsonProcessingException {
        JsonNode submitResponse = submitGeneration(prompt, documentUrl, fileName, userRole, presentationMode,
                Map.of("outline_only", "true"));
        String taskId = submitResponse.path("task_id").asText("");
        if (taskId.isBlank()) {
            throw new AppException(ErrorCode.AI_API_ERROR, "AI không trả về mã tác vụ khi lập dàn ý.");
        }
        log.info("[document-service] AI outline task submitted, task_id={}", taskId);
        return taskId;
    }

    /**
     * Nhờ ai-service sửa dàn ý đang duyệt. {@code outlineJson} là dàn ý đang hiện, gồm cả chỗ người dùng tự sửa.
     * Trả về {outline, deck_title}; ai-service cũng thay dàn ý đã lưu nên bước viết bài dùng bản mới.
     * Lỗi thì người dùng giữ dàn ý cũ; mỗi mã lỗi HTTP được đổi thành một câu báo dễ hiểu.
     */
    public JsonNode reviseOutline(String outlineTaskId, String outlineJson, String instruction, String userRole) {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.MULTIPART_FORM_DATA);
        MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
        body.add("outline_task_id", outlineTaskId);
        body.add("instruction", instruction);
        body.add("outline", outlineJson == null ? "" : outlineJson);
        body.add("plan", resolveAiPlan(userRole));
        try {
            String response = restTemplate.postForObject(
                    buildAiUrl("/api/revise-outline"), new HttpEntity<>(body, headers), String.class);
            return AiReply.data(objectMapper.readTree(response));
        } catch (HttpStatusCodeException e) {
            int status = e.getStatusCode().value();
            log.warn("[document-service] Outline revision failed ({}): {}", status, e.getResponseBodyAsString());
            String message = switch (status) {
                case 400 -> "Hãy nhập yêu cầu sửa dàn ý.";
                case 410 -> "Dàn ý đã hết hạn. Hãy quay lại và lập dàn ý mới.";
                case 429 -> "Dàn ý này đã nhờ AI sửa đủ số lần cho phép. Bạn vẫn sửa tay được, hoặc tạo slide theo "
                        + "dàn ý hiện tại.";
                case 409 -> "Gói của bạn tạo tối đa " + maxSlidesOf(e.getResponseBodyAsString()) + " slide, nên AI "
                        + "không thực hiện được yêu cầu này. Dàn ý vẫn giữ nguyên; hãy bỏ bớt slide hoặc yêu cầu "
                        + "rút gọn trước.";
                default -> "AI chưa sửa được dàn ý theo yêu cầu này. Dàn ý vẫn giữ nguyên; bạn có thể diễn đạt lại "
                        + "yêu cầu hoặc sửa tay.";
            };
            throw new AppException(ErrorCode.AI_API_ERROR, message);
        } catch (Exception e) {
            log.warn("[document-service] Outline revision failed: {}", e.getMessage());
            throw new AppException(ErrorCode.AI_API_ERROR,
                    "AI đang không phản hồi. Dàn ý vẫn giữ nguyên, bạn thử lại sau ít phút.");
        }
    }

    /**
     * Số slide tối đa của gói, đọc từ lỗi 409 của ai-service ({"code": "OUTLINE_TOO_LONG", "data": {"max_slides": n}}),
     * hoặc chữ "số" nếu không đọc được. Bản trả lời cũ để nó trong {"detail": {"max_slides": n}}.
     */
    private String maxSlidesOf(String body) {
        try {
            JsonNode reply = objectMapper.readTree(body);
            int max = reply.path("data").path("max_slides").asInt(reply.path("detail").path("max_slides").asInt(0));
            return max > 0 ? String.valueOf(max) : "số";
        } catch (Exception ignored) {
            return "số";
        }
    }

    /** Gửi một yêu cầu tạo bài (lời nhắn, file nguồn, gói, loại bài, các trường thêm) và trả về câu trả lời của ai-service. */
    private JsonNode submitGeneration(String prompt, String documentUrl, String fileName, String userRole,
                                      String presentationMode, Map<String, String> extraFields)
            throws JsonProcessingException {
        String submitUrl = buildAiUrl("/api/generate-slide-spec");
        log.info("[document-service] Calling AI submit endpoint: {}", submitUrl);

        File tempFile = null;
        if (documentUrl != null && !documentUrl.isBlank()) {
            log.info("[document-service] Downloading source document from S3 for AI request: {}", documentUrl);
            tempFile = downloadFileToTemp(documentUrl, fileName);
        }

        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.MULTIPART_FORM_DATA);

            MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
            body.add("text", prompt != null ? prompt : "");
            body.add("plan", resolveAiPlan(userRole));
            body.add("image_limit", null);
            if ("lecture".equals(presentationMode) || "presentation".equals(presentationMode)) {
                body.add("mode", presentationMode);
            }
            extraFields.forEach(body::add);

            if (tempFile != null && tempFile.exists() && tempFile.length() > 0) {
                FileSystemResource fileResource = new FileSystemResource(tempFile);

                String contentType = "application/octet-stream";
                String nameToUse = tempFile.getName();
                if (nameToUse.toLowerCase().endsWith(".pdf")) {
                    contentType = "application/pdf";
                } else if (nameToUse.toLowerCase().endsWith(".docx")) {
                    contentType = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
                } else if (nameToUse.toLowerCase().endsWith(".txt")) {
                    contentType = "text/plain";
                }

                HttpHeaders fileHeaders = new HttpHeaders();
                fileHeaders.setContentType(MediaType.parseMediaType(contentType));
                HttpEntity<FileSystemResource> filePart = new HttpEntity<>(fileResource, fileHeaders);

                body.add("file", filePart);
                log.info("[document-service] Attached source file to AI request: {}", nameToUse);
            } else {
                log.info("[document-service] No source document attached to AI request");
            }

            HttpEntity<MultiValueMap<String, Object>> requestEntity = new HttpEntity<>(body, headers);
            String responseStr = restTemplate.postForObject(submitUrl, requestEntity, String.class);
            return AiReply.data(objectMapper.readTree(responseStr));
        } catch (HttpStatusCodeException e) {
            String responseBody = e.getResponseBodyAsString();
            String errorMessage = null;
            try {
                JsonNode errorNode = objectMapper.readTree(responseBody);
                errorMessage = AiReply.errorMessage(errorNode);
            } catch (Exception jsonEx) {
                // Ignore
            }
            if (errorMessage == null || errorMessage.isBlank()) {
                errorMessage = "AI API error (" + e.getStatusCode() + "): " + responseBody;
            }
            throw new AppException(ErrorCode.AI_API_ERROR, errorMessage);
        } finally {
            if (tempFile != null && tempFile.exists()) {
                try {
                    boolean deleted = tempFile.delete();
                    log.info("[document-service] Deleted temp AI source file: {}, result={}", tempFile.getAbsolutePath(), deleted);
                } catch (Exception e) {
                    log.warn("[document-service] Could not delete temp AI source file: {}", tempFile.getAbsolutePath(), e);
                }
            }
        }
    }

    /** Gợi ý giao diện (màu, không khí, kiểu chữ, họa tiết) cho mẫu theo chủ đề; lỗi gì cũng trả {"ok": false}. */
    public JsonNode themeBrief(String subject) {
        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.MULTIPART_FORM_DATA);
            MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
            body.add("subject", subject);
            String response = restTemplate.postForObject(
                    buildAiUrl("/api/theme-brief"), new HttpEntity<>(body, headers), String.class);
            return AiReply.data(objectMapper.readTree(response));
        } catch (Exception exception) {
            log.warn("[document-service] Theme brief failed: {}", exception.getMessage());
            return objectMapper.createObjectNode().put("ok", false);
        }
    }

    /** Nhờ AI sửa bài đã có theo lời nhắn (/api/revise-slide-spec) rồi chờ kết quả, giống generateSlides. */
    public JsonNode reviseSlides(
            String sourceTaskId,
            String revisionPrompt,
            String userRole,
            Boolean generateImages,
            String revisionScope,
            Integer slideIndex,
            Integer slideNumber,
            Integer contextSlideNumber,
            Integer imageLimit,
            String currentSpecJson,
            Consumer<String> taskIdConsumer
    ) throws JsonProcessingException {
        String submitUrl = buildAiUrl("/api/revise-slide-spec");
        log.info("[document-service] Calling AI revise endpoint: {}", submitUrl);

        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.MULTIPART_FORM_DATA);

            MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
            body.add("source_task_id", sourceTaskId);
            body.add("revision_prompt", revisionPrompt);
            body.add("plan", resolveAiPlan(userRole));
            body.add("revision_scope", revisionScope == null || revisionScope.isBlank() ? "auto" : revisionScope);

            if (slideIndex != null) {
                body.add("slide_index", slideIndex);
            }
            if (slideNumber != null) {
                body.add("slide_number", slideNumber);
            }
            if (contextSlideNumber != null) {
                body.add("context_slide_number", contextSlideNumber);
            }
            if (imageLimit != null) {
                body.add("image_limit", imageLimit);
            }
            // Gửi bài đúng như đang có trong trình soạn, để AI sửa bản người dùng đã chỉnh
            // chứ không sửa bản AI sinh lần đầu.
            if (currentSpecJson != null && !currentSpecJson.isBlank()) {
                body.add("current_spec", currentSpecJson);
            }

            HttpEntity<MultiValueMap<String, Object>> requestEntity = new HttpEntity<>(body, headers);
            String responseStr = restTemplate.postForObject(submitUrl, requestEntity, String.class);
            JsonNode submitResponse = AiReply.data(objectMapper.readTree(responseStr));

            String taskId = submitResponse.path("task_id").asText("");
            if (taskId.isBlank()) {
                throw new RuntimeException("AI revise response does not contain task_id: " + responseStr);
            }

            if (taskIdConsumer != null) {
                try {
                    taskIdConsumer.accept(taskId);
                } catch (Exception e) {
                    log.warn("[document-service] Error invoking revise taskIdConsumer", e);
                }
            }

            log.info("[document-service] AI revise task submitted, task_id={}, source_task_id={}", taskId, sourceTaskId);
            return waitForCompletedSpec(taskId);
        } catch (HttpStatusCodeException e) {
            String responseBody = e.getResponseBodyAsString();
            String errorMessage = null;
            try {
                JsonNode errorNode = objectMapper.readTree(responseBody);
                errorMessage = AiReply.errorMessage(errorNode);
            } catch (Exception jsonEx) {
                // Ignore
            }
            if (errorMessage == null || errorMessage.isBlank()) {
                errorMessage = "AI revise API error (" + e.getStatusCode() + "): " + responseBody;
            }
            throw new AppException(ErrorCode.AI_API_ERROR, errorMessage);
        }
    }

    /**
     * Đăng ký với ai-service một bài không do AI vừa sinh (bài nhập từ PPTX, hoặc task cũ đã hết hạn) thành một task
     * đã xong, và trả mã task đó để nhờ AI sửa được.
     */
    public String adoptSlideSpec(String currentSpecJson, String deckTitle) {
        String adoptUrl = buildAiUrl("/api/adopt-slide-spec");
        log.info("[document-service] Adopting the current deck as an AI revision source: {}", adoptUrl);

        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.MULTIPART_FORM_DATA);
        MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
        body.add("spec", currentSpecJson);
        if (deckTitle != null && !deckTitle.isBlank()) {
            body.add("title", deckTitle);
        }

        try {
            String responseStr = restTemplate.postForObject(adoptUrl, new HttpEntity<>(body, headers), String.class);
            JsonNode response = AiReply.data(objectMapper.readTree(responseStr));
            String taskId = response.path("task_id").asText("");
            if (taskId.isBlank()) {
                throw new AppException(ErrorCode.AI_API_ERROR, "AI không trả về mã tác vụ khi nhận bài hiện tại.");
            }
            return taskId;
        } catch (HttpStatusCodeException e) {
            throw new AppException(ErrorCode.AI_API_ERROR,
                    "Không dùng được bài hiện tại làm nguồn để sửa (" + e.getStatusCode() + "): " + e.getResponseBodyAsString());
        } catch (JsonProcessingException e) {
            throw new AppException(ErrorCode.AI_API_ERROR, "Phản hồi không hợp lệ khi nhận bài hiện tại: " + e.getMessage());
        }
    }

    /** Hỏi trạng thái task mỗi 2 giây tới khi xong (trả kết quả), lỗi hoặc bị hủy (báo lỗi), hoặc quá 20 phút. */
    private JsonNode waitForCompletedSpec(String taskId) throws JsonProcessingException, AppException {
        String statusUrl = buildAiUrl("/api/status/" + taskId);
        long deadline = System.currentTimeMillis() + AI_MAX_WAIT.toMillis();

        while (System.currentTimeMillis() < deadline) {
            try {
                String statusResponseStr = restTemplate.getForObject(statusUrl, String.class);
                JsonNode statusResponse = AiReply.data(objectMapper.readTree(statusResponseStr));
                String status = statusResponse.path("status").asText("");
                int progress = statusResponse.path("progress").asInt(-1);
                log.info("[document-service] AI task {} status={}, progress={}", taskId, status, progress);

                if ("completed".equalsIgnoreCase(status)) {
                    JsonNode result = statusResponse.path("result");
                    if (result.isMissingNode() || result.isNull() || !result.hasNonNull("deck")) {
                        throw new AppException(ErrorCode.AI_API_ERROR, "Tác vụ AI hoàn thành nhưng không có dữ liệu slide.");
                    }
                    return result;
                }

                if ("error".equalsIgnoreCase(status) || "failed".equalsIgnoreCase(status)) {
                    String message = statusResponse.path("result").path("error").asText(statusResponse.toString());
                    throw new AppException(ErrorCode.AI_API_ERROR, message);
                }

                if ("cancelled".equalsIgnoreCase(status) || "canceled".equalsIgnoreCase(status)) {
                    throw new AppException(ErrorCode.AI_API_ERROR, "Tác vụ tạo slide đã bị hủy.");
                }

                Thread.sleep(AI_POLL_INTERVAL.toMillis());
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new RuntimeException("Interrupted while waiting for AI task: " + taskId, e);
            } catch (HttpStatusCodeException e) {
                String responseBody = e.getResponseBodyAsString();
                String errorMessage = null;
                try {
                    JsonNode errorNode = objectMapper.readTree(responseBody);
                    errorMessage = AiReply.errorMessage(errorNode);
                } catch (Exception jsonEx) {
                    // Ignore
                }
                if (errorMessage == null || errorMessage.isBlank()) {
                    errorMessage = "AI status API error (" + e.getStatusCode() + "): " + responseBody;
                }
                throw new AppException(ErrorCode.AI_API_ERROR, errorMessage);
            }
        }

        throw new AppException(ErrorCode.AI_API_ERROR, "Thời gian chờ tác vụ AI vượt quá giới hạn.");
    }

    /** Ghép địa chỉ ai-service với đường dẫn API; bỏ dấu / thừa và /api thừa ở cuối địa chỉ cấu hình. */
    private String buildAiUrl(String path) {
        String base = aiUrl == null || aiUrl.isBlank() ? "http://localhost:8000" : aiUrl.trim();
        while (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        if (base.endsWith("/api")) {
            base = base.substring(0, base.length() - "/api".length());
        }
        return base + path;
    }

    /** Đổi vai trò gói (USER_FREE, USER_PRO, USER_ULTRA) sang tên gói ai-service hiểu: free, pro, ultra. */
    private String resolveAiPlan(String userRole) {
        if (userRole == null || userRole.isBlank()) {
            return "free";
        }
        String normalizedRole = userRole.toLowerCase();
        if (Constants.USER_ROLES.USER_ULTRA.equalsIgnoreCase(userRole) || normalizedRole.contains("extra") || normalizedRole.contains("ultra")) {
            return "ultra";
        }
        if (Constants.USER_ROLES.USER_PRO.equalsIgnoreCase(userRole) || normalizedRole.contains("pro")) {
            return "pro";
        }
        return "free";
    }

    /** Tải tài liệu nguồn từ S3 về file tạm (giữ đuôi file để ai-service nhận đúng loại); lỗi thì trả null. */
    private File downloadFileToTemp(String fileUrl, String originalFileName) {
        try {
            String key = extractS3KeyFromUrl(fileUrl);
            if (key == null) {
                log.warn("Could not extract S3 key from URL: {}", fileUrl);
                return null;
            }

            String suffix = ".tmp";
            if (originalFileName != null && !originalFileName.isBlank()) {
                int dotIndex = originalFileName.lastIndexOf('.');
                if (dotIndex != -1) {
                    suffix = originalFileName.substring(dotIndex).toLowerCase();
                }
            }

            Path tempFilePath = Files.createTempFile("slide-doc-", suffix);
            File tempFile = tempFilePath.toFile();
            tempFile.deleteOnExit();

            GetObjectRequest getObjectRequest = GetObjectRequest.builder()
                    .bucket(bucketName.trim())
                    .key(key)
                    .build();

            try (ResponseInputStream<GetObjectResponse> s3Stream = s3Client.getObject(getObjectRequest)) {
                Files.copy(s3Stream, tempFilePath, StandardCopyOption.REPLACE_EXISTING);
            }
            log.info("Downloaded source document to temp file: {}, size={} bytes", tempFile.getAbsolutePath(), tempFile.length());
            return tempFile;
        } catch (Exception e) {
            log.error("Error downloading S3 file to temp file: {}", fileUrl, e);
            return null;
        }
    }

    /** Lấy khóa S3 (đường dẫn trong bucket) từ URL đã lưu, bỏ phần truy vấn và tên bucket nếu có. */
    private String extractS3KeyFromUrl(String url) {
        try {
            String cleanUrl = url.contains("?") ? url.split("\\?")[0] : url;
            URL parsedUrl = new URL(cleanUrl);
            String path = parsedUrl.getPath();

            path = URLDecoder.decode(path, StandardCharsets.UTF_8);

            if (path.startsWith("/")) {
                path = path.substring(1);
            }

            String bName = bucketName.trim();
            if (path.startsWith(bName + "/")) {
                path = path.substring(bName.length() + 1);
            }

            return path;
        } catch (Exception e) {
            log.error("Error extracting S3 key from URL: {}", url);
            return null;
        }
    }

    /** Trạng thái hiện tại của một task bên ai-service: {status, progress, result}. */
    public JsonNode checkAiTaskStatus(String taskId) {
        String statusUrl = buildAiUrl("/api/status/" + taskId);
        log.info("[document-service] Checking AI task status: {}", statusUrl);
        try {
            String responseStr = restTemplate.getForObject(statusUrl, String.class);
            return AiReply.data(objectMapper.readTree(responseStr));
        } catch (Exception e) {
            log.error("[document-service] Error checking AI task status: {}", taskId, e);
            throw new RuntimeException("Lỗi kiểm tra trạng thái AI task: " + e.getMessage(), e);
        }
    }

    /** Báo ai-service hủy một task đang chạy. */
    public JsonNode cancelAiTask(String taskId) {
        String cancelUrl = buildAiUrl("/api/cancel/" + taskId);
        log.info("[document-service] Cancelling AI task: {}", cancelUrl);
        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            HttpEntity<String> entity = new HttpEntity<>("{}", headers);
            String responseStr = restTemplate.postForObject(cancelUrl, entity, String.class);
            return AiReply.data(objectMapper.readTree(responseStr));
        } catch (Exception e) {
            log.error("[document-service] Error cancelling AI task: {}", taskId, e);
            throw new RuntimeException("Lỗi hủy AI task: " + e.getMessage(), e);
        }
    }
}
