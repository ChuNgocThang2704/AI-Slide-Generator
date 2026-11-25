import React from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuthStore, useUIStore } from './store';
import { authService } from './services/authService';
import { subscriptionService } from './services/subscriptionService';
import { homePathFor } from './utils/roles';

import Navbar from './components/layout/Navbar';
import AppSidebar from './components/layout/AppSidebar';
import AdminRoute from './components/layout/AdminRoute';
import AdminLayout from './components/layout/AdminLayout';
import ToastContainer from './components/common/Toast';
import DialogHost from './components/common/DialogHost';
import InterfaceSwitchers from './components/common/InterfaceSwitchers';
import UpdateNotice from './components/common/UpdateNotice';
import { useI18n } from './i18n/I18nContext';

import LandingPage from './pages/LandingPage/LandingPage';
import AuthPage from './pages/AuthPage/AuthPage';
import ForgotPasswordPage from './pages/ForgotPasswordPage/ForgotPasswordPage';
import VerifyCodePage from './pages/VerifyCodePage/VerifyCodePage';
import DashboardPage from './pages/DashboardPage/DashboardPage';
import GeneratePage from './pages/GeneratePage/GeneratePage';
import EditorPage from './pages/EditorPage/EditorPage';
import PresentPage from './pages/PresentPage/PresentPage';
import PricingPage from './pages/PricingPage/PricingPage';
import DocumentsPage from './pages/DocumentsPage/DocumentsPage';
import TemplatesPage from './pages/TemplatesPage/TemplatesPage';
import ScriptPage from './pages/ScriptPage/ScriptPage';
import AdminRevenuePage from './pages/admin/AdminRevenuePage';
import AdminActivityPage from './pages/admin/AdminActivityPage';
import AdminUsersPage from './pages/admin/AdminUsersPage';
import AdminPackagesPage from './pages/admin/AdminPackagesPage';
import SettingsPage from './pages/SettingsPage/SettingsPage';
import PaymentResultPage from './pages/PaymentResultPage/PaymentResultPage';

// Developer-only layout bench; compiled out of production builds.
const LayoutLab = import.meta.env.DEV ? React.lazy(() => import('./pages/LayoutLab/LayoutLab')) : null;

function PrivateRoute({ children }) {
  const { isAuthenticated } = useAuthStore();
  return isAuthenticated ? children : <Navigate to="/login" replace />;
}

function PublicOnlyRoute({ children }) {
  const { isAuthenticated, token } = useAuthStore();
  return !isAuthenticated ? children : <Navigate to={homePathFor(token)} replace />;
}

function Layout({ children, hideNav, hideSwitchers = false, sidebar = false }) {
  const { isAuthenticated } = useAuthStore();
  const showSidebar = sidebar === true || (sidebar === 'authenticated' && isAuthenticated);

  return (
    <>
      {showSidebar ? (
        <div className="app-shell">
          <AppSidebar />
          <div className="app-shell-content">{children}</div>
        </div>
      ) : (
        <>
          {hideNav ? (!hideSwitchers && <InterfaceSwitchers floating />) : <Navbar />}
          {children}
        </>
      )}
      <ToastContainer />
      <DialogHost />
      <UpdateNotice />
    </>
  );
}

function ScrollToTop() {
  const { pathname, hash } = useLocation();

  React.useEffect(() => {
    if ('scrollRestoration' in window.history) {
      window.history.scrollRestoration = 'manual';
    }
  }, []);

  // A link such as "/#features" lands on that section instead of the top of the page.
  React.useEffect(() => {
    if (!hash) return undefined;
    const frame = window.requestAnimationFrame(() => {
      document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [pathname, hash]);

  React.useLayoutEffect(() => {
    if (hash) return undefined;
    const root = document.documentElement;
    const previousBehavior = root.style.scrollBehavior;
    root.style.scrollBehavior = 'auto';
    window.scrollTo(0, 0);
    root.scrollTop = 0;
    document.body.scrollTop = 0;
    const frame = window.requestAnimationFrame(() => {
      root.style.scrollBehavior = previousBehavior;
    });
    return () => {
      window.cancelAnimationFrame(frame);
      root.style.scrollBehavior = previousBehavior;
    };
  }, [pathname, hash]);

  return null;
}

function SubscriptionSync() {
  const { isAuthenticated, user, updateUser } = useAuthStore();

  React.useEffect(() => {
    if (!isAuthenticated || !user?.id) return;

    let cancelled = false;
    subscriptionService.getMySubscription()
      .then((subscription) => {
        if (cancelled) return;
        const packageCode = subscription?.packageCode?.toLowerCase();
        const updates = {};
        if (packageCode && packageCode !== user.plan) updates.plan = packageCode;
        // What the plan includes (e.g. uploading an own template), so locked features show as locked.
        const features = subscription?.features;
        const known = useAuthStore.getState().user?.features;
        if (features && JSON.stringify(features) !== JSON.stringify(known)) updates.features = features;
        if (Object.keys(updates).length) updateUser(updates);
      })
      .catch((error) => {
        console.warn('Cannot synchronize active subscription:', error);
      });

    return () => {
      cancelled = true;
    };
  }, [isAuthenticated, user?.id, user?.plan, updateUser]);

  return null;
}

function GoogleCallback() {
  const location = useLocation();
  const navigate = useNavigate();
  const { login } = useAuthStore();
  const { addToast } = useUIStore();
  const { tr } = useI18n();
  const code = React.useMemo(() => new URLSearchParams(location.search).get('code'), [location.search]);
  const [error, setError] = React.useState(() => code ? null : tr('Không tìm thấy mã xác thực Google'));
  const hasRun = React.useRef(false);

  React.useEffect(() => {
    console.log('GoogleCallback mounted. Search:', location.search);
    
    if (!code) {
      console.warn('GoogleCallback: No code parameter found in URL');
      addToast(tr('Mã xác thực Google không hợp lệ'), 'error');
      navigate('/login', { replace: true });
      return;
    }

    if (hasRun.current) {
      console.log('GoogleCallback: Login already in progress or completed, skipping re-run.');
      return;
    }
    
    hasRun.current = true;

    const processLogin = async () => {
      try {
        console.log('GoogleCallback: Sending code to backend for token exchange...', code);
        const result = await authService.loginWithGoogle(code);
        console.log('GoogleCallback: Backend exchange successful, result:', result);
        
        login(result.user, result.token, result.refreshToken);
        addToast(tr('Đăng nhập bằng Google thành công!'), 'success');
        
        console.log('GoogleCallback: Navigating to /dashboard');
        navigate('/dashboard', { replace: true });
      } catch (err) {
        console.error('GoogleCallback: Login process failed. Error detail:', err);
        setError(err.message || tr('Đăng nhập Google thất bại'));
        addToast(err.message || tr('Đăng nhập Google thất bại'), 'error');
        navigate('/login', { replace: true });
      }
    };

    processLogin();
  }, [location.search, code, navigate, login, addToast, tr]);

  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      height: '100vh',
      background: 'var(--app-canvas)',
      color: 'var(--app-text)',
      fontFamily: 'sans-serif'
    }}>
      {error ? (
        <div style={{ textAlign: 'center' }}>
          <h2 style={{ color: '#ff6584', marginBottom: 16 }}>{tr('Đăng nhập thất bại')}</h2>
          <p>{error}</p>
        </div>
      ) : (
        <>
          <div className="spinner" style={{ marginBottom: 20, width: 50, height: 50, borderWidth: 4 }}></div>
          <h2>{tr('Đang xử lý đăng nhập Google...')}</h2>
          <p style={{ color: 'var(--app-text-secondary)', marginTop: 8 }}>{tr('Vui lòng đợi trong giây lát')}</p>
        </>
      )}
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <ScrollToTop />
      <SubscriptionSync />
      <Routes>
        {/* Public */}
        {LayoutLab && (
          <Route path="/__layout-lab" element={<React.Suspense fallback={null}><LayoutLab /></React.Suspense>} />
        )}
        <Route path="/" element={<Layout><LandingPage /></Layout>} />
        <Route path="/pricing" element={<Layout sidebar="authenticated"><PricingPage /></Layout>} />
        <Route path="/success" element={<PrivateRoute><Layout><PaymentResultPage /></Layout></PrivateRoute>} />
        <Route path="/cancel" element={<PrivateRoute><Layout><PaymentResultPage cancelled /></Layout></PrivateRoute>} />

        {/* Auth only for non-logged-in */}
        <Route path="/login" element={
          <PublicOnlyRoute>
            <Layout hideNav><AuthPage mode="login" /></Layout>
          </PublicOnlyRoute>
        } />
        <Route path="/register" element={
          <PublicOnlyRoute>
            <Layout hideNav><AuthPage mode="register" /></Layout>
          </PublicOnlyRoute>
        } />
        <Route path="/forgot-password" element={
          <PublicOnlyRoute>
            <Layout hideNav><ForgotPasswordPage /></Layout>
          </PublicOnlyRoute>
        } />
        <Route path="/verify-code" element={
          <Layout hideNav><VerifyCodePage /></Layout>
        } />
        <Route path="/api/v1/auth/google/redirect" element={
          <GoogleCallback />
        } />

        {/* Private */}
        <Route path="/dashboard" element={
          <PrivateRoute>
            <Layout sidebar><DashboardPage /></Layout>
          </PrivateRoute>
        } />
        <Route path="/generate" element={
          <PrivateRoute>
            <Layout sidebar><GeneratePage /></Layout>
          </PrivateRoute>
        } />
        <Route path="/editor/:id" element={
          <PrivateRoute>
            <Layout hideNav hideSwitchers><EditorPage /></Layout>
          </PrivateRoute>
        } />
        <Route path="/present/:id" element={
          <PrivateRoute><PresentPage /></PrivateRoute>
        } />
        <Route path="/script/*" element={
          <PrivateRoute>
            <Layout sidebar><ScriptPage /></Layout>
          </PrivateRoute>
        } />
        <Route path="/documents" element={
          <PrivateRoute>
            <Layout sidebar><DocumentsPage /></Layout>
          </PrivateRoute>
        } />
        <Route path="/templates" element={
          <PrivateRoute>
            <Layout sidebar><TemplatesPage /></Layout>
          </PrivateRoute>
        } />
        <Route path="/settings" element={
          <PrivateRoute>
            <Layout sidebar><SettingsPage /></Layout>
          </PrivateRoute>
        } />
        <Route path="/admin" element={<AdminRoute><AdminLayout /></AdminRoute>}>
          <Route index element={<Navigate to="/admin/revenue" replace />} />
          <Route path="revenue" element={<AdminRevenuePage />} />
          <Route path="activity" element={<AdminActivityPage />} />
          <Route path="users" element={<AdminUsersPage />} />
          <Route path="packages" element={<AdminPackagesPage />} />
        </Route>

        {/* Fallback */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
