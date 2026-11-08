import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { confirmDialog } from '../../services/dialogService';
import { useAuthStore, useProjectStore, useUIStore } from '../../store';
import { projectService } from '../../services/documentService';
import { isCustomTemplateId, templateService } from '../../services/templateService';
import ElementCanvas from '../../components/slides/ElementCanvas';
import { formatSlideDeck, toSlidePageUpdate } from '../../utils/slideMapping';
import { slidesFromImportedManifest } from '../../utils/pptxImport';
import { useI18n } from '../../i18n/I18nContext';
import { useTheme } from '../../theme/ThemeContext';
import { readableInk } from '../../theme/ink';
import {
  Plus, Trash2, Clock, Loader2,
  Sparkles, Search, FileText, Eye, ChevronLeft, ChevronRight, BarChart3, Palette, UploadCloud
} from 'lucide-react';
import './DashboardPage.css';
import { GENERATION_STEPS, generationMessage, generationStep } from '../../utils/generationStages';

const PLAN_INFO = {
  free: { label: 'Free', color: '#6c63ff', desc: '3 bài trình chiếu/ngày', price: 'Miễn phí' },
  pro: { label: 'Pro', color: '#f72585', desc: '20 bài trình chiếu/ngày', price: '199.000đ/tháng' },
  ultra: { label: 'Ultra', color: '#fbbf24', desc: 'Không giới hạn lượt tạo', price: '499.000đ/tháng' },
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
  };
  return mapping[key] || { label: tr('Đang xử lý...'), color: '#3b82f6', bg: 'rgba(59,130,246,0.15)' };
};
const PAGE_SIZE = 12;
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
  if (coverTitle && looksLikePromptName(project?.name)) return coverTitle;
  return project?.name || coverTitle || 'Bài trình chiếu';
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
  const { projects, setProjects, updateProject, deleteProject } = useProjectStore();
  const { addToast } = useUIStore();
  const navigate = useNavigate();
  const { tr, locale } = useI18n();
  const { theme } = useTheme();
  const ink = (color) => readableInk(color, theme);

  const [search, setSearch] = useState('');
  const [activeTab, setActiveTab] = useState('all');
  const [loading, setLoading] = useState(true);
  const [deleting, setDeleting] = useState(null);
  const [progressById, setProgressById] = useState({});
  const [previewById, setPreviewById] = useState({});
  const [activePreviewId, setActivePreviewId] = useState(null);
  const [page, setPage] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [totalElements, setTotalElements] = useState(0);
  const [importing, setImporting] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => loadProjects(), search ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [page, search]);

  const loadProjects = async ({ silent = false } = {}) => {
    try {
      if (!silent) {
        setLoading(true);
        // Never paint an editor-era preview while the latest persisted pages
        // are being fetched after returning to the dashboard.
        setPreviewById({});
      }
      const data = await projectService.getAll(page, PAGE_SIZE, search.trim());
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
  };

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
            next[result.value.id] = result.value.progress;
          }
        });
        return next;
      });
      loadProjects({ silent: true });
    };
    refreshProcessing();
    const intervalId = window.setInterval(refreshProcessing, 3000);

    return () => window.clearInterval(intervalId);
  }, [hasProcessingProjects, projects.length]);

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

  const filtered = projects
    .sort((a, b) => activeTab === 'recent'
      ? new Date(b.updatedAt || b.createdAt || 0) - new Date(a.updatedAt || a.createdAt || 0)
      : 0)
    .slice(0, activeTab === 'recent' ? 8 : undefined);

  const planInfo = PLAN_INFO[user?.plan || 'free'];
  const upgradeInfo = user?.plan === 'ultra'
      ? { title: tr('Đã mở khóa Ultra'), description: tr('Toàn bộ tính năng cao cấp'), clickable: false }
    : user?.plan === 'pro'
      ? { title: tr('Nâng cấp Ultra'), description: tr('Giới hạn cao nhất + ảnh chất lượng cao'), clickable: true }
      : { title: tr('Nâng cấp Pro'), description: tr('20 bài trình chiếu/ngày'), clickable: true };

  // A deck opened from a PPTX keeps a private, hidden template behind it (its pictures live
  // there). It is not in the user's template picker, so once its deck is gone nothing else
  // can reach it — remove it too, best effort. A template that IS in the picker is a real
  // custom template the user may still want, and is left alone.
  const discardImportedTemplate = async (templateId) => {
    if (!isCustomTemplateId(templateId)) return;
    try {
      const visible = await templateService.getAll();
      if (visible.some((template) => template.id === templateId)) return;
      await templateService.deleteCustom(templateId);
    } catch {
      // Leftover storage only; never worth failing the delete the user asked for.
    }
  };

  const handleDelete = async (id, e) => {
    e.stopPropagation();
    const project = projects.find((item) => item.id === id);
    const isGenerating = [0, 'CREATE', 'PROCESSING'].includes(project?.status);
    const confirmation = isGenerating
      ? 'Bài trình chiếu đang được tạo. Bạn có muốn hủy tác vụ và xóa bài này?'
      : 'Bạn có chắc muốn xóa bài trình chiếu này?';
    if (!(await confirmDialog({ title: 'Xóa bài trình chiếu', message: confirmation, confirmLabel: isGenerating ? 'Hủy và xóa' : 'Xóa', danger: true }))) return;
    try {
      setDeleting(id);
      await projectService.deleteMultiple([id]);
      deleteProject(id);
      discardImportedTemplate(project?.templateId);
      if (projects.length === 1 && page > 0) {
        setPage((current) => current - 1);
      } else {
        loadProjects();
      }
      addToast('Đã xóa thành công', 'success');
    } catch (err) {
      addToast(err.message || 'Xóa thất bại', 'error');
    } finally {
      setDeleting(null);
    }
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
            <p className="dash-subtitle">
              {tr('Quản lý tất cả bài thuyết trình của bạn tại đây')}
            </p>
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
              <div className="dsc-value">{loading ? '-' : projects.length}</div>
              <div className="dsc-label">{tr('Bài trên trang này')}</div>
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
              }}
            />
          </div>
          <div className="dash-tabs">
            {['all', 'recent'].map((t) => (
              <button key={t} className={`chip ${activeTab === t ? 'active' : ''}`} onClick={() => setActiveTab(t)}>
                {t === 'all' ? tr('Tất cả') : tr('Gần đây')}
              </button>
            ))}
          </div>
        </div>

        {/* ── Content ── */}
        {loading ? (
          <div className="dash-empty">
            <div className="spinner-large"></div>
            <h3>{tr('Đang tải projects...')}</h3>
          </div>
        ) : filtered.length === 0 ? (
          <div className="dash-empty">
            <div className="empty-icon"><Palette size={44} strokeWidth={1.4} /></div>
            <h3>{tr('Chưa có bài thuyết trình nào')}</h3>
            <p style={{ color: 'rgba(255,255,255,0.4)', fontSize: '0.9rem', marginTop: 8, marginBottom: 24 }}>
              {tr('Bắt đầu tạo slide AI đầu tiên của bạn ngay nào!')}
            </p>
            <button className="btn btn-primary btn-lg" onClick={() => navigate('/generate')}>
              <Sparkles size={18} /> {tr('Tạo slide đầu tiên')}
            </button>
          </div>
        ) : (
          <div className="pres-grid">
            {filtered.map((pres) => {
              const taskProgress = progressById[pres.id];
              const progressPercent = Math.max(0, Math.min(100, Number(taskProgress?.progress) || 0));
              const previewSlides = previewById[pres.id];
              const previewSlide = Array.isArray(previewSlides) ? previewSlides[0] : previewSlides;
              const displayName = projectDisplayName(pres, previewSlide);
              const statusKey = typeof pres.status === 'string' ? pres.status.toUpperCase() : pres.status;
              const isCompleted = statusKey === 1 || statusKey === 'DONE' || statusKey === 'COMPLETED';
              const isPreviewLoading = isCompleted && typeof previewSlide === 'undefined';
              const isGenerating = progressPercent < 100
                && (statusKey === 0 || statusKey === 'CREATE' || statusKey === 'PROCESSING');
              return (
                <div
                  key={pres.id}
                  className="pres-card"
                  onClick={() => handleOpen(pres)}
                  onMouseEnter={() => setActivePreviewId(pres.id)}
                  onMouseLeave={() => setActivePreviewId((current) => current === pres.id ? null : current)}
                >
                  <div className="pres-thumb" style={{
                    background: 'linear-gradient(135deg,#0d0d1a,#1c1c3a)'
                  }}>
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
                    <div className="pres-thumb-overlay" title={tr('Xem slide')} aria-label={tr('Xem slide')}>
                      <Eye size={18} />
                    </div>
                  </div>

                  <div className="pres-info">
                    <div className="pres-info-top">
                      <h4 className="pres-title-text">{displayName}</h4>
                      <button className="pres-delete-btn" onClick={(e) => handleDelete(pres.id, e)} title={tr('Xóa')} disabled={deleting === pres.id}>
                        <Trash2 size={14} />
                      </button>
                    </div>
                    <div className="pres-meta" style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                      {(() => {
                        const effectiveStatus = progressPercent >= 100
                          || taskProgress?.projectStatus === 1
                          || String(taskProgress?.aiStatus || '').toLowerCase() === 'completed'
                          ? 1
                          : pres.status;
                        const badge = getStatusBadge(effectiveStatus, tr);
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
                        <span className="pres-progress-stage">
                          {tr(generationMessage(progressPercent, taskProgress?.aiStatus, Boolean(taskProgress?.result?.images)))}
                        </span>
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
              onClick={() => setPage((current) => Math.max(0, current - 1))}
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
                    onClick={() => setPage(index)}
                    aria-current={index === page ? 'page' : undefined}
                  >
                    {index + 1}
                  </button>
                </React.Fragment>
              ))}
            <button
              type="button"
              className="dash-page-btn dash-page-arrow"
              onClick={() => setPage((current) => Math.min(totalPages - 1, current + 1))}
              disabled={page >= totalPages - 1}
              title={tr('Trang sau')}
            >
              <ChevronRight size={17} />
            </button>
            <span className="dash-page-total">{totalElements} {tr('bài trình chiếu')}</span>
          </nav>
        )}
      </div>
    </div>
  );
}
