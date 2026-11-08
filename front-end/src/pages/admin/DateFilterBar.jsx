import { RefreshCw } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';

// range: the object returned by useDateRange().
// onApply(start, end): called when the user picks a preset or presses reload.
export default function DateFilterBar({ range, onApply }) {
  const { tr } = useI18n();
  const { startDate, endDate, setStartDate, setEndDate, applyPreset } = range;
  const pick = (preset) => {
    const { start, end } = applyPreset(preset);
    onApply(start, end);
  };

  return (
    <div className="date-filter-bar">
      <div className="date-inputs">
        <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="date-input" aria-label={tr('Từ ngày')} />
        <span>{tr('đến')}</span>
        <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="date-input" aria-label={tr('Đến ngày')} />
      </div>
      <div className="filter-presets">
        <button type="button" className="preset-btn" onClick={() => pick(7)}>{tr('7 ngày')}</button>
        <button type="button" className="preset-btn" onClick={() => pick('month')}>{tr('Tháng này')}</button>
        <button type="button" className="preset-btn" onClick={() => pick('year')}>{tr('Năm nay')}</button>
        <button type="button" className="refresh-btn" onClick={() => onApply(startDate, endDate)} title={tr('Tải lại')} aria-label={tr('Tải lại')}>
          <RefreshCw size={14} />
        </button>
      </div>
    </div>
  );
}
