// Constants and small helpers shared by the admin pages.

export const toLocalDateInput = (date) => {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

export const USER_STATUS_META = {
  0: { label: 'Mới tạo', className: 'created' },
  1: { label: 'Đã xác thực', className: 'verified' },
  2: { label: 'Hoạt động', className: 'active' },
  3: { label: 'Dừng sử dụng', className: 'deactivated' }
};

// status là số user-service trả: 0 mới tạo, 1 đã xác thực, 2 hoạt động, 3 dừng sử dụng.
export const getUserStatusMeta = (status) => (
  USER_STATUS_META[status] || { label: `Không xác định (${status})`, className: 'unknown' }
);

export const PACKAGE_META = {
  FREE: { label: 'Gói Miễn Phí', className: 'free' },
  PRO: { label: 'Gói Chuyên Nghiệp', className: 'pro' },
  ULTRA: { label: 'Gói Vô Cực', className: 'ultra' }
};

export const getPackageMeta = (packageCode) => {
  const normalized = String(packageCode ?? '').toUpperCase();
  return PACKAGE_META[normalized] || { label: 'Chưa xác định', className: 'unknown' };
};

// The package a row is about, from its code or its Vietnamese name ("Gói Vô Cực - Hàng năm").
export const packageTone = (value) => {
  const text = String(value || '').toLowerCase();
  if (/ultra|vô cực/.test(text)) return 'ultra';
  if (/pro|chuyên nghiệp/.test(text)) return 'pro';
  return 'free';
};

export const roleNamesOf = (member) => (member?.roles || []).map((role) => role?.name || role?.code).filter(Boolean);
export const isAdminMember = (member) => roleNamesOf(member).some((name) => name === 'ADMIN' || name === 'ROLE_ADMIN');

export const emptyUserForm = {
  fullName: '', email: '', password: '', phoneNumber: '', dateOfBirth: '', avatarUrl: '',
  status: 2, emailVerified: true, isAdmin: false
};

export const initialUserFilters = {
  page: 0,
  size: 10,
  search: '',
  status: '',
  role: ''
};

export const paginationOf = (data, fallback) => ({
  page: data?.page ?? fallback.page,
  size: data?.size ?? fallback.size,
  totalElements: data?.totalElements ?? 0,
  totalPages: data?.totalPages ?? 0
});

export const formatLastLogin = (lastLoginAt, locale, tr) => {
  if (!lastLoginAt) return tr('Chưa đăng nhập');
  const date = new Date(lastLoginAt);
  if (Number.isNaN(date.getTime())) return tr('Không hợp lệ');
  return new Intl.DateTimeFormat(locale, {
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit'
  }).format(date);
};

export const formatCurrency = (amount, currency = 'VND') => {
  if (amount === undefined || amount === null) return '0';
  if (currency === 'VND') {
    return new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' }).format(amount);
  }
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(amount);
};
