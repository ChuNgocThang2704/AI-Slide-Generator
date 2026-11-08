import { RefreshCw } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';

// range: the object returned by useDateRange(). Changing it (typing a date or picking a preset)
// is enough for the page to reload; onRefresh only forces a reload of the same window.
export default function DateFilterBar({ range, onRefresh }) {
  const { tr } = useI18n();
  const { startDate, endDate, setStartDate, setEndDate, applyPreset } = range;

  return (
    <div className="date-filter-bar">
      <div className="date-inputs">
        <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="date-input" aria-label={tr('Từ ngày')} />
        <span>{tr('đến')}</span>
        <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="date-input" aria-label={tr('Đến ngày')} />
      </div>
      <div className="filter-presets">
        <button type="button" className="preset-btn" onClick={() => applyPreset(7)}>{tr('7 ngày')}</button>
        <button type="button" className="preset-btn" onClick={() => applyPreset('month')}>{tr('Tháng này')}</button>
        <button type="button" className="preset-btn" onClick={() => applyPreset('year')}>{tr('Năm nay')}</button>
        <button type="button" className="refresh-btn" onClick={onRefresh} title={tr('Tải lại')} aria-label={tr('Tải lại')}>
          <RefreshCw size={14} />
        </button>
      </div>
    </div>
  );
}
