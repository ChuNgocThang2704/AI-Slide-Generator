package com.backend.templateservice.service;

import com.backend.templateservice.dto.request.TemplateMatchRequest;
import com.backend.templateservice.entity.Template;
import com.backend.templateservice.exception.CustomException;
import com.backend.templateservice.exception.ErrorCode;
import com.backend.templateservice.repository.CategoryRepository;
import com.backend.templateservice.repository.TemplateRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.AuditorAware;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class TemplateServiceOwnershipTest {

    @Mock
    private TemplateRepository templateRepository;
    @Mock
    private CategoryRepository categoryRepository;
    @Mock
    private S3Service s3Service;
    @Mock
    private PowerPointTemplateParser templateParser;
    @Mock
    private TemplateLayoutMatcher layoutMatcher;
    @Mock
    private AuditorAware<String> auditorProvider;
    @Mock
    private PlanAccess planAccess;

    private TemplateService templateService;

    @BeforeEach
    void setUp() {
        lenient().when(auditorProvider.getCurrentAuditor()).thenReturn(Optional.of("owner@example.com"));
        templateService = new TemplateService(
                templateRepository,
                categoryRepository,
                s3Service,
                templateParser,
                layoutMatcher,
                new ObjectMapper(),
                auditorProvider,
                planAccess
        );
    }

    @Test
    void listsOnlySharedTemplatesAndCustomTemplatesOwnedByCurrentUser() {
        when(templateRepository.searchVisibleTemplates(isNull(), eq("owner@example.com"), any(Pageable.class)))
                .thenReturn(new PageImpl<>(List.of()));

        templateService.getAllTemplates(null, 0, 10);

        verify(templateRepository).searchVisibleTemplates(
                isNull(),
                eq("owner@example.com"),
                any(Pageable.class)
        );
    }

    @Test
    void rejectsMatchingAnotherUsersCustomTemplate() {
        UUID templateId = UUID.randomUUID();
        Template template = new Template();
        template.setId(templateId);
        template.setSourceType("CUSTOM_PPTX");
        template.setCreatedBy("other@example.com");
        when(templateRepository.findById(templateId)).thenReturn(Optional.of(template));

        assertThatThrownBy(() -> templateService.matchLayout(templateId, new TemplateMatchRequest()))
                .isInstanceOf(CustomException.class)
                .extracting("errorCode")
                .isEqualTo(ErrorCode.TEMPLATE_NOT_FOUND);

        verify(layoutMatcher, never()).match(any(), any());
    }

    @Test
    void publicListExcludesEveryCustomTemplate() {
        when(templateRepository.searchPublicTemplates(isNull(), any(Pageable.class)))
                .thenReturn(new PageImpl<>(List.of()));

        templateService.getPublicTemplates(null, 0, 10);

        verify(templateRepository).searchPublicTemplates(
                isNull(),
                any(Pageable.class)
        );
    }

    @Test
    void deletesOwnedCustomTemplateAndItsStoredFile() {
        UUID templateId = UUID.randomUUID();
        Template template = new Template();
        template.setId(templateId);
        template.setSourceType("CUSTOM_PPTX");
        template.setCreatedBy("owner@example.com");
        template.setS3Url("https://bucket.example/templates/custom/owned.pptx");
        when(templateRepository.findById(templateId)).thenReturn(Optional.of(template));

        templateService.deleteCustomTemplate(templateId);

        verify(s3Service).deleteFile(template.getS3Url());
        verify(templateRepository).delete(template);
    }

    @Test
    void rejectsDeletingAnotherUsersOrBuiltInTemplate() {
        Template otherUsersTemplate = new Template();
        otherUsersTemplate.setId(UUID.randomUUID());
        otherUsersTemplate.setSourceType("CUSTOM_PPTX");
        otherUsersTemplate.setCreatedBy("other@example.com");
        when(templateRepository.findById(otherUsersTemplate.getId())).thenReturn(Optional.of(otherUsersTemplate));

        Template builtInTemplate = new Template();
        builtInTemplate.setId(UUID.randomUUID());
        builtInTemplate.setSourceType("BUILT_IN");
        builtInTemplate.setCreatedBy("owner@example.com");
        when(templateRepository.findById(builtInTemplate.getId())).thenReturn(Optional.of(builtInTemplate));

        assertThatThrownBy(() -> templateService.deleteCustomTemplate(otherUsersTemplate.getId()))
                .isInstanceOf(CustomException.class)
                .extracting("errorCode")
                .isEqualTo(ErrorCode.TEMPLATE_NOT_FOUND);
        assertThatThrownBy(() -> templateService.deleteCustomTemplate(builtInTemplate.getId()))
                .isInstanceOf(CustomException.class)
                .extracting("errorCode")
                .isEqualTo(ErrorCode.TEMPLATE_NOT_FOUND);

        verify(s3Service, never()).deleteFile(anyString());
        verify(templateRepository, never()).delete(any());
    }

    @Test
    void refusesAnOwnTemplateWhenThePlanDoesNotIncludeIt() throws Exception {
        org.mockito.Mockito.doThrow(new com.backend.templateservice.exception.CustomException(
                        com.backend.templateservice.exception.ErrorCode.CUSTOM_TEMPLATE_NOT_IN_PLAN))
                .when(planAccess).ensureIncluded(PlanAccess.CUSTOM_TEMPLATE,
                        com.backend.templateservice.exception.ErrorCode.CUSTOM_TEMPLATE_NOT_IN_PLAN);
        org.springframework.mock.web.MockMultipartFile file = new org.springframework.mock.web.MockMultipartFile(
                "file", "mine.pptx", "application/octet-stream", new byte[]{1, 2, 3});

        com.backend.templateservice.exception.CustomException error = org.junit.jupiter.api.Assertions.assertThrows(
                com.backend.templateservice.exception.CustomException.class,
                () -> templateService.uploadCustomTemplate(file, "Mine"));

        org.junit.jupiter.api.Assertions.assertEquals(
                com.backend.templateservice.exception.ErrorCode.CUSTOM_TEMPLATE_NOT_IN_PLAN, error.getErrorCode());
        org.mockito.Mockito.verifyNoInteractions(templateParser, s3Service, templateRepository);
    }
}
