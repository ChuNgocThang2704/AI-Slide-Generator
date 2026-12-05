import { useState } from 'react';
import { FileSpreadsheet, Loader2, RefreshCw } from 'lucide-react';
import { useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { useI18n } from '../../i18n/I18nContext';
import DatePicker from '../../components/common/DatePicker';

const EXPORT_FILE_NAMES = { users: 'bao-cao-hoat-dong', revenue: 'bao-cao-doanh-thu' };

// Thanh chọn khoảng ngày của các trang thống kê quản trị.
// range: đối tượng useDateRange() trả về. Đổi nó (gõ ngày hoặc chọn nhanh) là trang tự tải lại;
// onRefresh chỉ để tải lại đúng khoảng đang chọn.
// exportReport ('users' hoặc 'revenue') thêm nút tải báo cáo của khoảng đó dưới dạng Excel.
export default function DateFilterBar({ range, onRefresh, exportReport }) {
  const { tr } = useI18n();
  const { addToast } = useUIStore();
  const { startDate, endDate, setStartDate, setEndDate, applyPreset } = range;
  const [exporting, setExporting] = useState(false);

  // Gọi backend dựng file .xlsx rồi cho trình duyệt tải xuống qua một link tạm.
  const handleExport = async () => {
    setExporting(true);
    try {
      const blob = await adminService.exportDashboard(exportReport, startDate, endDate);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${EXPORT_FILE_NAMES[exportReport]}_${startDate}_${endDate}.xlsx`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      addToast(error.message || tr('Không thể xuất báo cáo'), 'error');
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="date-filter-bar">
      <div className="date-inputs">
        <DatePicker size="sm" className="date-input" value={startDate} max={endDate} onChange={setStartDate} ariaLabel={tr('Từ ngày')} />
        <span>{tr('đến')}</span>
        <DatePicker size="sm" className="date-input" value={endDate} min={startDate} onChange={setEndDate} ariaLabel={tr('Đến ngày')} />
      </div>
      <div className="filter-presets">
        <button type="button" className="preset-btn" onClick={() => applyPreset(7)}>{tr('7 ngày')}</button>
        <button type="button" className="preset-btn" onClick={() => applyPreset('month')}>{tr('Tháng này')}</button>
        <button type="button" className="preset-btn" onClick={() => applyPreset('year')}>{tr('Năm nay')}</button>
        <button type="button" className="refresh-btn" onClick={onRefresh} title={tr('Tải lại')} aria-label={tr('Tải lại')}>
          <RefreshCw size={14} />
        </button>
        {exportReport && (
          <button type="button" className="preset-btn export-btn" onClick={handleExport} disabled={exporting}>
            {exporting ? <Loader2 size={14} className="spin" /> : <FileSpreadsheet size={14} />} {tr('Xuất Excel')}
          </button>
        )}
      </div>
    </div>
  );
}
