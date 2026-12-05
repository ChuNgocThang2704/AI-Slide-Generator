import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CreditCard, DollarSign, Sparkles } from 'lucide-react';
import { useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { useI18n } from '../../i18n/I18nContext';
import { formatCurrency, packageTone } from './adminShared.js';
import { useDateRange } from './useDateRange.js';
import AdminPageFrame from './AdminPageFrame.jsx';
import DateFilterBar from './DateFilterBar.jsx';
import GrowthBadge from './GrowthBadge.jsx';
import './Admin.css';

// Trang quản trị "Doanh thu & giao dịch": thẻ tổng quan (VNĐ, USD, gói đang hoạt động, kèm tăng trưởng so với
// kỳ trước), phân bổ theo gói và theo trạng thái giao dịch. Số liệu từ statistic-service, lọc theo khoảng ngày.
export default function AdminRevenuePage() {
  const { tr } = useI18n();
  const { addToast } = useUIStore();
  const range = useDateRange();
  const [loading, setLoading] = useState(true);
  const [revenueData, setRevenueData] = useState(null);

  const load = useCallback(async (start, end) => {
    setLoading(true);
    try {
      const data = await adminService.getRevenueDashboard(start, end);
      if (!data?.summary) throw new Error('Dữ liệu dashboard doanh thu không hợp lệ');
      setRevenueData(data);
    } catch (error) {
      console.error('[AdminRevenuePage] Gọi API Revenue Dashboard thất bại:', error);
      setRevenueData(null);
      addToast(tr('Không thể tải dữ liệu doanh thu. Vui lòng kiểm tra các service.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast, tr]);

  // Tải lại mỗi khi khoảng ngày đổi (gõ ngày, chọn nhanh, lần vào đầu tiên).
  useEffect(() => {
    const timer = window.setTimeout(() => void load(range.startDate, range.endDate), 0);
    return () => window.clearTimeout(timer);
  }, [load, range.startDate, range.endDate]);

  return (
    <AdminPageFrame loading={loading}>
      {/* Header & Date Filter */}
      <div className="pane-header-with-filter">
        <DateFilterBar range={range} onRefresh={() => load(range.startDate, range.endDate)} exportReport="revenue" />
      </div>

      {revenueData && (
        <div className="dashboard-body">
          {(revenueData.unclassified_payment_records ?? 0) > 0 && (
            <div className="warning-banner unverified payment-data-warning">
              <AlertTriangle size={18} />
              <div>
                <strong>{revenueData.unclassified_payment_records}</strong> {tr('giao dịch cũ chưa lưu loại tiền/nhà cung cấp nên không được cộng vào doanh thu để tránh tính sai.')}
              </div>
            </div>
          )}
          {/* Summary KPI Cards */}
          <div className="kpi-grid">
            <div className="kpi-card glass-panel">
              <div className="kpi-icon-wrap vnd">
                <DollarSign size={20} />
              </div>
              <div className="kpi-info">
                <span className="kpi-label">{tr('Doanh thu VNĐ (PayOS)')}</span>
                <div className="kpi-value-row">
                  <span className="kpi-value">{formatCurrency(revenueData.summary?.total_revenue_vnd?.current_value, 'VND')}</span>
                  <GrowthBadge growth={revenueData.summary?.total_revenue_vnd?.growth} current={revenueData.summary?.total_revenue_vnd?.current_value} />
                </div>
                <span className="kpi-subtext">{tr('Kỳ trước:')} {formatCurrency(revenueData.summary?.total_revenue_vnd?.previous_value, 'VND')}</span>
              </div>
            </div>

            <div className="kpi-card glass-panel">
              <div className="kpi-icon-wrap usd">
                <CreditCard size={20} />
              </div>
              <div className="kpi-info">
                <span className="kpi-label">Doanh thu USD (Stripe)</span>
                <div className="kpi-value-row">
                  <span className="kpi-value">{formatCurrency(revenueData.summary?.total_revenue_usd?.current_value, 'USD')}</span>
                  <GrowthBadge growth={revenueData.summary?.total_revenue_usd?.growth} current={revenueData.summary?.total_revenue_usd?.current_value} />
                </div>
                <span className="kpi-subtext">{tr('Kỳ trước:')} {formatCurrency(revenueData.summary?.total_revenue_usd?.previous_value, 'USD')}</span>
              </div>
            </div>

            <div className="kpi-card glass-panel">
              <div className="kpi-icon-wrap subs">
                <Sparkles size={20} />
              </div>
              <div className="kpi-info">
                <span className="kpi-label">{tr('Gói cước đang hoạt động')}</span>
                <div className="kpi-value-row">
                  <span className="kpi-value">{revenueData.summary?.active_subscriptions?.current_value ?? 0}</span>
                  <GrowthBadge growth={revenueData.summary?.active_subscriptions?.growth} current={revenueData.summary?.active_subscriptions?.current_value} />
                </div>
                <span className="kpi-subtext">{tr('Kỳ trước:')} {revenueData.summary?.active_subscriptions?.previous_value ?? 0} {tr('gói')}</span>
              </div>
            </div>
          </div>

          {/* Package & Transaction Distribution */}
          <div className="dashboard-grid-2">
            <div className="panel-card glass-panel">
              <h4 className="panel-title">{tr('Phân bổ Gói dịch vụ')}</h4>
              <div className="distribution-list">
                {!(revenueData.package_distribution || []).length && (
                  <p className="panel-empty">{tr('Chưa có gói nào được đăng ký trong khoảng đã chọn')}</p>
                )}
                {(revenueData.package_distribution || []).map((pkg, idx) => {
                  const name = pkg.package_name || pkg.package_code || tr('Gói khác');
                  const count = pkg.count ?? pkg.total ?? 0;
                  const percent = pkg.percent ?? Math.min(100, count * 10);
                  const tagClass = packageTone(pkg.package_code || name);
                  return (
                    <div key={idx} className="dist-item">
                      <div className="dist-header">
                        <span className={`pkg-tag ${tagClass}`}>{name}</span>
                        <span className="dist-count">{count} {tr('đăng ký')} ({percent}%)</span>
                      </div>
                      <div className="progress-bar-wrap">
                        <div className={`progress-fill ${tagClass}`} style={{ width: `${Math.min(100, percent)}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="panel-card glass-panel">
              <h4 className="panel-title">{tr('Trạng thái Giao dịch')}</h4>
              {!(revenueData.transaction_status_distribution || []).length && (
                <p className="panel-empty">{tr('Chưa có giao dịch nào trong khoảng đã chọn')}</p>
              )}
              <div className="tx-status-grid">
                {(revenueData.transaction_status_distribution || []).map((tx, idx) => {
                  const name = tx.package_name || tx.status || tr('Khác');
                  const count = tx.count ?? tx.total ?? 0;
                  const percent = tx.percent ?? 0;
                  const isSuccess = name.toUpperCase().includes('SUCCESS') || name.includes('Thành công');
                  const isPending = name.toUpperCase().includes('PENDING') || name.includes('Đang xử lý');
                  const statusClass = isSuccess ? 'success' : isPending ? 'pending' : 'failed';
                  return (
                    <div key={idx} className={`tx-status-box ${statusClass}`}>
                      <span className="tx-status-name" style={{ fontSize: '0.7rem', textAlign: 'center' }}>{name}</span>
                      <span className="tx-status-count">{count}</span>
                      <span className="tx-status-sub">{percent}% {tr('giao dịch')}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}
    </AdminPageFrame>
  );
}
