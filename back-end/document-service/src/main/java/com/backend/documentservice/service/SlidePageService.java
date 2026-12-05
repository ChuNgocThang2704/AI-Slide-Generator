package com.backend.documentservice.service;

import com.backend.documentservice.dto.request.SlidePageUpdateRequest;
import com.backend.documentservice.dto.response.SlidePageResponse;
import com.backend.documentservice.entity.SlidePage;
import com.backend.documentservice.exception.AppException;
import com.backend.documentservice.exception.ErrorCode;
import com.backend.documentservice.repository.SlidePageRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.*;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Đọc, sửa từng trang và đồng bộ toàn bộ các trang slide của một bài trình chiếu.
 *
 * Các trường có cấu trúc (bullets, chart, table, richText, elements, sourcePages) lưu trong DB dưới dạng
 * chuỗi JSON; service này đổi qua lại giữa chuỗi và cây JSON khi đọc và ghi. Mọi hàm đều gọi
 * getProjectDetail trước để chắc người dùng có quyền với bài.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class SlidePageService {

    private final ProjectService projectService;
    private final SlidePageRepository slidePageRepository;
    private final ObjectMapper objectMapper;

    /** Danh sách trang của bài, theo thứ tự trang. */
    public List<SlidePageResponse> getSlidePages(UUID projectId, UUID userId) {
        log.info("[document-service] lấy danh sách slide page của project id: {} cho user: {}", projectId, userId);
        projectService.getProjectDetail(projectId, userId);

        return slidePageRepository.findByProjectIdOrderByPageIndexAsc(projectId).stream()
                .map(this::toResponse)
                .collect(Collectors.toList());
    }

    /**
     * Sửa một trang: chỉ ghi các trường có gửi lên (null nghĩa là giữ nguyên). Trang phải thuộc đúng bài,
     * nếu không báo ACCESS_DENIED để không sửa nhầm trang của bài khác.
     */
    @Transactional
    public SlidePageResponse updateSlidePage(UUID projectId, UUID pageId, UUID userId, SlidePageUpdateRequest request) {
        log.info("[document-service] cập nhật slide page id: {} của project id: {} cho user: {}", pageId, projectId, userId);
        projectService.getProjectDetail(projectId, userId);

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

        return toResponse(slidePageRepository.save(page));
    }

    /**
     * Đồng bộ cả bài với danh sách trang trình soạn đang có (lúc bấm lưu): trang không còn trong danh sách thì
     * xóa, trang có id cũ thì cập nhật, trang không có id thì thêm mới; thứ tự trong danh sách là thứ tự trang.
     */
    @Transactional
    public List<SlidePageResponse> syncSlidePages(UUID projectId, UUID userId, List<SlidePageUpdateRequest> requests) {
        log.info("[document-service] đồng bộ slide pages cho project id: {} cho user: {}", projectId, userId);
        projectService.getProjectDetail(projectId, userId);

        List<SlidePage> currentPages = slidePageRepository.findByProjectIdOrderByPageIndexAsc(projectId);
        Map<UUID, SlidePage> currentPagesMap = currentPages.stream()
                .collect(Collectors.toMap(SlidePage::getId, page -> page));

        // 1. Xóa các trang người dùng đã bỏ khỏi bài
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

        // 2. Cập nhật trang cũ hoặc tạo trang mới, đánh lại số thứ tự theo vị trí trong danh sách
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

        return slidePageRepository.saveAll(pagesToSave).stream()
                .map(this::toResponse)
                .collect(Collectors.toList());
    }

    /** Đổi một trang trong DB thành response: các cột JSON dạng chuỗi được đọc lại thành cây JSON. */
    private SlidePageResponse toResponse(SlidePage page) {
        return SlidePageResponse.builder()
                .id(page.getId())
                .projectId(page.getProjectId())
                .pageIndex(page.getPageIndex())
                .title(page.getTitle())
                .bullets(parseJson(page, page.getBullets()))
                .notes(page.getNotes())
                .chart(parseJson(page, page.getChart()))
                .table(parseJson(page, page.getTable()))
                .richText(parseJson(page, page.getRichText()))
                .elements(parseJson(page, page.getElements()))
                .imageUrl(page.getImageUrl())
                .layout(page.getLayout())
                .primaryVisual(page.getPrimaryVisual())
                .likelyMultiPptxSlides(page.getLikelyMultiPptxSlides())
                .pedagogicalRole(page.getPedagogicalRole())
                .sourcePages(parseJson(page, page.getSourcePages()))
                .createdAt(page.getCreatedAt())
                .updatedAt(page.getUpdatedAt())
                .build();
    }

    /** Đọc một cột JSON; cột trống hoặc JSON hỏng thì trả null (chỉ ghi log) để một trang lỗi không làm hỏng cả bài. */
    private Object parseJson(SlidePage page, String json) {
        if (json == null || json.isEmpty()) return null;
        try {
            return objectMapper.readTree(json);
        } catch (Exception e) {
            log.error("Lỗi khi parse thuộc tính JSON cho slide ID: {}", page.getId(), e);
            return null;
        }
    }
}
