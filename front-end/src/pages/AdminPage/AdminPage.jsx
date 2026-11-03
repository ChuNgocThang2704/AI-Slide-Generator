import { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { confirmDialog } from '../../services/dialogService';
import { useAuthStore, useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { 
  Users, Trash2, Eye, Pencil, Plus, X, Save, Search, RotateCcw, ChevronLeft, ChevronRight,
  AlertTriangle, Loader2,
  TrendingUp, DollarSign, BarChart3, Activity,
  RefreshCw, Zap, AlertCircle,
  ArrowUpRight, ArrowDownRight, Sparkles, Clock, CreditCard, LayoutDashboard
} from 'lucide-react';
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer,
  Tooltip, XAxis, YAxis
} from 'recharts';
import './AdminPage.css';
import { useI18n } from '../../i18n/I18nContext';
import { useTheme } from '../../theme/ThemeContext';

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

// The package a row is about, from its code or its Vietnamese name ("Gói Vô Cực - Hàng năm").
const packageTone = (value) => {
  const text = String(value || '').toLowerCase();
  if (/ultra|vô cực/.test(text)) return 'ultra';
  if (/pro|chuyên nghiệp/.test(text)) return 'pro';
  return 'free';
};

const roleNamesOf = (member) => (member?.roles || []).map((role) => role?.name || role?.code).filter(Boolean);
const isAdminMember = (member) => roleNamesOf(member).some((name) => name === 'ADMIN' || name === 'ROLE_ADMIN');
const planRoleOf = (member) => roleNamesOf(member).find((name) => /^USER_(FREE|PRO|ULTRA)$/.test(name)) || 'USER_FREE';

const emptyUserForm = {
  fullName: '', email: '', password: '', phoneNumber: '', dateOfBirth: '', avatarUrl: '',
  status: 2, emailVerified: true, planRole: 'USER_FREE', isAdmin: false
};

const initialUserFilters = {
  page: 0,
  size: 10,
  search: '',
  status: '',
  role: ''
};

const paginationOf = (data, fallback) => ({
  page: data?.page ?? fallback.page,
  size: data?.size ?? fallback.size,
  totalElements: data?.totalElements ?? 0,
  totalPages: data?.totalPages ?? 0
});

const formatLastLogin = (lastLoginAt, locale, tr) => {
  if (!lastLoginAt) return tr('Chưa đăng nhập');
  const date = new Date(lastLoginAt);
  if (Number.isNaN(date.getTime())) return tr('Không hợp lệ');
  return new Intl.DateTimeFormat(locale, {
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit'
  }).format(date);
};

const ADMIN_TABS = [
  { id: 'revenue-stats', label: 'Doanh thu & Giao dịch', icon: TrendingUp },
  { id: 'user-stats', label: 'Hoạt động & AI Usage', icon: Activity },
  { id: 'users', label: 'Quản lý thành viên', icon: Users },
  { id: 'packages', label: 'Giá gói cước', icon: CreditCard },
];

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
  const { theme } = useTheme();
  // Axis and grid ink for the chart, which cannot read CSS variables.
  const chartInk = theme === 'light'
    ? { grid: 'rgba(47,58,78,0.1)', x: '#69758c', y: '#8a94a8' }
    : { grid: 'rgba(255,255,255,0.06)', x: 'rgba(255,255,255,0.55)', y: 'rgba(255,255,255,0.45)' };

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
  const [userFilters, setUserFilters] = useState(initialUserFilters);
  const userFiltersRef = useRef(initialUserFilters);
  const [usersPagination, setUsersPagination] = useState({ page: 0, size: 10, totalElements: 0, totalPages: 0 });
  const [userDialog, setUserDialog] = useState(null);
  const [userForm, setUserForm] = useState(emptyUserForm);
  const [userDialogLoading, setUserDialogLoading] = useState(false);
  const [userSaving, setUserSaving] = useState(false);
  const [packages, setPackages] = useState([]);
  const [packageDialog, setPackageDialog] = useState(null);
  const [packageForm, setPackageForm] = useState({ priceVnd: '', priceUsd: '' });
  const [packageSaving, setPackageSaving] = useState(false);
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

  const loadTabData = useCallback(async (customStart = startDate, customEnd = endDate) => {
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
        const data = await adminService.getUsers(userFiltersRef.current);
        if (data && (data.items || data.content)) {
          setUsersList(data.items || data.content || []);
          setUsersPagination(paginationOf(data, userFiltersRef.current));
        } else {
          setUsersList(getMockUsers());
        }
      } else if (activeTab === 'packages') {
        setPackages(await adminService.getSubscriptionPackages());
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
    } finally {
      setLoading(false);
    }
  }, [activeTab, addToast, endDate, startDate, tr]);

  // Privilege Check & Initial Load
  useEffect(() => {
    const isAdmin = user?.roles?.some(r => r.name === 'ADMIN' || r.code === 'ADMIN' || r.name === 'ROLE_ADMIN') || user?.email === 'admin@aislide.com';
    if (!isAdmin) {
      addToast(tr('Bạn không có quyền truy cập trang quản trị!'), 'error');
      navigate('/dashboard');
      return undefined;
    }
    const timer = window.setTimeout(() => void loadTabData(), 0);
    return () => window.clearTimeout(timer);
  }, [addToast, loadTabData, navigate, tr, user]);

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

  const [roleSavingId, setRoleSavingId] = useState(null);
  const adminCount = usersList.filter(isAdminMember).length;

  // Admin is added to or removed from the member's roles; their plan role (USER_FREE/PRO/ULTRA) stays.
  const handleRoleChange = async (member, makeAdmin) => {
    if (isAdminMember(member) === makeAdmin) return;
    const name = member.profile?.fullName || member.fullName || member.username || member.email;
    const confirmed = await confirmDialog({
      title: makeAdmin ? tr('Cấp quyền Admin') : tr('Chuyển về User'),
      message: makeAdmin
        ? tr('{{name}} sẽ vào được trang quản trị (doanh thu, danh sách và xoá thành viên). Có hiệu lực từ lần đăng nhập tiếp theo của họ.', { name })
        : tr('{{name}} sẽ không vào được trang quản trị nữa. Có hiệu lực từ lần đăng nhập tiếp theo của họ.', { name }),
      confirmLabel: makeAdmin ? tr('Cấp quyền Admin') : tr('Chuyển về User'),
      danger: !makeAdmin,
    });
    if (!confirmed) return;
    const others = roleNamesOf(member).filter((role) => role !== 'ADMIN' && role !== 'ROLE_ADMIN');
    const roles = makeAdmin ? [...others, 'ADMIN'] : (others.length ? others : ['USER_FREE']);
    setRoleSavingId(member.id);
    try {
      const updated = await adminService.updateUserRoles(member.id, roles);
      const nextRoles = updated?.roles ? [...updated.roles] : roles.map((role) => ({ name: role }));
      setUsersList((current) => current.map((item) => (item.id === member.id ? { ...item, roles: nextRoles } : item)));
      addToast(makeAdmin ? tr('Đã cấp quyền Admin') : tr('Đã chuyển về User'), 'success');
    } catch (err) {
      addToast(err.message || tr('Không đổi được vai trò'), 'error');
    } finally {
      setRoleSavingId(null);
    }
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

  const loadUsersPage = async (filters) => {
    const nextFilters = { ...userFiltersRef.current, ...filters };
    userFiltersRef.current = nextFilters;
    setUserFilters(nextFilters);
    setLoading(true);
    try {
      const data = await adminService.getUsers(nextFilters);
      setUsersList(data?.items || data?.content || []);
      setUsersPagination(paginationOf(data, nextFilters));
    } catch (err) {
      addToast(err.message || tr('Không thể tải danh sách người dùng'), 'error');
    } finally {
      setLoading(false);
    }
  };

  const updateUserFilter = ({ target: { name, value } }) =>
    setUserFilters((current) => ({ ...current, [name]: value }));
  const applyUserFilters = (patch = {}) =>
    void loadUsersPage({ ...userFilters, ...patch, page: 0 });

  const mapMemberToForm = (member) => ({
    fullName: member.profile?.fullName || member.fullName || '',
    email: member.email || '',
    password: '',
    phoneNumber: member.profile?.phoneNumber || '',
    dateOfBirth: member.profile?.dateOfBirth || '',
    avatarUrl: member.profile?.avatarUrl || '',
    status: Number(member.status ?? 2),
    emailVerified: Boolean(member.emailVerified),
    planRole: planRoleOf(member),
    isAdmin: isAdminMember(member)
  });

  const openCreateUser = () => {
    setUserForm({ ...emptyUserForm });
    setUserDialog({ mode: 'create', member: null });
  };

  const openUser = async (member, mode) => {
    setUserDialog({ mode, member });
    setUserForm(mapMemberToForm(member));
    setUserDialogLoading(true);
    try {
      const detail = await adminService.getUser(member.id);
      const enriched = { ...detail, packageCode: member.packageCode };
      setUserDialog({ mode, member: enriched });
      setUserForm(mapMemberToForm(enriched));
    } catch (err) {
      addToast(err.message || tr('Không thể tải chi tiết người dùng'), 'error');
      setUserDialog(null);
    } finally {
      setUserDialogLoading(false);
    }
  };

  const handleUserField = (event) => {
    const { name, value, type, checked } = event.target;
    setUserForm((current) => ({ ...current, [name]: type === 'checkbox' ? checked : value }));
  };

  const handleSaveUser = async (event) => {
    event.preventDefault();
    if (!userForm.fullName.trim() || !userForm.email.trim()) {
      addToast(tr('Họ tên và email là bắt buộc'), 'error');
      return;
    }
    if (userDialog.mode === 'create' && userForm.password.length < 6) {
      addToast(tr('Mật khẩu phải có ít nhất 6 ký tự'), 'error');
      return;
    }
    if (userDialog.mode === 'edit' && userForm.password && userForm.password.length < 6) {
      addToast(tr('Mật khẩu mới phải có ít nhất 6 ký tự'), 'error');
      return;
    }

    const payload = {
      fullName: userForm.fullName.trim(),
      email: userForm.email.trim(),
      phoneNumber: userForm.phoneNumber.trim() || null,
      dateOfBirth: userForm.dateOfBirth || null,
      avatarUrl: userForm.avatarUrl.trim() || null,
      status: Number(userForm.status),
      emailVerified: userForm.emailVerified,
      // Package tiers are managed by subscription/payment flows, not by user administration.
      roles: [userForm.planRole, ...(userForm.isAdmin ? ['ADMIN'] : [])]
    };
    if (userForm.password) payload.password = userForm.password;

    setUserSaving(true);
    try {
      if (userDialog.mode === 'create') {
        const created = await adminService.createUser(payload);
        setUsersList((current) => [{ ...created, packageCode: 'FREE' }, ...current]);
        addToast(tr('Thêm người dùng thành công'), 'success');
      } else {
        const updated = await adminService.updateUser(userDialog.member.id, payload);
        setUsersList((current) => current.map((item) => item.id === updated.id
          ? { ...item, ...updated, packageCode: item.packageCode }
          : item));
        addToast(tr('Cập nhật người dùng thành công'), 'success');
      }
      setUserDialog(null);
    } catch (err) {
      addToast(err.message || tr('Không thể lưu người dùng'), 'error');
    } finally {
      setUserSaving(false);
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

  const openPackagePriceEditor = (subscriptionPackage) => {
    setPackageDialog(subscriptionPackage);
    setPackageForm({
      priceVnd: String(subscriptionPackage.priceVnd ?? ''),
      priceUsd: String(subscriptionPackage.priceUsd ?? '')
    });
  };

  const handleSavePackagePrice = async (event) => {
    event.preventDefault();
    const priceVnd = Number(packageForm.priceVnd);
    const priceUsd = Number(packageForm.priceUsd);
    if (!Number.isFinite(priceVnd) || !Number.isFinite(priceUsd) || priceVnd < 0 || priceUsd < 0) {
      addToast(tr('Giá phải là số không âm'), 'error');
      return;
    }

    setPackageSaving(true);
    try {
      // Keep package identity, content and billing cycle unchanged; only prices are editable here.
      const updated = await adminService.updateSubscriptionPackage(packageDialog.id, {
        name: packageDialog.name,
        description: packageDialog.description,
        billingCycle: packageDialog.billingCycle,
        priceVnd,
        priceUsd
      });
      setPackages((current) => current.map((item) => item.id === updated.id ? updated : item));
      setPackageDialog(null);
      addToast(tr('Đã cập nhật giá gói'), 'success');
    } catch (err) {
      addToast(err.message || tr('Không thể cập nhật giá gói'), 'error');
    } finally {
      setPackageSaving(false);
    }
  };

  const dateFilter = (
    <div className="date-filter-bar">
      <div className="date-inputs">
        <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="date-input" aria-label={tr('Từ ngày')} />
        <span>{tr('đến')}</span>
        <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="date-input" aria-label={tr('Đến ngày')} />
      </div>
      <div className="filter-presets">
        <button type="button" className="preset-btn" onClick={() => handleApplyPreset(7)}>{tr('7 ngày')}</button>
        <button type="button" className="preset-btn" onClick={() => handleApplyPreset('month')}>{tr('Tháng này')}</button>
        <button type="button" className="preset-btn" onClick={() => handleApplyPreset('year')}>{tr('Năm nay')}</button>
        <button type="button" className="refresh-btn" onClick={() => loadTabData(startDate, endDate)} title={tr('Tải lại')} aria-label={tr('Tải lại')}>
          <RefreshCw size={14} />
        </button>
      </div>
    </div>
  );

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
    <div className="admin-page page-enter">
      <div className="admin-inner">
        
        <header className="admin-header">
          <span className="admin-heading-icon"><LayoutDashboard size={20} /></span>
          <div>
            <h1 className="admin-title">{tr('Quản trị hệ thống')}</h1>
            <p className="admin-desc">{tr('Báo cáo doanh thu, chỉ số AI Usage và quản lý thành viên')}</p>
          </div>
        </header>

        <nav className="admin-tabs" aria-label={tr('Mục quản trị')}>
          {ADMIN_TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              className={`admin-tab${activeTab === id ? ' active' : ''}`}
              aria-current={activeTab === id ? 'page' : undefined}
              onClick={() => setActiveTab(id)}
            >
              <Icon size={15} /> {tr(label)}
            </button>
          ))}
        </nav>

        <div className="admin-layout">
          <div className="admin-content">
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
                  {dateFilter}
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
                  {dateFilter}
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
                    <div className="dashboard-stack">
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
                              <CartesianGrid stroke={chartInk.grid} vertical={false} />
                              <XAxis
                                dataKey="displayDate"
                                axisLine={false}
                                tickLine={false}
                                tick={{ fill: chartInk.x, fontSize: 11 }}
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
                                    <span className={`pkg-tag ${String(u.package_tier || 'free').toLowerCase()}`}>
                                      {u.package_tier || 'FREE'}
                                    </span>
                                  </td>
                                  <td className="num-cell"><strong>{u.slides_count}</strong> slide</td>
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
                <div className="pane-header member-pane-header">
                  <div>
                    <h3>{tr('Quản lý thành viên hệ thống')}</h3>
                    <p>{tr('Xem chi tiết, thêm mới, cập nhật và thu hồi tài khoản người dùng.')}</p>
                  </div>
                  <button type="button" className="admin-primary-btn" onClick={openCreateUser}>
                    <Plus size={15} /> {tr('Thêm người dùng')}
                  </button>
                </div>

                <form className="member-filter-bar" onSubmit={(event) => { event.preventDefault(); applyUserFilters(); }}>
                  <label className="member-search-field">
                    <Search size={15} />
                    <input name="search" value={userFilters.search} onChange={updateUserFilter} placeholder={tr('Tìm theo tên hoặc email')} aria-label={tr('Tìm theo tên hoặc email')} />
                  </label>
                  <select name="status" value={userFilters.status} onChange={updateUserFilter} aria-label={tr('Lọc theo trạng thái')}>
                    <option value="">{tr('Tất cả trạng thái')}</option>
                    {Object.entries(USER_STATUS_META).map(([value, meta]) => <option key={value} value={value}>{tr(meta.label)}</option>)}
                  </select>
                  <select name="role" value={userFilters.role} onChange={updateUserFilter} aria-label={tr('Lọc theo vai trò')}>
                    <option value="">{tr('Tất cả vai trò')}</option>
                    <option value="USER">User</option>
                    <option value="ADMIN">Admin</option>
                  </select>
                  <button type="submit" className="admin-primary-btn"><Search size={14} /> {tr('Áp dụng')}</button>
                  <button type="button" className="admin-secondary-btn" onClick={() => void loadUsersPage(initialUserFilters)}><RotateCcw size={14} /> {tr('Đặt lại')}</button>
                </form>

                <div className="table-wrap">
                  <table className="admin-table members-table">
                    <thead>
                      <tr>
                        <th>{tr('Tên người dùng')}</th>
                        <th>Email</th>
                        <th>{tr('Vai trò')}</th>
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
                            {(() => {
                              const admin = isAdminMember(u);
                              const self = u.email === user?.email;
                              const lastAdmin = admin && adminCount <= 1;
                              const locked = roleSavingId === u.id || self || lastAdmin;
                              const hint = self ? tr('Không thể tự đổi vai trò của chính mình')
                                : lastAdmin ? tr('Cần giữ ít nhất một Admin') : undefined;
                              return (
                                <div className={`role-switch${roleSavingId === u.id ? ' saving' : ''}`} role="group" aria-label={tr('Vai trò')} title={hint}>
                                  <button type="button" className={admin ? '' : 'active'} aria-pressed={!admin} disabled={locked || !admin} onClick={() => handleRoleChange(u, false)}>User</button>
                                  <button type="button" className={admin ? 'active admin' : ''} aria-pressed={admin} disabled={locked || admin} onClick={() => handleRoleChange(u, true)}>Admin</button>
                                </div>
                              );
                            })()}
                          </td>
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
                            <div className="member-actions">
                            <button type="button" className="admin-icon-btn" onClick={() => openUser(u, 'view')} title={tr('Xem chi tiết')} aria-label={`${tr('Xem chi tiết')} ${u.email}`}>
                              <Eye size={14} />
                            </button>
                            <button type="button" className="admin-icon-btn" onClick={() => openUser(u, 'edit')} title={tr('Chỉnh sửa')} aria-label={`${tr('Chỉnh sửa')} ${u.email}`}>
                              <Pencil size={14} />
                            </button>
                            <button
                              type="button"
                              className="admin-icon-btn danger"
                              onClick={() => handleDeleteUser(u.id)}
                              disabled={u.email === user?.email}
                              title={tr('Xóa tài khoản')}
                              aria-label={`${tr('Xóa tài khoản')} ${u.email}`}
                            >
                              <Trash2 size={13} />
                            </button>
                            </div>
                          </td>
                        </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                <div className="member-pagination">
                  <div>
                    {tr('Hiển thị')} <strong>{usersList.length}</strong> / <strong>{usersPagination.totalElements}</strong> {tr('người dùng')}
                  </div>
                  <div className="member-page-controls">
                    <label>{tr('Số dòng')}<select value={userFilters.size} onChange={({ target }) => applyUserFilters({ size: Number(target.value) })}><option value="10">10</option><option value="20">20</option><option value="50">50</option></select></label>
                    <button type="button" className="admin-icon-btn" onClick={() => void loadUsersPage({ page: usersPagination.page - 1 })} disabled={usersPagination.page <= 0} aria-label={tr('Trang trước')}><ChevronLeft size={16} /></button>
                    <span>{tr('Trang')} <strong>{usersPagination.totalPages ? usersPagination.page + 1 : 0}</strong> / <strong>{usersPagination.totalPages}</strong></span>
                    <button type="button" className="admin-icon-btn" onClick={() => void loadUsersPage({ page: usersPagination.page + 1 })} disabled={usersPagination.page + 1 >= usersPagination.totalPages} aria-label={tr('Trang sau')}><ChevronRight size={16} /></button>
                  </div>
                </div>
              </div>
            )}

            {activeTab === 'packages' && (
              <div className="tab-pane">
                <div className="pane-header member-pane-header">
                  <div>
                    <h3>{tr('Giá gói cước')}</h3>
                    <p>{tr('Chỉ cập nhật giá hiển thị và giá thanh toán. Tên, mô tả và quyền lợi của gói được giữ cố định.')}</p>
                  </div>
                </div>
                <div className="table-wrap">
                  <table className="admin-table members-table">
                    <thead>
                      <tr>
                        <th>{tr('Gói')}</th>
                        <th>{tr('Chu kỳ')}</th>
                        <th>{tr('Giá VNĐ')}</th>
                        <th>{tr('Giá USD')}</th>
                        <th>{tr('Thao tác')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {packages.map((subscriptionPackage) => (
                        <tr key={subscriptionPackage.id}>
                          <td><strong>{subscriptionPackage.name || subscriptionPackage.code}</strong></td>
                          <td>{Number(subscriptionPackage.billingCycle) === 1 ? tr('Hằng năm') : tr('Hằng tháng')}</td>
                          <td>{formatCurrency(subscriptionPackage.priceVnd, 'VND')}</td>
                          <td>{formatCurrency(subscriptionPackage.priceUsd, 'USD')}</td>
                          <td>
                            <button type="button" className="admin-icon-btn" onClick={() => openPackagePriceEditor(subscriptionPackage)} title={tr('Sửa giá')} aria-label={`${tr('Sửa giá')} ${subscriptionPackage.name || subscriptionPackage.code}`}>
                              <Pencil size={14} />
                            </button>
                          </td>
                        </tr>
                      ))}
                      {!loading && packages.length === 0 && (
                        <tr><td colSpan="5">{tr('Chưa có gói cước')}</td></tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {userDialog && (
              <div className="admin-modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && !userSaving && setUserDialog(null)}>
                <section className="admin-user-modal" role="dialog" aria-modal="true" aria-labelledby="admin-user-dialog-title">
                  <header className="admin-modal-header">
                    <div>
                      <h3 id="admin-user-dialog-title">
                        {tr(userDialog.mode === 'create' ? 'Thêm người dùng' : userDialog.mode === 'edit' ? 'Cập nhật người dùng' : 'Chi tiết người dùng')}
                      </h3>
                      <p>{userDialog.member?.email || tr('Tạo tài khoản mới trong hệ thống')}</p>
                    </div>
                    <button type="button" className="admin-icon-btn" onClick={() => setUserDialog(null)} disabled={userSaving} aria-label={tr('Đóng')}><X size={18} /></button>
                  </header>

                  {userDialogLoading ? (
                    <div className="admin-modal-loading"><Loader2 className="spin" size={24} /> {tr('Đang tải thông tin...')}</div>
                  ) : (
                    <form onSubmit={handleSaveUser}>
                      <div className="admin-user-form">
                        <label><span>{tr('Họ và tên')} *</span><input name="fullName" value={userForm.fullName} onChange={handleUserField} disabled={userDialog.mode === 'view'} required maxLength={100} /></label>
                        <label><span>Email *</span><input type="email" name="email" value={userForm.email} onChange={handleUserField} disabled={userDialog.mode === 'view'} required /></label>
                        {userDialog.mode !== 'view' && <label><span>{tr(userDialog.mode === 'create' ? 'Mật khẩu *' : 'Mật khẩu mới')}</span><input type="password" name="password" value={userForm.password} onChange={handleUserField} required={userDialog.mode === 'create'} minLength={6} placeholder={userDialog.mode === 'edit' ? tr('Để trống nếu không đổi') : ''} /></label>}
                        <label><span>{tr('Số điện thoại')}</span><input name="phoneNumber" value={userForm.phoneNumber} onChange={handleUserField} disabled={userDialog.mode === 'view'} /></label>
                        <label><span>{tr('Ngày sinh')}</span><input type="date" name="dateOfBirth" value={userForm.dateOfBirth} onChange={handleUserField} disabled={userDialog.mode === 'view'} /></label>
                        <label><span>{tr('Trạng thái')}</span><select name="status" value={userForm.status} onChange={handleUserField} disabled={userDialog.mode === 'view'}>{Object.entries(USER_STATUS_META).map(([value, meta]) => <option key={value} value={value}>{tr(meta.label)}</option>)}</select></label>
                        <label className="admin-check-field"><input type="checkbox" name="emailVerified" checked={userForm.emailVerified} onChange={handleUserField} disabled={userDialog.mode === 'view'} /><span>{tr('Email đã xác thực')}</span></label>
                        <label className="admin-check-field"><input type="checkbox" name="isAdmin" checked={userForm.isAdmin} onChange={handleUserField} disabled={userDialog.mode === 'view' || userDialog.member?.email === user?.email} /><span>{tr('Quyền quản trị viên')}</span></label>
                      </div>

                      {userDialog.member && <div className="admin-user-meta"><span>{tr('Tên đăng nhập')}: {userDialog.member.username || '—'}</span><span>{tr('Gói cước')}: {tr(getPackageMeta(userDialog.member.packageCode).label)}</span><span>{tr('Đăng nhập gần nhất')}: {formatLastLogin(userDialog.member.lastLoginAt, locale, tr)}</span></div>}

                      <footer className="admin-modal-footer">
                        <button type="button" className="admin-secondary-btn" onClick={() => setUserDialog(null)} disabled={userSaving}>{tr(userDialog.mode === 'view' ? 'Đóng' : 'Hủy')}</button>
                        {userDialog.mode !== 'view' && <button type="submit" className="admin-primary-btn" disabled={userSaving}>{userSaving ? <Loader2 className="spin" size={15} /> : <Save size={15} />}{tr(userDialog.mode === 'create' ? 'Tạo người dùng' : 'Lưu thay đổi')}</button>}
                      </footer>
                    </form>
                  )}
                </section>
              </div>
            )}

            {packageDialog && (
              <div className="admin-modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && !packageSaving && setPackageDialog(null)}>
                <section className="admin-user-modal" role="dialog" aria-modal="true" aria-labelledby="package-price-dialog-title">
                  <header className="admin-modal-header">
                    <div>
                      <h3 id="package-price-dialog-title">{tr('Cập nhật giá gói')} {packageDialog.name || packageDialog.code}</h3>
                      <p>{Number(packageDialog.billingCycle) === 1 ? tr('Chu kỳ hằng năm') : tr('Chu kỳ hằng tháng')}</p>
                    </div>
                    <button type="button" className="admin-icon-btn" onClick={() => setPackageDialog(null)} disabled={packageSaving} aria-label={tr('Đóng')}><X size={18} /></button>
                  </header>
                  <form onSubmit={handleSavePackagePrice}>
                    <div className="admin-user-form">
                      <label><span>{tr('Giá VNĐ')}</span><input type="number" min="0" step="1" value={packageForm.priceVnd} onChange={({ target }) => setPackageForm((current) => ({ ...current, priceVnd: target.value }))} required /></label>
                      <label><span>{tr('Giá USD')}</span><input type="number" min="0" step="0.01" value={packageForm.priceUsd} onChange={({ target }) => setPackageForm((current) => ({ ...current, priceUsd: target.value }))} required /></label>
                    </div>
                    <footer className="admin-modal-footer">
                      <button type="button" className="admin-secondary-btn" onClick={() => setPackageDialog(null)} disabled={packageSaving}>{tr('Hủy')}</button>
                      <button type="submit" className="admin-primary-btn" disabled={packageSaving}>{packageSaving ? <Loader2 className="spin" size={15} /> : <Save size={15} />}{tr('Lưu giá')}</button>
                    </footer>
                  </form>
                </section>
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
