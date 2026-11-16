package com.backend.documentservice.service;

import com.backend.documentservice.entity.Project;
import com.backend.documentservice.entity.SlidePage;
import com.backend.documentservice.exception.AppException;
import com.backend.documentservice.exception.ErrorCode;
import com.backend.documentservice.repository.ProjectRepository;
import com.backend.documentservice.repository.SlidePageRepository;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;

/** Tải ảnh của một bài trình chiếu qua máy chủ, chỉ cho phép các địa chỉ thuộc chính bài đó. */
@Service
@RequiredArgsConstructor
@Slf4j
public class ProjectImageProxyService {

    private final ProjectRepository projectRepository;
    private final SlidePageRepository slidePageRepository;
    private final ObjectMapper objectMapper;
    private final RestTemplate imageProxyClient = new RestTemplate();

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
}
