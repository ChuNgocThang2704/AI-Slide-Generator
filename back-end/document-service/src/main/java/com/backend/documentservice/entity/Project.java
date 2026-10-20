package com.backend.documentservice.entity;

import com.backend.documentservice.converter.StringListConverter;
import jakarta.persistence.Column;
import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.ForeignKey;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;
import lombok.experimental.SuperBuilder;
import org.hibernate.annotations.SQLDelete;
import org.hibernate.annotations.Where;
import org.hibernate.annotations.JdbcTypeCode;

import java.sql.Types;
import java.util.List;
import java.util.UUID;

@Entity
@Table(name = "projects")
@Getter
@Setter
@SuperBuilder
@NoArgsConstructor
@SQLDelete(sql = "UPDATE projects SET is_active = false WHERE id = ?")
@Where(clause = "is_active = true")
public class Project extends AbstractAuditingEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    @JdbcTypeCode(Types.VARCHAR)
    private UUID id;

    @Column(name = "name", nullable = false)
    private String name;

    @Column(name = "owner_id", nullable = false)
    @JdbcTypeCode(Types.VARCHAR)
    private UUID ownerId;

    @Column(name = "source_doc_id")
    @JdbcTypeCode(Types.VARCHAR)
    private UUID sourceDocId;

    /**
     * Read-only JPA view of {@link #sourceDocId}. The UUID field remains the
     * writable mapping so existing builders, repositories and service logic do
     * not need to change during the relationship migration.
     */
    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(
            name = "source_doc_id",
            referencedColumnName = "id",
            insertable = false,
            updatable = false,
            foreignKey = @ForeignKey(name = "fk_projects_source_document")
    )
    private SourceDocument sourceDocument;

    @Column(name = "template_id")
    private String templateId;

    @Column(name = "initial_prompt", columnDefinition = "TEXT")
    private String initialPrompt;

    @Column(name = "slide_url")
    private String slideUrl;

    @Column(name = "status")
    private Integer status;

    @Column(name = "ai_task_id")
    private String aiTaskId;

    @Column(name = "presentation_mode")
    private String presentationMode;

    @Convert(converter = StringListConverter.class)
    @Column(name = "learning_objectives", columnDefinition = "TEXT")
    private List<String> learningObjectives;

    // Deck-wide logo/slide-number/footer settings, applied to every slide (master-lite).
    // Stored as a raw JSON string, same pattern as SlidePage.richText, parsed on the front-end.
    @Column(name = "deck_master", columnDefinition = "TEXT")
    private String deckMaster;
}
