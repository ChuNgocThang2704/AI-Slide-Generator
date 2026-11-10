import React from 'react';
import { Navigate } from 'react-router-dom';
import { useAuthStore, useUIStore } from '../../store';
import { useI18n } from '../../i18n/I18nContext';
import { isAdmin } from '../../utils/roles';

// Wraps the /admin area. This only steers the interface: the backend still rejects
// every admin API call that does not carry the ADMIN role.
export default function AdminRoute({ children }) {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const token = useAuthStore((state) => state.token);
  const addToast = useUIStore((state) => state.addToast);
  const { tr } = useI18n();
  const warned = React.useRef(false);

  const allowed = isAuthenticated && isAdmin(token);
  const denied = isAuthenticated && !allowed;

  React.useEffect(() => {
    // StrictMode runs effects twice in development; warn only once per visit.
    if (denied && !warned.current) {
      warned.current = true;
      addToast(tr('Bạn không có quyền truy cập trang quản trị!'), 'error');
    }
  }, [denied, addToast, tr]);

  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (!allowed) return <Navigate to="/dashboard" replace />;
  return children;
}
