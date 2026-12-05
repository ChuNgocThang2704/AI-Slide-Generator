import { useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { BarChart3, Camera, KeyRound, Loader2, Save, UserRound } from 'lucide-react';
import { toAvatarBlob } from './avatarImage';
import { useAuthStore, useUIStore } from '../../store';
import { authService } from '../../services/authService';
import { useI18n } from '../../i18n/I18nContext';
import MyStatistics from './MyStatistics';
import './SettingsPage.css';
import DatePicker from '../../components/common/DatePicker';

// Trang Cài đặt có hai tab: Hồ sơ (đổi tên, số điện thoại, ngày sinh, ảnh đại diện, mật khẩu) và Thống kê của tôi.
// Tab nằm trên URL (?tab=stats) để mở thẳng được.
export default function SettingsPage() {
  const { user, updateUser } = useAuthStore();
  const { addToast } = useUIStore();
  const { tr } = useI18n();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = searchParams.get('tab') === 'stats' ? 'stats' : 'profile';
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef(null);
  const [form, setForm] = useState({
    fullName: user?.name || '',
    phoneNumber: user?.phoneNumber || '',
    dateOfBirth: user?.dateOfBirth || '',
    avatarUrl: user?.avatar || '',
    currentPassword: '',
    password: '',
    confirmPassword: '',
  });

  // Đổi ảnh đại diện: kiểm loại ảnh (JPG/PNG/WebP, tối đa 10 MB), cắt vuông và thu nhỏ 256×256 ở trình duyệt
  // (toAvatarBlob) nên vừa giới hạn 2 MB của máy chủ, rồi tải lên.
  const handleAvatar = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) return addToast(tr('Chỉ hỗ trợ ảnh JPG, PNG hoặc WebP'), 'error');
    if (file.size > 10 * 1024 * 1024) return addToast(tr('Ảnh tối đa 10MB'), 'error');
    setUploading(true);
    try {
      const updated = await authService.uploadAvatar(await toAvatarBlob(file));
      updateUser(updated);
      setForm((current) => ({ ...current, avatarUrl: updated?.avatar || updated?.avatarUrl || current.avatarUrl }));
      addToast(tr('Đã cập nhật ảnh đại diện'), 'success');
    } catch (error) {
      addToast(error.message || tr('Không thể tải ảnh lên'), 'error');
    } finally {
      setUploading(false);
    }
  };

  // Tạo hàm xử lý onChange cho ô nhập của trường `key` trong biểu mẫu.
  const change = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }));

  // Lưu hồ sơ: kiểm tên không rỗng, mật khẩu mới từ 8 ký tự và khớp ô xác nhận, đổi mật khẩu thì phải nhập mật khẩu
  // hiện tại (trừ tài khoản Google chưa từng đặt mật khẩu).
  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!form.fullName.trim()) return addToast(tr('Tên hiển thị không được để trống'), 'error');
    if (form.password && form.password.length < 8) return addToast(tr('Mật khẩu mới phải có ít nhất 8 ký tự'), 'error');
    if (form.password !== form.confirmPassword) return addToast(tr('Mật khẩu xác nhận chưa khớp'), 'error');
    if (form.password && user?.hasPassword && !form.currentPassword) return addToast(tr('Nhập mật khẩu hiện tại để đổi mật khẩu'), 'error');

    setSaving(true);
    try {
      const updated = await authService.updateProfile(user.id, {
        fullName: form.fullName.trim(),
        phoneNumber: form.phoneNumber.trim() || null,
        dateOfBirth: form.dateOfBirth ? form.dateOfBirth.split('-').reverse().join('/') : null,
        avatarUrl: form.avatarUrl.trim() || null,
        password: form.password || null,
        currentPassword: form.password ? form.currentPassword || null : null,
      });
      updateUser(updated);
      setForm((current) => ({ ...current, currentPassword: '', password: '', confirmPassword: '' }));
      addToast(tr('Đã cập nhật tài khoản'), 'success');
    } catch (error) {
      addToast(error.message || tr('Không thể cập nhật tài khoản'), 'error');
    } finally {
      setSaving(false);
    }
  };

  return (
    <main className="settings-page page-enter">
      <div className="settings-shell">
        <header className="settings-heading">
          <div><h1>{tr('Hồ sơ người dùng')}</h1></div>
          <span className="settings-plan">{(user?.plan || 'free').toUpperCase()}</span>
        </header>
        <div className="settings-tabs" role="tablist">
          <button type="button" role="tab" aria-selected={tab === 'profile'} className={tab === 'profile' ? 'active' : ''} onClick={() => setSearchParams({})}><UserRound size={15}/> {tr('Thông tin tài khoản')}</button>
          <button type="button" role="tab" aria-selected={tab === 'stats'} className={tab === 'stats' ? 'active' : ''} onClick={() => setSearchParams({ tab: 'stats' })}><BarChart3 size={15}/> {tr('Thống kê sử dụng')}</button>
        </div>
        {tab === 'stats' ? <MyStatistics/> : <form className="settings-form" onSubmit={handleSubmit}>
          <section className="settings-section">
            <div className="settings-section-title"><UserRound size={18}/><span>{tr('Thông tin cá nhân')}</span></div>
            <div className="settings-profile-row">
              <button type="button" className="settings-avatar-btn" onClick={() => fileInput.current?.click()} disabled={uploading} aria-label={tr('Đổi ảnh đại diện')}>
                {form.avatarUrl || user?.avatar
                  ? <img src={form.avatarUrl || user?.avatar} alt="" className="settings-avatar"/>
                  : <span className="settings-avatar settings-avatar-initial" aria-hidden="true">{(form.fullName || user?.name || user?.email || '?').trim().charAt(0).toUpperCase()}</span>}
                <span className="settings-avatar-overlay">{uploading ? <Loader2 size={18} className="spin"/> : <Camera size={18}/>}</span>
              </button>
              <div className="settings-avatar-info">
                <button type="button" className="settings-upload-btn" onClick={() => fileInput.current?.click()} disabled={uploading}>
                  {uploading ? <Loader2 size={14} className="spin"/> : <Camera size={14}/>} {tr('Tải ảnh lên')}
                </button>
                <span>{tr('JPG, PNG hoặc WebP. Ảnh được cắt vuông và thu nhỏ trước khi tải lên.')}</span>
              </div>
              <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={handleAvatar}/>
            </div>
            <div className="settings-grid">
              <label className="settings-field"><span>{tr('Tên hiển thị')}</span><input value={form.fullName} onChange={change('fullName')} maxLength={100}/></label>
              <label className="settings-field"><span>Email</span><input value={user?.email || ''} disabled/></label>
              <label className="settings-field"><span>{tr('Số điện thoại')}</span><input value={form.phoneNumber} onChange={change('phoneNumber')} maxLength={20}/></label>
              <div className="settings-field"><span>{tr('Ngày sinh')}</span><DatePicker className="settings-date" value={form.dateOfBirth} max={new Date().toLocaleDateString('sv-SE')} clearable ariaLabel={tr('Ngày sinh')} onChange={(value) => setForm((current) => ({ ...current, dateOfBirth: value }))}/></div>
            </div>
          </section>
          <section className="settings-section">
            <div className="settings-section-title"><KeyRound size={18}/><span>{tr('Đổi mật khẩu')}</span></div>
            {!user?.hasPassword && <p className="settings-hint">{tr('Tài khoản đăng nhập bằng Google chưa có mật khẩu riêng. Đặt mật khẩu để đăng nhập được bằng email.')}</p>}
            <div className="settings-grid">
              {user?.hasPassword && <label className="settings-field"><span>{tr('Mật khẩu hiện tại')}</span><input type="password" value={form.currentPassword} onChange={change('currentPassword')} autoComplete="current-password"/></label>}
              {user?.hasPassword && <span className="settings-grid-gap"/>}
              <label className="settings-field"><span>{tr('Mật khẩu mới')}</span><input type="password" value={form.password} onChange={change('password')} autoComplete="new-password"/></label>
              <label className="settings-field"><span>{tr('Xác nhận mật khẩu')}</span><input type="password" value={form.confirmPassword} onChange={change('confirmPassword')} autoComplete="new-password"/></label>
            </div>
          </section>
          <div className="settings-actions"><button className="btn btn-primary" type="submit" disabled={saving}>{saving ? <Loader2 size={16} className="spin"/> : <Save size={16}/>} {tr('Lưu thay đổi')}</button></div>
        </form>}
      </div>
    </main>
  );
}
