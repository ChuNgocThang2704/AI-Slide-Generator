import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowRight, ChevronLeft, ChevronRight, Loader2, Presentation, X } from 'lucide-react';
import ElementCanvas from '../../components/slides/ElementCanvas';
import { useI18n } from '../../i18n/I18nContext';

function SlidePreviewCanvas({ slide, theme, className = '' }) {
  const hostRef = useRef(null);
  const [scale, setScale] = useState(0.5);

  useEffect(() => {
    if (!hostRef.current) return undefined;
    const updateScale = () => {
      const width = hostRef.current?.clientWidth || 0;
      if (width > 0) setScale(width / 960);
    };
    updateScale();
    const observer = new ResizeObserver(updateScale);
    observer.observe(hostRef.current);
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={hostRef} className={`preview-slide-host ${className}`.trim()}>
      <div className="preview-slide-canvas" style={{ transform: `scale(${scale})` }}>
        <ElementCanvas slide={slide} theme={theme || 'soft-blue'} scale={1} readonly />
      </div>
    </div>
  );
}

export default function PresentationPreviewDialog({ preview, onClose, onOpenEditor }) {
  const { tr } = useI18n();
  const dialogRef = useRef(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const slides = preview?.slides || [];
  const currentIndex = Math.min(activeIndex, Math.max(0, slides.length - 1));
  const activeSlide = slides[currentIndex] || slides[0];
  const canNavigate = slides.length > 1;

  useEffect(() => {
    if (!preview) return undefined;
    const previousOverflow = document.body.style.overflow;
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') onClose();
      if (event.key === 'ArrowLeft' && canNavigate) {
        setActiveIndex((current) => (current - 1 + slides.length) % slides.length);
      }
      if (event.key === 'ArrowRight' && canNavigate) {
        setActiveIndex((current) => (current + 1) % slides.length);
      }
    };
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', handleKeyDown);
    const focusFrame = window.requestAnimationFrame(() => dialogRef.current?.focus());
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', handleKeyDown);
      window.cancelAnimationFrame(focusFrame);
    };
  }, [canNavigate, onClose, preview, slides.length]);

  if (!preview) return null;

  const previousSlide = () => setActiveIndex((current) => (current - 1 + slides.length) % slides.length);
  const nextSlide = () => setActiveIndex((current) => (current + 1) % slides.length);

  return createPortal(
    <div className="presentation-preview-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section ref={dialogRef} className="presentation-preview-dialog" role="dialog" aria-modal="true" aria-labelledby="presentation-preview-title" tabIndex={-1}>
        <header className="presentation-preview-header">
          <div className="presentation-preview-heading">
            <span className="presentation-preview-icon"><Presentation size={19} /></span>
            <div>
              <small>{tr('Xem trước bài trình chiếu')}</small>
              <h2 id="presentation-preview-title">{preview.name}</h2>
            </div>
          </div>
          <div className="presentation-preview-header-actions">
            {preview.loading && slides.length > 0 && <span className="presentation-preview-sync"><Loader2 size={13} className="spin" /> {tr('Đang tải thêm slide')}</span>}
            <button type="button" className="presentation-preview-close" onClick={onClose} title={tr('Đóng')} aria-label={tr('Đóng')}><X size={19} /></button>
          </div>
        </header>

        {preview.loading && slides.length === 0 ? (
          <div className="presentation-preview-state">
            <Loader2 size={30} className="spin" />
            <strong>{tr('Đang tải toàn bộ bài trình chiếu...')}</strong>
          </div>
        ) : !activeSlide ? (
          <div className="presentation-preview-state error">
            <Presentation size={36} />
            <strong>{preview.error || tr('Bài trình chiếu chưa có nội dung')}</strong>
          </div>
        ) : (
          <div className="presentation-preview-body">
            <aside className="presentation-preview-thumbnails" aria-label={tr('Danh sách slide')}>
              {slides.map((slide, index) => (
                <button
                  type="button"
                  key={slide.id || index}
                  className={`presentation-preview-thumbnail${index === currentIndex ? ' active' : ''}`}
                  onClick={() => setActiveIndex(index)}
                  aria-current={index === currentIndex ? 'true' : undefined}
                  aria-label={tr('Mở slide {{number}}', { number: index + 1 })}
                >
                  <span className="presentation-preview-thumbnail-number">{index + 1}</span>
                  <SlidePreviewCanvas slide={slide} theme={preview.project.templateId} />
                </button>
              ))}
            </aside>

            <main className="presentation-preview-stage">
              <div className="presentation-preview-canvas-wrap">
                <SlidePreviewCanvas key={activeSlide.id || currentIndex} slide={activeSlide} theme={preview.project.templateId} className="large" />
                {canNavigate && (
                  <>
                    <button type="button" className="presentation-preview-nav previous" onClick={previousSlide} title={tr('Slide trước')} aria-label={tr('Slide trước')}><ChevronLeft size={21} /></button>
                    <button type="button" className="presentation-preview-nav next" onClick={nextSlide} title={tr('Slide tiếp theo')} aria-label={tr('Slide tiếp theo')}><ChevronRight size={21} /></button>
                  </>
                )}
              </div>
              {preview.error && <div className="presentation-preview-warning">{preview.error}</div>}
            </main>
          </div>
        )}

        <footer className="presentation-preview-footer">
          <span className="presentation-preview-count">
            {slides.length ? tr('Slide {{current}} / {{total}}', { current: currentIndex + 1, total: slides.length }) : tr('Chưa có slide')}
          </span>
          <div className="presentation-preview-actions">
            <button type="button" className="btn btn-secondary" onClick={onClose}>{tr('Đóng')}</button>
            <button type="button" className="btn btn-primary" onClick={onOpenEditor} disabled={!slides.length}>
              {tr('Mở trong editor')} <ArrowRight size={16} />
            </button>
          </div>
        </footer>
      </section>
    </div>,
    document.body,
  );
}
