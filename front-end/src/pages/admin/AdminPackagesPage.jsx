import { useCallback, useEffect, useState } from 'react';
import { Copy, Loader2, Pencil, RefreshCw, Save, X } from 'lucide-react';
import { useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { useI18n } from '../../i18n/I18nContext';
import { formatCurrency } from './adminShared.js';
import AdminPageFrame from './AdminPageFrame.jsx';
import './Admin.css';
import { useContextMenu } from '../../components/common/useContextMenu';

export default function AdminPackagesPage() {
  const { tr } = useI18n();
  const { addToast } = useUIStore();
  const [loading, setLoading] = useState(true);
  const [packages, setPackages] = useState([]);
  const [packageDialog, setPackageDialog] = useState(null);
  const [packageForm, setPackageForm] = useState({ priceVnd: '', priceUsd: '' });
  const [packageSaving, setPackageSaving] = useState(false);
  const { openMenu, contextMenu } = useContextMenu({ ariaLabel: tr('Thao tác với gói cước') });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setPackages(await adminService.getSubscriptionPackages());
    } catch (error) {
      addToast(error.message || tr('Không thể tải danh sách gói cước'), 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast, tr]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const copyPackageCode = async (code) => {
    try {
      await navigator.clipboard.writeText(code);
      addToast(tr('Đã sao chép mã gói'), 'success');
    } catch {
      addToast(tr('Không thể sao chép mã gói'), 'error');
    }
  };

  // Right-click on a package row: edit its price, copy its code, or reload the list.
  const openPackageMenu = (event, subscriptionPackage) => {
    openMenu(event, [
      { id: 'edit-price', label: tr('Sửa giá'), icon: Pencil, onSelect: () => openPackagePriceEditor(subscriptionPackage) },
      subscriptionPackage.code && { id: 'copy-code', label: tr('Sao chép mã gói'), icon: Copy, onSelect: () => void copyPackageCode(subscriptionPackage.code) },
      { type: 'separator' },
      { id: 'reload', label: tr('Tải lại danh sách'), icon: RefreshCw, disabled: loading, onSelect: () => void load() },
    ]);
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

  return (
    <AdminPageFrame loading={loading}>
      <div className="pane-header member-pane-header">
        <div>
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
              <tr key={subscriptionPackage.id} onContextMenu={(event) => openPackageMenu(event, subscriptionPackage)}>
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
      {contextMenu}
    </AdminPageFrame>
  );
}
