import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ChevronLeft, ChevronRight, Copy, Eye, Loader2, Pencil, Plus, RotateCcw, Save, Search, Shield, Trash2, User, X,
} from 'lucide-react';
import { confirmDialog } from '../../services/dialogService';
import { useAuthStore, useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { useI18n } from '../../i18n/I18nContext';
import {
  USER_STATUS_META, emptyUserForm, formatLastLogin, getPackageMeta, getUserStatusMeta,
  initialUserFilters, isAdminMember, paginationOf, planRoleOf, roleNamesOf,
} from './adminShared.js';
import AdminPageFrame from './AdminPageFrame.jsx';
import './Admin.css';
import SelectMenu from '../../components/common/SelectMenu';
import DatePicker from '../../components/common/DatePicker';
import { useContextMenu } from '../../components/common/useContextMenu';

export default function AdminUsersPage() {
  const { tr, locale } = useI18n();
  const { user } = useAuthStore();
  const { addToast } = useUIStore();
  const { openMenu, contextMenu } = useContextMenu({ ariaLabel: tr('Thao tác với tài khoản') });
  const [loading, setLoading] = useState(true);

  const [usersList, setUsersList] = useState([]);
  const [userFilters, setUserFilters] = useState(initialUserFilters);
  const userFiltersRef = useRef(initialUserFilters);
  const [usersPagination, setUsersPagination] = useState({ page: 0, size: 10, totalElements: 0, totalPages: 0 });
  const [userDialog, setUserDialog] = useState(null);
  const [userForm, setUserForm] = useState(emptyUserForm);
  const [userDialogLoading, setUserDialogLoading] = useState(false);
  const [userSaving, setUserSaving] = useState(false);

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

  const loadUsersPage = useCallback(async (filters) => {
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
  }, [addToast, tr]);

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

  const copyEmail = async (email) => {
    try {
      await navigator.clipboard.writeText(email);
      addToast(tr('Đã sao chép email'), 'success');
    } catch {
      addToast(tr('Không thể sao chép email'), 'error');
    }
  };

  // Right-click on a member row: the row's buttons, the role switch and copying the email, in one place.
  const openMemberMenu = (event, member) => {
    const admin = isAdminMember(member);
    const self = member.email === user?.email;
    const roleLocked = roleSavingId === member.id || self || (admin && adminCount <= 1);
    openMenu(event, [
      { id: 'view', label: tr('Xem chi tiết'), icon: Eye, onSelect: () => openUser(member, 'view') },
      { id: 'edit', label: tr('Chỉnh sửa'), icon: Pencil, onSelect: () => openUser(member, 'edit') },
      member.email && { id: 'copy-email', label: tr('Sao chép email'), icon: Copy, onSelect: () => void copyEmail(member.email) },
      { type: 'separator' },
      admin
        ? { id: 'make-user', label: tr('Chuyển thành User'), icon: User, disabled: roleLocked, onSelect: () => handleRoleChange(member, false) }
        : { id: 'make-admin', label: tr('Cấp quyền Admin'), icon: Shield, disabled: roleLocked, onSelect: () => handleRoleChange(member, true) },
      { type: 'separator' },
      { id: 'delete', label: tr('Xóa tài khoản'), icon: Trash2, danger: true, disabled: self, onSelect: () => handleDeleteUser(member.id) },
    ]);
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

  // First visit: load page 0. Errors show a toast and leave the table empty (no placeholder users).
  useEffect(() => {
    const timer = window.setTimeout(() => void loadUsersPage({}), 0);
    return () => window.clearTimeout(timer);
  }, [loadUsersPage]);

  return (
    <AdminPageFrame loading={loading}>
      <div className="pane-header member-pane-header">
        <button type="button" className="admin-primary-btn" onClick={openCreateUser}>
          <Plus size={15} /> {tr('Thêm người dùng')}
        </button>
      </div>

      <form className="member-filter-bar" onSubmit={(event) => { event.preventDefault(); applyUserFilters(); }}>
        <label className="member-search-field">
          <Search size={15} />
          <input name="search" value={userFilters.search} onChange={updateUserFilter} placeholder={tr('Tìm theo tên hoặc email')} aria-label={tr('Tìm theo tên hoặc email')} />
        </label>
        <SelectMenu size="sm" className="member-filter-select" ariaLabel={tr('Lọc theo trạng thái')} value={userFilters.status}
          options={[{ value: '', label: tr('Tất cả trạng thái') }, ...Object.entries(USER_STATUS_META).map(([value, meta]) => ({ value, label: tr(meta.label) }))]}
          onChange={(value) => setUserFilters((current) => ({ ...current, status: value }))} />
        <SelectMenu size="sm" className="member-filter-select" ariaLabel={tr('Lọc theo vai trò')} value={userFilters.role}
          options={[{ value: '', label: tr('Tất cả vai trò') }, { value: 'USER', label: tr('Người dùng') }, { value: 'ADMIN', label: tr('Quản trị viên') }]}
          onChange={(value) => setUserFilters((current) => ({ ...current, role: value }))} />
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
              <tr key={u.id} onContextMenu={(event) => openMemberMenu(event, u)}>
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
          <span className="member-page-size">{tr('Số dòng')}<SelectMenu size="xs" ariaLabel={tr('Số dòng')} value={String(userFilters.size)} options={['10', '20', '50'].map((v) => ({ value: v, label: v }))} onChange={(v) => applyUserFilters({ size: Number(v) })} /></span>
          <button type="button" className="admin-icon-btn" onClick={() => void loadUsersPage({ page: usersPagination.page - 1 })} disabled={usersPagination.page <= 0} aria-label={tr('Trang trước')}><ChevronLeft size={16} /></button>
          <span>{tr('Trang')} <strong>{usersPagination.totalPages ? usersPagination.page + 1 : 0}</strong> / <strong>{usersPagination.totalPages}</strong></span>
          <button type="button" className="admin-icon-btn" onClick={() => void loadUsersPage({ page: usersPagination.page + 1 })} disabled={usersPagination.page + 1 >= usersPagination.totalPages} aria-label={tr('Trang sau')}><ChevronRight size={16} /></button>
        </div>
      </div>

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
                  <div className="admin-user-form-field"><span>{tr('Ngày sinh')}</span><DatePicker className="admin-user-form-date" value={userForm.dateOfBirth} max={new Date().toLocaleDateString('sv-SE')} clearable disabled={userDialog.mode === 'view'} ariaLabel={tr('Ngày sinh')} onChange={(value) => setUserForm((current) => ({ ...current, dateOfBirth: value }))} /></div>
                  <div className="admin-user-form-field"><span>{tr('Trạng thái')}</span><SelectMenu size="sm" className="admin-user-form-select" ariaLabel={tr('Trạng thái')} value={userForm.status} disabled={userDialog.mode === 'view'} options={Object.entries(USER_STATUS_META).map(([value, meta]) => ({ value, label: tr(meta.label) }))} onChange={(value) => setUserForm((current) => ({ ...current, status: value }))} /></div>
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
      {contextMenu}
    </AdminPageFrame>
  );
}
