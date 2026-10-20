import {
  AlignHorizontalDistributeCenter, AlignHorizontalJustifyCenter, AlignHorizontalJustifyEnd, AlignHorizontalJustifyStart,
  AlignVerticalDistributeCenter, AlignVerticalJustifyCenter, AlignVerticalJustifyEnd, AlignVerticalJustifyStart,
  Group, Ungroup,
} from 'lucide-react';
import './SelectionTools.css';
import { useI18n } from '../../i18n/I18nContext';

const stop = (event) => event.stopPropagation();

const ALIGNS = [
  ['left', 'Căn trái', AlignHorizontalJustifyStart],
  ['center', 'Căn giữa ngang', AlignHorizontalJustifyCenter],
  ['right', 'Căn phải', AlignHorizontalJustifyEnd],
  ['top', 'Căn trên', AlignVerticalJustifyStart],
  ['middle', 'Căn giữa dọc', AlignVerticalJustifyCenter],
  ['bottom', 'Căn dưới', AlignVerticalJustifyEnd],
];

/** Alignment, distribution and grouping for the current selection. */
export default function SelectionTools({ count, canGroup, canUngroup, onAlign, onDistribute, onGroup, onUngroup }) {
  const { tr } = useI18n();
  const target = tr(count > 1 ? 'các phần tử đã chọn' : 'trang chiếu');
  return (
    <div className="selection-tools" onPointerDown={stop}>
      <div className="st-title">{tr('Căn chỉnh theo {{target}}', { target })}</div>
      <div className="st-row">
        {ALIGNS.map(([mode, label, Icon]) => (
          <button key={mode} type="button" title={tr(label)} aria-label={tr(label)} onClick={() => onAlign(mode)}>
            <Icon size={16} />
          </button>
        ))}
      </div>
      <div className="st-title">{tr('Phân bố đều')}</div>
      <div className="st-row">
        <button type="button" title={tr('Phân bố đều theo chiều ngang (cần ≥ 3 phần tử)')} aria-label={tr('Phân bố ngang')} disabled={count < 3} onClick={() => onDistribute('h')}>
          <AlignHorizontalDistributeCenter size={16} />
        </button>
        <button type="button" title={tr('Phân bố đều theo chiều dọc (cần ≥ 3 phần tử)')} aria-label={tr('Phân bố dọc')} disabled={count < 3} onClick={() => onDistribute('v')}>
          <AlignVerticalDistributeCenter size={16} />
        </button>
      </div>
      <div className="st-title">{tr('Nhóm')}</div>
      <div className="st-row wide">
        <button type="button" disabled={!canGroup} onClick={onGroup} title={tr('Gộp nhóm (Ctrl+G)')}><Group size={15} /> {tr('Gộp nhóm')}</button>
        <button type="button" disabled={!canUngroup} onClick={onUngroup} title={tr('Tách nhóm (Ctrl+Shift+G)')}><Ungroup size={15} /> {tr('Tách nhóm')}</button>
      </div>
    </div>
  );
}
