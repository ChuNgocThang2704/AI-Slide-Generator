package com.backend.documentservice.dto.request;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

/** Creates an empty project with no AI generation step (used to duplicate a project);
 *  the caller fills its slides right after via syncSlidePages. */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class ProjectImportRequest {
    private String name;
    private String templateId;
}
