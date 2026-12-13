// Thanh tiến độ không được tụt trong một lượt tạo: khi document-service không hỏi được ai-service một lần, nó trả về
// 0% nên thanh rơi về 0 rồi nhảy lại. Lượt đó xong, lỗi hay huỷ thì quên mốc, lượt tạo lại đếm từ đầu.
const shown = new Map();
const ENDED = ['completed', 'failed', 'cancelled'];

export function steadyProgress(projectId, answer) {
  if (!answer) return answer;
  if (ENDED.includes(answer.aiStatus)) {
    shown.delete(projectId);
    return answer;
  }
  const value = Math.max(shown.get(projectId) || 0, Number(answer.progress) || 0);
  shown.set(projectId, value);
  return { ...answer, progress: value };
}
