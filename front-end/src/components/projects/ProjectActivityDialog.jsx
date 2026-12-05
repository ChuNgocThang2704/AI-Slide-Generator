import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  AlertCircle,
  Check,
  Clock3,
  FileClock,
  Image,
  Loader2,
  RefreshCw,
  Sparkles,
  X,
} from 'lucide-react';
import { projectService } from '../../services/documentService';
import { useI18n } from '../../i18n/I18nContext';
import {
  normalizeTaskLogs,
  taskDuration,
} from '../../utils/projectActivity';
import './ProjectActivityDialog.css';

const STATUS_ICON = {
  0: Clock3,
  1: Loader2,
  2: Check,
  3: AlertCircle,
};

const formatDuration = (seconds, tr) => {
  if (seconds == null) return tr('Chưa hoàn tất');
  if (seconds < 60) return tr('{{count}} giây', { count: seconds });
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return remainder
    ? tr('{{minutes}} phút {{seconds}} giây', { minutes, seconds: remainder })
    : tr('{{count}} phút', { count: minutes });
};

export default function ProjectActivityDialog({ projectId, projectName, refreshKey = 0, onClose }) {
  const { locale, tr } = useI18n();
  const dialogRef = useRef(null);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const loadActivity = useCallback(async ({ quiet = false } = {}) => {
    if (!projectId) return;
    if (quiet) setRefreshing(true);
    else setLoading(true);
    setError('');
    try {
      setLogs(normalizeTaskLogs(await projectService.getTaskLogs(projectId)));
    } catch (loadError) {
      setError(loadError?.message || tr('Không thể tải hoạt động của bài trình chiếu'));
    }
    setLoading(false);
    setRefreshing(false);
  }, [projectId, tr]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadActivity(), 0);
    return () => window.clearTimeout(timer);
  }, [loadActivity, refreshKey]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (logs.some((item) => item.active)) void loadActivity({ quiet: true });
    }, 5000);
    return () => window.clearInterval(timer);
  }, [loadActivity, logs]);

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') onClose();
    };
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', handleKeyDown);
    const focusFrame = window.requestAnimationFrame(() => dialogRef.current?.focus());
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', handleKeyDown);
      window.cancelAnimationFrame(focusFrame);
    };
  }, [onClose]);

  const formatDateTime = (value) => {
    if (!value) return tr('Không có thời gian');
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return tr('Không có thời gian');
    return new Intl.DateTimeFormat(locale, {
      day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
    }).format(date);
  };

  return createPortal(
    <div className="project-activity-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section ref={dialogRef} className="project-activity-dialog" role="dialog" aria-modal="true" aria-labelledby="project-activity-title" tabIndex={-1}>
        <header className="project-activity-header">
          <div className="project-activity-heading">
            <span className="project-activity-heading-icon"><FileClock size={19} /></span>
            <div>
              <small>{tr('Hoạt động của bài trình chiếu')}</small>
              <h2 id="project-activity-title">{projectName}</h2>
            </div>
          </div>
          <div className="project-activity-header-actions">
            <button type="button" onClick={() => void loadActivity({ quiet: true })} disabled={refreshing} title={tr('Làm mới')} aria-label={tr('Làm mới')}>
              <RefreshCw size={17} className={refreshing ? 'spin' : ''} />
            </button>
            <button type="button" onClick={onClose} title={tr('Đóng')} aria-label={tr('Đóng')}><X size={19} /></button>
          </div>
        </header>

        {error && <div className="project-activity-error" role="alert"><AlertCircle size={16} /><span>{error}</span></div>}

        <div className="project-activity-body">
          {loading ? (
            <div className="project-activity-state"><Loader2 size={27} className="spin" /><strong>{tr('Đang tải hoạt động...')}</strong></div>
          ) : logs.length ? (
            <ol className="project-task-list">
              {logs.map((log) => {
                const StatusIcon = STATUS_ICON[log.status] || Clock3;
                return (
                  <li className={`project-task-item status-${log.status}`} key={log.id}>
                    <span className="project-task-marker"><StatusIcon size={16} className={log.active ? 'spin' : ''} /></span>
                    <div className="project-task-content">
                      <div className="project-task-title">
                        <span>{log.taskType === 1 ? <Image size={15} /> : <Sparkles size={15} />}</span>
                        <strong>{tr(log.taskKey)}</strong>
                        <em>{tr(log.statusKey)}</em>
                      </div>
                      <div className="project-task-meta">
                        <span><Clock3 size={13} /> {formatDateTime(log.startedAt || log.createdAt)}</span>
                        <span>{tr('Thời gian')}: {formatDuration(taskDuration(log), tr)}</span>
                      </div>
                      {log.errorMessage && <div className="project-task-error"><AlertCircle size={14} /><span>{log.errorMessage}</span></div>}
                    </div>
                  </li>
                );
              })}
            </ol>
          ) : (
            <div className="project-activity-state empty"><Sparkles size={32} /><strong>{tr('Chưa có nhật ký AI')}</strong><span>{tr('Nhật ký sẽ xuất hiện khi AI bắt đầu xử lý bài trình chiếu.')}</span></div>
          )}
        </div>

        <footer className="project-activity-footer">
          <span>{tr('{{count}} bước xử lý', { count: logs.length })}</span>
          <button type="button" className="btn btn-secondary" onClick={onClose}>{tr('Đóng')}</button>
        </footer>
      </section>
    </div>,
    document.body,
  );
}
