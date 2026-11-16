package com.backend.documentservice.service;

import com.backend.documentservice.entity.Project;
import com.backend.documentservice.entity.SlidePage;
import com.backend.documentservice.exception.AppException;
import com.backend.documentservice.exception.ErrorCode;
import com.backend.documentservice.repository.ProjectRepository;
import com.backend.documentservice.repository.SlidePageRepository;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.text.Normalizer;
import java.util.*;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/** Chuyển bản deck do AI trả về thành các trang slide đã lưu, giữ lại phần người dùng đã chỉnh sửa. */
@Service
@RequiredArgsConstructor
@Slf4j
public class SlideDeckService {

    private final ProjectRepository projectRepository;
    private final SlidePageRepository slidePageRepository;
    private final ObjectMapper objectMapper;

    @Value("${app.ai.url}")
    private String aiUrl;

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
    boolean fillTextFromElements(SlidePage page) {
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

    void replaceSlidePagesFromDeck(Project project, JsonNode aiResponse) {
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
    String buildCurrentSpecJson(List<SlidePage> pages) {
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

    void replaceSlidePagesFromDeck(Project project, JsonNode aiResponse, List<SlidePage> previousPages) {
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

    void applyDeckMetadata(Project project, JsonNode deckNode) {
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
}
