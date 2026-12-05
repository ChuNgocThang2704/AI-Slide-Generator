import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { confirmDialog, promptDialog } from '../../services/dialogService';
import { useAuthStore, useProjectStore, useUIStore } from '../../store';
import { projectService } from '../../services/documentService';
import { isCustomTemplateId, templateService } from '../../services/templateService';
import ElementCanvas from '../../components/slides/ElementCanvas';
import SelectMenu from '../../components/common/SelectMenu';
import { useContextMenu } from '../../components/common/useContextMenu';
import { formatSlideDeck, toSlidePageUpdate } from '../../utils/slideMapping';
import { slidesFromImportedManifest } from '../../utils/pptxImport';
import { duplicateProject as duplicateProjectDeck, EMPTY_PROJECT_COPY } from '../../utils/projectDuplicate';
import PresentationPreviewDialog from './PresentationPreviewDialog';
import ProjectActivityDialog from '../../components/projects/ProjectActivityDialog';
import { useI18n } from '../../i18n/I18nContext';
import { useTheme } from '../../theme/themeContext';
import { readableInk } from '../../theme/ink';
import {
  Plus, Trash2, Clock, Loader2,
  Sparkles, Search, FileText, Eye, ChevronLeft, ChevronRight, BarChart3, Palette, UploadCloud,
  ArrowUpDown, Check, Copy, ExternalLink, FileClock, ListFilter, Pencil, Square, X,
} from 'lucide-react';
import './DashboardPage.css';
import { GENERATION_STEPS, generationMessage, generationStep } from '../../utils/generationStages';
import {
  duplicateProjectName,
  MAX_PROJECT_NAME_LENGTH,
  normalizeProjectName,
  PROJECT_SORT_OPTIONS,
  PROJECT_STATUS_FILTERS,
  projectNameError,
  projectStatusGroup,
} from '../../utils/projectLibrary';

const PLAN_INFO = {
  free: { label: 'Free', color: '#6c63ff', desc: '5 bài trình chiếu miễn phí', price: 'Miễn phí' },
  pro: { label: 'Pro', color: '#f72585', desc: '10 bài trình chiếu/ngày', price: '199.000đ/tháng' },
  ultra: { label: 'Ultra', color: '#fbbf24', desc: '50 bài trình chiếu/ngày', price: '499.000đ/tháng' },
};

const getStatusBadge = (status, tr) => {
  const key = typeof status === 'string' ? status.toUpperCase() : status;
  const mapping = {
    0: { label: tr('Đang tạo...'), color: '#3b82f6', bg: 'rgba(59,130,246,0.15)' },
    'CREATE': { label: tr('Đang tạo...'), color: '#3b82f6', bg: 'rgba(59,130,246,0.15)' },
    'PROCESSING': { label: tr('Đang tạo...'), color: '#3b82f6', bg: 'rgba(59,130,246,0.15)' },
    1: { label: tr('Hoàn thành'), color: '#10b981', bg: 'rgba(16,185,129,0.15)' },
    'DONE': { label: tr('Hoàn thành'), color: '#10b981', bg: 'rgba(16,185,129,0.15)' },
    'COMPLETED': { label: tr('Hoàn thành'), color: '#10b981', bg: 'rgba(16,185,129,0.15)' },
    2: { label: tr('Thất bại'), color: '#ef4444', bg: 'rgba(239,68,68,0.15)' },
    'FAILED': { label: tr('Thất bại'), color: '#ef4444', bg: 'rgba(239,68,68,0.15)' },
    'CANCELLED': { label: tr('Đã hủy'), color: '#e39b48', bg: 'rgba(227,155,72,0.15)' },
  };
  return mapping[key] || { label: tr('Đang xử lý...'), color: '#3b82f6', bg: 'rgba(59,130,246,0.15)' };
};
const PAGE_SIZE = 12;
const RECENT_LIMIT = 8;
const MAX_PREVIEW_SLIDES = 4;

const looksLikePromptName = (value) => {
  const name = String(value || '').trim();
  if (!name) return true;
  const normalized = name
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
  return name.endsWith('...')
    || /^(hay\s+)?(tao|lam|soan|viet|thiet ke)\b/.test(normalized)
    || /^(create|make|prepare|generate)\b/.test(normalized);
};

const projectDisplayName = (project, previewSlide) => {
  const coverTitle = String(previewSlide?.title || '').trim();
  const storedName = String(project?.name || '').trim();
  const initialPrompt = String(project?.initialPrompt || '').trim();
  if (storedName && (!initialPrompt || storedName !== initialPrompt)) return storedName;
  if (coverTitle && looksLikePromptName(storedName)) return coverTitle;
  return storedName || coverTitle || 'Bài trình chiếu';
};

function ProjectSlideThumbnail({ slides, theme, isActive }) {
  const [scale, setScale] = useState(0.3);
  const [slideIndex, setSlideIndex] = useState(0);
  const [isSliding, setIsSliding] = useState(false);
  const hostRef = React.useRef(null);
  const slidingRef = React.useRef(false);
  const previewCount = Math.min(slides.length, MAX_PREVIEW_SLIDES);
  const nextSlideIndex = (slideIndex + 1) % previewCount;

  useEffect(() => {
    if (!isActive || previewCount < 2 || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      return undefined;
    }

    const interval = window.setInterval(() => {
      if (slidingRef.current) return;
      slidingRef.current = true;
      setIsSliding(true);
    }, 1000);
    return () => window.clearInterval(interval);
  }, [isActive, previewCount]);

  const handleSlideTransitionEnd = (event) => {
    if (event.target !== event.currentTarget || event.propertyName !== 'transform') return;
    setSlideIndex((current) => (current + 1) % previewCount);
    setIsSliding(false);
    slidingRef.current = false;
  };

  useEffect(() => {
    if (!hostRef.current) return undefined;
    const updateScale = () => {
      const width = hostRef.current?.clientWidth || 0;
      if (width > 0) setScale(width / 960);
    };
    updateScale();
    const observer = new ResizeObserver(updateScale);
    observer.observe(hostRef.current);
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={hostRef} className="pres-real-thumb" aria-hidden="true">
      {isActive && previewCount > 1 ? (
        <div
          className="pres-real-thumb-track"
          style={{
            transform: isSliding ? 'translateX(-50%)' : 'translateX(0)',
            transition: isSliding ? 'transform 420ms cubic-bezier(0.22, 0.68, 0.22, 1)' : 'none',
          }}
          onTransitionEnd={handleSlideTransitionEnd}
        >
          <div className="pres-real-thumb-slide">
            <div className="pres-real-thumb-canvas" style={{ transform: `scale(${scale})` }}>
              <ElementCanvas slide={slides[slideIndex]} theme={theme || 'soft-blue'} scale={1} readonly />
            </div>
          </div>
          <div className="pres-real-thumb-slide">
            <div className="pres-real-thumb-canvas" style={{ transform: `scale(${scale})` }}>
              <ElementCanvas slide={slides[nextSlideIndex]} theme={theme || 'soft-blue'} scale={1} readonly />
            </div>
          </div>
        </div>
      ) : (
        <div className="pres-real-thumb-canvas" style={{ transform: `scale(${scale})` }}>
          <ElementCanvas slide={slides[slideIndex]} theme={theme || 'soft-blue'} scale={1} readonly />
        </div>
      )}
    </div>
  );
}

// Opening an existing .pptx is switched off until it can reproduce the file exactly (see
// utils/pptxImport.js); the import path below is kept so it can be switched back on.
const OPEN_PPTX_ENABLED = false;

export default function DashboardPage() {
  const { user } = useAuthStore();
  const { projects, setProjects, updateProject, deleteProject, deleteMultipleProjects } = useProjectStore();
  const { addToast } = useUIStore();
  const navigate = useNavigate();
  const { tr, locale } = useI18n();
  const { theme } = useTheme();
  const ink = (color) => readableInk(color, theme);

  const [search, setSearch] = useState('');
  const [activeTab, setActiveTab] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [sort, setSort] = useState('updatedAt:desc');
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [loading, setLoading] = useState(true);
  const [deleting, setDeleting] = useState(null);
  const [renamingId, setRenamingId] = useState(null);
  const [duplicatingId, setDuplicatingId] = useState(null);
  const [cancelingId, setCancelingId] = useState(null);
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [progressById, setProgressById] = useState({});
  const [previewById, setPreviewById] = useState({});
  const [activePreviewId, setActivePreviewId] = useState(null);
  const [presentationPreview, setPresentationPreview] = useState(null);
  const [activityProject, setActivityProject] = useState(null);
  const previewRequestRef = useRef(0);
  const { openMenu, contextMenu } = useContextMenu({ ariaLabel: tr('Thao tác với bài trình chiếu') });
  const [page, setPage] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [totalElements, setTotalElements] = useState(0);
  const [importing, setImporting] = useState(false);

  const loadProjects = useCallback(async ({ silent = false } = {}) => {
    try {
      if (!silent) {
        setLoading(true);
        // Never paint an editor-era preview while the latest persisted pages
        // are being fetched after returning to the dashboard.
        setPreviewById({});
      }
      // Tab "Gần đây" luôn lấy 8 bài cập nhật mới nhất của toàn bộ danh sách.
      const recent = activeTab === 'recent';
      const data = await projectService.getAll(recent ? 0 : page, recent ? RECENT_LIMIT : PAGE_SIZE, search.trim(), {
        status: statusFilter,
        sort: recent ? 'updatedAt:desc' : sort,
      });
      console.log('Projects loaded:', data);
      if (data.items) {
        let items = data.items;

        // The project list can briefly contain a stale CREATE status after the
        // AI task has completed. Reconcile those rows before the first render
        // so a refresh does not flash a misleading 0% progress state.
        if (!silent) {
          const pending = items.filter((project) => {
            const status = typeof project.status === 'string' ? project.status.toUpperCase() : project.status;
            return status === 0 || status === 'CREATE' || status === 'PROCESSING';
          });
          const results = await Promise.allSettled(pending.map(async (project) => ({
            id: project.id,
            progress: await projectService.getProgress(project.id),
          })));
          const progressMap = {};
          results.forEach((result) => {
            if (result.status === 'fulfilled') {
              progressMap[result.value.id] = result.value.progress;
            }
          });
          setProgressById(progressMap);
          items = items.map((project) => {
            const task = progressMap[project.id];
            const aiStatus = String(task?.aiStatus || '').toLowerCase();
            const completed = Number(task?.progress) >= 100
              || task?.projectStatus === 1
              || aiStatus === 'completed';
            const failed = task?.projectStatus === 2
              || aiStatus === 'failed'
              || aiStatus === 'error';
            if (completed) return { ...project, status: 1 };
            if (failed) return { ...project, status: 2 };
            return project;
          });
        }
        setProjects(items);
        setTotalPages(Number(data.totalPages) || 0);
        setTotalElements(Number(data.totalElements) || items.length);
      }
    } catch (err) {
      console.error('Load projects error:', err);
      if (silent) return;
      addToast(err.message || 'Không thể tải projects', 'error');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [activeTab, addToast, page, search, setProjects, sort, statusFilter]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadProjects(), search ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [loadProjects, search]);

  const hasProcessingProjects = projects.some((project) => {
    const status = typeof project.status === 'string' ? project.status.toUpperCase() : project.status;
    return status === 0 || status === 'CREATE' || status === 'PROCESSING';
  });

  useEffect(() => {
    if (!hasProcessingProjects) return undefined;

    const refreshProcessing = async () => {
      const processing = projects.filter((project) => {
        const status = typeof project.status === 'string' ? project.status.toUpperCase() : project.status;
        return status === 0 || status === 'CREATE' || status === 'PROCESSING';
      });
      const results = await Promise.allSettled(processing.map(async (project) => ({
        id: project.id,
        progress: await projectService.getProgress(project.id),
      })));
      results.forEach((result) => {
        if (result.status !== 'fulfilled') return;
        const task = result.value.progress;
        const aiStatus = String(task?.aiStatus || '').toLowerCase();
        if (Number(task?.progress) >= 100 || task?.projectStatus === 1 || aiStatus === 'completed') {
          updateProject(result.value.id, { status: 1 });
        }
      });
      setProgressById((current) => {
        const next = { ...current };
        results.forEach((result) => {
          if (result.status === 'fulfilled') {
            const incoming = result.value.progress;
            const completed = Number(incoming?.progress) >= 100
              || incoming?.projectStatus === 1
              || String(incoming?.aiStatus || '').toLowerCase() === 'completed';
            if (current[result.value.id]?.aiStatus !== 'cancelled' || completed) {
              next[result.value.id] = incoming;
            }
          }
        });
        return next;
      });
    };
    void refreshProcessing();
    const intervalId = window.setInterval(refreshProcessing, 3000);

    return () => window.clearInterval(intervalId);
  }, [hasProcessingProjects, projects, updateProject]);

  useEffect(() => {
    let cancelled = false;
    const completed = projects.filter((project) => {
      const status = typeof project.status === 'string' ? project.status.toUpperCase() : project.status;
      return (status === 1 || status === 'DONE' || status === 'COMPLETED')
        && typeof previewById[project.id] === 'undefined';
    });
    if (!completed.length) return undefined;

    const loadPreviews = async () => {
      // The endpoint returns the complete deck; retain only the first few slides
      // for lightweight hover previews on the dashboard.
      for (let offset = 0; offset < completed.length && !cancelled; offset += 4) {
        const batch = completed.slice(offset, offset + 4);
        const results = await Promise.allSettled(batch.map(async (project) => {
          const pages = await projectService.getSlidePages(project.id);
          const slides = formatSlideDeck(pages || [], project.presentationMode).slice(0, MAX_PREVIEW_SLIDES);
          return { id: project.id, slides };
        }));
        if (cancelled) return;
        setPreviewById((current) => {
          const next = { ...current };
          results.forEach((result, index) => {
            const id = batch[index].id;
            next[id] = result.status === 'fulfilled' && result.value.slides.length ? result.value.slides : false;
          });
          return next;
        });
      }
    };
    loadPreviews();
    return () => { cancelled = true; };
  }, [projects, previewById]);

  // Lọc trạng thái và sắp xếp đã do server làm trên toàn bộ danh sách, giữ nguyên thứ tự nhận về.
  const filtered = projects;

  const visibleIds = useMemo(() => filtered.map((project) => project.id), [filtered]);
  const allVisibleSelected = visibleIds.length > 0 && visibleIds.every((id) => selectedIds.has(id));

  const toggleSelected = (id, event) => {
    event?.stopPropagation();
    setSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAllVisible = () => {
    setSelectedIds((current) => {
      const next = new Set(current);
      visibleIds.forEach((id) => {
        if (allVisibleSelected) next.delete(id);
        else next.add(id);
      });
      return next;
    });
  };

  const planInfo = PLAN_INFO[user?.plan || 'free'];
  const upgradeInfo = user?.plan === 'ultra'
      ? { title: tr('Đã mở khóa Ultra'), description: tr('Toàn bộ tính năng cao cấp'), clickable: false }
    : user?.plan === 'pro'
      ? { title: tr('Nâng cấp Ultra'), description: tr('Giới hạn cao nhất + ảnh chất lượng cao'), clickable: true }
      : { title: tr('Nâng cấp Pro'), description: tr('10 bài trình chiếu/ngày'), clickable: true };

  // A deck opened from a PPTX keeps a private, hidden template behind it (its pictures live
  // there). It is not in the user's template picker, so once its deck is gone nothing else
  // can reach it — remove it too, best effort. A template that IS in the picker is a real
  // custom template the user may still want, and is left alone.
  const discardImportedTemplates = async (templateIds) => {
    const customIds = [...new Set(templateIds.filter(isCustomTemplateId))];
    if (!customIds.length) return;
    try {
      const visible = await templateService.getAll();
      const visibleIds = new Set(visible.map((template) => template.id));
      await Promise.allSettled(customIds
        .filter((templateId) => !visibleIds.has(templateId))
        .map((templateId) => templateService.deleteCustom(templateId)));
    } catch {
      // Leftover storage only; never worth failing the delete the user asked for.
    }
  };

  const handleDelete = async (id, e) => {
    e.stopPropagation();
    const project = projects.find((item) => item.id === id);
    const isGenerating = projectStatusGroup(project, progressById[id]) === 'processing';
    const confirmation = isGenerating
      ? tr('Bài trình chiếu đang được tạo. Bạn có muốn hủy tác vụ và xóa bài này?')
      : tr('Bạn có chắc muốn xóa bài trình chiếu này?');
    if (!(await confirmDialog({ title: tr('Xóa bài trình chiếu'), message: confirmation, confirmLabel: isGenerating ? tr('Hủy và xóa') : tr('Xóa'), danger: true }))) return;
    try {
      setDeleting(id);
      await projectService.deleteMultiple([id]);
      deleteProject(id);
      setSelectedIds((current) => {
        const next = new Set(current);
        next.delete(id);
        return next;
      });
      void discardImportedTemplates([project?.templateId]);
      if (projects.length === 1 && page > 0) {
        setPage((current) => current - 1);
      } else {
        void loadProjects({ silent: true });
      }
      addToast(tr('Đã xóa thành công'), 'success');
    } catch (err) {
      addToast(err.message || tr('Xóa thất bại'), 'error');
    } finally {
      setDeleting(null);
    }
  };

  const handleBulkDelete = async () => {
    const ids = [...selectedIds];
    if (!ids.length || bulkDeleting) return;
    const selectedProjects = projects.filter((project) => selectedIds.has(project.id));
    const processingCount = selectedProjects.filter((project) => (
      projectStatusGroup(project, progressById[project.id]) === 'processing'
    )).length;
    const message = processingCount > 0
      ? tr('Bạn có chắc muốn xóa {{count}} bài trình chiếu? Có {{processing}} bài đang được tạo và tác vụ cũng sẽ bị hủy.', { count: ids.length, processing: processingCount })
      : tr('Bạn có chắc muốn xóa {{count}} bài trình chiếu?', { count: ids.length });
    const confirmed = await confirmDialog({
      title: tr('Xóa các bài đã chọn'),
      message,
      confirmLabel: tr('Xóa {{count}} bài', { count: ids.length }),
      danger: true,
    });
    if (!confirmed) return;

    setBulkDeleting(true);
    try {
      await projectService.deleteMultiple(ids);
      deleteMultipleProjects(ids);
      setSelectedIds(new Set());
      void discardImportedTemplates(selectedProjects.map((project) => project.templateId));
      if (selectedProjects.length === projects.length && page > 0) {
        setPage((current) => current - 1);
      } else {
        await loadProjects({ silent: true });
      }
      addToast(tr('Đã xóa {{count}} bài trình chiếu', { count: ids.length }), 'success');
    } catch (err) {
      addToast(err.message || tr('Không thể xóa các bài đã chọn'), 'error');
    } finally {
      setBulkDeleting(false);
    }
  };

  const handleRename = async (project, displayName, event) => {
    event.stopPropagation();
    const value = await promptDialog({
      title: tr('Đổi tên bài trình chiếu'),
      message: tr('Tên mới sẽ được hiển thị trong thư viện bài trình chiếu.'),
      defaultValue: project.name || displayName,
      placeholder: tr('Nhập tên bài trình chiếu'),
      confirmLabel: tr('Lưu tên'),
    });
    if (value === null) return;

    const error = projectNameError(value);
    if (error === 'required') {
      addToast(tr('Tên bài trình chiếu không được để trống'), 'error');
      return;
    }
    if (error === 'tooLong') {
      addToast(tr('Tên bài trình chiếu tối đa {{count}} ký tự', { count: MAX_PROJECT_NAME_LENGTH }), 'error');
      return;
    }

    const name = normalizeProjectName(value);
    if (name === project.name) return;
    setRenamingId(project.id);
    try {
      const updated = await projectService.update(project.id, { name });
      updateProject(project.id, { ...updated, name: updated?.name || name });
      addToast(tr('Đã đổi tên bài trình chiếu'), 'success');
    } catch (errorResponse) {
      addToast(errorResponse.message || tr('Không thể đổi tên bài trình chiếu'), 'error');
    } finally {
      setRenamingId(null);
    }
  };

  const handleDuplicate = async (project, displayName, event) => {
    event.stopPropagation();
    const name = duplicateProjectName(displayName, tr('Bản sao'));
    const confirmed = await confirmDialog({
      title: tr('Nhân bản bài trình chiếu'),
      message: tr('Tạo một bản sao đầy đủ của "{{name}}"?', { name: displayName }),
      confirmLabel: tr('Tạo bản sao'),
    });
    if (!confirmed) return;

    setDuplicatingId(project.id);
    try {
      const copy = await duplicateProjectDeck({ project, name, service: projectService });
      await loadProjects({ silent: true });
      addToast(tr('Đã tạo bản sao "{{name}}"', { name: copy.name }), 'success');
    } catch (errorResponse) {
      const message = errorResponse?.code === EMPTY_PROJECT_COPY
        ? tr('Bài trình chiếu này chưa có slide để nhân bản')
        : errorResponse?.message || tr('Không thể nhân bản bài trình chiếu');
      addToast(message, 'error');
    } finally {
      setDuplicatingId(null);
    }
  };

  const closePresentationPreview = useCallback(() => {
    previewRequestRef.current += 1;
    setPresentationPreview(null);
  }, []);

  const handlePreview = async (project, displayName, event) => {
    event.stopPropagation();
    const requestId = previewRequestRef.current + 1;
    previewRequestRef.current = requestId;
    const cachedSlides = Array.isArray(previewById[project.id]) ? previewById[project.id] : [];
    setPresentationPreview({
      project,
      name: displayName,
      slides: cachedSlides,
      loading: true,
      error: null,
    });

    try {
      const pages = await projectService.getSlidePages(project.id);
      if (previewRequestRef.current !== requestId) return;
      const slides = formatSlideDeck(
        pages || [],
        project.presentationMode || '',
        project.templateId || 'soft-blue'
      );
      setPresentationPreview({
        project,
        name: displayName,
        slides,
        loading: false,
        error: slides.length ? null : tr('Bài trình chiếu chưa có nội dung'),
      });
    } catch (errorResponse) {
      if (previewRequestRef.current !== requestId) return;
      setPresentationPreview((current) => current?.project?.id === project.id ? {
        ...current,
        loading: false,
        error: errorResponse?.message || tr('Không thể tải bản xem trước'),
      } : current);
    }
  };

  const handleCancelGeneration = async (project, displayName, event) => {
    event.stopPropagation();
    const confirmed = await confirmDialog({
      title: tr('Hủy tạo bài trình chiếu'),
      message: tr('Bạn có chắc muốn dừng quá trình tạo "{{name}}"? Nội dung chưa hoàn tất sẽ không được sử dụng.', { name: displayName }),
      confirmLabel: tr('Dừng tạo slide'),
      danger: true,
    });
    if (!confirmed) return;

    setCancelingId(project.id);
    try {
      await projectService.cancel(project.id);
      let progress = null;
      try {
        progress = await projectService.getProgress(project.id);
      } catch {
        progress = null;
      }

      if (projectStatusGroup(project, progress) === 'completed') {
        updateProject(project.id, { status: 1 });
        setProgressById((current) => ({ ...current, [project.id]: progress }));
        addToast(tr('Bài trình chiếu đã hoàn tất trước khi yêu cầu hủy được xử lý'), 'info');
        return;
      }

      const cancelledProgress = {
        ...(progressById[project.id] || {}),
        ...(progress || {}),
        projectStatus: 2,
        aiStatus: 'cancelled',
        errorMessage: tr('Tác vụ đã bị hủy.'),
      };
      updateProject(project.id, { status: 2 });
      setProgressById((current) => ({ ...current, [project.id]: cancelledProgress }));
      addToast(tr('Đã hủy tiến trình tạo slide'), 'success');
    } catch (errorResponse) {
      addToast(errorResponse?.message || tr('Không thể hủy tiến trình tạo slide'), 'error');
    } finally {
      setCancelingId(null);
    }
  };

  // The card's right-click menu: the same actions as its buttons, gathered in one place.
  const openCardMenu = (event, pres, displayName, statusGroup) => {
    const isCompleted = statusGroup === 'completed';
    const isGenerating = statusGroup === 'processing';
    const busy = deleting === pres.id || duplicatingId === pres.id || cancelingId === pres.id;
    // The card handlers stop the click from reaching the card; a menu pick has no such click.
    const menuEvent = { stopPropagation: () => {}, preventDefault: () => {} };
    openMenu(event, [
      { id: 'open', label: tr('Mở trong editor'), icon: ExternalLink, onSelect: () => handleOpen(pres) },
      isCompleted && { id: 'preview', label: tr('Xem trước'), icon: Eye, onSelect: () => void handlePreview(pres, displayName, menuEvent) },
      { id: 'activity', label: tr('Lịch sử tiến trình AI'), icon: FileClock, onSelect: () => setActivityProject({ id: pres.id, name: displayName }) },
      { type: 'separator' },
      isCompleted && { id: 'duplicate', label: tr('Nhân bản'), icon: Copy, disabled: busy, onSelect: () => void handleDuplicate(pres, displayName, menuEvent) },
      { id: 'rename', label: tr('Đổi tên'), icon: Pencil, disabled: renamingId === pres.id, onSelect: () => void handleRename(pres, displayName, menuEvent) },
      { id: 'select', label: selectedIds.has(pres.id) ? tr('Bỏ chọn') : tr('Chọn'), icon: Check, onSelect: () => toggleSelected(pres.id, menuEvent) },
      isGenerating && { id: 'cancel', label: tr('Hủy tạo'), icon: Square, disabled: Boolean(cancelingId), onSelect: () => void handleCancelGeneration(pres, displayName, menuEvent) },
      { type: 'separator' },
      { id: 'delete', label: tr('Xóa'), icon: Trash2, danger: true, disabled: busy, onSelect: () => void handleDelete(pres.id, menuEvent) },
    ]);
  };

  const handleOpen = (pres) => {
    navigate(`/editor/${pres.id}`);
  };

  // Opens a real .pptx for editing: parse it (each slide kept 1-to-1, real text and
  // pictures), create a blank project with no AI step, then seed its slides straight
  // from the parse — see utils/pptxImport.js for what does and doesn't come through.
  const handleImportPptx = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    setImporting(true);
    try {
      const imported = await templateService.importSlides(file);
      const slides = slidesFromImportedManifest(imported.manifest);
      if (!slides.length) throw new Error('Không đọc được slide nào trong file này');
      const projectName = file.name.replace(/\.(pptx|potx)$/i, '');
      const project = await projectService.createImported(projectName, imported.templateId);
      await projectService.syncSlidePages(project.id, slides.map(toSlidePageUpdate));
      addToast(`Đã mở "${projectName}" — ${slides.length} slide`, 'success');
      navigate(`/editor/${project.id}`);
    } catch (err) {
      addToast(err.message || 'Không thể mở file này', 'error');
    } finally {
      setImporting(false);
    }
  };

  const formatDate = (d) => {
    if (!d) return '';
    const date = new Date(d);
    return date.toLocaleDateString(locale, { day: '2-digit', month: '2-digit', year: 'numeric' });
  };

  return (
    <div className="dashboard page-enter">
      <div className="container">

        {/* ── Header ── */}
        <div className="dash-header">
          <div>
            <h1 className="dash-title">
              {tr('Xin chào,')} <span className="gradient-text">{user?.name}</span>
            </h1>
          </div>
          <div style={{ display: 'flex', gap: 10 }}>
            {OPEN_PPTX_ENABLED && (
            <label className={`btn btn-ghost btn-lg ${importing ? 'disabled' : ''}`} style={{ cursor: importing ? 'not-allowed' : 'pointer' }}>
              {importing ? <Loader2 size={18} className="spin" /> : <UploadCloud size={18} />}
              {importing ? tr('Đang mở...') : tr('Mở file PPTX có sẵn')}
              <input type="file" accept=".pptx,.potx,application/vnd.openxmlformats-officedocument.presentationml.presentation" onChange={handleImportPptx} disabled={importing} hidden />
            </label>
            )}
            <button className="btn btn-primary btn-lg" onClick={() => navigate('/generate')}>
              <Plus size={18} /> {tr('Tạo slide mới')}
            </button>
          </div>
        </div>

        {/* ── Stats cards ── */}
        <div className="dash-stats">
          <div className="dash-stat-card">
            <div className="dsc-icon" style={{ background: 'rgba(108,99,255,0.15)', color: '#a89fff' }}>
              <BarChart3 size={20} />
            </div>
            <div>
              <div className="dsc-value">{loading ? '-' : totalElements}</div>
              <div className="dsc-label">{tr('Tổng bài thuyết trình')}</div>
            </div>
          </div>
          <div className="dash-stat-card">
            <div className="dsc-icon" style={{ background: 'rgba(39,174,96,0.15)', color: '#27ae60' }}>
              <FileText size={20} />
            </div>
            <div>
              <div className="dsc-value">{loading ? '-' : projects.filter((project) => [0, 'CREATE', 'PROCESSING'].includes(typeof project.status === 'string' ? project.status.toUpperCase() : project.status)).length}</div>
              <div className="dsc-label">{tr('Bài đang tạo')}</div>
            </div>
          </div>
          <div className="dash-stat-card">
            <div className="dsc-icon" style={{ background: planInfo.color + '22', color: planInfo.color }}>
              <Sparkles size={20} />
            </div>
            <div>
              <div className="dsc-value" style={{ color: ink(planInfo.color) }}>{planInfo.label}</div>
              <div className="dsc-label">{tr('Gói hiện tại')} – {tr(planInfo.price)}</div>
            </div>
          </div>
          <div
            className={`dash-stat-card upgrade-card ${upgradeInfo.clickable ? '' : 'is-current-plan'}`}
            onClick={upgradeInfo.clickable ? () => navigate('/pricing') : undefined}
            style={{ cursor: upgradeInfo.clickable ? 'pointer' : 'default' }}
          >
            <div className="upgrade-glow" />
            <div className="dsc-icon" style={{ background: 'rgba(251,191,36,0.15)', color: '#fbbf24' }}>
              <Sparkles size={20} />
            </div>
            <div>
              <div className="dsc-value" style={{ color: ink('#fbbf24') }}>{upgradeInfo.title}</div>
              <div className="dsc-label">{upgradeInfo.description}</div>
            </div>
          </div>
        </div>

        {/* ── Toolbar ── */}
        <div className="dash-toolbar">
          <div className="dash-search">
            <Search size={15} className="search-icon" />
            <input
              className="input search-input"
              placeholder={tr('Tìm bài thuyết trình...')}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(0);
                setSelectedIds(new Set());
              }}
            />
            {search && (
              <button type="button" className="dash-search-clear" onClick={() => { setSearch(''); setPage(0); setSelectedIds(new Set()); }} title={tr('Xóa tìm kiếm')} aria-label={tr('Xóa tìm kiếm')}>
                <X size={14} />
              </button>
            )}
          </div>
          <div className="dash-toolbar-controls">
            <div className="dash-tabs">
              {['all', 'recent'].map((t) => (
                <button key={t} className={`chip ${activeTab === t ? 'active' : ''}`} onClick={() => { setActiveTab(t); setSelectedIds(new Set()); }}>
                  {t === 'all' ? tr('Tất cả') : tr('Gần đây')}
                </button>
              ))}
            </div>
            <SelectMenu
              className="dash-select-control"
              align="end"
              icon={ListFilter}
              ariaLabel={tr('Lọc theo trạng thái')}
              value={statusFilter}
              options={PROJECT_STATUS_FILTERS.map((option) => ({ value: option.value, label: tr(option.label) }))}
              onChange={(next) => { setStatusFilter(next); setPage(0); setSelectedIds(new Set()); }}
            />
            <SelectMenu
              className="dash-select-control"
              align="end"
              icon={ArrowUpDown}
              ariaLabel={tr('Sắp xếp bài trình chiếu')}
              value={sort}
              options={PROJECT_SORT_OPTIONS.map((option) => ({ value: option.value, label: tr(option.label) }))}
              onChange={(next) => { setSort(next); setPage(0); setSelectedIds(new Set()); }}
              disabled={activeTab === 'recent'}
            />
          </div>
        </div>

        {!loading && filtered.length > 0 && (
          <div className={`dash-selection-bar${selectedIds.size ? ' active' : ''}`}>
            <label className="dash-select-all">
              <input type="checkbox" checked={allVisibleSelected} onChange={toggleAllVisible} />
              <span>{allVisibleSelected ? tr('Bỏ chọn bài trên trang') : tr('Chọn tất cả bài trên trang')}</span>
            </label>
            {selectedIds.size > 0 && (
              <div className="dash-selection-actions">
                <strong>{tr('Đã chọn {{count}} bài', { count: selectedIds.size })}</strong>
                <button type="button" className="dash-clear-selection" onClick={() => setSelectedIds(new Set())} title={tr('Bỏ chọn tất cả')} aria-label={tr('Bỏ chọn tất cả')}>
                  <X size={15} />
                </button>
                <button type="button" className="btn btn-danger btn-sm" onClick={() => void handleBulkDelete()} disabled={bulkDeleting}>
                  {bulkDeleting ? <Loader2 size={15} className="spin" /> : <Trash2 size={15} />}
                  {tr('Xóa mục đã chọn')}
                </button>
              </div>
            )}
          </div>
        )}

        {/* ── Content ── */}
        {loading ? (
          <div className="dash-empty">
            <div className="spinner-large"></div>
            <h3>{tr('Đang tải bài trình chiếu...')}</h3>
          </div>
        ) : filtered.length === 0 ? (
          <div className="dash-empty">
            <div className="empty-icon"><Palette size={44} strokeWidth={1.4} /></div>
            {search.trim() || statusFilter !== 'all' ? (
              <>
                <h3>{tr('Không có bài trình chiếu phù hợp')}</h3>
                <p className="dash-empty-copy">{tr('Thử đổi từ khóa hoặc bộ lọc trạng thái.')}</p>
                <button type="button" className="btn btn-ghost" onClick={() => { setSearch(''); setStatusFilter('all'); setPage(0); setSelectedIds(new Set()); }}>
                  <X size={16} /> {tr('Xóa bộ lọc')}
                </button>
              </>
            ) : (
              <>
                <h3>{tr('Chưa có bài thuyết trình nào')}</h3>
                <p className="dash-empty-copy">{tr('Bắt đầu tạo slide AI đầu tiên của bạn ngay nào!')}</p>
                <button className="btn btn-primary btn-lg" onClick={() => navigate('/generate')}>
                  <Sparkles size={18} /> {tr('Tạo slide đầu tiên')}
                </button>
              </>
            )}
          </div>
        ) : (
          <div className="pres-grid">
            {filtered.map((pres) => {
              const taskProgress = progressById[pres.id];
              const progressPercent = Math.max(0, Math.min(100, Number(taskProgress?.progress) || 0));
              const previewSlides = previewById[pres.id];
              const previewSlide = Array.isArray(previewSlides) ? previewSlides[0] : previewSlides;
              const displayName = projectDisplayName(pres, previewSlide);
              const statusGroup = projectStatusGroup(pres, taskProgress);
              const isCompleted = statusGroup === 'completed';
              const isPreviewLoading = isCompleted && typeof previewSlide === 'undefined';
              const isGenerating = statusGroup === 'processing';
              const selected = selectedIds.has(pres.id);
              return (
                <div
                  key={pres.id}
                  className={`pres-card${selected ? ' selected' : ''}`}
                  onClick={() => handleOpen(pres)}
                  onContextMenu={(event) => openCardMenu(event, pres, displayName, statusGroup)}
                  onMouseEnter={() => setActivePreviewId(pres.id)}
                  onMouseLeave={() => setActivePreviewId((current) => current === pres.id ? null : current)}
                >
                  <div className="pres-thumb" style={{
                    background: 'linear-gradient(135deg,#0d0d1a,#1c1c3a)'
                  }}>
                    <button
                      type="button"
                      className="pres-select-btn"
                      aria-pressed={selected}
                      aria-label={tr('Chọn bài trình chiếu {{name}}', { name: displayName })}
                      onClick={(event) => toggleSelected(pres.id, event)}
                    >
                      <Check size={16} />
                    </button>
                    {isPreviewLoading ? (
                      <div className="pres-thumb-loading" aria-label={tr('Đang tải ảnh xem trước')}>
                        <span />
                      </div>
                    ) : previewSlide ? (
                      <ProjectSlideThumbnail
                        key={`${pres.id}-${activePreviewId === pres.id ? 'active' : 'idle'}`}
                        slides={previewSlides}
                        theme={pres.templateId || 'soft-blue'}
                        isActive={activePreviewId === pres.id}
                      />
                    ) : (
                      <>
                        <div className="pres-thumb-deco" style={{ background: '#6c63ff25' }} />
                        <div className="pres-thumb-badge" style={{ color: '#6c63ff', background: '#6c63ff18', borderColor: '#6c63ff44' }}>
                          {isGenerating ? <><span className="pres-thumb-live" />{tr(GENERATION_STEPS[generationStep(progressPercent, Boolean(taskProgress?.result?.images))])}</> : '✦ AI Slide'}
                        </div>
                        <div className="pres-thumb-title" style={{ color: 'white' }}>
                          {displayName}
                        </div>
                        <div className="pres-thumb-bar" style={{ background: '#6c63ff' }} />
                      </>
                    )}
                    {isCompleted && (
                      <button type="button" className="pres-thumb-overlay" onClick={(event) => void handlePreview(pres, displayName, event)} title={tr('Xem trước bài trình chiếu')} aria-label={tr('Xem trước {{name}}', { name: displayName })}>
                        <Eye size={18} />
                      </button>
                    )}
                  </div>

                  <div className="pres-info">
                    <div className="pres-info-top">
                      <h4 className="pres-title-text">{displayName}</h4>
                      <div className="pres-card-actions">
                        <button
                          className="pres-activity-btn"
                          onClick={(event) => {
                            event.stopPropagation();
                            setActivityProject({ id: pres.id, name: displayName });
                          }}
                          title={tr('Xem lịch sử và tiến trình')}
                          aria-label={tr('Xem hoạt động của {{name}}', { name: displayName })}
                        >
                          <FileClock size={14} />
                        </button>
                        {isCompleted && (
                          <button className="pres-duplicate-btn" onClick={(event) => void handleDuplicate(pres, displayName, event)} title={tr('Nhân bản')} aria-label={tr('Nhân bản {{name}}', { name: displayName })} disabled={duplicatingId === pres.id}>
                            {duplicatingId === pres.id ? <Loader2 size={14} className="spin" /> : <Copy size={14} />}
                          </button>
                        )}
                        <button className="pres-rename-btn" onClick={(event) => void handleRename(pres, displayName, event)} title={tr('Đổi tên')} aria-label={tr('Đổi tên {{name}}', { name: displayName })} disabled={renamingId === pres.id}>
                          {renamingId === pres.id ? <Loader2 size={14} className="spin" /> : <Pencil size={14} />}
                        </button>
                        <button className="pres-delete-btn" onClick={(e) => handleDelete(pres.id, e)} title={tr('Xóa')} disabled={deleting === pres.id || duplicatingId === pres.id || cancelingId === pres.id}>
                          {deleting === pres.id ? <Loader2 size={14} className="spin" /> : <Trash2 size={14} />}
                        </button>
                      </div>
                    </div>
                    <div className="pres-meta" style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                      {(() => {
                        const badge = getStatusBadge(statusGroup, tr);
                        return (
                          <span className="pres-template-tag" style={{ color: ink(badge.color), background: badge.bg }}>
                            {badge.label}
                          </span>
                        );
                      })()}
                    </div>
                    {isGenerating && (
                      <div className="pres-progress">
                        <div className="pres-progress-row">
                          <div className="pres-progress-track"><span style={{ width: `${progressPercent}%` }} /></div>
                          <span>{progressPercent}%</span>
                        </div>
                        <div className="pres-progress-footer">
                          <span className="pres-progress-stage">
                            {cancelingId === pres.id ? tr('Đang hủy...') : tr(generationMessage(progressPercent, taskProgress?.aiStatus, Boolean(taskProgress?.result?.images)))}
                          </span>
                          <button type="button" className="pres-cancel-generation" onClick={(event) => void handleCancelGeneration(pres, displayName, event)} disabled={Boolean(cancelingId)} title={tr('Hủy tạo bài trình chiếu')}>
                            {cancelingId === pres.id ? <Loader2 size={11} className="spin" /> : <Square size={10} fill="currentColor" />}
                            {tr('Hủy tạo')}
                          </button>
                        </div>
                      </div>
                    )}
                    <div className="pres-date">
                      <Clock size={12} /> {formatDate(pres.createdAt)}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {!loading && activeTab === 'all' && totalPages > 1 && (
          <nav className="dash-pagination" aria-label={tr('Phân trang bài trình chiếu')}>
            <button
              type="button"
              className="dash-page-btn dash-page-arrow"
              onClick={() => { setSelectedIds(new Set()); setPage((current) => Math.max(0, current - 1)); }}
              disabled={page === 0}
              title={tr('Trang trước')}
            >
              <ChevronLeft size={17} />
            </button>
            {Array.from({ length: totalPages }, (_, index) => index)
              .filter((index) => index === 0 || index === totalPages - 1 || Math.abs(index - page) <= 1)
              .map((index, position, visible) => (
                <React.Fragment key={index}>
                  {position > 0 && index - visible[position - 1] > 1 && <span className="dash-page-gap">...</span>}
                  <button
                    type="button"
                    className={`dash-page-btn ${index === page ? 'active' : ''}`}
                    onClick={() => { setSelectedIds(new Set()); setPage(index); }}
                    aria-current={index === page ? 'page' : undefined}
                  >
                    {index + 1}
                  </button>
                </React.Fragment>
              ))}
            <button
              type="button"
              className="dash-page-btn dash-page-arrow"
              onClick={() => { setSelectedIds(new Set()); setPage((current) => Math.min(totalPages - 1, current + 1)); }}
              disabled={page >= totalPages - 1}
              title={tr('Trang sau')}
            >
              <ChevronRight size={17} />
            </button>
            <span className="dash-page-total">{totalElements} {tr('bài trình chiếu')}</span>
          </nav>
        )}
      </div>
      <PresentationPreviewDialog
        key={presentationPreview?.project?.id || 'closed'}
        preview={presentationPreview}
        onClose={closePresentationPreview}
        onOpenEditor={() => {
          const project = presentationPreview?.project;
          closePresentationPreview();
          if (project) handleOpen(project);
        }}
      />
      {contextMenu}
      {activityProject && (
        <ProjectActivityDialog
          projectId={activityProject.id}
          projectName={activityProject.name}
          onClose={() => setActivityProject(null)}
        />
      )}
    </div>
  );
}
