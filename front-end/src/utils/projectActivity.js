const TASK_TYPE_KEYS = {
  0: 'Tạo nội dung slide',
  1: 'Tạo hình ảnh',
};

const TASK_STATUS_KEYS = {
  0: 'Đang chờ',
  1: 'Đang xử lý',
  2: 'Hoàn thành',
  3: 'Thất bại',
};

const timeOf = (value) => {
  const timestamp = new Date(value || 0).getTime();
  return Number.isFinite(timestamp) ? timestamp : 0;
};

export function taskTypeKey(taskType) {
  return TASK_TYPE_KEYS[Number(taskType)] || 'Tác vụ AI';
}

export function taskStatusKey(status) {
  return TASK_STATUS_KEYS[Number(status)] || 'Không xác định';
}

export function normalizeTaskLogs(logs) {
  if (!Array.isArray(logs)) return [];
  return logs
    .filter((item) => item?.id)
    .map((item) => ({
      ...item,
      taskType: Number(item.taskType),
      status: Number(item.status),
      taskKey: taskTypeKey(item.taskType),
      statusKey: taskStatusKey(item.status),
      failed: Number(item.status) === 3,
      active: Number(item.status) === 0 || Number(item.status) === 1,
    }))
    .sort((a, b) => timeOf(b.startedAt || b.createdAt) - timeOf(a.startedAt || a.createdAt));
}

export function taskDuration(log) {
  const startedAt = timeOf(log?.startedAt || log?.createdAt);
  const completedAt = timeOf(log?.completedAt);
  if (!startedAt || !completedAt || completedAt < startedAt) return null;
  return Math.max(0, Math.round((completedAt - startedAt) / 1000));
}
