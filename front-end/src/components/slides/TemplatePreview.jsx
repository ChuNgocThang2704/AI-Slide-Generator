import React from 'react';
import ElementCanvas from './ElementCanvas';
import { isCustomTemplateId, templateService } from '../../services/templateService';
import { applyCustomTemplateResult, prepareTemplateContent } from '../../utils/templateSwitching';
import './TemplatePreview.css';

const coverSlide = (title, subtitle) => ({
  id: 'template-preview', type: 'title', title, bullets: subtitle ? [subtitle] : [], elements: [],
});

// An uploaded PowerPoint template only shows its real look after the server matches a slide to
// one of its layouts; the result is the same for the same cover, so each one is fetched once.
const customCovers = new Map();

function customCover(templateId, title, subtitle) {
  const key = `${templateId}\n${title}\n${subtitle}`;
  if (!customCovers.has(key)) {
    const content = prepareTemplateContent(coverSlide(title, subtitle), 'soft-blue');
    customCovers.set(key, templateService.match(templateId, content)
      .then((match) => applyCustomTemplateResult(content, match, 'soft-blue'))
      .catch(() => {
        customCovers.delete(key);
        return null;
      }));
  }
  return customCovers.get(key);
}

function useDebounced(value, delay) {
  const [settled, setSettled] = React.useState(value);
  React.useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

// The cover of a template drawn by the real slide renderer, so its colours, fonts and ornaments
// are exactly what the editor will show. `theme` is a built-in id, a generated theme code or an
// uploaded template's id; `fallback` (a CSS background) is shown while an uploaded one loads.
export default function TemplatePreview({ theme, title, subtitle = '', fallback = '#ffffff', className = '' }) {
  const ref = React.useRef(null);
  const [scale, setScale] = React.useState(0);
  const custom = isCustomTemplateId(theme);
  const settledTitle = useDebounced(title, custom ? 600 : 0);
  const [customSlide, setCustomSlide] = React.useState(null);

  React.useEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    setScale(node.clientWidth / 960);
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(() => setScale(node.clientWidth / 960));
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  React.useEffect(() => {
    if (!custom) return undefined;
    let cancelled = false;
    customCover(theme, settledTitle, subtitle).then((slide) => {
      if (!cancelled) setCustomSlide({ theme, slide });
    });
    return () => { cancelled = true; };
  }, [custom, theme, settledTitle, subtitle]);

  // A different uploaded template keeps its plain background until its own cover arrives.
  const slide = custom ? (customSlide?.theme === theme ? customSlide.slide : null) : coverSlide(title, subtitle);
  return (
    <div className={`template-preview ${className}`} ref={ref} style={{ background: fallback }}>
      {slide && scale > 0 && (
        <div className="template-preview-stage" style={{ transform: `scale(${scale})` }}>
          <ElementCanvas
            slide={slide}
            theme={theme}
            scale={1}
            readonly
            preserveTemplateStyles={custom}
            onUpdate={() => {}}
          />
        </div>
      )}
    </div>
  );
}
