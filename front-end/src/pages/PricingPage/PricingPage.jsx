import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { confirmDialog } from '../../services/dialogService';
import { useAuthStore, useUIStore } from '../../store';
import { Check, Sparkles, Zap, Crown, Loader2, X, QrCode, CreditCard, Lock } from 'lucide-react';
import { subscriptionService } from '../../services/subscriptionService';
import { useI18n } from '../../i18n/I18nContext';
import { useTheme } from '../../theme/themeContext';
import { readableInk } from '../../theme/ink';
import { planFeatureLines, planPackageOf } from '../../utils/packageLimits';
import './PricingPage.css';

const PLANS = [
  {
    id: 'free',
    name: 'Free',
    price: '0',
    period: 'mãi mãi',
    desc: 'Lý tưởng để bắt đầu trải nghiệm',
    icon: <Sparkles size={22} />,
    color: '#6c63ff',
      features: [
        'Tổng cộng 5 bài trình chiếu',
        'Tối đa 10 slide mỗi bài',
        'Tối đa 5 hình ảnh mỗi bài',
        'Giới hạn 10.000 ký tự nội dung',
        '2 lượt chỉnh sửa bằng AI mỗi ngày',
        'Toàn bộ 12 template thiết kế',
        'Chỉnh sửa slide tự do: văn bản, bố cục, biểu đồ, bảng',
        'Xuất PDF và PPTX (PowerPoint)',
    ],
    notIncluded: ['Lượt tạo bài làm mới mỗi ngày', 'Nhiều lượt chỉnh sửa bằng AI hơn', 'Tải template riêng từ PowerPoint'],
  },
  {
    id: 'pro',
    name: 'Pro',
    price: '199.000đ',
    period: 'tháng',
    desc: 'Dành cho cá nhân và chuyên nghiệp',
    icon: <Zap size={22} />,
    color: '#f72585',
    popular: true,
      features: [
        'Tối đa 10 bài trình chiếu / ngày',
        'Tối đa 30 slide mỗi bài',
        'Tối đa 15 hình ảnh mỗi bài',
        'Giới hạn 100.000 ký tự nội dung',
        '10 lượt chỉnh sửa bằng AI mỗi ngày',
        'Toàn bộ 12 template thiết kế',
        'Chỉnh sửa slide tự do: văn bản, bố cục, biểu đồ, bảng',
        'Xuất PDF và PPTX (PowerPoint)',
    ],
    notIncluded: ['Tạo đến 50 bài mỗi ngày', 'Tải template riêng từ PowerPoint'],
  },
  {
    id: 'ultra',
    name: 'Ultra',
    price: '499.000đ',
    period: 'tháng',
    desc: 'Dành cho đội ngũ và doanh nghiệp',
    icon: <Crown size={22} />,
    color: '#fbbf24',
      features: [
        'Tối đa 50 bài trình chiếu / ngày',
        'Tối đa 50 slide mỗi bài',
        'Tối đa 35 hình ảnh mỗi bài',
        'Giới hạn 350.000 ký tự nội dung',
        '30 lượt chỉnh sửa bằng AI mỗi ngày',
        'Toàn bộ 12 template thiết kế',
        'Tải template riêng từ PowerPoint',
        'Chỉnh sửa slide tự do: văn bản, bố cục, biểu đồ, bảng',
        'Xuất PDF và PPTX (PowerPoint)',
    ],
    notIncluded: [],
  },
];

// Fallback only for a temporary API failure. Normal display always uses the
// package prices configured by an administrator.
const PRICE_FALLBACKS = {
  free: { 0: { PAYOS: 0, STRIPE: 0 } },
  pro: { 0: { PAYOS: 199000, STRIPE: 10 }, 1: { PAYOS: 1990000, STRIPE: 100 } },
  ultra: { 0: { PAYOS: 499000, STRIPE: 20 }, 1: { PAYOS: 4990000, STRIPE: 200 } }
};

export default function PricingPage() {
  const { isAuthenticated, user, updateUser } = useAuthStore();
  const { addToast } = useUIStore();
  const navigate = useNavigate();
  const { tr, locale, language } = useI18n();
  const { theme } = useTheme();
  const ink = (color) => readableInk(color, theme);

  const [loadingPlan, setLoadingPlan] = useState(null);
  const [subDetail, setSubDetail] = useState(null);
  const [loadingSub, setLoadingSub] = useState(isAuthenticated);
  const [actionLoading, setActionLoading] = useState(false);
  const [quotas, setQuotas] = useState([]);
  const [history, setHistory] = useState([]);
  const [packages, setPackages] = useState([]);

  // Payment modal state
  const [showPaymentModal, setShowPaymentModal] = useState(false);
  const [selectedPlanId, setSelectedPlanId] = useState(null);
  const [paymentProvider, setPaymentProvider] = useState('PAYOS'); // 'PAYOS' or 'STRIPE'
  const [billingCycle, setBillingCycle] = useState(0); // 0 = monthly, 1 = yearly

  useEffect(() => {
    if (!showPaymentModal) return undefined;
    const closeOnEscape = (event) => { if (event.key === 'Escape') setShowPaymentModal(false); };
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [showPaymentModal]);

  const loadQuotas = async () => {
    if (!isAuthenticated) return;
    try {
      const data = await subscriptionService.getMyQuotas();
      setQuotas(data || []);
    } catch (err) {
      console.error('Lỗi lấy quotas:', err);
    }
  };

  const loadHistory = async () => {
    if (!isAuthenticated) return;
    try {
      const data = await subscriptionService.getMyHistory();
      setHistory(data || []);
    } catch (err) {
      console.error('Lỗi lấy lịch sử:', err);
    }
  };

  const loadSubscription = async () => {
    if (!isAuthenticated) return;
    setLoadingSub(true);
    try {
      const data = await subscriptionService.getMySubscription();
      setSubDetail(data);
      if (data && data.packageCode) {
        updateUser({ plan: data.packageCode.toLowerCase() });
      }
      await loadQuotas();
      await loadHistory();
    } catch (err) {
      console.error('Lỗi lấy subscription:', err);
    } finally {
      setLoadingSub(false);
    }
  };

  useEffect(() => {
    if (!isAuthenticated) return undefined;
    let active = true;

    subscriptionService.getMySubscription()
      .then(async (data) => {
        if (!active) return;
        setSubDetail(data);
        if (data?.packageCode) updateUser({ plan: data.packageCode.toLowerCase() });

        const [quotaResult, historyResult] = await Promise.allSettled([
          subscriptionService.getMyQuotas(),
          subscriptionService.getMyHistory(),
        ]);
        if (!active) return;
        if (quotaResult.status === 'fulfilled') setQuotas(quotaResult.value || []);
        if (historyResult.status === 'fulfilled') setHistory(historyResult.value || []);
      })
      .catch((error) => {
        console.error('Lỗi lấy subscription:', error);
      })
      .finally(() => {
        if (active) setLoadingSub(false);
      });

    return () => {
      active = false;
    };
  }, [isAuthenticated, updateUser]);

  // Pricing remains public, so load it independently from the signed-in user's subscription.
  useEffect(() => {
    subscriptionService.getPackages().then((data) => setPackages(data || [])).catch((err) => {
      console.error('Lỗi lấy giá gói:', err);
    });
  }, []);

  const getPackagePrice = (planId, cycle, provider) => {
    const subscriptionPackage = packages.find((item) =>
      String(item.code || '').toLowerCase() === planId && Number(item.billingCycle) === cycle
    );
    const configuredPrice = provider === 'PAYOS' ? subscriptionPackage?.priceVnd : subscriptionPackage?.priceUsd;
    return configuredPrice ?? PRICE_FALLBACKS[planId]?.[cycle]?.[provider] ?? 0;
  };

  // Limits shown on a plan card come from the configured package; the built-in text is only a fallback while
  // the packages are loading or unavailable.
  const planLines = (plan) => planFeatureLines(planPackageOf(packages, plan.id), locale) || {
    included: plan.features.map((text) => ({ text })),
    notIncluded: (plan.notIncluded || []).map((text) => ({ text })),
  };

  const formatPackagePrice = (amount, provider) => provider === 'PAYOS'
    ? `${new Intl.NumberFormat('vi-VN').format(Number(amount) || 0)}đ`
    : new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(Number(amount) || 0);

  const handleChoose = async (planId) => {
    if (!isAuthenticated) { navigate('/register'); return; }

    if (planId === 'free') {
      setLoadingPlan('free');
      try {
        await subscriptionService.upgrade('FREE');
        addToast(tr('Đã quay lại gói Free thành công'), 'success');
        updateUser({ plan: 'free' });
        await loadSubscription();
      } catch (err) {
        console.error(err);
        addToast(err.message || tr('Thao tác thất bại'), 'error');
      } finally {
        setLoadingPlan(null);
      }
      return;
    }

    // Mở modal thanh toán cho Pro hoặc Ultra
    setSelectedPlanId(planId);
    setShowPaymentModal(true);
  };

  const handlePaymentSubmit = async () => {
    if (!selectedPlanId) return;
    setLoadingPlan(selectedPlanId);
    setShowPaymentModal(false);
    
    try {
      const pkgCode = selectedPlanId.toUpperCase(); // 'PRO' or 'ULTRA'
      addToast(tr('Đang khởi tạo liên kết thanh toán...'), 'info');
      
      const response = await subscriptionService.upgrade(pkgCode, paymentProvider, billingCycle);
      
      if (response && response.paymentRedirectUrl) {
        sessionStorage.setItem('pendingPaymentOrderCode', String(response.paymentCode));
        addToast(tr('Đang chuyển hướng sang trang thanh toán...'), 'success');
        window.location.href = response.paymentRedirectUrl;
      } else {
        addToast(tr('Khởi tạo liên kết thanh toán thành công, vui lòng chờ xử lý.'), 'success');
        await loadSubscription();
      }
    } catch (err) {
      console.error(err);
      addToast(err.message || tr('Khởi tạo thanh toán thất bại'), 'error');
    } finally {
      setLoadingPlan(null);
    }
  };

  const handleCancel = async () => {
    if (!(await confirmDialog({ title: tr('Hủy gia hạn'), message: tr('Bạn có chắc muốn hủy tự động gia hạn gói cước này? Gói vẫn sẽ hoạt động đến ngày hết hạn.'), confirmLabel: tr('Hủy gia hạn'), cancelLabel: tr('Giữ nguyên'), danger: true }))) return;
    setActionLoading(true);
    try {
      await subscriptionService.cancel();
      addToast(tr('Đã hủy tự động gia hạn thành công'), 'success');
      await loadSubscription();
    } catch (err) {
      addToast(err.message || tr('Không thể hủy gia hạn'), 'error');
    } finally {
      setActionLoading(false);
    }
  };

  const handleReactivate = async () => {
    setActionLoading(true);
    try {
      await subscriptionService.reactivate();
      addToast(tr('Kích hoạt lại gói cước thành công!'), 'success');
      await loadSubscription();
    } catch (err) {
      addToast(err.message || tr('Không thể kích hoạt lại gói cước'), 'error');
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <div className="pricing-page page-enter">
      <div className="pricing-glow" />
      <div className="container">
        <div className="pricing-header">
          <div className="section-badge">{tr('Bảng giá')}</div>
          <h1>{tr('Chọn gói phù hợp')}<br /><span className="gradient-text">{tr('với bạn')}</span></h1>
          <p style={{ color: 'var(--text-secondary)', maxWidth: 480, margin: '0 auto' }}>
            {tr('Bắt đầu miễn phí, nâng cấp bất cứ lúc nào. Không có phí ẩn.')}
          </p>
        </div>

        {/* Current subscription & quotas management section */}
        {isAuthenticated && (loadingSub ? (
          <div className="sub-management-loading">
            <Loader2 className="spin" size={24} style={{ color: '#6c63ff' }} />
          </div>
        ) : subDetail ? (
          <div className="sub-management-grid">
            <div className="current-sub-card">
              <div className="csc-header">
                <h3>{tr('Gói cước hiện tại')}</h3>
                <span className={`sub-status-badge status-${subDetail.status}`}>
                  {tr(subDetail.status === 1 ? 'Đang hoạt động' : subDetail.status === 3 ? 'Đã hủy gia hạn' : 'Hết hạn')}
                </span>
              </div>
              <div className="csc-body">
                <div className="csc-info-item">
                  <span className="csc-label">{tr('Gói:')}</span>
                  <strong className="csc-val" style={{ color: ink(PLANS.find(p=>p.id === String(subDetail.packageCode || '').toLowerCase())?.color || '#a855f7') }}>
                    {tr(subDetail.packageName || subDetail.packageCode)}
                  </strong>
                </div>
                {subDetail.startDate && (
                  <div className="csc-info-item">
                    <span className="csc-label">{tr('Ngày bắt đầu:')}</span>
                    <span className="csc-val">{new Date(subDetail.startDate).toLocaleDateString(locale)}</span>
                  </div>
                )}
                {subDetail.expireDate && (
                  <div className="csc-info-item">
                    <span className="csc-label">{tr('Ngày hết hạn:')}</span>
                    <span className="csc-val">{new Date(subDetail.expireDate).toLocaleDateString(locale)}</span>
                  </div>
                )}
                
                {subDetail.packageCode !== 'FREE' && (
                  <div className="csc-actions">
                    {subDetail.status === 1 ? (
                      <button className="btn btn-ghost btn-sm danger-hover" onClick={handleCancel} disabled={actionLoading} style={{ marginTop: 12 }}>
                        {actionLoading ? <Loader2 size={13} className="spin" /> : null} {tr('Hủy gia hạn')}
                      </button>
                    ) : subDetail.status === 3 ? (
                      <button className="btn btn-primary btn-sm" onClick={handleReactivate} disabled={actionLoading} style={{ marginTop: 12 }}>
                        {actionLoading ? <Loader2 size={13} className="spin" /> : null} {tr('Kích hoạt lại')}
                      </button>
                    ) : null}
                  </div>
                )}
              </div>
            </div>

            {quotas.length > 0 && (
              <div className="quotas-card">
                <h3>{tr('Hạn mức sử dụng của bạn')}</h3>
                <div className="quotas-list">
                  {quotas.map((q) => {
                    const isPerPresentationLimit = q.featureKey === 'MAX_IMAGES_PER_SLIDE';
                    const isUnlimited = Number(q.limitValue) >= 999999;
                    const percentage = isPerPresentationLimit || isUnlimited
                      ? 0
                      : Math.min(100, (q.currentUsage / q.limitValue) * 100);
                    const valueLabel = isPerPresentationLimit
                      ? (language === 'en' ? `Up to ${q.limitValue} images / presentation` : `Tối đa ${q.limitValue} ảnh / bài`)
                      : isUnlimited
                        ? (language === 'en' ? `${q.currentUsage} used / Unlimited` : `${q.currentUsage} đã sử dụng / Không giới hạn`)
                        : `${q.currentUsage} / ${q.limitValue}`;
                    return (
                      <div key={q.featureKey} className="quota-progress-item">
                        <div className="qpi-label-wrap">
                          <span className="qpi-title">{tr(q.displayName || q.featureKey)}</span>
                          <span className="qpi-value">{valueLabel}</span>
                        </div>
                        {!isPerPresentationLimit && !isUnlimited && (
                          <div className="qpi-bar-bg">
                            <div className="qpi-bar-fill" style={{ width: `${percentage}%`, background: percentage > 85 ? '#ef4444' : '#10b981' }} />
                          </div>
                        )}
                        {isPerPresentationLimit && (
                          <span className="qpi-caption">{tr('Áp dụng riêng cho từng bài, không cộng dồn')}</span>
                        )}
                        {!isPerPresentationLimit && isUnlimited && (
                          <span className="qpi-caption">{tr('Gói hiện tại không giới hạn hạn mức này')}</span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {history.length > 0 && (
              <div className="current-sub-card" style={{ gridColumn: 'span 2', marginTop: 12 }}>
                <h3 style={{ borderBottom: '1px solid var(--app-border)', paddingBottom: 12, marginBottom: 12 }}>{tr('Lịch sử nâng cấp')}</h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10, maxHeight: 200, overflowY: 'auto', paddingRight: 6 }}>
                  {history.map((h) => {
                    const actionLabels = {
                      0: 'Khởi tạo gói',
                      1: 'Nâng cấp',
                      2: 'Hạ cấp',
                      3: 'Hủy gia hạn',
                      4: 'Gia hạn/Kích hoạt lại'
                    };
                    // A paid plan bought through checkout was once logged as "created" (0); it is an upgrade.
                    const paidPlan = h.newPackageCode && String(h.newPackageCode).toUpperCase() !== 'FREE';
                    const action = Number(h.action) === 0 && paidPlan ? 1 : h.action;
                    return (
                      <div key={h.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.85rem', paddingBottom: 8, borderBottom: '1px solid var(--app-border)' }}>
                        <div>
                          <strong style={{ color: 'var(--text-primary)' }}>{tr(actionLabels[action] || 'Giao dịch')}</strong>
                          {h.newPackageCode && <span style={{ marginLeft: 8, color: '#f72585', fontSize: '0.78rem', background: 'rgba(247,37,133,0.1)', padding: '2px 8px', borderRadius: 4 }}>{h.newPackageCode}</span>}
                          {h.note && <div style={{ color: 'var(--text-muted)', fontSize: '0.75rem', marginTop: 2 }}>{h.note}</div>}
                        </div>
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>{new Date(h.createdAt).toLocaleString(locale)}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        ) : null)}

        <div className="plans-grid">
          {PLANS.map((plan) => {
            const isCurrent = user?.plan === plan.id;
            return (
              <div key={plan.id} className={`plan-card ${plan.popular ? 'popular' : ''}`}>
                {plan.popular && (
                  <div className="plan-popular-badge">{tr('Phổ biến nhất')}</div>
                )}
                <div className="plan-icon" style={{ background: plan.color + '18', color: plan.color }}>
                  {plan.icon}
                </div>
                <div className="plan-name" style={{ color: ink(plan.color) }}>{plan.name}</div>
                <div className="plan-price">
                  <span className="price-amount">{plan.id === 'free' ? plan.price : formatPackagePrice(getPackagePrice(plan.id, 0, 'PAYOS'), 'PAYOS')}</span>
                  <span className="price-period">/{tr(plan.period)}</span>
                </div>
                <p className="plan-desc">{tr(plan.desc)}</p>
                <div className="plan-divider" style={{ background: plan.color + '40' }} />

                <ul className="plan-features">
                  {planLines(plan).included.map((f) => (
                    <li key={f.text} className="feature-item included">
                      <Check size={14} style={{ color: plan.color, flexShrink: 0 }} />
                      <span>{tr(f.text, f.vars)}</span>
                    </li>
                  ))}
                  {planLines(plan).notIncluded.map((f) => (
                    <li key={f.text} className="feature-item not-included">
                      <span className="feature-cross">×</span>
                      <span>{tr(f.text, f.vars)}</span>
                    </li>
                  ))}
                </ul>

                <button
                  className={`plan-btn ${plan.popular ? 'plan-btn-primary' : 'plan-btn-secondary'}${isCurrent ? ' plan-btn-current' : ''}`}
                  style={isCurrent
                    ? {
                        background: `${plan.color}1c`,
                        border: `1px solid ${plan.color}55`,
                        color: theme === 'light' ? ink(plan.color) : '#fff',
                        boxShadow: `0 8px 24px ${plan.color}26`
                      }
                    : plan.popular ? { background: `linear-gradient(135deg, ${plan.color}, #a855f7)` } : {}}
                  onClick={() => handleChoose(plan.id)}
                  disabled={loadingPlan !== null || isCurrent}
                >
                  {loadingPlan === plan.id ? (
                    <Loader2 size={15} className="spin" style={{ margin: '0 auto' }} />
                  ) : isCurrent ? (
                    tr('Gói hiện tại')
                  ) : plan.id === 'free' ? (
                    tr('Bắt đầu miễn phí')
                  ) : (
                    `${tr('Chọn gói')} ${plan.name}`
                  )}
                </button>
              </div>
            );
          })}
        </div>

        {/* Payment Modal */}
        {showPaymentModal && selectedPlanId && (() => {
          const plan = PLANS.find((item) => item.id === selectedPlanId);
          const monthly = getPackagePrice(selectedPlanId, 0, paymentProvider);
          const yearly = getPackagePrice(selectedPlanId, 1, paymentProvider);
          const savePercent = monthly > 0 && yearly > 0 ? Math.round((1 - yearly / (monthly * 12)) * 100) : 0;
          const total = billingCycle === 0 ? monthly : yearly;
          const cycleLabel = tr(billingCycle === 0 ? 'Hằng tháng' : 'Hằng năm');
          const providerLabel = paymentProvider === 'PAYOS' ? 'VietQR / PayOS' : 'Stripe';
          const providers = [
            { id: 'PAYOS', icon: <QrCode size={20} />, title: 'VietQR / PayOS (VNĐ)', desc: 'Chuyển khoản nhanh qua app Ngân hàng Việt Nam' },
            { id: 'STRIPE', icon: <CreditCard size={20} />, title: 'Thẻ Quốc tế / Stripe (USD)', desc: 'Thanh toán Visa, Mastercard, JCB quốc tế' },
          ];
          return (
            <div className="payment-modal-overlay" onMouseDown={(event) => { if (event.target === event.currentTarget) setShowPaymentModal(false); }}>
              <div
                className={`payment-modal-card pmc-plan-${selectedPlanId}`}
                role="dialog"
                aria-modal="true"
                aria-labelledby="pmc-title"
                style={{ '--pmc-accent': plan?.color }}
              >
                <div className="pmc-header">
                  <div className="pmc-plan-icon">{plan?.icon}</div>
                  <div className="pmc-heading">
                    <h3 id="pmc-title">{tr('Nâng cấp gói')} {selectedPlanId.toUpperCase()}</h3>
                    <p>{tr('Chọn chu kỳ và phương thức thanh toán')}</p>
                  </div>
                  <button type="button" className="pmc-close-btn" onClick={() => setShowPaymentModal(false)} aria-label={tr('Đóng')}>
                    <X size={18} />
                  </button>
                </div>

                <div className="pmc-body">
                  <div className="pmc-section">
                    <span className="pmc-section-title">{tr('Chu kỳ thanh toán')}</span>
                    <div className="pmc-cycle" role="radiogroup" aria-label={tr('Chu kỳ thanh toán')}>
                      {[0, 1].map((cycle) => (
                        <button
                          key={cycle}
                          type="button"
                          role="radio"
                          aria-checked={billingCycle === cycle}
                          className={`pmc-cycle-btn ${billingCycle === cycle ? 'active' : ''}`}
                          onClick={() => setBillingCycle(cycle)}
                        >
                          <span className="pmc-cycle-name">
                            {tr(cycle === 0 ? 'Hằng tháng' : 'Hằng năm')}
                            {cycle === 1 && savePercent > 0 && <em className="pmc-save-badge">{tr('Tiết kiệm {{percent}}%', { percent: savePercent })}</em>}
                          </span>
                          <span className="pmc-cycle-price">
                            {formatPackagePrice(cycle === 0 ? monthly : yearly, paymentProvider)} / {tr(cycle === 0 ? 'tháng' : 'năm')}
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="pmc-section">
                    <span className="pmc-section-title">{tr('Phương thức thanh toán')}</span>
                    <div className="pmc-provider-list" role="radiogroup" aria-label={tr('Phương thức thanh toán')}>
                      {providers.map((provider) => (
                        <button
                          key={provider.id}
                          type="button"
                          role="radio"
                          aria-checked={paymentProvider === provider.id}
                          className={`pmc-provider-item ${paymentProvider === provider.id ? 'active' : ''}`}
                          onClick={() => setPaymentProvider(provider.id)}
                        >
                          <span className="pmc-provider-icon">{provider.icon}</span>
                          <span className="pmc-provider-details">
                            <strong>{tr(provider.title)}</strong>
                            <span>{tr(provider.desc)}</span>
                          </span>
                          <span className="pmc-provider-check" aria-hidden="true"><Check size={13} strokeWidth={3} /></span>
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="pmc-price-box">
                    <div className="pmc-price-info">
                      <span className="pmc-price-label">{tr('Tổng thanh toán')}</span>
                      <span className="pmc-price-meta">{selectedPlanId.toUpperCase()} · {cycleLabel} · {providerLabel}</span>
                    </div>
                    <div className="pmc-price-amount">
                      <span className="pmc-price-value">{formatPackagePrice(total, paymentProvider)}</span>
                      <span className="pmc-price-unit">/ {tr(billingCycle === 0 ? 'tháng' : 'năm')}</span>
                    </div>
                  </div>

                  <p className="pmc-note"><Lock size={13} /> {tr('Bạn sẽ được chuyển sang trang thanh toán an toàn. Có thể hủy gia hạn bất cứ lúc nào.')}</p>
                </div>

                <div className="pmc-footer">
                  <button type="button" className="pmc-btn pmc-btn-ghost" onClick={() => setShowPaymentModal(false)}>
                    {tr('Hủy bỏ')}
                  </button>
                  <button type="button" className="pmc-btn pmc-btn-pay" onClick={handlePaymentSubmit}>
                    <Lock size={15} /> {tr('Thanh toán ngay')}
                  </button>
                </div>
              </div>
            </div>
          );
        })()}

        {/* FAQ */}
        <div className="pricing-faq">
          <h2 style={{ textAlign: 'center', marginBottom: 40 }}>{tr('Câu hỏi thường gặp')}</h2>
          <div className="faq-grid">
            {[
              { q: 'Tôi có thể hủy bất cứ lúc nào không?', a: 'Có, bạn có thể hủy gói bất cứ lúc nào. Gói sẽ vẫn hoạt động đến hết chu kỳ thanh toán.' },
              { q: 'Xuất PDF có giữ nguyên định dạng không?', a: 'Có, slide được xuất PDF với đúng màu sắc, font chữ và bố cục như trên web.' },
              { q: 'AI tạo slide có chính xác không?', a: 'AI tạo bản nháp có cấu trúc từ chủ đề hoặc tài liệu của bạn. Bạn vẫn có thể chỉnh sửa trực tiếp sau khi tạo.' },
              { q: 'Có giới hạn nào trong gói Free không?', a: 'Có. Gói Free giới hạn tổng số bài, số slide và số ảnh mỗi bài, số lượt chỉnh sửa bằng AI mỗi ngày; con số cụ thể ghi trên thẻ gói ở trên. Chỉnh sửa, 12 template có sẵn và xuất tệp dùng được ở mọi gói; tải template riêng từ PowerPoint chỉ có ở gói ghi rõ quyền lợi này.' },
            ].map((faq, i) => (
              <div key={i} className="faq-card">
                <h4 className="faq-q">{tr(faq.q)}</h4>
                <p className="faq-a">{tr(faq.a)}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
