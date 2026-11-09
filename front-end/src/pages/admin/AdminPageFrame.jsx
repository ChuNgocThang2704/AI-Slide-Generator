import { Loader2 } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';

// Common wrapper of every admin page: spacing, theme variables and the loading overlay.
export default function AdminPageFrame({ loading = false, children }) {
  const { tr } = useI18n();
  return (
    <div className="admin-page page-enter">
      <div className="admin-inner">
        <div className="admin-layout">
          <div className="admin-content">
            {loading && (
              <div className="admin-loading-overlay">
                <Loader2 className="spin" size={24} />
                <span>{tr('Đang tải dữ liệu báo cáo...')}</span>
              </div>
            )}
            <div className="tab-pane">{children}</div>
          </div>
        </div>
      </div>
    </div>
  );
}
