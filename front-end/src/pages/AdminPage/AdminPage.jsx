import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { confirmDialog } from '../../services/dialogService';
import { useAuthStore, useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { 
  Users, ShieldAlert, Trash2,
  AlertTriangle, ShieldCheck, Loader2,
  TrendingUp, DollarSign, BarChart3, Activity,
  RefreshCw, Zap, AlertCircle,
  ArrowUpRight, ArrowDownRight, Sparkles, Clock, CreditCard
} from 'lucide-react';
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer,
  Tooltip, XAxis, YAxis
} from 'recharts';
import './AdminPage.css';
import { useI18n } from '../../i18n/I18nContext';

const toLocalDateInput = (date) => {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

const USER_STATUS_META = {
  0: { label: 'Mới tạo', className: 'created' },
  1: { label: 'Đã xác thực', className: 'verified' },
  2: { label: 'Hoạt động', className: 'active' },
  3: { label: 'Dừng sử dụng', className: 'deactivated' }
};

const getUserStatusMeta = (status) => {
  if (typeof status === 'number' || /^\d+$/.test(String(status ?? ''))) {
    return USER_STATUS_META[Number(status)] || { label: `Không xác định (${status})`, className: 'unknown' };
  }

  const normalized = String(status ?? '').toUpperCase();
  const byName = {
    CREATED: USER_STATUS_META[0],
    VERIFIED: USER_STATUS_META[1],
    ACTIVE: USER_STATUS_META[2],
    DEACTIVATED: USER_STATUS_META[3]
  };
  return byName[normalized] || { label: 'Không xác định', className: 'unknown' };
};

const PACKAGE_META = {
  FREE: { label: 'Gói Miễn Phí', className: 'free' },
  PRO: { label: 'Gói Chuyên Nghiệp', className: 'pro' },
  ULTRA: { label: 'Gói Vô Cực', className: 'ultra' }
};

const getPackageMeta = (packageCode) => {
  const normalized = String(packageCode ?? '').toUpperCase();
  return PACKAGE_META[normalized] || { label: 'Chưa xác định', className: 'unknown' };
};

const formatLastLogin = (lastLoginAt, locale, tr) => {
  if (!lastLoginAt) return tr('Chưa đăng nhập');
  const date = new Date(lastLoginAt);
  if (Number.isNaN(date.getTime())) return tr('Không hợp lệ');
  return new Intl.DateTimeFormat(locale, {
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit'
  }).format(date);
};

const SlideTrendTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="trend-tooltip">
      <span>{point.displayDate}</span>
      <strong>{point.slides} slide</strong>
    </div>
  );
};

export default function AdminPage() {
  const { tr, locale } = useI18n();
  const { user } = useAuthStore();
  const { addToast } = useUIStore();
  const navigate = useNavigate();

  const [activeTab, setActiveTab] = useState('revenue-stats');
  const [loading, setLoading] = useState(false);

  // Mặc định lọc từ đầu tháng hiện tại đến hôm nay.
  const [startDate, setStartDate] = useState(() => {
    const today = new Date();
    return toLocalDateInput(new Date(today.getFullYear(), today.getMonth(), 1));
  });
  const [endDate, setEndDate] = useState(() => toLocalDateInput(new Date()));

  // Dashboard Data States
  const [revenueData, setRevenueData] = useState(null);
  const [usersDashboardData, setUsersDashboardData] = useState(null);
  const dailySlides = usersDashboardData?.daily_slides_chart || [];
  const trendSlides = dailySlides.slice(-10).map(item => ({
    date: item.date,
    displayDate: item.date ? item.date.split('-').reverse().slice(0, 2).join('/') : '',
    slides: Number(item.total_slides) || 0
  }));
  const hasTrendData = trendSlides.some(item => item.slides > 0);

  // States for management tabs
  const [usersList, setUsersList] = useState([]);
  const [rolesList, setRolesList] = useState([]);
  const [permsList, setPermsList] = useState([]);
  const [, setAiConfigs] = useState([
    {
      roleCode: 'USER_FREE',
      configName: 'Gói Miễn Phí',
      language: 'Vietnamese',
      tone: 'Professional',
      maxProjectsPerDay: 3,
      minPagesPerProject: 5,
      maxPagesPerProject: 10
    },
    {
      roleCode: 'USER_PRO',
      configName: 'Gói Chuyên Nghiệp',
      language: 'Vietnamese',
      tone: 'Professional',
      maxProjectsPerDay: 20,
      minPagesPerProject: 5,
      maxPagesPerProject: 25
    }
  ]);

  // Privilege Check & Initial Load
  useEffect(() => {
    const isAdmin = user?.roles?.some(r => r.name === 'ADMIN' || r.code === 'ADMIN' || r.name === 'ROLE_ADMIN') || user?.email === 'admin@aislide.com';
    if (!isAdmin) {
      addToast(tr('Bạn không có quyền truy cập trang quản trị!'), 'error');
      navigate('/dashboard');
    } else {
      loadTabData();
    }
  }, [activeTab]);

  const loadTabData = async (customStart = startDate, customEnd = endDate) => {
    setLoading(true);
    try {
      if (activeTab === 'revenue-stats') {
        try {
          const data = await adminService.getRevenueDashboard(customStart, customEnd);
          if (data && data.summary) {
            setRevenueData(data);
          } else {
            throw new Error('Dữ liệu dashboard doanh thu không hợp lệ');
          }
        } catch (e) {
          console.error('[AdminPage] Gọi API Revenue Dashboard thất bại:', e);
          setRevenueData(null);
          addToast(tr('Không thể tải dữ liệu doanh thu. Vui lòng kiểm tra các service.'), 'error');
        }
      } else if (activeTab === 'user-stats') {
        try {
          const data = await adminService.getUsersDashboard(customStart, customEnd);
          if (data && data.summary) {
            setUsersDashboardData(data);
          } else {
            throw new Error('Dữ liệu dashboard hoạt động không hợp lệ');
          }
        } catch (e) {
          console.error('[AdminPage] Gọi API Users Dashboard thất bại:', e);
          setUsersDashboardData(null);
          addToast(tr('Không thể tải dữ liệu project. Vui lòng kiểm tra document-service.'), 'error');
        }
      } else if (activeTab === 'users') {
        const data = await adminService.getUsers(0, 100);
        if (data && (data.items || data.content)) {
          setUsersList(data.items || data.content || []);
        } else {
          setUsersList(getMockUsers());
        }
      } else if (activeTab === 'roles') {
        const rolesData = await adminService.getRoles();
        const permsData = await adminService.getPermissions();
        setRolesList(rolesData || getMockRoles());
        setPermsList(permsData || getMockPermissions());
      } else if (activeTab === 'configs') {
        try {
          const configs = await adminService.getAIConfigs();
          if (configs && configs.length > 0) {
            setAiConfigs(configs);
          }
        } catch {
          console.log('Sử dụng cấu hình mặc định cho gói AI');
        }
      }
    } catch (err) {
      console.error(err);
      if (activeTab === 'users') setUsersList(getMockUsers());
      if (activeTab === 'roles') {
        setRolesList(getMockRoles());
        setPermsList(getMockPermissions());
      }
    } finally {
      setLoading(false);
    }
  };

  // Quick Preset Date Selectors
  const handleApplyPreset = (days) => {
    const today = new Date();
    const end = toLocalDateInput(today);
    let start;
    if (days === 'year') {
      start = `${today.getFullYear()}-01-01`;
    } else if (days === 'month') {
      start = toLocalDateInput(new Date(today.getFullYear(), today.getMonth(), 1));
    } else {
      const d = new Date(today);
      d.setDate(d.getDate() - (days - 1));
      start = toLocalDateInput(d);
    }
    setStartDate(start);
    setEndDate(end);
    loadTabData(start, end);
  };

  const handleDeleteUser = async (userId) => {
    if (!(await confirmDialog({ title: tr('Xóa tài khoản'), message: tr('Bạn có chắc muốn xóa tài khoản này?'), confirmLabel: tr('Xóa'), danger: true }))) return;
    try {
      await adminService.deleteUser(userId);
      setUsersList(prev => prev.filter(u => u.id !== userId));
      addToast(tr('Xóa người dùng thành công'), 'success');
    } catch (err) {
      addToast(err.message || tr('Xóa người dùng thất bại'), 'error');
    }
  };

  // Helper formatting functions
  const formatCurrency = (amount, currency = 'VND') => {
    if (amount === undefined || amount === null) return '0';
    if (currency === 'VND') {
      return new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' }).format(amount);
    }
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(amount);
  };

  const renderGrowthBadge = (growth) => {
    const isPositive = growth >= 0;
    return (
      <span className={`growth-badge ${isPositive ? 'positive' : 'negative'}`}>
        {isPositive ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
        {Math.abs(growth)}%
      </span>
    );
  };

  return (
    <div className="admin-page page-enter" style={{ marginTop: 0, paddingTop: 12 }}>
      <div className="container" style={{ marginTop: 0, paddingTop: 0 }}>
        
        {/* Header */}
        <div className="admin-header" style={{ marginTop: 0, paddingTop: 0, marginBottom: 20 }}>
          <h1 className="admin-title" style={{ marginTop: 0, paddingTop: 0 }}>
            {tr('Hệ thống')} <span className="gradient-text">{tr('Quản trị Admin')}</span>
          </h1>
          <p className="admin-desc">{tr('Báo cáo doanh thu, chỉ số AI Usage, phân tích thành viên và phân quyền hệ thống')}</p>
        </div>

        <div className="admin-layout">
          {/* Left Sidebar Menu */}
          <div className="admin-sidebar">
            <div className="sidebar-group-title">{tr('BÁO CÁO THỐNG KÊ')}</div>
            <button 
              className={`admin-menu-btn ${activeTab === 'revenue-stats' ? 'active' : ''}`}
              onClick={() => setActiveTab('revenue-stats')}
            >
              <TrendingUp size={16} />
              <span>{tr('Doanh thu & Giao dịch')}</span>
            </button>
            <button 
              className={`admin-menu-btn ${activeTab === 'user-stats' ? 'active' : ''}`}
              onClick={() => setActiveTab('user-stats')}
            >
              <Activity size={16} />
              <span>{tr('Hoạt động & AI Usage')}</span>
            </button>

            <div className="sidebar-group-title" style={{ marginTop: 16 }}>{tr('QUẢN LÝ HỆ THỐNG')}</div>
            <button 
              className={`admin-menu-btn ${activeTab === 'users' ? 'active' : ''}`}
              onClick={() => setActiveTab('users')}
            >
              <Users size={16} />
              <span>{tr('Quản lý thành viên')}</span>
            </button>
            <button 
              className={`admin-menu-btn ${activeTab === 'roles' ? 'active' : ''}`}
              onClick={() => setActiveTab('roles')}
            >
              <ShieldAlert size={16} />
              <span>{tr('Vai trò & Quyền hạn')}</span>
            </button>
          </div>

          {/* Right Main Content */}
          <div className="admin-content-card">
            {loading && (
              <div className="admin-loading-overlay">
                <Loader2 className="spin" size={24} />
                <span>{tr('Đang tải dữ liệu báo cáo...')}</span>
              </div>
            )}

            {/* TAB 1: DASHBOARD DOANH THU & GIAO DỊCH */}
            {activeTab === 'revenue-stats' && (
              <div className="tab-pane">
                {/* Header & Date Filter */}
                <div className="pane-header-with-filter">
                  <div>
                    <h3>{tr('Báo cáo Doanh Thu & Giao Dịch')}</h3>
                    <p>{tr('Theo dõi doanh thu VNĐ/USD, số gói cước đang hoạt động và trạng thái giao dịch.')}</p>
                  </div>
                  <div className="date-filter-bar">
                    <div className="date-inputs">
                      <input 
                        type="date" 
                        value={startDate} 
                        onChange={(e) => setStartDate(e.target.value)} 
                        className="date-input"
                      />
                      <span>{tr('đến')}</span>
                      <input 
                        type="date" 
                        value={endDate} 
                        onChange={(e) => setEndDate(e.target.value)} 
                        className="date-input"
                      />
                    </div>
                    <div className="filter-presets">
                      <button className="preset-btn" onClick={() => handleApplyPreset(7)}>{tr('7 ngày')}</button>
                      <button className="preset-btn" onClick={() => handleApplyPreset('month')}>{tr('Tháng này')}</button>
                      <button className="preset-btn" onClick={() => handleApplyPreset('year')}>{tr('Năm nay')}</button>
                      <button className="refresh-btn" onClick={() => loadTabData(startDate, endDate)}>
                        <RefreshCw size={14} />
                      </button>
                    </div>
                  </div>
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
                            {renderGrowthBadge(revenueData.summary?.total_revenue_vnd?.growth ?? 0)}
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
                            {renderGrowthBadge(revenueData.summary?.total_revenue_usd?.growth ?? 0)}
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
                            {renderGrowthBadge(revenueData.summary?.active_subscriptions?.growth ?? 0)}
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
                          {(revenueData.package_distribution || []).map((pkg, idx) => {
                            const name = pkg.package_name || pkg.package_code || tr('Gói khác');
                            const count = pkg.count ?? pkg.total ?? 0;
                            const percent = pkg.percent ?? Math.min(100, count * 10);
                            const tagClass = name.toLowerCase().includes('pro') ? 'pro' : name.toLowerCase().includes('ultra') ? 'ultra' : 'free';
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
              </div>
            )}

            {/* TAB 2: DASHBOARD HOẠT ĐỘNG NGƯỜI DÙNG & AI USAGE */}
            {activeTab === 'user-stats' && (
              <div className="tab-pane">
                {/* Header & Date Filter */}
                <div className="pane-header-with-filter">
                  <div>
                    <h3>{tr('Báo cáo Hoạt Động Người Dùng & AI Usage')}</h3>
                    <p>{tr('Thống kê số lượng Slide tạo ra, tần suất sử dụng AI và cảnh báo hệ thống.')}</p>
                  </div>
                  <div className="date-filter-bar">
                    <div className="date-inputs">
                      <input 
                        type="date" 
                        value={startDate} 
                        onChange={(e) => setStartDate(e.target.value)} 
                        className="date-input"
                      />
                      <span>{tr('đến')}</span>
                      <input 
                        type="date" 
                        value={endDate} 
                        onChange={(e) => setEndDate(e.target.value)} 
                        className="date-input"
                      />
                    </div>
                    <div className="filter-presets">
                      <button className="preset-btn" onClick={() => handleApplyPreset(7)}>{tr('7 ngày')}</button>
                      <button className="preset-btn" onClick={() => handleApplyPreset('month')}>{tr('Tháng này')}</button>
                      <button className="preset-btn" onClick={() => handleApplyPreset('year')}>{tr('Năm nay')}</button>
                      <button className="refresh-btn" onClick={() => loadTabData(startDate, endDate)}>
                        <RefreshCw size={14} />
                      </button>
                    </div>
                  </div>
                </div>

                {usersDashboardData && (
                  <div className="dashboard-body">
                    {/* System Warnings Banners */}
                    {usersDashboardData.user_warnings && (
                      <div className="warnings-container">
                        <div className="warning-banner inactive">
                          <AlertCircle size={18} />
                          <div>
                            <strong>{usersDashboardData.user_warnings.inactive_users_30d ?? 0}</strong> {tr('người dùng không tạo slide trong khoảng đã chọn')}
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
                            {renderGrowthBadge(usersDashboardData.summary?.total_users?.growth ?? 0)}
                          </div>
                          <span className="kpi-subtext">{tr('Kỳ trước:')} {usersDashboardData.summary?.total_users?.previous_value ?? 0} {tr('người')}</span>
                        </div>
                      </div>

                      <div className="kpi-card glass-panel">
                        <div className="kpi-icon-wrap slides">
                          <Zap size={20} />
                        </div>
                        <div className="kpi-info">
                          <span className="kpi-label">{tr('Tổng Slide AI đã tạo')}</span>
                          <div className="kpi-value-row">
                            <span className="kpi-value">{usersDashboardData.summary?.slides_generated?.current_value ?? 0}</span>
                            {renderGrowthBadge(usersDashboardData.summary?.slides_generated?.growth ?? 0)}
                          </div>
                          <span className="kpi-subtext">{tr('Kỳ trước:')} {usersDashboardData.summary?.slides_generated?.previous_value ?? 0} slide</span>
                        </div>
                      </div>

                      <div className="kpi-card glass-panel">
                        <div className="kpi-icon-wrap avg">
                          <BarChart3 size={20} />
                        </div>
                        <div className="kpi-info">
                          <span className="kpi-label">{tr('Trung bình Slide / Người dùng')}</span>
                          <div className="kpi-value-row">
                            <span className="kpi-value">{usersDashboardData.summary?.average_slides_per_user?.current_value ?? 0}</span>
                            {renderGrowthBadge(usersDashboardData.summary?.average_slides_per_user?.growth ?? 0)}
                          </div>
                          <span className="kpi-subtext">{tr('Kỳ trước:')} {usersDashboardData.summary?.average_slides_per_user?.previous_value ?? 0} slide/user</span>
                        </div>
                      </div>
                    </div>

                    {/* Charts & Top Users */}
                    <div className="dashboard-grid-2">
                      {/* Daily Slide Generation Chart */}
                      <div className="panel-card glass-panel trend-panel">
                        <div className="trend-panel-header">
                          <h4 className="panel-title">{tr('Xu hướng tạo Slide theo ngày')}</h4>
                          <span className="trend-range-badge">{tr('10 ngày gần nhất')}</span>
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
                              <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                              <XAxis
                                dataKey="displayDate"
                                axisLine={false}
                                tickLine={false}
                                tick={{ fill: 'rgba(255,255,255,0.46)', fontSize: 11 }}
                                dy={8}
                              />
                              <YAxis
                                allowDecimals={false}
                                axisLine={false}
                                tickLine={false}
                                tick={{ fill: 'rgba(255,255,255,0.38)', fontSize: 11 }}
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
                                dot={{ r: 3, fill: '#6c63ff', stroke: '#f72585', strokeWidth: 1 }}
                              />
                            </AreaChart>
                          </ResponsiveContainer>
                          {!hasTrendData && (
                            <div className="trend-empty-state">{tr('Chưa có slide được tạo trong 10 ngày gần nhất')}</div>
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
                                <th>{tr('Số Slide')}</th>
                                <th>{tr('Tăng trưởng')}</th>
                              </tr>
                            </thead>
                            <tbody>
                              {(usersDashboardData.top_active_users || []).map((u, idx) => (
                                <tr key={u.email || idx}>
                                  <td><strong>{u.email}</strong></td>
                                  <td>
                                    <span className={`pkg-tag ${u.package_tier?.toLowerCase()}`}>
                                      {u.package_tier || 'FREE'}
                                    </span>
                                  </td>
                                  <td><strong>{u.slides_count}</strong> slide</td>
                                  <td>{renderGrowthBadge(u.growth ?? 0)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* TAB: QUẢN LÝ THÀNH VIÊN */}
            {activeTab === 'users' && (
              <div className="tab-pane">
                <div className="pane-header">
                  <h3>{tr('Quản lý thành viên hệ thống')}</h3>
                  <p>{tr('Xem danh sách tài khoản đăng ký, lịch sử đăng nhập cuối và thu hồi/xóa tài khoản.')}</p>
                </div>

                <div className="table-wrap">
                  <table className="admin-table members-table">
                    <thead>
                      <tr>
                        <th>{tr('Tên người dùng')}</th>
                        <th>Email</th>
                        <th>{tr('Gói cước')}</th>
                        <th>{tr('Trạng thái')}</th>
                        <th>{tr('Đăng nhập gần nhất')}</th>
                        <th>{tr('Thao tác')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {usersList.map(u => {
                        const statusMeta = getUserStatusMeta(u.status);
                        const packageMeta = getPackageMeta(u.packageCode);
                        return (
                        <tr key={u.id}>
                          <td><strong>{u.profile?.fullName || u.fullName || u.username || 'N/A'}</strong></td>
                          <td>{u.email}</td>
                          <td>
                            <span className={`role-badge ${packageMeta.className}`}>
                              {tr(packageMeta.label)}
                            </span>
                          </td>
                          <td>
                            <span className={`status-dot ${statusMeta.className}`}>
                              {tr(statusMeta.label)}
                            </span>
                          </td>
                          <td className="last-login-cell">{formatLastLogin(u.lastLoginAt, locale, tr)}</td>
                          <td>
                            <button 
                              className="btn btn-ghost btn-xs danger-hover"
                              onClick={() => handleDeleteUser(u.id)}
                              disabled={u.email === user?.email}
                            >
                              <Trash2 size={13} />
                            </button>
                          </td>
                        </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* TAB: VAI TRÒ & QUYỀN HẠN */}
            {activeTab === 'roles' && (
              <div className="tab-pane">
                <div className="pane-header">
                  <h3>{tr('Phân quyền chức năng (RBAC)')}</h3>
                  <p>{tr('Xem và tùy chọn các quyền hạn chi tiết gắn với từng nhóm vai trò thành viên.')}</p>
                </div>

                <div className="rbac-grid">
                  <div className="rbac-section">
                    <h4>{tr('Danh sách Quyền (Permissions)')}</h4>
                    <div className="rbac-list">
                      {permsList.map(p => (
                        <div key={p.name || p.code} className="rbac-item">
                          <ShieldCheck size={14} className="doc-icon-color" />
                          <div>
                            <strong>{p.name || p.code}</strong>
                            <span>{p.description || tr('Không có mô tả')}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="rbac-section">
                    <h4>{tr('Vai trò (Roles)')}</h4>
                    <div className="rbac-list">
                      {rolesList.map(r => (
                        <div key={r.name || r.code} className="rbac-item card-style">
                          <div>
                            <strong>🔑 {r.name || r.code}</strong>
                            <span>{r.description || tr('Không có mô tả')}</span>
                            <div className="rbac-badge-list">
                              {(r.permissions || []).map(p => (
                                <span key={p.name || p.code} className="rbac-tag">{p.name || p.code}</span>
                              ))}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            )}

          </div>
        </div>

      </div>
    </div>
  );
}

function getMockUsers() {
  return [
    { id: 'u1', email: 'admin@aislide.com', fullName: 'Hệ Thống Admin', status: 'ACTIVE', roles: [{ code: 'ADMIN', name: 'ADMIN' }] },
    { id: 'u2', email: 'chuthanglsz@gmail.com', fullName: 'Chu Thắng', status: 'ACTIVE', roles: [{ code: 'USER_FREE', name: 'USER_FREE' }] },
    { id: 'u3', email: 'userpro@example.com', fullName: 'Trần Văn Pro', status: 'ACTIVE', roles: [{ code: 'USER_PRO', name: 'USER_PRO' }] },
    { id: 'u4', email: 'banneduser@example.com', fullName: 'Tài Khoản Spamer', status: 'BANNED', roles: [{ code: 'USER_FREE', name: 'USER_FREE' }] }
  ];
}

function getMockRoles() {
  return [
    { 
      code: 'ADMIN', 
      name: 'ADMIN', 
      description: 'Quản trị viên toàn quyền hệ thống', 
      permissions: [{ code: 'EXPORT_PPTX' }, { code: 'EXPORT_PDF' }, { code: 'GEN_IMAGE_FLUX' }, { code: 'SYNC_AI_CONFIGS' }] 
    },
    { 
      code: 'USER_PRO', 
      name: 'USER_PRO', 
      description: 'Thành viên gói chuyên nghiệp trả phí', 
      permissions: [{ code: 'EXPORT_PPTX' }, { code: 'EXPORT_PDF' }, { code: 'GEN_IMAGE_FLUX' }] 
    },
    { 
      code: 'USER_FREE', 
      name: 'USER_FREE', 
      description: 'Thành viên dùng thử miễn phí mặc định', 
      permissions: [{ code: 'EXPORT_PDF' }] 
    }
  ];
}

function getMockPermissions() {
  return [
    { code: 'EXPORT_PPTX', name: 'Xuất slide PPTX', description: 'Cho phép xuất tệp PowerPoint vật lý về máy' },
    { code: 'EXPORT_PDF', name: 'Xuất slide PDF', description: 'Cho phép convert slide sang file PDF' },
    { code: 'GEN_IMAGE_FLUX', name: 'Sinh ảnh minh họa', description: 'Quyền tạo ảnh minh họa cho bài trình chiếu' },
    { code: 'SYNC_AI_CONFIGS', name: 'Đồng bộ cấu hình', description: 'Thay đổi giới hạn tạo slide của các gói cước' }
  ];
}
