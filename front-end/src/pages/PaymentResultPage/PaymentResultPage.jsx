import { useEffect, useState } from 'react';
import { CheckCircle2, Loader2, XCircle } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
import { useAuthStore } from '../../store';
import { subscriptionService } from '../../services/subscriptionService';
import { useI18n } from '../../i18n/I18nContext';
import './PaymentResultPage.css';

export default function PaymentResultPage({ cancelled = false }) {
  const { updateUser } = useAuthStore();
  const { tr } = useI18n();
  const location = useLocation();
  const [checking, setChecking] = useState(!cancelled);
  const [confirmed, setConfirmed] = useState(false);

  useEffect(() => {
    if (cancelled) return undefined;
    let disposed = false;
    const verify = async () => {
      const query = new URLSearchParams(location.search);
      const orderCode = query.get('paymentCode') || query.get('orderCode') || sessionStorage.getItem('pendingPaymentOrderCode');
      try {
        if (orderCode) {
          // First read our DB. If webhook already activated the plan, do not query the gateway.
          const localPayment = await subscriptionService.getPaymentStatus(orderCode);
          let activated = localPayment?.subscriptionActivated;

          // Webhook has not updated the order yet: reconcile directly with PayOS/Stripe now.
          if (!activated) {
            const verifiedPayment = await subscriptionService.verifyPayment(orderCode);
            activated = verifiedPayment?.subscriptionActivated;
          }

          if (activated && !disposed) {
            const subscription = await subscriptionService.getMySubscription();
            updateUser({ plan: String(subscription?.packageCode || '').toLowerCase() });
            sessionStorage.removeItem('pendingPaymentOrderCode');
            setConfirmed(true);
          }
          return;
        }

      } catch {
        // Gateway or webhook may still be processing. User can refresh this result page later.
      } finally {
        if (!disposed) setChecking(false);
      }
    };
    verify();
    return () => { disposed = true; };
  }, [cancelled, location.search, updateUser]);

  return (
    <main className="payment-result-page page-enter">
      <div className="payment-result-panel">
        {cancelled ? <XCircle size={48} className="payment-cancel-icon"/> : checking ? <Loader2 size={48} className="spin payment-wait-icon"/> : <CheckCircle2 size={48} className="payment-success-icon"/>}
        <h1>{tr(cancelled ? 'Đã hủy thanh toán' : checking ? 'Đang xác nhận thanh toán' : confirmed ? 'Nâng cấp thành công' : 'Đã nhận kết quả thanh toán')}</h1>
        <p>{tr(cancelled ? 'Bạn chưa bị trừ tiền và gói hiện tại vẫn được giữ nguyên.' : checking ? 'Hệ thống đang chờ cổng thanh toán xác nhận gói của bạn.' : confirmed ? 'Quyền lợi mới đã được cập nhật vào tài khoản.' : 'Nếu gói chưa đổi ngay, hệ thống sẽ cập nhật sau khi webhook được xác nhận.')}</p>
        <div className="payment-result-actions"><Link to="/dashboard" className="btn btn-primary">{tr('Về Dashboard')}</Link><Link to="/pricing" className="btn btn-ghost">{tr('Xem gói cước')}</Link></div>
      </div>
    </main>
  );
}
