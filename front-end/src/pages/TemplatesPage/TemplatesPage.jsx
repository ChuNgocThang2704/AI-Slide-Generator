import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle, ArrowRight, ArrowUpDown, CheckCircle2, Clock3, Eye, Layers3,
  Loader2, Palette, PanelsTopLeft, Plus, RefreshCw, Search, Trash2, UploadCloud, X,
} from 'lucide-react';
import { confirmDialog } from '../../services/dialogService';
import { templateService } from '../../services/templateService';
import { BUILT_IN_TEMPLATES } from '../../utils/templateCatalog';
import {
  sortTemplates, TEMPLATE_SORT_OPTIONS, validateTemplateFile,
} from '../../utils/templateLibrary';
import { useUIStore } from '../../store';
import { useI18n } from '../../i18n/I18nContext';
import TemplatePreview from '../../components/slides/TemplatePreview';
import './TemplatesPage.css';
import PlanLocked from '../../components/common/PlanLocked';
import { PLAN_FEATURE, usePlanFeature } from '../../utils/planFeatures';
import SelectMenu from '../../components/common/SelectMenu';
import { useContextMenu } from '../../components/common/useContextMenu';

const TEMPLATE_ACCEPT = '.pptx,.potx,application/vnd.openxmlformats-officedocument.presentationml.presentation,application/vnd.openxmlformats-officedocument.presentationml.template';

export default function TemplatesPage() {
  const { addToast } = useUIStore();
  const navigate = useNavigate();
  const { tr, locale } = useI18n();
  const customTemplate = usePlanFeature(PLAN_FEATURE.CUSTOM_TEMPLATE);
  const detailDialogRef = useRef(null);
  const { openMenu, contextMenu } = useContextMenu({ ariaLabel: tr('Thao tác với template') });
  const [templates, setTemplates] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadQueue, setUploadQueue] = useState([]);
  const [dragActive, setDragActive] = useState(false);
  const [deletingId, setDeletingId] = useState(null);
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState('recommended');
  const [activeSource, setActiveSource] = useState('builtin');
  const [detailTemplate, setDetailTemplate] = useState(null);

  const loadTemplates = async () => {
    setLoading(true);
    setLoadError(false);
    try {
      const items = await templateService.getAll();
      setTemplates(items.filter((item) => item.sourceType === 'CUSTOM_PPTX'));
    } catch (error) {
      setLoadError(true);
      addToast(error.message || tr('Không thể tải danh sách template'), 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    templateService.getAll()
      .then((items) => {
        if (!active) return;
        setTemplates(items.filter((item) => item.sourceType === 'CUSTOM_PPTX'));
        setLoadError(false);
      })
      .catch((error) => {
        if (!active) return;
        setLoadError(true);
        addToast(error.message || tr('Không thể tải danh sách template'), 'error');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [addToast, tr]);

  useEffect(() => {
    if (!detailTemplate) return undefined;
    const previousOverflow = document.body.style.overflow;
    const closeOnEscape = (event) => {
      if (event.key === 'Escape') setDetailTemplate(null);
    };
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', closeOnEscape);
    const focusFrame = window.requestAnimationFrame(() => detailDialogRef.current?.focus());
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', closeOnEscape);
      window.cancelAnimationFrame(focusFrame);
    };
  }, [detailTemplate]);

  const sourceTemplates = activeSource === 'builtin' ? BUILT_IN_TEMPLATES : templates;
  const filteredTemplates = useMemo(() => {
    const query = search.trim().toLocaleLowerCase(locale);
    const matches = query
      ? sourceTemplates.filter((item) => String(item.name || '').toLocaleLowerCase(locale).includes(query))
      : sourceTemplates;
    return sortTemplates(matches, sort, activeSource === 'builtin');
  }, [activeSource, locale, search, sort, sourceTemplates]);

  const availableSortOptions = activeSource === 'builtin'
    ? TEMPLATE_SORT_OPTIONS.filter((option) => !option.value.startsWith('createdAt'))
    : TEMPLATE_SORT_OPTIONS;

  const updateQueueItem = (id, patch) => {
    setUploadQueue((current) => current.map((item) => item.id === id ? { ...item, ...patch } : item));
  };

  const validateUpload = (file) => {
    const error = validateTemplateFile(file);
    if (error === 'type') addToast(tr('Chỉ hỗ trợ template định dạng PPTX hoặc POTX'), 'error');
    if (error === 'size') addToast(tr('Dung lượng template tối đa là 50 MB'), 'error');
    return !error;
  };

  const uploadQueueItem = async (item) => {
    updateQueueItem(item.id, { status: 'uploading', progress: 0, error: '' });
    try {
      const template = await templateService.uploadCustom(
        item.file,
        '',
        (progress) => updateQueueItem(item.id, { progress }),
      );
      updateQueueItem(item.id, { status: 'done', progress: 100, templateId: template.id });
      return template;
    } catch (error) {
      updateQueueItem(item.id, {
        status: 'error',
        error: error.message || tr('Không thể tải template lên'),
      });
      return null;
    }
  };

  const addUploadedTemplates = (uploaded) => {
    if (!uploaded.length) return;
    setTemplates((current) => {
      const uploadedIds = new Set(uploaded.map((item) => item.id));
      return [...uploaded, ...current.filter((item) => !uploadedIds.has(item.id))];
    });
  };

  const processFiles = async (files) => {
    if (uploading) return;
    const accepted = [...files].filter(validateUpload);
    if (!accepted.length) return;

    const batchId = Date.now();
    const entries = accepted.map((file, index) => ({
      id: `${batchId}-${index}-${file.name}`,
      file,
      status: 'queued',
      progress: 0,
      error: '',
    }));

    setActiveSource('mine');
    setSort('recommended');
    setUploading(true);
    setUploadQueue((current) => [...entries, ...current.filter((item) => item.status === 'uploading')]);
    const uploaded = [];
    for (const entry of entries) {
      const template = await uploadQueueItem(entry);
      if (template) uploaded.push(template);
    }
    addUploadedTemplates(uploaded);
    setUploading(false);
    if (uploaded.length) addToast(tr('Đã tải lên {{count}} template', { count: uploaded.length }), 'success');
  };

  const handleUpload = (event) => {
    // Copy the files first: clearing the input (so the same file can be picked again) also empties its FileList.
    const files = Array.from(event.target.files || []);
    event.target.value = '';
    if (files?.length) void processFiles(files);
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setDragActive(false);
    if (event.dataTransfer.files?.length) void processFiles(event.dataTransfer.files);
  };

  const retryUpload = async (item) => {
    if (uploading) return;
    setUploading(true);
    const template = await uploadQueueItem(item);
    setUploading(false);
    if (template) {
      addUploadedTemplates([template]);
      addToast(tr('Đã tải template lên thành công'), 'success');
    }
  };

  const handleDelete = async (template) => {
    const confirmed = await confirmDialog({
      title: tr('Xóa template'),
      message: tr('Bạn có chắc chắn muốn xóa template này khỏi thư viện?'),
      confirmLabel: tr('Xóa'),
      danger: true,
    });
    if (!confirmed) return;

    setDeletingId(template.id);
    try {
      await templateService.deleteCustom(template.id);
      setTemplates((current) => current.filter((item) => item.id !== template.id));
      if (detailTemplate?.template.id === template.id) setDetailTemplate(null);
      addToast(tr('Đã xóa template thành công'), 'success');
    } catch (error) {
      addToast(error.message || tr('Không thể xóa template'), 'error');
    } finally {
      setDeletingId(null);
    }
  };

  const applyTemplate = (template) => {
    setDetailTemplate(null);
    navigate('/generate', { state: { preSelectedTemplateId: template.id } });
  };

  // Right-click on a template card: use it, see its details, or delete one of the user's own.
  const openTemplateMenu = (event, template, isBuiltIn) => {
    openMenu(event, [
      { id: 'use', label: tr('Dùng template'), icon: ArrowRight, onSelect: () => applyTemplate(template) },
      { id: 'details', label: tr('Xem chi tiết'), icon: Eye, onSelect: () => setDetailTemplate({ template, isBuiltIn }) },
      !isBuiltIn && { type: 'separator' },
      !isBuiltIn && {
        id: 'delete', label: tr('Xóa template'), icon: Trash2, danger: true,
        disabled: deletingId === template.id, onSelect: () => void handleDelete(template),
      },
    ]);
  };

  const switchSource = (source) => {
    setActiveSource(source);
    setSearch('');
    setSort('recommended');
  };

  const formatDate = (value) => {
    if (!value) return '';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '';
    return new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', year: 'numeric' }).format(date);
  };

  const formatSize = (bytes) => {
    if (!bytes) return '0 KB';
    const megabytes = bytes / (1024 * 1024);
    return megabytes >= 1 ? `${megabytes.toFixed(2)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
  };

  const renderPreview = (template, isBuiltIn, className = '') => (
    <TemplatePreview
      className={className}
      theme={template.id}
      title={tr('Trí tuệ nhân tạo')}
      subtitle={tr('Tương lai của công nghệ và giáo dục')}
      fallback={isBuiltIn ? template.preview : (template.backgroundColor || '#ffffff')}
    />
  );

  return (
    <main className="templates-page page-enter">
      <div className="templates-page-inner">
        <header className="templates-header">
          <div className="templates-heading">
            <span className="templates-heading-icon"><PanelsTopLeft size={20} /></span>
            <div>
              <h1>{tr('Thư viện template')}</h1>
              <p>{tr('Chọn mẫu có sẵn hoặc quản lý template PowerPoint của bạn.')}</p>
            </div>
          </div>
          {customTemplate.allowed ? (
            <label className={`btn btn-primary templates-upload${uploading ? ' is-disabled' : ''}`}>
              {uploading ? <Loader2 size={17} className="spin" /> : <Plus size={17} />}
              {uploading ? tr('Đang tải lên...') : tr('Tải template lên')}
              <input type="file" accept={TEMPLATE_ACCEPT} multiple onChange={handleUpload} disabled={uploading} hidden />
            </label>
          ) : (
            <PlanLocked className="btn btn-primary templates-upload" reason={customTemplate.reason} below iconSize={17}>
              {tr('Tải template lên')}
            </PlanLocked>
          )}
        </header>

        <div className="templates-toolbar">
          <div className="templates-toolbar-left">
            <div className="templates-source-switch" role="group" aria-label={tr('Loại template')}>
              <button type="button" aria-pressed={activeSource === 'builtin'} className={activeSource === 'builtin' ? 'active' : ''} onClick={() => switchSource('builtin')}>
                {tr('Có sẵn')} <span>{BUILT_IN_TEMPLATES.length}</span>
              </button>
              <button type="button" aria-pressed={activeSource === 'mine'} className={activeSource === 'mine' ? 'active' : ''} onClick={() => switchSource('mine')}>
                {tr('Của tôi')} <span>{loading ? '—' : templates.length}</span>
              </button>
            </div>
            <div className="templates-count">
              <strong>{activeSource === 'builtin' ? filteredTemplates.length : (loading ? '—' : filteredTemplates.length)}</strong>
              <span>{tr('kết quả')}</span>
            </div>
          </div>
          <div className="templates-toolbar-right">
            <label className="templates-search">
              <Search size={16} aria-hidden="true" />
              <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder={tr('Tìm template theo tên')} aria-label={tr('Tìm template theo tên')} />
            </label>
            <div className="templates-sort">
              <ArrowUpDown size={15} aria-hidden="true" />
              <SelectMenu bare size="sm" align="end" ariaLabel={tr('Sắp xếp mẫu slide')} value={sort}
                options={availableSortOptions.map((option) => ({ value: option.value, label: tr(option.label) }))}
                onChange={setSort} />
            </div>
          </div>
        </div>

        {activeSource === 'mine' && customTemplate.allowed && (
          <div
            className={`templates-dropzone${dragActive ? ' active' : ''}${uploading ? ' disabled' : ''}`}
            onDragEnter={(event) => { event.preventDefault(); if (!uploading) setDragActive(true); }}
            onDragOver={(event) => event.preventDefault()}
            onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setDragActive(false); }}
            onDrop={handleDrop}
          >
            <UploadCloud size={18} />
            <span>{tr('Kéo thả PPTX hoặc POTX vào đây để tải lên')}</span>
            <label>{tr('Chọn tệp')}<input type="file" accept={TEMPLATE_ACCEPT} multiple onChange={handleUpload} disabled={uploading} hidden /></label>
          </div>
        )}

        {uploadQueue.length > 0 && activeSource === 'mine' && (
          <section className="templates-upload-queue" aria-label={tr('Hàng đợi tải lên')} aria-live="polite">
            <header>
              <strong>{tr('Hàng đợi tải lên')}</strong>
              {!uploading && <button type="button" onClick={() => setUploadQueue([])} aria-label={tr('Đóng hàng đợi')} title={tr('Đóng')}><X size={15} /></button>}
            </header>
            {uploadQueue.map((item) => (
              <div className={`templates-upload-item ${item.status}`} key={item.id}>
                <span className="templates-upload-status">
                  {item.status === 'uploading' && <Loader2 size={16} className="spin" />}
                  {item.status === 'queued' && <Clock3 size={16} />}
                  {item.status === 'done' && <CheckCircle2 size={16} />}
                  {item.status === 'error' && <AlertCircle size={16} />}
                </span>
                <div className="templates-upload-copy">
                  <div><strong title={item.file.name}>{item.file.name}</strong><span>{formatSize(item.file.size)}</span></div>
                  <div className="templates-upload-progress"><span style={{ width: `${item.progress}%` }} /></div>
                  {item.error && <small>{item.error}</small>}
                </div>
                {item.status === 'error' && <button type="button" onClick={() => void retryUpload(item)} disabled={uploading} title={tr('Thử lại')} aria-label={`${tr('Thử lại')}: ${item.file.name}`}><RefreshCw size={15} /></button>}
              </div>
            ))}
          </section>
        )}

        {activeSource === 'mine' && loading ? (
          <div className="page-loading" role="status" aria-label={tr('Đang tải template...')}><Loader2 size={28} className="spin" /></div>
        ) : activeSource === 'mine' && loadError ? (
          <div className="templates-empty">
            <PanelsTopLeft size={28} />
            <h2>{tr('Không thể tải template')}</h2>
            <button type="button" className="btn btn-secondary" onClick={loadTemplates}><RefreshCw size={15} /> {tr('Thử tải lại')}</button>
          </div>
        ) : filteredTemplates.length ? (
          <section className="templates-grid" aria-label={activeSource === 'builtin' ? tr('Template có sẵn') : tr('Template của tôi')}>
            {filteredTemplates.map((template) => {
              const isBuiltIn = activeSource === 'builtin';
              return (
                <article className="template-card" key={template.id} onContextMenu={(event) => openTemplateMenu(event, template, isBuiltIn)}>
                  <button type="button" className="template-card-preview-button" onClick={() => setDetailTemplate({ template, isBuiltIn })} aria-label={`${tr('Xem chi tiết')} ${template.name || ''}`}>
                    {renderPreview(template, isBuiltIn, 'template-card-preview')}
                    <span className="template-preview-action"><Eye size={16} /> {tr('Xem chi tiết')}</span>
                  </button>
                  <div className="template-card-content">
                    <div className="template-card-meta">
                      <div className="template-card-name" title={template.name}>{template.name || tr('Template chưa đặt tên')}</div>
                      <span className="template-card-type">{isBuiltIn ? 'PSLIDE' : 'PPTX'}</span>
                    </div>
                    <div className="template-card-date">
                      <Clock3 size={13} /> {isBuiltIn ? tr('Template có sẵn trong PSlide') : (formatDate(template.createdAt) || tr('Đã lưu trong thư viện'))}
                    </div>
                    <div className="template-card-actions">
                      <button type="button" className="btn btn-primary template-use-btn" onClick={() => applyTemplate(template)}>{tr('Dùng template')} <ArrowRight size={15} /></button>
                      <button type="button" className="template-icon-btn" onClick={() => setDetailTemplate({ template, isBuiltIn })} title={tr('Xem chi tiết')} aria-label={`${tr('Xem chi tiết')} ${template.name || ''}`}><Eye size={16} /></button>
                      {!isBuiltIn && (
                        <button type="button" className="template-delete-btn" onClick={() => void handleDelete(template)} disabled={deletingId === template.id} title={tr('Xóa template')} aria-label={`${tr('Xóa template')} ${template.name || ''}`}>
                          {deletingId === template.id ? <Loader2 size={16} className="spin" /> : <Trash2 size={16} />}
                        </button>
                      )}
                    </div>
                  </div>
                </article>
              );
            })}
          </section>
        ) : (
          <div className="templates-empty">
            <span className="templates-empty-icon"><UploadCloud size={24} /></span>
            <h2>{search ? tr('Không tìm thấy template phù hợp') : tr('Chưa có template nào')}</h2>
            <p>{search ? tr('Thử tìm bằng tên khác.') : tr('Tải file PPTX hoặc POTX lên để dùng lại cho các bài trình chiếu sau.')}</p>
            {!search && activeSource === 'mine' && (customTemplate.allowed ? (
              <label className={`btn btn-primary templates-empty-upload${uploading ? ' is-disabled' : ''}`}>
                {uploading ? <Loader2 size={16} className="spin" /> : <UploadCloud size={16} />}
                {tr('Tải template lên')}
                <input type="file" accept={TEMPLATE_ACCEPT} multiple onChange={handleUpload} disabled={uploading} hidden />
              </label>
            ) : (
              <PlanLocked className="btn btn-primary templates-empty-upload" reason={customTemplate.reason} iconSize={16}>
                {tr('Tải template lên')}
              </PlanLocked>
            ))}
          </div>
        )}
      </div>

      {detailTemplate && createPortal(
        <div className="template-detail-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setDetailTemplate(null); }}>
          <section ref={detailDialogRef} className="template-detail-dialog" role="dialog" aria-modal="true" aria-labelledby="template-detail-title" tabIndex={-1}>
            <header>
              <div className="template-detail-heading">
                <span className="template-detail-icon"><PanelsTopLeft size={20} /></span>
                <div>
                  <small>{detailTemplate.isBuiltIn ? tr('Template có sẵn') : tr('Template của tôi')}</small>
                  <h2 id="template-detail-title">{detailTemplate.template.name || tr('Template chưa đặt tên')}</h2>
                </div>
              </div>
              <button className="template-detail-close" type="button" onClick={() => setDetailTemplate(null)} aria-label={tr('Đóng')} title={tr('Đóng')}><X size={18} /></button>
            </header>
            <div className="template-detail-body">
              <div className="template-detail-preview-wrap">
                {renderPreview(detailTemplate.template, detailTemplate.isBuiltIn, 'template-detail-preview')}
                <span>{detailTemplate.isBuiltIn ? tr('Thiết kế PSlide') : tr('Template PowerPoint đã tải lên')}</span>
              </div>
              <div className="template-detail-info">
                <dl className="template-detail-meta">
                  <div><dt>{tr('Nguồn')}</dt><dd>{detailTemplate.isBuiltIn ? tr('Có sẵn trong PSlide') : tr('Thư viện của bạn')}</dd></div>
                  <div><dt>{tr('Định dạng')}</dt><dd>{detailTemplate.isBuiltIn ? tr('Thiết kế PSlide') : 'PPTX / POTX'}</dd></div>
                  <div><dt>{tr('Số bố cục')}</dt><dd>{detailTemplate.isBuiltIn ? tr('Tự động') : (detailTemplate.template.numSlides || '—')}</dd></div>
                  <div><dt>{tr('Trạng thái')}</dt><dd className="template-ready"><CheckCircle2 size={14} /> {tr('Sẵn sàng')}</dd></div>
                  {!detailTemplate.isBuiltIn && <div><dt>{tr('Ngày tải')}</dt><dd>{formatDate(detailTemplate.template.createdAt) || '—'}</dd></div>}
                </dl>
                <div className="template-detail-colors">
                  <div><Palette size={15} /><span>{tr('Màu template')}</span></div>
                  <div className="template-color-swatches">
                    <span title={tr('Màu chủ đạo')} style={{ background: detailTemplate.template.primaryColor || detailTemplate.template.colors?.primary || '#6c63ff' }} />
                    <span title={tr('Màu nền')} style={{ background: detailTemplate.template.backgroundColor || (detailTemplate.isBuiltIn && detailTemplate.template.isLight ? '#ffffff' : '#171329') }} />
                  </div>
                </div>
              </div>
            </div>
            <footer>
              {!detailTemplate.isBuiltIn ? (
                <button type="button" className="template-detail-delete" onClick={() => void handleDelete(detailTemplate.template)} disabled={deletingId === detailTemplate.template.id}>
                  {deletingId === detailTemplate.template.id ? <Loader2 size={16} className="spin" /> : <Trash2 size={16} />}{tr('Xóa')}
                </button>
              ) : <span className="template-detail-included"><Layers3 size={15} /> {tr('Có sẵn trong tài khoản')}</span>}
              <div className="template-detail-actions">
                <button type="button" className="btn btn-secondary" onClick={() => setDetailTemplate(null)}>{tr('Đóng')}</button>
                <button type="button" className="btn btn-primary" onClick={() => applyTemplate(detailTemplate.template)}>{tr('Dùng template')} <ArrowRight size={16} /></button>
              </div>
            </footer>
          </section>
        </div>,
        document.body,
      )}
      {contextMenu}
    </main>
  );
}
