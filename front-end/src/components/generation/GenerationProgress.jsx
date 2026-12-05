import { Check } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';
import { GENERATION_STEPS, generationStep } from '../../utils/generationStages';
import './GenerationProgress.css';

// Hàng năm bước tạo bài: bước đã xong có dấu tích, bước đang chạy được làm nổi.
export function GenerationSteps({ pct, drawingImages = false }) {
  const { tr } = useI18n();
  const current = generationStep(pct, drawingImages);
  return (
    <ol className="gen-steps" aria-label={tr('Các bước tạo bài')}>
      {GENERATION_STEPS.map((label, index) => {
        const state = index < current ? 'is-done' : index === current ? 'is-current' : '';
        return (
          <li key={label} className={`gen-step ${state}`} aria-current={index === current ? 'step' : undefined}>
            <span className="gen-step-dot">{index < current ? <Check size={11} strokeWidth={3} /> : index + 1}</span>
            <span className="gen-step-label">{tr(label)}</span>
          </li>
        );
      })}
    </ol>
  );
}

// Bản xem trước: dàn ý, rồi bản nháp, làm mờ cho tới khi bài hoàn chỉnh. Chưa có gì để hiện thì các thẻ trống nhấp
// nháy thay chỗ slide để khung không bị trống. Khi chưa biết số slide (`countUnknown`, AI đang lập dàn ý) thì hiện
// vài dòng nhấp nháy thay vì thẻ, vì thẻ sẽ gợi ý một số slide mà AI chưa chọn.
export function GenerationPreview({ preview, revealed = false, placeholders = 0, countUnknown = false }) {
  const { tr } = useI18n();
  const slides = preview?.slides || [];
  if (!slides.length && countUnknown) {
    return (
      <div className="gen-preview">
        <p className="gen-preview-label">{tr('AI đang chọn số slide và lập dàn ý theo nội dung')}</p>
        <div className="gen-preview-pending" aria-hidden="true">
          <span className="gen-preview-line is-title" />
          <span className="gen-preview-line" />
          <span className="gen-preview-line is-short" />
        </div>
      </div>
    );
  }
  if (!slides.length && !placeholders) return null;
  return (
    <div className="gen-preview">
      <p className="gen-preview-label">
        {!slides.length
          ? tr('Bản xem trước sẽ hiện khi có bản nháp đầu tiên')
          : preview.stage === 'outline' ? tr('Dàn ý đã lập — đang viết nội dung') : tr('Bản nháp — đang soát và hoàn thiện')}
      </p>
      <div className={`gen-preview-grid${revealed ? ' is-revealed' : ''}${slides.length ? '' : ' is-empty'}`} aria-hidden="true">
        {slides.length
          ? slides.map((slide, index) => (
            <div
              key={index}
              className={`gen-preview-slide${index === 0 ? ' is-cover' : ''}`}
              style={{ animationDelay: `${Math.min(index, 20) * 60}ms` }}
            >
              <span className="gen-preview-number">{index + 1}</span>
              <strong className="gen-preview-title">{slide.title}</strong>
              {index > 0 && (slide.bullets || []).slice(0, 3).map((bullet, i) => (
                <span key={i} className="gen-preview-bullet">{bullet}</span>
              ))}
            </div>
          ))
          : Array.from({ length: placeholders }, (_, index) => (
            <div key={index} className="gen-preview-slide is-placeholder">
              <span className="gen-preview-line is-title" />
              <span className="gen-preview-line" />
              <span className="gen-preview-line is-short" />
            </div>
          ))}
      </div>
    </div>
  );
}
