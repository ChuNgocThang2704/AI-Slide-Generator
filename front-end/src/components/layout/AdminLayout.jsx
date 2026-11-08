import React from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity, ArrowLeftRight, CreditCard, LogOut, PanelLeftClose, PanelLeftOpen, Shield, TrendingUp, UserRound, Users,
} from 'lucide-react';
import { useAuthStore } from '../../store';
import { authService } from '../../services/authService';
import { useI18n } from '../../i18n/I18nContext';
import InterfaceSwitchers from '../common/InterfaceSwitchers';
import ToastContainer from '../common/Toast';
import DialogHost from '../common/DialogHost';
import UpdateNotice from '../common/UpdateNotice';
import './AdminLayout.css';

const STORAGE_KEY = 'lecgen.admin-sidebar-collapsed';

const NAV_GROUPS = [
  {
    label: 'Thống kê',
    items: [
      { to: '/admin/revenue', label: 'Doanh thu & Giao dịch', icon: TrendingUp },
      { to: '/admin/activity', label: 'Hoạt động & AI Usage', icon: Activity },
    ],
  },
  {
    label: 'Quản lý',
    items: [
      { to: '/admin/users', label: 'Quản lý thành viên', icon: Users },
      { to: '/admin/packages', label: 'Giá gói cước', icon: CreditCard },
    ],
  },
];

function readCollapsedState() {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    return saved === null ? window.innerWidth <= 760 : saved === 'true';
  } catch {
    return window.innerWidth <= 760;
  }
}

// Frame of the whole /admin area: its own sidebar and top bar, with the active admin page
// rendered through <Outlet />. It is deliberately separate from the user layout.
export default function AdminLayout() {
  const { user, logout } = useAuthStore();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { tr } = useI18n();
  const [collapsed, setCollapsed] = React.useState(readCollapsedState);

  React.useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, String(collapsed));
    } catch {
      // Keep the preference for this session if storage is unavailable.
    }
  }, [collapsed]);

  const activeItem = NAV_GROUPS.flatMap((group) => group.items)
    .find((item) => pathname === item.to || pathname.startsWith(`${item.to}/`));
  const title = activeItem ? tr(activeItem.label) : tr('Quản trị hệ thống');
  const toggleLabel = collapsed ? tr('Mở rộng thanh bên') : tr('Thu gọn thanh bên');

  const handleLogout = async () => {
    try {
      await authService.logout();
    } catch (error) {
      console.error('Lỗi khi gọi API đăng xuất:', error);
    } finally {
      logout();
      navigate('/');
    }
  };

  return (
    <>
      <div className="admin-shell">
        <aside className={`admin-sidebar${collapsed ? ' is-collapsed' : ''}`}>
          <div className="admin-sidebar-top">
            <NavLink to="/admin" className="admin-sidebar-brand" title="LecGen Admin">
              <span className="admin-sidebar-logo"><Shield size={18} /></span>
              <span className="admin-sidebar-brand-name">Lec<span>Gen</span> Admin</span>
            </NavLink>
            <button
              type="button"
              className="admin-sidebar-toggle"
              onClick={() => setCollapsed((value) => !value)}
              aria-label={toggleLabel}
              title={toggleLabel}
              aria-expanded={!collapsed}
            >
              {collapsed ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}
            </button>
          </div>

          <nav className="admin-sidebar-nav" aria-label={tr('Mục quản trị')}>
            {NAV_GROUPS.map((group) => (
              <div className="admin-sidebar-group" key={group.label}>
                <div className="admin-sidebar-group-label">{tr(group.label)}</div>
                {group.items.map(({ to, label, icon: Icon }) => (
                  <NavLink
                    key={to}
                    to={to}
                    className={({ isActive }) => `admin-sidebar-link${isActive ? ' active' : ''}`}
                    title={tr(label)}
                  >
                    <Icon size={19} />
                    <span>{tr(label)}</span>
                  </NavLink>
                ))}
              </div>
            ))}
          </nav>

          <div className="admin-sidebar-bottom">
            <Link to="/dashboard" className="admin-sidebar-link" title={tr('Chuyển sang giao diện người dùng')}>
              <ArrowLeftRight size={19} />
              <span>{tr('Chuyển sang giao diện người dùng')}</span>
            </Link>
            <div className="admin-sidebar-user" title={user?.name || tr('Tài khoản')}>
              {user?.avatar
                ? <img src={user.avatar} alt="" />
                : <span className="admin-sidebar-avatar"><UserRound size={18} /></span>}
              <span className="admin-sidebar-user-copy">
                <strong>{user?.name || tr('Tài khoản')}</strong>
                <small>Admin</small>
              </span>
            </div>
            <button type="button" className="admin-sidebar-link danger" onClick={handleLogout} title={tr('Đăng xuất')}>
              <LogOut size={19} />
              <span>{tr('Đăng xuất')}</span>
            </button>
          </div>
        </aside>

        <div className="admin-shell-body">
          <header className="admin-topbar">
            <h1 className="admin-topbar-title">{title}</h1>
            <div className="admin-topbar-actions" aria-label={tr('Tùy chọn giao diện')}>
              <InterfaceSwitchers />
            </div>
          </header>
          <main className="admin-main">
            <Outlet />
          </main>
        </div>
      </div>
      <ToastContainer />
      <DialogHost />
      <UpdateNotice />
    </>
  );
}
