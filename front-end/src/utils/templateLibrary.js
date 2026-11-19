export const MAX_TEMPLATE_SIZE = 50 * 1024 * 1024;

export const TEMPLATE_SORT_OPTIONS = [
  { value: 'recommended', label: 'Mặc định' },
  { value: 'createdAt:desc', label: 'Mới nhất' },
  { value: 'createdAt:asc', label: 'Cũ nhất' },
  { value: 'name:asc', label: 'Tên A-Z' },
  { value: 'name:desc', label: 'Tên Z-A' },
];

const templateExtension = (fileName = '') => {
  const separator = String(fileName).lastIndexOf('.');
  return separator >= 0 ? String(fileName).slice(separator).toLowerCase() : '';
};

export const validateTemplateFile = (file) => {
  if (!file || !['.pptx', '.potx'].includes(templateExtension(file.name))) return 'type';
  if (Number(file.size) > MAX_TEMPLATE_SIZE) return 'size';
  return '';
};

const dateValue = (value) => {
  const timestamp = new Date(value || 0).getTime();
  return Number.isNaN(timestamp) ? 0 : timestamp;
};

export const sortTemplates = (items, mode = 'recommended', builtIn = false) => {
  const templates = [...(Array.isArray(items) ? items : [])];
  const byName = (left, right) => String(left?.name || '').localeCompare(
    String(right?.name || ''),
    undefined,
    { numeric: true, sensitivity: 'base' },
  );

  if (mode === 'name:asc') return templates.sort(byName);
  if (mode === 'name:desc') return templates.sort((left, right) => byName(right, left));
  if (mode === 'createdAt:asc') return templates.sort((left, right) => dateValue(left?.createdAt) - dateValue(right?.createdAt));
  if (mode === 'createdAt:desc' || (mode === 'recommended' && !builtIn)) {
    return templates.sort((left, right) => dateValue(right?.createdAt) - dateValue(left?.createdAt));
  }
  return templates;
};
