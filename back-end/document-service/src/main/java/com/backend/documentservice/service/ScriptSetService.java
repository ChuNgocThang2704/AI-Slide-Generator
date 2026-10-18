package com.backend.documentservice.service;

import com.backend.documentservice.entity.ScriptSet;
import com.backend.documentservice.exception.AppException;
import com.backend.documentservice.exception.ErrorCode;
import com.backend.documentservice.repository.ScriptSetRepository;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.Delete;
import software.amazon.awssdk.services.s3.model.DeleteObjectsRequest;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.model.ListObjectsV2Request;
import software.amazon.awssdk.services.s3.model.NoSuchKeyException;
import software.amazon.awssdk.services.s3.model.ObjectIdentifier;
import software.amazon.awssdk.services.s3.model.PutObjectRequest;
import software.amazon.awssdk.services.s3.model.S3Object;

import java.io.IOException;
import java.net.URLDecoder;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.regex.Pattern;

/**
 * Saved sets of lecture scripts: listed, reopened, edited and exported again without the AI.
 * The .pptx each script was written from is kept beside its set (S3, one object per script), so
 * "PPTX with narration" works on a reopened set without asking for the file again.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class ScriptSetService {

    private static final long MAX_DECK_BYTES = 50L * 1024 * 1024;
    private static final Pattern ITEM_ID = Pattern.compile("[A-Za-z0-9_-]{1,64}");
    private static final String PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation";

    private static final int WORDS_PER_MINUTE = 140;
    private static final int MAX_ITEMS = 20;
    private static final int MAX_CONTENT_CHARS = 8_000_000;
    private static final int MAX_SETS_PER_USER = 500;

    private final ScriptSetRepository repository;
    private final ObjectMapper objectMapper;
    private final S3Client s3Client;

    @Value("${aws.s3.bucket}")
    private String bucketName;

    /** A slide deck kept for one script: its bytes and the name it was uploaded under. */
    public record Deck(byte[] bytes, String fileName) {}

    @Transactional(readOnly = true)
    public JsonNode list(UUID userId) {
        ArrayNode list = objectMapper.createArrayNode();
        repository.findSummariesByUserId(userId).forEach(row -> {
            ObjectNode node = list.addObject();
            node.put("id", row.getId().toString());
            node.put("name", row.getName());
            node.put("itemCount", row.getItemCount() == null ? 0 : row.getItemCount());
            node.put("totalWords", row.getTotalWords() == null ? 0 : row.getTotalWords());
            node.put("totalMinutes", row.getTotalMinutes() == null ? 0 : row.getTotalMinutes());
            node.put("createdAt", String.valueOf(row.getCreatedAt()));
            node.put("updatedAt", String.valueOf(row.getUpdatedAt()));
        });
        return list;
    }

    @Transactional(readOnly = true)
    public JsonNode get(UUID id, UUID userId) {
        ObjectNode node = (ObjectNode) detail(owned(id, userId));
        ArrayNode decks = node.putArray("decks");
        deckItemIds(userId, id).forEach(decks::add);
        return node;
    }

    @Transactional
    public JsonNode create(UUID userId, JsonNode request) {
        if (repository.countByUserId(userId) >= MAX_SETS_PER_USER) {
            throw new AppException(ErrorCode.INVALID_KEY,
                    "Bạn đã lưu tối đa " + MAX_SETS_PER_USER + " bộ kịch bản. Hãy xoá bớt bộ cũ.");
        }
        ScriptSet set = new ScriptSet();
        set.setUserId(userId);
        set.setIsActive(true);
        apply(set, request);
        return summary(repository.save(set));
    }

    @Transactional
    public JsonNode update(UUID id, UUID userId, JsonNode request) {
        ScriptSet set = owned(id, userId);
        apply(set, request);
        set.setUpdatedAt(Instant.now());
        return summary(repository.save(set));
    }

    @Transactional
    public void delete(UUID id, UUID userId) {
        repository.delete(owned(id, userId));
        deleteDecks(userId, id);
    }

    /** Keeps the deck a script was written from, replacing an earlier one for the same script. */
    public void saveDeck(UUID id, UUID userId, String itemId, MultipartFile file) {
        owned(id, userId);
        String name = file == null || file.getOriginalFilename() == null ? "" : file.getOriginalFilename();
        if (file == null || file.isEmpty() || !name.toLowerCase().endsWith(".pptx")) {
            throw new AppException(ErrorCode.INVALID_KEY, "Chỉ lưu được file .pptx");
        }
        if (file.getSize() > MAX_DECK_BYTES) {
            throw new AppException(ErrorCode.INVALID_KEY, "File slide tối đa 50 MB");
        }
        try {
            s3Client.putObject(PutObjectRequest.builder()
                            .bucket(bucketName.trim())
                            .key(deckKey(userId, id, itemId))
                            .contentType(PPTX)
                            .metadata(Map.of("filename", URLEncoder.encode(name, StandardCharsets.UTF_8)))
                            .build(),
                    RequestBody.fromBytes(file.getBytes()));
        } catch (IOException exception) {
            throw new AppException(ErrorCode.INVALID_KEY, "Không đọc được file tải lên");
        }
    }

    /** The deck kept for a script, or null when none was kept (an older set, or a PDF source). */
    public Deck findDeck(UUID id, UUID userId, String itemId) {
        owned(id, userId);
        try {
            var response = s3Client.getObjectAsBytes(GetObjectRequest.builder()
                    .bucket(bucketName.trim()).key(deckKey(userId, id, itemId)).build());
            String encoded = response.response().metadata().getOrDefault("filename", "slides.pptx");
            return new Deck(response.asByteArray(), URLDecoder.decode(encoded, StandardCharsets.UTF_8));
        } catch (NoSuchKeyException exception) {
            return null;
        }
    }

    /** Which scripts of a set have their deck kept. */
    private List<String> deckItemIds(UUID userId, UUID id) {
        try {
            return listDecks(userId, id).stream()
                    .map(S3Object::key)
                    .map(key -> key.substring(key.lastIndexOf('/') + 1).replaceFirst("\\.pptx$", ""))
                    .toList();
        } catch (Exception exception) {
            log.warn("[document-service] Could not list the decks of script set {}: {}", id, exception.getMessage());
            return List.of();
        }
    }

    private void deleteDecks(UUID userId, UUID id) {
        try {
            List<ObjectIdentifier> keys = listDecks(userId, id).stream()
                    .map(object -> ObjectIdentifier.builder().key(object.key()).build())
                    .toList();
            if (!keys.isEmpty()) {
                s3Client.deleteObjects(DeleteObjectsRequest.builder()
                        .bucket(bucketName.trim()).delete(Delete.builder().objects(keys).build()).build());
            }
        } catch (Exception exception) {
            // The set itself is gone; a leftover deck only costs storage.
            log.warn("[document-service] Could not delete the decks of script set {}: {}", id, exception.getMessage());
        }
    }

    private List<S3Object> listDecks(UUID userId, UUID id) {
        return s3Client.listObjectsV2Paginator(ListObjectsV2Request.builder()
                        .bucket(bucketName.trim()).prefix(deckPrefix(userId, id)).build())
                .contents().stream().toList();
    }

    private static String deckPrefix(UUID userId, UUID id) {
        return "lecture-scripts/" + userId + "/" + id + "/";
    }

    private static String deckKey(UUID userId, UUID id, String itemId) {
        if (itemId == null || !ITEM_ID.matcher(itemId).matches()) {
            throw new AppException(ErrorCode.INVALID_KEY, "Mã kịch bản không hợp lệ");
        }
        return deckPrefix(userId, id) + itemId + ".pptx";
    }

    private ScriptSet owned(UUID id, UUID userId) {
        return repository.findByIdAndUserId(id, userId)
                .orElseThrow(() -> new AppException(ErrorCode.DOCUMENT_NOT_FOUND, "Không tìm thấy bộ kịch bản"));
    }

    private void apply(ScriptSet set, JsonNode request) {
        JsonNode items = request == null ? null : request.get("items");
        if (items == null || !items.isArray() || items.isEmpty()) {
            throw new AppException(ErrorCode.INVALID_KEY, "Bộ kịch bản chưa có kịch bản nào");
        }
        if (items.size() > MAX_ITEMS) {
            throw new AppException(ErrorCode.INVALID_KEY, "Một bộ tối đa " + MAX_ITEMS + " kịch bản");
        }
        String content = items.toString();
        if (content.length() > MAX_CONTENT_CHARS) {
            throw new AppException(ErrorCode.INVALID_KEY, "Bộ kịch bản quá lớn để lưu");
        }
        String name = request.path("name").asText("").trim();
        if (name.isEmpty()) {
            name = items.get(0).path("title").asText("").trim();
        }
        if (name.isEmpty()) {
            name = "Bộ kịch bản";
        }
        int words = 0;
        int minutes = 0;
        for (JsonNode item : items) {
            int itemWords = 0;
            for (JsonNode row : item.path("rows")) {
                String script = row.path("script").asText("").trim();
                if (!script.isEmpty()) {
                    itemWords += script.split("\\s+").length;
                }
            }
            words += itemWords;
            minutes += itemWords == 0 ? 0 : Math.max(1, Math.round(itemWords / (float) WORDS_PER_MINUTE));
        }
        String prompt = request.path("prompt").asText("");
        set.setName(name.length() > 200 ? name.substring(0, 200) : name);
        set.setPrompt(prompt.length() > 1500 ? prompt.substring(0, 1500) : prompt);
        set.setItemCount(items.size());
        set.setTotalWords(words);
        set.setTotalMinutes(minutes);
        set.setContent(content);
    }

    /** What a save answers with: the list row, not the scripts the caller just sent. */
    private ObjectNode summary(ScriptSet set) {
        ObjectNode node = objectMapper.createObjectNode();
        node.put("id", set.getId().toString());
        node.put("name", set.getName());
        node.put("prompt", set.getPrompt() == null ? "" : set.getPrompt());
        node.put("itemCount", set.getItemCount() == null ? 0 : set.getItemCount());
        node.put("totalWords", set.getTotalWords() == null ? 0 : set.getTotalWords());
        node.put("totalMinutes", set.getTotalMinutes() == null ? 0 : set.getTotalMinutes());
        node.put("updatedAt", String.valueOf(set.getUpdatedAt()));
        return node;
    }

    private JsonNode detail(ScriptSet set) {
        ObjectNode node = summary(set);
        try {
            node.set("items", objectMapper.readTree(set.getContent() == null ? "[]" : set.getContent()));
        } catch (Exception exception) {
            node.set("items", objectMapper.createArrayNode());
        }
        return node;
    }
}
