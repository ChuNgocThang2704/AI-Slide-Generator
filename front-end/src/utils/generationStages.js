// The stages follow services/task_progress.py in the AI service: outline and writing share 15-60% (the outline
// preview lifts the bar to 30), review runs from 60%, pictures report an image count, and the layout starts at 90%.
export const GENERATION_STEPS = ['Dàn ý', 'Viết nội dung', 'Rà soát', 'Hình minh họa', 'Bố cục'];

export function generationStep(pct, drawingImages = false) {
  if (pct >= 90) return 4;
  if (drawingImages) return 3;
  if (pct >= 60) return 2;
  if (pct >= 30) return 1;
  return 0;
}

// The sentence under the bar. Returns a Vietnamese key; callers pass it through tr().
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
