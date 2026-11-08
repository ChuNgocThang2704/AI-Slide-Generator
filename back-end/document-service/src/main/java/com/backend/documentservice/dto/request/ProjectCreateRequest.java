package com.backend.documentservice.dto.request;

import com.fasterxml.jackson.databind.JsonNode;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class ProjectCreateRequest {

    private String prompt;

    private String templateId;

    private UUID sourceDocId;

    private String fileUrl;
    private String fileName;
    private Long fileSize;

    private UUID ownerId;

    /** A quick draft: the AI skips its longest steps (see ai-service "fast"). */
    private Boolean fastMode;

    /** "lecture" or "presentation" picked on the create form; empty or "auto" lets the AI decide. */
    private String presentationMode;

    /**
     * The AI task that planned the outline the user reviewed (POST /outline). When set, the deck is
     * written from that outline instead of planning a new one.
     */
    private String outlineTaskId;

    /** The reviewed outline: slides in order, each {source_index, title, purpose}; null keeps the AI's outline. */
    private JsonNode outline;
}
