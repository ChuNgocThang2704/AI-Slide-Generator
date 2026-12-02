package com.backend.documentservice.service;

import com.backend.documentservice.mapper.ProjectMapper;
import com.backend.documentservice.repository.ProjectRepository;
import com.backend.documentservice.util.Constants;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Sort;

import java.util.List;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoMoreInteractions;

/** Lọc trạng thái và sắp xếp danh sách bài trình chiếu được thực hiện ở cơ sở dữ liệu, trên cả danh sách. */
@ExtendWith(MockitoExtension.class)
class ProjectListQueryTest {

    private static final UUID USER = UUID.randomUUID();

    @Mock ProjectRepository projectRepository;
    @Mock ProjectMapper projectMapper;
    @InjectMocks ProjectService projectService;

    @BeforeEach
    void emptyPageForEveryQuery() {
        lenient().when(projectRepository.findByOwnerId(any(), any(Pageable.class)))
                .thenReturn(new PageImpl<>(List.of()));
        lenient().when(projectRepository.findByOwnerIdAndFilters(any(), any(), any(), any(Pageable.class)))
                .thenReturn(new PageImpl<>(List.of()));
    }

    @Test
    void noFilterKeepsNewestCreatedFirst() {
        projectService.getProjectsByUser(USER, null, null, null, null, 0, 12);

        ArgumentCaptor<Pageable> pageable = ArgumentCaptor.forClass(Pageable.class);
        verify(projectRepository).findByOwnerId(eq(USER), pageable.capture());
        assertEquals(Sort.by(Sort.Order.desc("createdAt")), pageable.getValue().getSort());
        assertEquals(12, pageable.getValue().getPageSize());
        verifyNoMoreInteractions(projectRepository);
    }

    @Test
    void statusFilterIsPassedToTheQueryNotAppliedToTheCurrentPage() {
        projectService.getProjectsByUser(USER, "", "completed", null, null, 2, 12);

        ArgumentCaptor<Pageable> pageable = ArgumentCaptor.forClass(Pageable.class);
        verify(projectRepository).findByOwnerIdAndFilters(eq(USER), isNull(), eq(Constants.PROJECT_STATUS.DONE), pageable.capture());
        assertEquals(2, pageable.getValue().getPageNumber());
    }

    @Test
    void searchAndStatusAreCombinedInOneQuery() {
        projectService.getProjectsByUser(USER, "ielts", "failed", null, null, 0, 12);

        verify(projectRepository).findByOwnerIdAndFilters(
                eq(USER), eq("%ielts%"), eq(Constants.PROJECT_STATUS.FAILED), any(Pageable.class));
    }

    @Test
    void allStatusMeansNoStatusFilter() {
        projectService.getProjectsByUser(USER, "ielts", "all", null, null, 0, 12);

        verify(projectRepository).findByOwnerIdAndFilters(eq(USER), eq("%ielts%"), isNull(), any(Pageable.class));
    }

    @Test
    void wildcardsTypedByTheUserAreTreatedAsPlainText() {
        assertEquals("%100!%!_done%", ProjectService.nameLikePattern("100%_done"));
        assertEquals("%a!!b%", ProjectService.nameLikePattern("a!b"));
        assertNull(ProjectService.nameLikePattern("   "));
        assertNull(ProjectService.nameLikePattern(null));
    }

    @Test
    void sortByNameIsCaseInsensitiveWithNewestAsTieBreaker() {
        Sort sort = ProjectService.projectListSort("name", "asc");

        Sort.Order name = sort.getOrderFor("name");
        assertTrue(name.isAscending());
        assertTrue(name.isIgnoreCase());
        assertTrue(sort.getOrderFor("createdAt").isDescending());
    }

    @Test
    void sortByUpdatedAtDescending() {
        Sort sort = ProjectService.projectListSort("updatedAt", "desc");

        assertTrue(sort.getOrderFor("updatedAt").isDescending());
        assertTrue(sort.getOrderFor("createdAt").isDescending());
    }

    @Test
    void oldestFirstSortsCreatedAtAscending() {
        assertEquals(Sort.by(Sort.Order.asc("createdAt")), ProjectService.projectListSort("createdAt", "asc"));
    }

    @Test
    void unknownSortFieldFallsBackToCreatedAtDescending() {
        assertEquals(Sort.by(Sort.Order.desc("createdAt")), ProjectService.projectListSort("password", "asc-ish"));
        assertEquals(Sort.by(Sort.Order.desc("createdAt")), ProjectService.projectListSort(null, null));
    }

    @Test
    void statusNamesMapToStoredCodes() {
        assertEquals(Constants.PROJECT_STATUS.CREATE, ProjectService.projectStatusCode("processing"));
        assertEquals(Constants.PROJECT_STATUS.DONE, ProjectService.projectStatusCode("Completed"));
        assertEquals(Constants.PROJECT_STATUS.FAILED, ProjectService.projectStatusCode(" failed "));
        assertNull(ProjectService.projectStatusCode("all"));
        assertNull(ProjectService.projectStatusCode(null));
        assertNull(ProjectService.projectStatusCode("something-else"));
    }

    @Test
    void pageSizeIsCapped() {
        projectService.getProjectsByUser(USER, null, null, null, null, 0, 100000);

        ArgumentCaptor<Pageable> pageable = ArgumentCaptor.forClass(Pageable.class);
        verify(projectRepository).findByOwnerId(eq(USER), pageable.capture());
        assertEquals(100, pageable.getValue().getPageSize());
    }
}
