export const PROJECT_STATUS_FILTERS = [
  { value: 'all', label: 'Tất cả trạng thái' },
  { value: 'completed', label: 'Hoàn thành' },
  { value: 'processing', label: 'Đang tạo...' },
  { value: 'failed', label: 'Thất bại' },
];

export const PROJECT_SORT_OPTIONS = [
  { value: 'updatedAt:desc', label: 'Mới cập nhật' },
  { value: 'createdAt:desc', label: 'Mới tạo' },
  { value: 'createdAt:asc', label: 'Cũ nhất' },
  { value: 'name:asc', label: 'Tên A-Z' },
  { value: 'name:desc', label: 'Tên Z-A' },
];

export const MAX_PROJECT_NAME_LENGTH = 120;

export function normalizeProjectName(value) {
  return String(value || '').trim().replace(/\s+/g, ' ');
}

export function projectNameError(value) {
  const name = normalizeProjectName(value);
  if (!name) return 'required';
  if (name.length > MAX_PROJECT_NAME_LENGTH) return 'tooLong';
  return null;
}

export function duplicateProjectName(value, copyLabel = 'Bản sao') {
  const name = normalizeProjectName(value) || 'Bài trình chiếu';
  const suffix = ` - ${normalizeProjectName(copyLabel) || 'Bản sao'}`;
  const available = Math.max(1, MAX_PROJECT_NAME_LENGTH - suffix.length);
  return `${name.slice(0, available).trim()}${suffix}`;
}

export function projectStatusGroup(project, progress) {
  const status = project?.status;
  const aiStatus = String(progress?.aiStatus || '').toLowerCase();
  if (Number(progress?.progress) >= 100 || progress?.projectStatus === 1 || aiStatus === 'completed'
    || status === 1) return 'completed';
  if (aiStatus === 'cancelled') return 'cancelled';
  if (progress?.projectStatus === 2 || aiStatus === 'failed' || status === 2) return 'failed';
  return 'processing';
}

