import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle, AlertTriangle, BarChart3, Clock, Users, Zap,
} from 'lucide-react';
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from 'recharts';
import { useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { useI18n } from '../../i18n/I18nContext';
import { useTheme } from '../../theme/themeContext';
import { useDateRange } from './useDateRange.js';
import AdminPageFrame from './AdminPageFrame.jsx';
import DateFilterBar from './DateFilterBar.jsx';
import GrowthBadge from './GrowthBadge.jsx';
import './Admin.css';

// Khung chú thích khi rê chuột vào một điểm của biểu đồ số bài theo ngày.
const SlideTrendTooltip = ({ active, payload }) => {
  const { tr } = useI18n();
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="trend-tooltip">
      <span>{point.displayDate}</span>
      <strong>{point.slides} {tr('bài')}</strong>
    </div>
  );
};

// Trang quản trị "Hoạt động người dùng": người dùng mới, số bài tạo, trung bình bài mỗi người, cảnh báo
// (người không hoạt động, gói sắp hết hạn, email chưa xác thực), biểu đồ theo ngày và top người dùng.
export default function AdminActivityPage() {
  const { tr } = useI18n();
  const { addToast } = useUIStore();
  const { theme } = useTheme();
  const range = useDateRange();
  const [loading, setLoading] = useState(true);
  const [usersDashboardData, setUsersDashboardData] = useState(null);

  // Màu trục và lưới của biểu đồ (thư viện biểu đồ không đọc được biến CSS nên lấy màu theo chủ đề).
  const chartInk = theme === 'light'
    ? { grid: 'rgba(47,58,78,0.1)', x: '#69758c', y: '#8a94a8' }
    : { grid: 'rgba(255,255,255,0.06)', x: 'rgba(255,255,255,0.55)', y: 'rgba(255,255,255,0.45)' };

  const dailySlides = usersDashboardData?.daily_slides_chart || [];
  const trendSlides = dailySlides.map((item) => ({
    date: item.date,
    displayDate: item.date ? item.date.split('-').reverse().slice(0, 2).join('/') : '',
    slides: Number(item.total_slides) || 0,
  }));
  const hasTrendData = trendSlides.some((item) => item.slides > 0);

  const load = useCallback(async (start, end) => {
    setLoading(true);
    try {
      const data = await adminService.getUsersDashboard(start, end);
      if (!data?.summary) throw new Error('Dữ liệu dashboard hoạt động không hợp lệ');
      setUsersDashboardData(data);
    } catch (error) {
      console.error('[AdminActivityPage] Gọi API Users Dashboard thất bại:', error);
      setUsersDashboardData(null);
      addToast(tr('Không thể tải dữ liệu project. Vui lòng kiểm tra document-service.'), 'error');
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
        <DateFilterBar range={range} onRefresh={() => load(range.startDate, range.endDate)} exportReport="users" />
      </div>

      {usersDashboardData && (
        <div className="dashboard-body">
          {/* System Warnings Banners */}
          {usersDashboardData.user_warnings && (
            <div className="warnings-container">
              <div className="warning-banner inactive">
                <AlertCircle size={18} />
                <div>
                  <strong>{usersDashboardData.user_warnings.inactive_users_30d ?? 0}</strong> {tr('người dùng không tạo bài nào trong khoảng đã chọn')}
                </div>
              </div>
              <div className="warning-banner expiring">
                <Clock size={18} />
                <div>
                  <strong>{usersDashboardData.user_warnings.package_expiring_3d ?? 0}</strong> {tr('gói cước sắp hết hạn trong 3 ngày tới')}
                </div>
              </div>
              <div className="warning-banner unverified">
                <AlertTriangle size={18} />
                <div>
                  <strong>{usersDashboardData.user_warnings.unverified_emails ?? 0}</strong> {tr('tài khoản chưa xác thực Email OTP')}
                </div>
              </div>
            </div>
          )}

          {/* Summary KPI Cards */}
          <div className="kpi-grid">
            <div className="kpi-card glass-panel">
              <div className="kpi-icon-wrap users">
                <Users size={20} />
              </div>
              <div className="kpi-info">
                <span className="kpi-label">{tr('Tổng người dùng mới')}</span>
                <div className="kpi-value-row">
                  <span className="kpi-value">{usersDashboardData.summary?.total_users?.current_value ?? 0}</span>
                  <GrowthBadge growth={usersDashboardData.summary?.total_users?.growth} current={usersDashboardData.summary?.total_users?.current_value} />
                </div>
                <span className="kpi-subtext">{tr('Kỳ trước:')} {usersDashboardData.summary?.total_users?.previous_value ?? 0} {tr('người')}</span>
              </div>
            </div>

            <div className="kpi-card glass-panel">
              <div className="kpi-icon-wrap slides">
                <Zap size={20} />
              </div>
              <div className="kpi-info">
                <span className="kpi-label">{tr('Tổng bài AI đã tạo')}</span>
                <div className="kpi-value-row">
                  <span className="kpi-value">{usersDashboardData.summary?.slides_generated?.current_value ?? 0}</span>
                  <GrowthBadge growth={usersDashboardData.summary?.slides_generated?.growth} current={usersDashboardData.summary?.slides_generated?.current_value} />
                </div>
                <span className="kpi-subtext">{tr('Kỳ trước:')} {usersDashboardData.summary?.slides_generated?.previous_value ?? 0} {tr('bài')}</span>
              </div>
            </div>

            <div className="kpi-card glass-panel">
              <div className="kpi-icon-wrap avg">
                <BarChart3 size={20} />
              </div>
              <div className="kpi-info">
                <span className="kpi-label">{tr('Trung bình bài / người dùng')}</span>
                <div className="kpi-value-row">
                  <span className="kpi-value">{usersDashboardData.summary?.average_slides_per_user?.current_value ?? 0}</span>
                  <GrowthBadge growth={usersDashboardData.summary?.average_slides_per_user?.growth} current={usersDashboardData.summary?.average_slides_per_user?.current_value} />
                </div>
                <span className="kpi-subtext">{tr('Kỳ trước:')} {usersDashboardData.summary?.average_slides_per_user?.previous_value ?? 0} {tr('bài/người')}</span>
              </div>
            </div>
          </div>

          {/* Charts & Top Users */}
          <div className="dashboard-stack">
            {/* Daily Slide Generation Chart */}
            <div className="panel-card glass-panel trend-panel">
              <div className="trend-panel-header">
                <h4 className="panel-title">{tr('Số bài tạo theo ngày')}</h4>
                <span className="trend-range-badge">{trendSlides.length ? `${trendSlides[0].displayDate} – ${trendSlides[trendSlides.length - 1].displayDate}` : ''}</span>
              </div>
              <div className="trend-chart-container">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trendSlides} margin={{ top: 12, right: 8, left: -20, bottom: 0 }}>
                    <defs>
                      <linearGradient id="slideTrendGradient" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#f72585" stopOpacity={0.5} />
                        <stop offset="100%" stopColor="#6c63ff" stopOpacity={0.03} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke={chartInk.grid} vertical={false} />
                    <XAxis
                      dataKey="displayDate"
                      axisLine={false}
                      tickLine={false}
                      tick={{ fill: chartInk.x, fontSize: 11 }}
                      minTickGap={16}
                      dy={8}
                    />
                    <YAxis
                      allowDecimals={false}
                      axisLine={false}
                      tickLine={false}
                      tick={{ fill: chartInk.y, fontSize: 11 }}
                      domain={[0, 'auto']}
                    />
                    <Tooltip content={<SlideTrendTooltip />} cursor={{ stroke: 'rgba(247,37,133,0.35)' }} />
                    <Area
                      type="monotone"
                      dataKey="slides"
                      stroke="#f72585"
                      strokeWidth={3}
                      fill="url(#slideTrendGradient)"
                      activeDot={{ r: 5, fill: '#f72585', stroke: '#fff', strokeWidth: 2 }}
                      dot={trendSlides.length <= 31 ? { r: 3, fill: '#6c63ff', stroke: '#f72585', strokeWidth: 1 } : false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
                {!hasTrendData && (
                  <div className="trend-empty-state">{tr('Chưa có bài nào được tạo trong khoảng đã chọn')}</div>
                )}
              </div>
            </div>

            {/* Top Active Users Leaderboard */}
            <div className="panel-card glass-panel">
              <h4 className="panel-title">{tr('Top Người Dùng Hoạt Động Năng Nổ Nhất')}</h4>
              <div className="table-wrap mini-table">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Email</th>
                      <th>{tr('Gói cước')}</th>
                      <th>{tr('Số bài')}</th>
                      <th>{tr('Tăng trưởng')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(usersDashboardData.top_active_users || []).map((u, idx) => (
                      <tr key={u.email || idx}>
                        <td><strong>{u.email}</strong></td>
                        <td>
                          <span className={`pkg-tag ${String(u.package_tier || 'free').toLowerCase()}`}>
                            {u.package_tier || 'FREE'}
                          </span>
                        </td>
                        <td className="num-cell"><strong>{u.slides_count}</strong> {tr('bài')}</td>
                        <td><GrowthBadge growth={u.growth} current={u.slides_count} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
    </AdminPageFrame>
  );
}
