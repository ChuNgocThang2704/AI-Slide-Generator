import React from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  ChevronDown, Clapperboard, CreditCard, FileText, Home,
  LogOut, PanelLeftClose, PanelLeftOpen, Settings, Shield, Sparkles, UserRound, PanelsTopLeft,
} from 'lucide-react';
import { useAuthStore } from '../../store';
import { authService } from '../../services/authService';
import { isAdmin } from '../../utils/roles';
import { useI18n } from '../../i18n/I18nContext';
import InterfaceSwitchers from '../common/InterfaceSwitchers';
import './AppSidebar.css';

const STORAGE_KEY = 'lecgen.sidebar-collapsed';

function readCollapsedState() {
  try {
    if (window.innerWidth <= 760) return true;
    const saved = window.localStorage.getItem(STORAGE_KEY);
    return saved === 'true';
  } catch {
    return window.innerWidth <= 760;
  }
}

export default function AppSidebar() {
  const { user, token, logout } = useAuthStore();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { tr } = useI18n();
  const [collapsed, setCollapsed] = React.useState(readCollapsedState);
  const [profileOpen, setProfileOpen] = React.useState(false);

  React.useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, String(collapsed));
    } catch {
      // Keep the preference for this session if storage is unavailable.
    }
  }, [collapsed]);

  React.useEffect(() => {
    const mobileViewport = window.matchMedia('(max-width: 760px)');
    const collapseOnMobile = (event) => {
      if (event.matches) setCollapsed(true);
    };
    mobileViewport.addEventListener('change', collapseOnMobile);
    return () => mobileViewport.removeEventListener('change', collapseOnMobile);
  }, []);

  const canManage = isAdmin(token);
  const closeProfileMenu = () => setProfileOpen(false);

  const groups = [
    {
      label: tr('Tạo'),
      items: [
        { to: '/generate', label: tr('Tạo slide'), icon: Sparkles },
        { to: '/script', label: tr('Kịch bản'), icon: Clapperboard },
      ],
    },
    {
      label: tr('Thư viện'),
      items: [
        { to: '/documents', label: tr('Tài liệu'), icon: FileText },
        { to: '/templates', label: tr('Mẫu slide'), icon: PanelsTopLeft },
      ],
    },
    {
      label: tr('Không gian làm việc'),
      items: [
        { to: '/pricing', label: tr('Bảng giá'), icon: CreditCard },
        { to: '/settings', label: tr('Tài khoản'), icon: Settings },
      ],
    },
  ];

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

  const isActive = (to) => pathname === to || (to !== '/dashboard' && pathname.startsWith(`${to}/`));
  const toggleLabel = collapsed ? tr('Mở rộng thanh bên') : tr('Thu gọn thanh bên');

  return (
    <aside className={`app-sidebar${collapsed ? ' is-collapsed' : ''}`}>
      <div className="app-sidebar-top">
        <Link to="/dashboard" className="app-sidebar-brand" title="LecGen" onClick={closeProfileMenu}>
          <span className="app-sidebar-logo"><Sparkles size={18} /></span>
          <span className="app-sidebar-brand-name">Lec<span>Gen</span></span>
        </Link>
        <button
          type="button"
          className="app-sidebar-toggle"
          onClick={() => setCollapsed((value) => !value)}
          aria-label={toggleLabel}
          title={toggleLabel}
          aria-expanded={!collapsed}
        >
          {collapsed ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}
        </button>
      </div>

      <nav className="app-sidebar-nav" aria-label={tr('Điều hướng chính')}>
        <Link
          to="/dashboard"
          onClick={closeProfileMenu}
          className={`app-sidebar-link app-sidebar-home${isActive('/dashboard') ? ' active' : ''}`}
          title={tr('Trang chủ')}
          aria-current={isActive('/dashboard') ? 'page' : undefined}
        >
          <Home size={19} />
          <span>{tr('Trang chủ')}</span>
        </Link>

        {groups.map((group) => (
          <div className="app-sidebar-group" key={group.label}>
            <div className="app-sidebar-group-label">{group.label}</div>
            {group.items.map(({ to, label, icon: Icon }) => (
              <Link
                to={to}
                key={to}
                onClick={closeProfileMenu}
                className={`app-sidebar-link${isActive(to) ? ' active' : ''}`}
                title={label}
                aria-current={isActive(to) ? 'page' : undefined}
              >
                <Icon size={19} />
                <span>{label}</span>
              </Link>
            ))}
          </div>
        ))}
      </nav>

      <div className="app-sidebar-bottom">
        <div className="app-sidebar-switchers" aria-label={tr('Tùy chọn giao diện')}>
          <InterfaceSwitchers>
            {canManage && (
              <Link to="/admin" className="app-sidebar-admin-btn" title={tr('Quản trị')} aria-label={tr('Quản trị')} onClick={closeProfileMenu}>
                <Shield size={16} />
                <span>{tr('Quản trị')}</span>
              </Link>
            )}
          </InterfaceSwitchers>
        </div>
        <div className={`app-sidebar-profile${profileOpen ? ' profile-open' : ''}`}>
          {profileOpen && (
            <div className="app-sidebar-profile-menu">
              <div className="app-sidebar-profile-heading">
                <strong>{user?.name}</strong>
                <span>{user?.email}</span>
              </div>
              <Link to="/settings" className="app-sidebar-profile-action" onClick={closeProfileMenu}>
                <UserRound size={16} /> {tr('Tài khoản')}
              </Link>
              <button type="button" className="app-sidebar-profile-action danger" onClick={handleLogout}>
                <LogOut size={16} /> {tr('Đăng xuất')}
              </button>
            </div>
          )}
          <button
            type="button"
            className="app-sidebar-user"
            onClick={() => setProfileOpen((value) => !value)}
            aria-expanded={profileOpen}
            title={user?.name || tr('Tài khoản')}
          >
            {user?.avatar ? <img src={user.avatar} alt="" /> : <span className="app-sidebar-avatar-fallback"><UserRound size={18} /></span>}
            <span className="app-sidebar-user-copy">
              <strong>{user?.name || tr('Tài khoản')}</strong>
              <small>{user?.plan || 'Free'}</small>
            </span>
            <ChevronDown size={15} className={profileOpen ? 'rotated' : ''} />
          </button>
        </div>
      </div>
    </aside>
  );
}
