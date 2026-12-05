// Các bước theo services/task_progress.py của ai-service: lập dàn ý và viết nội dung chung khoảng 15-60% (xem trước
// dàn ý đẩy thanh lên 30), rà soát từ 60%, hình minh họa báo theo số ảnh, dựng bố cục từ 90%.
export const GENERATION_STEPS = ['Dàn ý', 'Viết nội dung', 'Rà soát', 'Hình minh họa', 'Bố cục'];

// Chỉ số bước đang chạy (0-4 trong GENERATION_STEPS) theo phần trăm tiến độ; đang vẽ ảnh thì luôn là bước "Hình minh họa".
export function generationStep(pct, drawingImages = false) {
  if (pct >= 90) return 4;
  if (drawingImages) return 3;
  if (pct >= 60) return 2;
  if (pct >= 30) return 1;
  return 0;
}

// Câu hiện dưới thanh tiến độ. Trả về khóa tiếng Việt; nơi gọi đưa qua tr() để dịch.
export function generationMessage(pct, aiStatus, drawingImages = false) {
  if (aiStatus === 'failed' || aiStatus === 'error') return 'Có lỗi xảy ra trong quá trình xử lý.';
  if (aiStatus === 'cancelled') return 'Tác vụ đã bị hủy.';
  if (pct >= 100 || aiStatus === 'completed') return 'Hoàn thành! Đang chuẩn bị mở trình soạn thảo...';
  if (pct >= 90) return 'Đang dựng bố cục slide...';
  if (drawingImages) return 'Đang tạo hình minh họa...';
  if (pct >= 60) return 'Đang rà soát và hoàn thiện nội dung...';
  if (pct >= 30) return 'AI đang viết nội dung từng slide...';
  if (pct >= 15) return 'AI đang lập dàn ý...';
  return 'Đang xây dựng nội dung và bố cục slide, vui lòng chờ...';
}
