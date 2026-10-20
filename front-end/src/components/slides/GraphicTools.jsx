import { isValidColor } from '../../utils/shapeLibrary';
import './GraphicTools.css';
import { useI18n } from '../../i18n/I18nContext';

const stop = (event) => event.stopPropagation();

const hexOr = (value, fallback) => (isValidColor(value) ? value : fallback);

/** Colour, outline and opacity of the selected shape or icon. */
export function GraphicInspector({ element, onChange }) {
  const { tr } = useI18n();
  const isIcon = element.type === 'icon';
  const opacity = Math.round((element.opacity ?? 1) * 100);
  const noFill = !isIcon && (element.fill === 'transparent' || !element.fill);

  return (
    <div className="graphic-inspector" onPointerDown={stop}>
      {isIcon ? (
        <>
          <label className="gi-row">
            <span>{tr('Màu')}</span>
            <input type="color" value={hexOr(element.color, '#6c63ff')} onChange={(event) => onChange({ color: event.target.value })} />
          </label>
          <label className="gi-row">
            <span>{tr('Độ dày nét')}</span>
            <input type="range" min="1" max="4" step="0.5" value={element.strokeWidth || 2} onChange={(event) => onChange({ strokeWidth: Number(event.target.value) })} />
          </label>
        </>
      ) : (
        <>
          <div className="gi-row">
            <span>{tr('Màu nền')}</span>
            <span className="gi-inline">
              <input type="color" value={hexOr(element.fill, '#6c63ff')} disabled={noFill} onChange={(event) => onChange({ fill: event.target.value })} />
              <label className="gi-check">
                <input type="checkbox" checked={noFill} onChange={(event) => onChange({ fill: event.target.checked ? 'transparent' : hexOr(element.borderColor, '#6c63ff') })} /> {tr('Không tô')}
              </label>
            </span>
          </div>
          <div className="gi-row">
            <span>{tr('Viền')}</span>
            <span className="gi-inline">
              <input
                type="color"
                value={hexOr(element.borderColor, '#6c63ff')}
                onChange={(event) => onChange({ borderColor: event.target.value, borderWidth: element.borderWidth || 2 })}
              />
              <input type="range" min="0" max="16" value={element.borderWidth || 0} aria-label={tr('Độ dày viền')} onChange={(event) => onChange({ borderWidth: Number(event.target.value), borderColor: element.borderColor && element.borderColor !== 'transparent' ? element.borderColor : '#6c63ff' })} />
            </span>
          </div>
        </>
      )}
      <label className="gi-row">
        <span>{tr('Độ mờ')}</span>
        <input type="range" min="10" max="100" value={opacity} aria-label={tr('Độ mờ')} onChange={(event) => onChange({ opacity: Number(event.target.value) / 100 })} />
      </label>
    </div>
  );
}
