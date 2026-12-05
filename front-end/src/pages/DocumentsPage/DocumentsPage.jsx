import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { confirmDialog } from '../../services/dialogService';
import { useDocumentStore, useUIStore } from '../../store';
import { documentService } from '../../services/documentService';
import { useI18n } from '../../i18n/I18nContext';
import {
  AlertCircle, ArrowUpDown, Check, CheckCircle2, ChevronLeft, ChevronRight, Clock, Eye, FileText, Info,
  HardDrive, Loader2, Plus, RefreshCw, Search, Sparkles, Trash2, UploadCloud, X,
} from 'lucide-react';
import './DocumentsPage.css';
import SelectMenu from '../../components/common/SelectMenu';
import { useContextMenu } from '../../components/common/useContextMenu';

const PAGE_SIZE = 10;

const SORT_OPTIONS = [
  { value: 'createdAt:desc', label: 'Mới nhất' },
  { value: 'createdAt:asc', label: 'Cũ nhất' },
  { value: 'fileName:asc', label: 'Tên A-Z' },
  { value: 'fileName:desc', label: 'Tên Z-A' },
  { value: 'fileSize:desc', label: 'Dung lượng lớn nhất' },
];

export default function DocumentsPage() {
  const { documents, setDocuments } = useDocumentStore();
  const { addToast } = useUIStore();
  const navigate = useNavigate();
  const { tr, locale } = useI18n();
  const requestIdRef = useRef(0);
  const { openMenu, contextMenu } = useContextMenu({ ariaLabel: tr('Thao tác với tài liệu') });
  const detailDialogRef = useRef(null);

  const [loading, setLoading] = useState(true);
  // null until the first answer: neither the library nor the empty screen is drawn before it is known which one it is.
  const [libraryEmpty, setLibraryEmpty] = useState(null);
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState('createdAt:desc');
  const [page, setPage] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [totalElements, setTotalElements] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [uploadQueue, setUploadQueue] = useState([]);
  const [dragActive, setDragActive] = useState(false);
  const [deletingIds, setDeletingIds] = useState(new Set());
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [detailDocument, setDetailDocument] = useState(null);

  const [sortBy, sortDirection] = sort.split(':');

  const fetchDocs = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    try {
      const data = await documentService.getAll(page, PAGE_SIZE, query, sortBy, sortDirection);
      if (requestId !== requestIdRef.current) return;
      const items = Array.isArray(data) ? data : (data?.items || data?.content || []);
      setDocuments(items);
      setTotalPages(Array.isArray(data) ? (items.length ? 1 : 0) : Number(data?.totalPages) || 0);
      const total = Array.isArray(data) ? items.length : Number(data?.totalElements) || 0;
      setTotalElements(total);
      setLibraryEmpty(!query && total === 0);
    } catch (error) {
      if (requestId !== requestIdRef.current) return;
      console.error(error);
      setDocuments([]);
      setTotalPages(0);
      setTotalElements(0);
      setLibraryEmpty(!query);
      addToast(error.message || tr('Không thể tải danh sách tài liệu'), 'error');
    } finally {
      if (requestId === requestIdRef.current) setLoading(false);
    }
  }, [addToast, page, query, setDocuments, sortBy, sortDirection, tr]);

  useEffect(() => {
    const timer = window.setTimeout(() => void fetchDocs(), 0);
    return () => window.clearTimeout(timer);
  }, [fetchDocs]);

  useEffect(() => {
    const nextQuery = search.trim();
    if (nextQuery === query) return undefined;
    const timer = window.setTimeout(() => {
      setLoading(true);
      setPage(0);
      setQuery(nextQuery);
      setSelectedIds(new Set());
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query, search]);

  useEffect(() => {
    if (!detailDocument) return undefined;
    const previousOverflow = document.body.style.overflow;
    const closeOnEscape = (event) => {
      if (event.key === 'Escape') setDetailDocument(null);
    };
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', closeOnEscape);
    const focusFrame = window.requestAnimationFrame(() => detailDialogRef.current?.focus());
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', closeOnEscape);
      window.cancelAnimationFrame(focusFrame);
    };
  }, [detailDocument]);

  const validateUpload = (file) => {
    const extension = file.name.slice(file.name.lastIndexOf('.')).toLowerCase();
    if (!['.pdf', '.docx'].includes(extension)) {
      addToast(tr('Chỉ hỗ trợ định dạng tài liệu PDF hoặc DOCX'), 'error');
      return false;
    }
    if (file.size > 50 * 1024 * 1024) {
      addToast(tr('Dung lượng tài liệu tối đa là 50 MB'), 'error');
      return false;
    }
    return true;
  };

  const updateQueueItem = (id, patch) => {
    setUploadQueue((current) => current.map((item) => item.id === id ? { ...item, ...patch } : item));
  };

  const uploadQueueItem = async (item) => {
    updateQueueItem(item.id, { status: 'uploading', progress: 0, error: '' });
    try {
      await documentService.upload(item.file, (progress) => updateQueueItem(item.id, { progress }));
      updateQueueItem(item.id, { status: 'done', progress: 100 });
      return true;
    } catch (error) {
      updateQueueItem(item.id, { status: 'error', error: error.message || tr('Lỗi khi tải tài liệu lên') });
      return false;
    }
  };

  const showNewestDocuments = async () => {
    const stateWillChange = page !== 0 || query !== '' || sort !== 'createdAt:desc';
    setPage(0);
    setSearch('');
    setQuery('');
    setSort('createdAt:desc');
    if (!stateWillChange) await fetchDocs();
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

    setUploading(true);
    setUploadQueue((current) => [...entries, ...current.filter((item) => item.status === 'uploading')]);
    let succeeded = 0;
    for (const entry of entries) {
      if (await uploadQueueItem(entry)) succeeded += 1;
    }
    setUploading(false);
    if (succeeded) {
      addToast(tr('Đã tải lên {{count}} tài liệu', { count: succeeded }), 'success');
      await showNewestDocuments();
    }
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
    const succeeded = await uploadQueueItem(item);
    setUploading(false);
    if (succeeded) {
      addToast(tr('Tải tài liệu lên thành công!'), 'success');
      await showNewestDocuments();
    }
  };

  const refreshAfterDelete = async (ids) => {
    setSelectedIds((current) => new Set([...current].filter((id) => !ids.includes(id))));
    const removedEveryVisibleDocument = documents.length > 0 && documents.every((document) => ids.includes(document.id));
    if (removedEveryVisibleDocument && page > 0) setPage((current) => current - 1);
    else await fetchDocs();
  };

  const handleDelete = async (id, event) => {
    event.stopPropagation();
    const confirmed = await confirmDialog({
      title: tr('Xóa tài liệu'),
      message: tr('Bạn có chắc chắn muốn xóa tài liệu này? Điều này có thể ảnh hưởng đến slide được tạo từ nó.'),
      confirmLabel: tr('Xóa'),
      danger: true,
    });
    if (!confirmed) return;

    setDeletingIds(new Set([id]));
    try {
      await documentService.deleteMultiple([id]);
      addToast(tr('Đã xóa tài liệu thành công'), 'success');
      if (detailDocument?.id === id) setDetailDocument(null);
      await refreshAfterDelete([id]);
    } catch (error) {
      addToast(error.message || tr('Xóa tài liệu thất bại'), 'error');
    } finally {
      setDeletingIds(new Set());
    }
  };

  const handleBulkDelete = async () => {
    const ids = [...selectedIds];
    if (!ids.length) return;
    const confirmed = await confirmDialog({
      title: tr('Xóa các tài liệu đã chọn'),
      message: tr('Bạn có chắc chắn muốn xóa {{count}} tài liệu đã chọn?', { count: ids.length }),
      confirmLabel: tr('Xóa'),
      danger: true,
    });
    if (!confirmed) return;

    setDeletingIds(new Set(ids));
    try {
      await documentService.deleteMultiple(ids);
      addToast(tr('Đã xóa {{count}} tài liệu', { count: ids.length }), 'success');
      await refreshAfterDelete(ids);
    } catch (error) {
      addToast(error.message || tr('Xóa tài liệu thất bại'), 'error');
    } finally {
      setDeletingIds(new Set());
    }
  };

  const handleView = async (id, event) => {
    event?.stopPropagation();
    addToast(tr('Đang lấy liên kết xem trước...'), 'info');
    try {
      const url = await documentService.getViewUrl(id);
      if (url) window.open(url, '_blank', 'noopener,noreferrer');
      else addToast(tr('Không thể tạo liên kết xem trước'), 'error');
    } catch (error) {
      addToast(error.message || tr('Không thể xem tài liệu lúc này'), 'error');
    }
  };

  const handleCreateSlide = (document, event) => {
    event?.stopPropagation();
    navigate('/generate', {
      state: {
        preSelectedFile: {
          fileUrl: document.s3Url || document.url,
          fileName: document.fileName,
          fileSize: document.fileSize,
          id: document.id,
        },
      },
    });
  };

  // Right-click on a row: the row's own buttons, plus selection and deleting the whole selection.
  const openDocumentMenu = (event, document) => {
    const selected = selectedIds.has(document.id);
    const bulk = selected && selectedIds.size > 1;
    const busy = deletingIds.size > 0;
    openMenu(event, [
      { id: 'details', label: tr('Xem chi tiết'), icon: Info, onSelect: () => setDetailDocument(document) },
      { id: 'view', label: tr('Mở tệp'), icon: Eye, onSelect: () => void handleView(document.id) },
      { id: 'create', label: tr('Tạo slide từ tệp này'), icon: Sparkles, onSelect: () => handleCreateSlide(document) },
      { type: 'separator' },
      { id: 'select', label: selected ? tr('Bỏ chọn') : tr('Chọn'), icon: Check, onSelect: () => toggleDocument(document.id) },
      { type: 'separator' },
      bulk
        ? { id: 'delete-selected', label: tr('Xóa {{count}} tài liệu đã chọn', { count: selectedIds.size }), icon: Trash2, danger: true, disabled: busy, onSelect: () => void handleBulkDelete() }
        : { id: 'delete', label: tr('Xóa'), icon: Trash2, danger: true, disabled: busy, onSelect: () => void handleDelete(document.id, { stopPropagation: () => {} }) },
    ]);
  };

  const toggleDocument = (id) => {
    setSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const allVisibleSelected = documents.length > 0 && documents.every((document) => selectedIds.has(document.id));
  const toggleVisibleDocuments = () => {
    setSelectedIds((current) => {
      const next = new Set(current);
      documents.forEach((document) => {
        if (allVisibleSelected) next.delete(document.id);
        else next.add(document.id);
      });
      return next;
    });
  };

  const pageNumbers = useMemo(() => {
    const start = Math.max(0, Math.min(page - 2, totalPages - 5));
    return Array.from({ length: Math.min(5, totalPages) }, (_, index) => start + index);
  }, [page, totalPages]);

  const changePage = (nextPage) => {
    setLoading(true);
    setPage(nextPage);
  };

  const formatDate = (value) => {
    if (!value) return '';
    return new Date(value).toLocaleDateString(locale, { day: '2-digit', month: '2-digit', year: 'numeric' });
  };

  const formatSize = (bytes) => {
    if (!bytes) return '0 KB';
    const megabytes = bytes / (1024 * 1024);
    return megabytes >= 1 ? `${megabytes.toFixed(2)} MB` : `${(bytes / 1024).toFixed(0)} KB`;
  };

  const formatDocumentType = (documentItem) => {
    const extension = documentItem.fileName?.split('.').pop()?.trim().toUpperCase();
    if (extension === 'PDF' || extension === 'DOCX') return extension;
    return ({ 0: 'PDF', 1: 'DOCX', 2: 'TEXT' })[documentItem.fileType] || extension || '—';
  };

  const noSearchResults = !loading && Boolean(query) && totalElements === 0;
  const deleting = deletingIds.size > 0;

  return (
    <div className="docs-page page-enter">
      <div className="docs-bg" />
      <div className="container">
        <div className="docs-header">
          <h1 className="docs-title">{tr('Thư viện')} <span className="gradient-text">{tr('Tài liệu')}</span></h1>
          <div className="upload-btn-wrap">
            <input type="file" id="library-upload" accept=".pdf,.docx" multiple onChange={handleUpload} disabled={uploading} hidden />
            {libraryEmpty === false && (
              <label htmlFor="library-upload" className={`btn btn-primary ${uploading ? 'disabled' : ''}`}>
                {uploading ? <Loader2 size={16} className="spin" /> : <Plus size={16} />}
                {tr('Tải tài liệu lên')}
              </label>
            )}
          </div>
        </div>

        {libraryEmpty === false && (
          <>
            <div className="docs-stats">
              <div className="docs-stat-card">
                <div className="dsc-icon"><HardDrive size={18} /></div>
                <div>
                  <div className="dsc-value">{loading ? '-' : totalElements}</div>
                  <div className="dsc-label">{tr('Tài liệu đã tải lên')}</div>
                </div>
              </div>
            </div>

            <div className="docs-toolbar">
              <div className="docs-search">
                <Search size={15} className="search-icon" />
                <input className="input search-input" placeholder={tr('Tìm kiếm tài liệu theo tên...')} value={search} onChange={(event) => setSearch(event.target.value)} />
              </div>
              <div className="docs-sort">
                <ArrowUpDown size={15} />
                <SelectMenu bare size="sm" align="end" ariaLabel={tr('Sắp xếp tài liệu')} value={sort}
                  options={SORT_OPTIONS.map((option) => ({ value: option.value, label: tr(option.label) }))}
                  onChange={(next) => { setLoading(true); setSort(next); setPage(0); setSelectedIds(new Set()); }} />
              </div>
            </div>

            <div
              className={`docs-dropzone${dragActive ? ' active' : ''}${uploading ? ' disabled' : ''}`}
              onDragEnter={(event) => { event.preventDefault(); if (!uploading) setDragActive(true); }}
              onDragOver={(event) => event.preventDefault()}
              onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setDragActive(false); }}
              onDrop={handleDrop}
            >
              <UploadCloud size={18} />
              <span>{tr('Kéo thả PDF hoặc DOCX vào đây để tải lên')}</span>
              <label htmlFor="library-upload">{tr('Chọn tệp')}</label>
            </div>

            {uploadQueue.length > 0 && (
              <section className="docs-upload-queue" aria-label={tr('Hàng đợi tải lên')} aria-live="polite">
                <header>
                  <strong>{tr('Hàng đợi tải lên')}</strong>
                  {!uploading && <button type="button" onClick={() => setUploadQueue((current) => current.filter((item) => item.status === 'uploading'))} aria-label={tr('Đóng hàng đợi')}><X size={15} /></button>}
                </header>
                {uploadQueue.map((item) => (
                  <div className={`docs-upload-item ${item.status}`} key={item.id}>
                    <span className="docs-upload-status">
                      {item.status === 'uploading' && <Loader2 size={16} className="spin" />}
                      {item.status === 'queued' && <Clock size={16} />}
                      {item.status === 'done' && <CheckCircle2 size={16} />}
                      {item.status === 'error' && <AlertCircle size={16} />}
                    </span>
                    <div className="docs-upload-copy">
                      <div><strong title={item.file.name}>{item.file.name}</strong><span>{formatSize(item.file.size)}</span></div>
                      <div className="docs-upload-progress"><span style={{ width: `${item.progress}%` }} /></div>
                      {item.error && <small>{item.error}</small>}
                    </div>
                    {item.status === 'error' && <button type="button" onClick={() => void retryUpload(item)} disabled={uploading} title={tr('Thử lại')}><RefreshCw size={15} /></button>}
                  </div>
                ))}
              </section>
            )}

            {selectedIds.size > 0 && (
              <div className="docs-selection-bar" role="status">
                <span>{tr('Đã chọn {{count}} tài liệu', { count: selectedIds.size })}</span>
                <button type="button" className="btn btn-danger btn-sm" onClick={handleBulkDelete} disabled={deleting}>
                  {deleting ? <Loader2 size={15} className="spin" /> : <Trash2 size={15} />}{tr('Xóa mục đã chọn')}
                </button>
              </div>
            )}
          </>
        )}

        {libraryEmpty === null ? (
          <div className="page-loading" role="status" aria-label={tr('Đang tải tài liệu...')}><div className="spinner-large" /></div>
        ) : loading && !libraryEmpty ? (
          <div className="docs-empty"><div className="spinner-large" /><h3>{tr('Đang tải tài liệu...')}</h3></div>
        ) : libraryEmpty ? (
          <div className="docs-empty">
            <span className="docs-empty-icon"><FileText size={26} /></span>
            <h3>{tr('Chưa có tài liệu nào')}</h3>
            <p>{tr('Tải giáo trình hoặc tài liệu tham khảo lên một lần, rồi tạo slide từ đó bất cứ lúc nào.')}</p>
            <label htmlFor="library-upload" className={`btn btn-primary ${uploading ? 'disabled' : ''}`}>
              {uploading ? <Loader2 size={16} className="spin" /> : <Plus size={16} />}{tr('Tải tài liệu lên')}
            </label>
            <small>{tr('PDF hoặc DOCX, tối đa 50 MB')}</small>
          </div>
        ) : noSearchResults ? (
          <p className="docs-no-match">{tr('Không có tài liệu nào khớp “{{query}}”.', { query })}</p>
        ) : (
          <>
            <div className="docs-list-card">
              <div className="docs-table-header">
                <div className="col-select"><input type="checkbox" checked={allVisibleSelected} onChange={toggleVisibleDocuments} aria-label={allVisibleSelected ? tr('Bỏ chọn tất cả') : tr('Chọn tất cả tài liệu trên trang')} /></div>
                <div className="col-name">{tr('Tên tài liệu')}</div>
                <div className="col-size">{tr('Dung lượng')}</div>
                <div className="col-date">{tr('Ngày tải')}</div>
                <div className="col-actions">{tr('Thao tác')}</div>
              </div>

              <div className="docs-table-body">
                {documents.map((document) => {
                  const selected = selectedIds.has(document.id);
                  const deletingDocument = deletingIds.has(document.id);
                  return (
                    <div key={document.id} className={`docs-row${selected ? ' selected' : ''}`} onClick={() => setDetailDocument(document)} onContextMenu={(event) => openDocumentMenu(event, document)}>
                      <div className="col-select" onClick={(event) => event.stopPropagation()}>
                        <input type="checkbox" checked={selected} onChange={() => toggleDocument(document.id)} aria-label={tr('Chọn {{name}}', { name: document.fileName })} />
                      </div>
                      <div className="col-name flex items-center gap-3"><FileText size={18} className="doc-icon-color" /><span className="doc-name-text" title={document.fileName}>{document.fileName}</span></div>
                      <div className="col-size">{formatSize(document.fileSize)}</div>
                      <div className="col-date"><Clock size={12} />{formatDate(document.createdAt)}</div>
                      <div className="col-actions flex gap-2">
                        <button className="btn btn-ghost btn-xs" onClick={(event) => handleCreateSlide(document, event)} title={tr('Tạo slide từ tệp này')}><Sparkles size={13} /><span className="hide-mobile">{tr('Tạo slide')}</span></button>
                        <button className="btn btn-ghost btn-xs" onClick={(event) => handleView(document.id, event)} title={tr('Xem trước')}><Eye size={13} /></button>
                        <button className="btn btn-ghost btn-xs danger-hover" onClick={(event) => handleDelete(document.id, event)} disabled={deletingDocument} title={tr('Xóa')}>{deletingDocument ? <Loader2 size={13} className="spin" /> : <Trash2 size={13} />}</button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {totalPages > 1 && (
              <nav className="docs-pagination" aria-label={tr('Phân trang tài liệu')}>
                <button type="button" onClick={() => changePage(page - 1)} disabled={page === 0} aria-label={tr('Trang trước')}><ChevronLeft size={16} /></button>
                {pageNumbers.map((pageNumber) => <button type="button" key={pageNumber} className={pageNumber === page ? 'active' : ''} onClick={() => changePage(pageNumber)} aria-current={pageNumber === page ? 'page' : undefined}>{pageNumber + 1}</button>)}
                <button type="button" onClick={() => changePage(page + 1)} disabled={page >= totalPages - 1} aria-label={tr('Trang sau')}><ChevronRight size={16} /></button>
                <span>{tr('{{count}} tài liệu', { count: totalElements })}</span>
              </nav>
            )}
          </>
        )}
      </div>

      {detailDocument && createPortal(
        <div className="docs-detail-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setDetailDocument(null); }}>
          <section ref={detailDialogRef} className="docs-detail-dialog" role="dialog" aria-modal="true" aria-labelledby="document-detail-title" tabIndex={-1}>
            <header>
              <div className="docs-detail-heading">
                <span className="docs-detail-icon"><FileText size={21} /></span>
                <div>
                  <small>{tr('Chi tiết tài liệu')}</small>
                  <h2 id="document-detail-title">{detailDocument.fileName}</h2>
                </div>
              </div>
              <button className="docs-detail-close" type="button" onClick={() => setDetailDocument(null)} aria-label={tr('Đóng')} title={tr('Đóng')}><X size={18} /></button>
            </header>
            <div className="docs-detail-body">
              <div className="docs-detail-type"><FileText size={16} /><span>{formatDocumentType(detailDocument)}</span></div>
              <dl className="docs-detail-meta">
                <div><dt>{tr('Định dạng')}</dt><dd>{formatDocumentType(detailDocument)}</dd></div>
                <div><dt>{tr('Dung lượng')}</dt><dd>{formatSize(detailDocument.fileSize)}</dd></div>
                <div><dt>{tr('Ngày tải')}</dt><dd>{formatDate(detailDocument.createdAt)}</dd></div>
              </dl>
            </div>
            <footer>
              <button type="button" className="docs-detail-delete" onClick={(event) => void handleDelete(detailDocument.id, event)} disabled={deletingIds.has(detailDocument.id)}>
                {deletingIds.has(detailDocument.id) ? <Loader2 size={16} className="spin" /> : <Trash2 size={16} />}{tr('Xóa')}
              </button>
              <div className="docs-detail-actions">
                <button type="button" className="btn btn-secondary" onClick={(event) => void handleView(detailDocument.id, event)}><Eye size={16} />{tr('Xem trước')}</button>
                <button type="button" className="btn btn-primary" onClick={(event) => handleCreateSlide(detailDocument, event)}><Sparkles size={16} />{tr('Tạo slide')}</button>
              </div>
            </footer>
          </section>
        </div>,
        document.body
      )}
      {contextMenu}
    </div>
  );
}
