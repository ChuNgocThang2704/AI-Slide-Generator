import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowRight, Clock3, Loader2, PanelsTopLeft, Plus, RefreshCw,
  Search, Trash2, UploadCloud,
} from 'lucide-react';
import { confirmDialog } from '../../services/dialogService';
import { templateService } from '../../services/templateService';
import { BUILT_IN_TEMPLATES } from '../../utils/templateCatalog';
import { useUIStore } from '../../store';
import { useI18n } from '../../i18n/I18nContext';
import { isDarkColor } from '../../utils/templateArt';
import './TemplatesPage.css';

const MAX_TEMPLATE_SIZE = 50 * 1024 * 1024;

export default function TemplatesPage() {
  const { addToast } = useUIStore();
  const navigate = useNavigate();
  const { tr, locale } = useI18n();
  const [templates, setTemplates] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [deletingId, setDeletingId] = useState(null);
  const [search, setSearch] = useState('');
  const [activeSource, setActiveSource] = useState('builtin');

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
    loadTemplates();
  }, []);

  const sourceTemplates = activeSource === 'builtin' ? BUILT_IN_TEMPLATES : templates;
  const filteredTemplates = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    if (!query) return sourceTemplates;
    return sourceTemplates.filter((item) => String(item.name || '').toLocaleLowerCase().includes(query));
  }, [search, sourceTemplates]);

  const handleUpload = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;

    const extension = file.name.slice(file.name.lastIndexOf('.')).toLowerCase();
    if (!['.pptx', '.potx'].includes(extension)) {
      addToast(tr('Chỉ hỗ trợ template định dạng PPTX hoặc POTX'), 'error');
      return;
    }
    if (file.size > MAX_TEMPLATE_SIZE) {
      addToast(tr('Dung lượng template tối đa là 50 MB'), 'error');
      return;
    }

    setUploading(true);
    try {
      const template = await templateService.uploadCustom(file);
      setTemplates((current) => [template, ...current.filter((item) => item.id !== template.id)]);
      setActiveSource('mine');
      addToast(tr('Đã tải template lên thành công'), 'success');
    } catch (error) {
      addToast(error.message || tr('Không thể tải template lên'), 'error');
    } finally {
      setUploading(false);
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
      addToast(tr('Đã xóa template thành công'), 'success');
    } catch (error) {
      addToast(error.message || tr('Không thể xóa template'), 'error');
    } finally {
      setDeletingId(null);
    }
  };

  const formatDate = (value) => {
    if (!value) return '';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '';
    return new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', year: 'numeric' }).format(date);
  };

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
          <label className={`btn btn-primary templates-upload${uploading ? ' is-disabled' : ''}`}>
            {uploading ? <Loader2 size={17} className="spin" /> : <Plus size={17} />}
            {uploading ? tr('Đang tải lên...') : tr('Tải template lên')}
            <input
              type="file"
              accept=".pptx,.potx,application/vnd.openxmlformats-officedocument.presentationml.presentation,application/vnd.openxmlformats-officedocument.presentationml.template"
              onChange={handleUpload}
              disabled={uploading}
              hidden
            />
          </label>
        </header>

        <div className="templates-toolbar">
          <div className="templates-toolbar-left">
            <div className="templates-source-switch" role="group" aria-label={tr('Loại template')}>
              <button
                type="button"
                aria-pressed={activeSource === 'builtin'}
                className={activeSource === 'builtin' ? 'active' : ''}
                onClick={() => { setActiveSource('builtin'); setSearch(''); }}
              >
                {tr('Có sẵn')} <span>{BUILT_IN_TEMPLATES.length}</span>
              </button>
              <button
                type="button"
                aria-pressed={activeSource === 'mine'}
                className={activeSource === 'mine' ? 'active' : ''}
                onClick={() => { setActiveSource('mine'); setSearch(''); }}
              >
                {tr('Của tôi')} <span>{loading ? '—' : templates.length}</span>
              </button>
            </div>
            <div className="templates-count">
              <strong>{activeSource === 'builtin' ? filteredTemplates.length : (loading ? '—' : filteredTemplates.length)}</strong>
              <span>{tr('kết quả')}</span>
            </div>
          </div>
          <label className="templates-search">
            <Search size={16} aria-hidden="true" />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={tr('Tìm template theo tên')}
              aria-label={tr('Tìm template theo tên')}
            />
          </label>
        </div>

        {activeSource === 'mine' && loading ? (
          <div className="templates-grid" aria-label={tr('Đang tải template...')}>
            {[0, 1, 2].map((item) => <div className="template-skeleton" key={item} />)}
          </div>
        ) : activeSource === 'mine' && loadError ? (
          <div className="templates-empty">
            <PanelsTopLeft size={28} />
            <h2>{tr('Không thể tải template')}</h2>
            <button type="button" className="btn btn-secondary" onClick={loadTemplates}>
              <RefreshCw size={15} /> {tr('Thử tải lại')}
            </button>
          </div>
        ) : filteredTemplates.length ? (
          <section className="templates-grid" aria-label={activeSource === 'builtin' ? tr('Template có sẵn') : tr('Template của tôi')}>
            {filteredTemplates.map((template) => {
              const isBuiltIn = activeSource === 'builtin';
              const background = isBuiltIn ? template.preview : (template.backgroundColor || '#17172b');
              const dark = isBuiltIn ? !template.isLight : (/gradient\(/i.test(background) || isDarkColor(background));
              const primary = isBuiltIn ? template.colors.primary : (template.primaryColor || template.primary || '#7167f8');
              const textColor = isBuiltIn ? (template.isLight ? '#172033' : '#f8f9ff') : (template.textColor || (dark ? '#f8f9ff' : '#172033'));
              return (
                <article className="template-card" key={template.id}>
                  <div className="template-card-preview" style={{ background, color: textColor, '--template-accent': primary }}>
                    <span className="template-card-kicker">POWERPOINT</span>
                    <strong>{template.name || tr('Template chưa đặt tên')}</strong>
                    <span className="template-preview-line" />
                    <span className="template-preview-mark" />
                  </div>
                  <div className="template-card-content">
                    <div className="template-card-meta">
                      <div className="template-card-name" title={template.name}>{template.name || tr('Template chưa đặt tên')}</div>
                      <span className="template-card-type">PPTX</span>
                    </div>
                    <div className="template-card-date">
                      <Clock3 size={13} /> {isBuiltIn ? tr('Template có sẵn trong LecGen') : (formatDate(template.createdAt) || tr('Đã lưu trong thư viện'))}
                    </div>
                    <div className="template-card-actions">
                      <button
                        type="button"
                        className="btn btn-primary template-use-btn"
                        onClick={() => navigate('/generate', { state: { preSelectedTemplateId: template.id } })}
                      >
                        {tr('Dùng template')} <ArrowRight size={15} />
                      </button>
                      {!isBuiltIn && (
                        <button
                          type="button"
                          className="template-delete-btn"
                          onClick={() => handleDelete(template)}
                          disabled={deletingId === template.id}
                          title={tr('Xóa template')}
                          aria-label={`${tr('Xóa template')} ${template.name || ''}`}
                        >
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
            {!search && (
              <label className={`btn btn-primary templates-empty-upload${uploading ? ' is-disabled' : ''}`}>
                {uploading ? <Loader2 size={16} className="spin" /> : <UploadCloud size={16} />}
                {tr('Tải template lên')}
                <input type="file" accept=".pptx,.potx" onChange={handleUpload} disabled={uploading} hidden />
              </label>
            )}
          </div>
        )}
      </div>
    </main>
  );
}
