package com.backend.documentservice.dto.request;

import com.fasterxml.jackson.databind.JsonNode;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

/** The user's request to the AI to change the outline under review, with the outline as it is shown now. */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class OutlineReviseRequest {

    /** What to change, in the user's words, e.g. "add two practice slides after the examples". */
    private String instruction;

    /** The outline on screen, including the user's own edits: [{source_index, title, purpose}]. */
    private JsonNode outline;
}
