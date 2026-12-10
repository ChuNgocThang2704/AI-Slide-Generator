import { useCallback, useEffect, useState } from 'react';
import { Copy, Loader2, Pencil, RefreshCw, Save, X } from 'lucide-react';
import { useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { useI18n } from '../../i18n/I18nContext';
import { formatCurrency } from './adminShared.js';
import { LIMIT_FIELDS, UNLIMITED, limitChanges, limitFormOf } from '../../utils/packageLimits';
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
  const [limitForm, setLimitForm] = useState({});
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
      { id: 'edit-package', label: tr('Sửa gói'), icon: Pencil, onSelect: () => openPackageEditor(subscriptionPackage) },
      subscriptionPackage.code && { id: 'copy-code', label: tr('Sao chép mã gói'), icon: Copy, onSelect: () => void copyPackageCode(subscriptionPackage.code) },
      { type: 'separator' },
      { id: 'reload', label: tr('Tải lại danh sách'), icon: RefreshCw, disabled: loading, onSelect: () => void load() },
    ]);
  };

  const openPackageEditor = (subscriptionPackage) => {
    setPackageDialog(subscriptionPackage);
    setPackageForm({
      priceVnd: String(subscriptionPackage.priceVnd ?? ''),
      priceUsd: String(subscriptionPackage.priceUsd ?? '')
    });
    setLimitForm(limitFormOf(subscriptionPackage));
  };

  const handleSavePackage = async (event) => {
    event.preventDefault();
    const priceVnd = Number(packageForm.priceVnd);
    const priceUsd = Number(packageForm.priceUsd);
    if (!Number.isFinite(priceVnd) || !Number.isFinite(priceUsd) || priceVnd < 0 || priceUsd < 0) {
      addToast(tr('Giá phải là số không âm'), 'error');
      return;
    }
    const limits = limitChanges(limitForm, packageDialog);
    if (limits.error) {
      addToast(tr(limits.error), 'error');
      return;
    }

    setPackageSaving(true);
    try {
      // Name, description and billing cycle stay as they are; prices are this package's own, limits are shared
      // by the monthly and yearly package of the plan (the server applies them to both).
      await adminService.updateSubscriptionPackage(packageDialog.id, {
        name: packageDialog.name,
        description: packageDialog.description,
        billingCycle: packageDialog.billingCycle,
        priceVnd,
        priceUsd,
        ...(Object.keys(limits.features).length ? { features: limits.features } : {})
      });
      setPackages(await adminService.getSubscriptionPackages());
      setPackageDialog(null);
      addToast(tr('Đã cập nhật gói'), 'success');
    } catch (err) {
      addToast(err.message || tr('Không thể cập nhật gói'), 'error');
    } finally {
      setPackageSaving(false);
    }
  };

  const limitValueOf = (subscriptionPackage, key) =>
    (subscriptionPackage.features || []).find((feature) => feature.featureKey === key)?.featureValue;

  const formatLimit = (field, value) => {
    if (value === undefined || value === null) return '—';
    if (field.switch) return Number(value) === 1 ? tr('Được phép') : tr('Không được phép');
    return Number(value) >= UNLIMITED ? tr('Không giới hạn') : new Intl.NumberFormat('vi-VN').format(value);
  };

  return (
    <AdminPageFrame loading={loading}>
      <div className="pane-header member-pane-header">
        <div>
          <p>{tr('Sửa giá và hạn mức của gói. Tên, mô tả và chu kỳ của gói được giữ cố định.')}</p>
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
              <th>{tr('Hạn mức')}</th>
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
                  <ul className="package-limit-list">
                    {LIMIT_FIELDS.filter((field) => limitValueOf(subscriptionPackage, field.key) !== undefined).map((field) => (
                      <li key={field.key}><span>{tr(field.label)}</span><strong>{formatLimit(field, limitValueOf(subscriptionPackage, field.key))}</strong></li>
                    ))}
                  </ul>
                </td>
                <td>
                  <button type="button" className="admin-icon-btn" onClick={() => openPackageEditor(subscriptionPackage)} title={tr('Sửa gói')} aria-label={`${tr('Sửa gói')} ${subscriptionPackage.name || subscriptionPackage.code}`}>
                    <Pencil size={14} />
                  </button>
                </td>
              </tr>
            ))}
            {!loading && packages.length === 0 && (
              <tr><td colSpan="6">{tr('Chưa có gói cước')}</td></tr>
            )}
          </tbody>
        </table>
      </div>

      {packageDialog && (
        <div className="admin-modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && !packageSaving && setPackageDialog(null)}>
          <section className="admin-user-modal" role="dialog" aria-modal="true" aria-labelledby="package-price-dialog-title">
            <header className="admin-modal-header">
              <div>
                <h3 id="package-price-dialog-title">{tr('Cập nhật gói')} {packageDialog.name || packageDialog.code}</h3>
                <p>{Number(packageDialog.billingCycle) === 1 ? tr('Chu kỳ hằng năm') : tr('Chu kỳ hằng tháng')}</p>
              </div>
              <button type="button" className="admin-icon-btn" onClick={() => setPackageDialog(null)} disabled={packageSaving} aria-label={tr('Đóng')}><X size={18} /></button>
            </header>
            <form onSubmit={handleSavePackage}>
              <h4 className="package-form-section">{tr('Giá')}</h4>
              <div className="admin-user-form">
                <label><span>{tr('Giá VNĐ')}</span><input type="number" min="0" step="1" value={packageForm.priceVnd} onChange={({ target }) => setPackageForm((current) => ({ ...current, priceVnd: target.value }))} required /></label>
                <label><span>{tr('Giá USD')}</span><input type="number" min="0" step="0.01" value={packageForm.priceUsd} onChange={({ target }) => setPackageForm((current) => ({ ...current, priceUsd: target.value }))} required /></label>
              </div>
              {Object.keys(limitForm).length > 0 && (
                <>
                  <h4 className="package-form-section">{tr('Hạn mức')}</h4>
                  <p className="package-form-hint">{tr('Hạn mức áp dụng cho cả gói tháng và gói năm. Nhập 999999 để không giới hạn; 0 ở lượt dùng hằng ngày là tắt tính năng đó. AI áp dụng hạn mức mới sau tối đa 5 phút.')}</p>
                  <div className="admin-user-form">
                    {LIMIT_FIELDS.filter((field) => field.key in limitForm).map((field) => field.switch ? (
                      <label key={field.key} className="admin-check-field">
                        <input type="checkbox" checked={Boolean(limitForm[field.key])} onChange={({ target }) => setLimitForm((current) => ({ ...current, [field.key]: target.checked }))} />
                        <span>{tr(field.label)}</span>
                      </label>
                    ) : (
                      <label key={field.key}>
                        <span>{tr(field.label)}</span>
                        <input type="number" min={field.min} max={UNLIMITED} step="1" value={limitForm[field.key]} onChange={({ target }) => setLimitForm((current) => ({ ...current, [field.key]: target.value }))} required />
                      </label>
                    ))}
                  </div>
                </>
              )}
              <footer className="admin-modal-footer">
                <button type="button" className="admin-secondary-btn" onClick={() => setPackageDialog(null)} disabled={packageSaving}>{tr('Hủy')}</button>
                <button type="submit" className="admin-primary-btn" disabled={packageSaving}>{packageSaving ? <Loader2 className="spin" size={15} /> : <Save size={15} />}{tr('Lưu')}</button>
              </footer>
            </form>
          </section>
        </div>
      )}
      {contextMenu}
    </AdminPageFrame>
  );
}
