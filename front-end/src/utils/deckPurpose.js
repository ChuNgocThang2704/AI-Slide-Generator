// What the deck is for. "auto" (the default) lets the AI read it from the request and the document; picking a purpose
// overrides that. `mode` is the structure the AI builds (a lecture has objectives, worked examples and practice);
// the purposes that share a mode differ by `brief`, a sentence added to the request.
export const DECK_PURPOSES = [
  { value: 'auto', label: 'Tự động', mode: 'auto' },
  { value: 'teaching', label: 'Giảng dạy', mode: 'lecture' },
  {
    value: 'report',
    label: 'Báo cáo',
    mode: 'presentation',
    brief: {
      vi: 'Mục đích: bài báo cáo, đi từ bối cảnh đến nội dung chính và kết luận; chỉ nêu kết quả, số liệu có trong yêu cầu hoặc tài liệu.',
      en: 'Purpose: a report that goes from the context to the main content and the conclusion; state only results and figures given in the request or document.',
    },
  },
  {
    value: 'product',
    label: 'Giới thiệu sản phẩm',
    mode: 'presentation',
    brief: {
      vi: 'Mục đích: giới thiệu sản phẩm hoặc dịch vụ, nêu vấn đề của người dùng, cách sản phẩm giải quyết và lợi ích; không tự thêm giá, khách hàng hay số liệu.',
      en: 'Purpose: introduce a product or service, covering the user problem, how the product solves it and the benefits; do not add prices, customers or figures.',
    },
  },
  {
    value: 'proposal',
    label: 'Đề xuất kế hoạch',
    mode: 'presentation',
    brief: {
      vi: 'Mục đích: đề xuất kế hoạch, nêu thực trạng, giải pháp và các bước thực hiện; không tự thêm ngân sách, mốc thời gian hay cam kết kết quả.',
      en: 'Purpose: propose a plan, covering the current situation, the solution and the steps; do not add a budget, dates or promised results.',
    },
  },
];

export const purposeOf = (value) => DECK_PURPOSES.find((purpose) => purpose.value === value) || DECK_PURPOSES[0];

const hasVietnamese = (text) => /[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]/i.test(text);
const hasEnglish = (text) => /\b(the|a|an|of|for|about|and|with|create|make|from|on)\b/i.test(text);

/** The request sent to the AI: what the user wrote, plus what the chosen purpose asks for, in the same language. */
export function requestFor(prompt, purposeValue) {
  const text = String(prompt || '').trim();
  const { brief } = purposeOf(purposeValue);
  if (!text || !brief) return text;
  const language = !hasVietnamese(text) && hasEnglish(text) ? 'en' : 'vi';
  return `${text}\n\n${brief[language]}`;
}
