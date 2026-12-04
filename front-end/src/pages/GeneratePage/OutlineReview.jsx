import { useState } from 'react';
import {
  ArrowLeft, ArrowUp, ArrowDown, Trash2, Plus, GripVertical, Sparkles, Wand2, Loader2, FileText, ListChecks,
  ArrowUpToLine, ArrowDownToLine, Copy,
} from 'lucide-react';
import { projectService } from '../../services/documentService';
import { useUIStore } from '../../store';
import { useI18n } from '../../i18n/I18nContext';
import { useContextMenu } from '../../components/common/useContextMenu';
import { moveOutlineSlideTo, nextOutlineKey, toOutlineSlides } from '../../utils/outlineOrder';

// What each slide of a planned outline is for, as shown to the user while reviewing it.
const OUTLINE_ROLE_LABELS = {
  learning_objectives: 'Mục tiêu',
  worked_example: 'Ví dụ có lời giải',
  demonstration: 'Minh họa',
  practice: 'Bài tập',
  knowledge_check: 'Kiểm tra',
  summary: 'Tổng kết',
};

// Changes that are slow to make by hand; a chip only fills the request box, the user can still edit it.
const REVISION_SUGGESTIONS = [
  'Thêm 1 slide bài tập sau phần ví dụ',
  'Thêm 1 slide ví dụ minh họa',
  'Rút gọn bớt 2 slide',
  'Gộp các slide trùng ý',
];

const MAX_SLIDES = 40;

/**
 * The outline review step, on its own page: the slide list on the left (edit, add, remove, drag to reorder) and,
 * on the right, a box to ask the AI for changes that are slow to make by hand. The cover and the closing slide stay
 * first and last. `draft` is { taskId, deckTitle, slides: [{ key, source_index, title, purpose, role }] }.
 */
export default function OutlineReview({ draft, setDraft, prompt, fileName, onBack, onApprove }) {
  const { tr } = useI18n();
  const { addToast } = useUIStore();
  // A row is draggable only while its grip is held, so the text fields inside it still select text normally.
  // `gap` is where the dragged slide would land (a line above that row).
  const [drag, setDrag] = useState({ armed: null, from: null, gap: null });
  const [request, setRequest] = useState('');
  const [revising, setRevising] = useState(false);
  const [lastRequest, setLastRequest] = useState('');
  // How many more times the AI may revise this outline (the server counts and enforces it); null until known.
  const [revisionsLeft, setRevisionsLeft] = useState(null);
  const outOfRevisions = revisionsLeft === 0;
  const { openMenu, contextMenu } = useContextMenu({ ariaLabel: tr('Thao tác với slide trong dàn ý') });

  const slides = draft.slides;
  const last = slides.length - 1;
  const ready = slides.length >= 2 && slides.every((slide) => slide.title.trim());

  const update = (index, field, value) => setDraft((current) => ({
    ...current,
    slides: current.slides.map((slide, i) => (i === index ? { ...slide, [field]: value } : slide)),
  }));
  const move = (index, step) => setDraft((current) => {
    const target = index + step;
    const end = current.slides.length - 1;
    if (index <= 0 || index >= end || target <= 0 || target >= end) return current;
    const next = [...current.slides];
    [next[index], next[target]] = [next[target], next[index]];
    return { ...current, slides: next };
  });
  const remove = (index) => setDraft((current) => ({
    ...current,
    slides: current.slides.filter((_, i) => i !== index || i === 0 || i === current.slides.length - 1),
  }));
  const insertAt = (position, slide = { source_index: null, title: '', purpose: '', role: '' }) => setDraft((current) => {
    if (current.slides.length >= MAX_SLIDES) return current;
    const next = [...current.slides];
    const at = Math.max(1, Math.min(position, next.length - 1));
    next.splice(at, 0, { ...slide, key: nextOutlineKey() });
    return { ...current, slides: next };
  });
  const add = () => insertAt(slides.length - 1);
  const duplicate = (index) => {
    const { title, purpose, role } = slides[index];
    insertAt(index + 1, { source_index: null, title, purpose, role });
  };

  // Right-click on a row (not inside its text fields, where the browser's own menu is the useful one).
  const openRowMenu = (event, index) => {
    if (event.target.closest('input, textarea')) return;
    const fixed = index === 0 || index === last;
    const full = slides.length >= MAX_SLIDES;
    openMenu(event, [
      { id: 'add-above', label: tr('Thêm slide phía trên'), icon: ArrowUpToLine, disabled: revising || full || index === 0, onSelect: () => insertAt(index) },
      { id: 'add-below', label: tr('Thêm slide phía dưới'), icon: ArrowDownToLine, disabled: revising || full || index === last, onSelect: () => insertAt(index + 1) },
      { id: 'duplicate', label: tr('Nhân bản slide'), icon: Copy, disabled: revising || full || fixed, onSelect: () => duplicate(index) },
      { type: 'separator' },
      { id: 'up', label: tr('Đưa lên'), icon: ArrowUp, disabled: revising || fixed || index <= 1, onSelect: () => move(index, -1) },
      { id: 'down', label: tr('Đưa xuống'), icon: ArrowDown, disabled: revising || fixed || index >= last - 1, onSelect: () => move(index, 1) },
      { type: 'separator' },
      { id: 'delete', label: tr('Xóa slide'), icon: Trash2, danger: true, disabled: revising || fixed, onSelect: () => remove(index) },
    ]);
  };
  const drop = () => {
    if (drag.from != null && drag.gap != null) {
      setDraft((current) => ({ ...current, slides: moveOutlineSlideTo(current.slides, drag.from, drag.gap) }));
    }
    setDrag({ armed: null, from: null, gap: null });
  };
  const dragOver = (event, index) => {
    if (drag.from == null) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    const rect = event.currentTarget.getBoundingClientRect();
    const below = event.clientY > rect.top + rect.height / 2;
    const gap = Math.max(1, Math.min(last, below ? index + 1 : index));
    if (gap !== drag.gap) setDrag((current) => ({ ...current, gap }));
  };

  const approve = () => {
    if (!ready) {
      addToast(tr('Slide nào cũng cần có tiêu đề'), 'error');
      return;
    }
    onApprove();
  };

  // The AI changes the outline as it is on screen, the user's own edits included, and returns the whole new outline.
  const revise = async () => {
    const instruction = request.trim();
    if (instruction.length < 3) {
      addToast(tr('Hãy nhập yêu cầu sửa dàn ý.'), 'error');
      return;
    }
    // A slide without a title would be lost on the way to the AI, so it is named first.
    if (!ready) {
      addToast(tr('Slide nào cũng cần có tiêu đề'), 'error');
      return;
    }
    setRevising(true);
    try {
      const shown = slides
        .map(({ source_index, title, purpose }) => ({
          source_index: Number.isInteger(source_index) ? source_index : null,
          title: title.trim(),
          purpose: purpose.trim(),
        }));
      const result = await projectService.reviseOutline(draft.taskId, shown, instruction);
      const next = toOutlineSlides(result?.outline);
      if (next.length < 2) throw new Error(tr('AI chưa sửa được dàn ý theo yêu cầu này.'));
      setDraft((current) => ({ ...current, deckTitle: result.deckTitle || current.deckTitle, slides: next }));
      setLastRequest(instruction);
      if (Number.isInteger(result?.revisionsLeft)) setRevisionsLeft(result.revisionsLeft);
      setRequest('');
      addToast(tr('AI đã sửa dàn ý. Bạn xem lại trước khi tạo slide.'), 'success');
    } catch (error) {
      addToast(error.message || tr('AI chưa sửa được dàn ý theo yêu cầu này.'), 'error');
    } finally {
      setRevising(false);
    }
  };

  return (
    <div className="olr-page">
      <header className="olr-head">
        <button type="button" className="olr-back" onClick={onBack} disabled={revising}>
          <ArrowLeft size={16} /> {tr('Sửa yêu cầu')}
        </button>
        <div className="olr-title">
          <h1><ListChecks size={22} /> {tr('Dàn ý bài trình chiếu')}</h1>
          {draft.deckTitle && <p>{draft.deckTitle}</p>}
        </div>
        <span className="olr-count">{slides.length} {tr('slide')}</span>
      </header>

      <div className="olr-body">
        <section className={`olr-list${revising ? ' is-busy' : ''}`} aria-busy={revising}>
          <p className="olr-hint">{tr('Kéo ⋮⋮ để đổi thứ tự. AI viết từng slide theo dàn ý này.')}</p>
          {slides.map((slide, index) => {
            const fixed = index === 0 || index === last;
            const roleLabel = index === 0 ? 'Bìa' : OUTLINE_ROLE_LABELS[slide.role];
            const showGap = drag.from != null && drag.gap !== drag.from && drag.gap !== drag.from + 1;
            const lineAbove = showGap && drag.gap === index;
            const lineBelow = showGap && drag.gap === index + 1 && index === last - 1;
            return (
              <div
                key={slide.key}
                className={`outline-item${fixed ? ' fixed' : ''}${drag.from === index ? ' is-dragging' : ''}${lineAbove ? ' drop-above' : ''}${lineBelow ? ' drop-below' : ''}`}
                draggable={!fixed && drag.armed === index}
                onDragStart={(event) => {
                  event.dataTransfer.effectAllowed = 'move';
                  event.dataTransfer.setData('text/plain', String(index));
                  setDrag({ armed: index, from: index, gap: null });
                }}
                onDragOver={(event) => dragOver(event, index)}
                onDrop={(event) => { event.preventDefault(); drop(); }}
                onDragEnd={() => setDrag({ armed: null, from: null, gap: null })}
                onContextMenu={(event) => openRowMenu(event, index)}
              >
                {fixed ? (
                  <span className="outline-grip is-fixed" aria-hidden="true" />
                ) : (
                  <span
                    className="outline-grip"
                    title={tr('Kéo để đổi vị trí')}
                    aria-hidden="true"
                    onPointerDown={() => setDrag((current) => ({ ...current, armed: index }))}
                    onPointerUp={() => setDrag((current) => (current.from == null ? { ...current, armed: null } : current))}
                  >
                    <GripVertical size={16} />
                  </span>
                )}
                <span className="outline-num">{index + 1}</span>
                <div className="outline-fields">
                  <div className="outline-title-row">
                    <input
                      className="outline-title-input"
                      value={slide.title}
                      onChange={(event) => update(index, 'title', event.target.value)}
                      placeholder={tr('Tiêu đề slide')}
                      maxLength={200}
                      aria-label={`${tr('Tiêu đề slide')} ${index + 1}`}
                    />
                    {roleLabel && <span className="outline-role" data-role={index === 0 ? 'cover' : slide.role}>{tr(roleLabel)}</span>}
                  </div>
                  <textarea
                    className="outline-purpose-input"
                    value={slide.purpose}
                    onChange={(event) => update(index, 'purpose', event.target.value)}
                    placeholder={tr('Slide này trình bày gì')}
                    maxLength={600}
                    rows={1}
                    aria-label={`${tr('Nội dung chính của slide')} ${index + 1}`}
                  />
                </div>
                <div className="outline-actions">
                  <button type="button" className="outline-action-btn" onClick={() => move(index, -1)}
                    disabled={fixed || index <= 1} title={tr('Đưa lên')} aria-label={tr('Đưa lên')}>
                    <ArrowUp size={14} />
                  </button>
                  <button type="button" className="outline-action-btn" onClick={() => move(index, 1)}
                    disabled={fixed || index >= last - 1} title={tr('Đưa xuống')} aria-label={tr('Đưa xuống')}>
                    <ArrowDown size={14} />
                  </button>
                  <button type="button" className="outline-action-btn del" onClick={() => remove(index)}
                    disabled={fixed} title={tr('Xóa slide')} aria-label={tr('Xóa slide')}>
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
            );
          })}
          <button type="button" className="gen2-add-slide" onClick={add} disabled={slides.length >= MAX_SLIDES}>
            <Plus size={15} /> {tr('Thêm slide')}
          </button>
        </section>

        <aside className="olr-side">
          <div className="olr-card">
            <h2><Wand2 size={17} /> {tr('AI sửa dàn ý')}</h2>
            <textarea
              className="olr-request"
              value={request}
              onChange={(event) => setRequest(event.target.value)}
              placeholder={tr('Ví dụ: Thêm 2 slide bài tập sau phần ví dụ, bỏ phần lịch sử')}
              rows={4}
              maxLength={1000}
              disabled={revising || outOfRevisions}
              aria-label={tr('Yêu cầu sửa dàn ý')}
            />
            <div className="olr-chips">
              {REVISION_SUGGESTIONS.map((text) => (
                <button key={text} type="button" disabled={revising || outOfRevisions}
                  onClick={() => setRequest((current) => (current.trim() ? `${current.trim()}. ${tr(text)}` : tr(text)))}>
                  + {tr(text)}
                </button>
              ))}
            </div>
            <button type="button" className="btn btn-secondary olr-revise" onClick={revise}
              disabled={revising || outOfRevisions || !request.trim()}>
              {revising ? <Loader2 size={16} className="spin" /> : <Wand2 size={16} />}
              {revising ? tr('AI đang sửa dàn ý...') : tr('Gửi yêu cầu')}
            </button>
            {lastRequest && !revising && (
              <p className="olr-last">{tr('Lần sửa gần nhất:')} “{lastRequest}”</p>
            )}
            {revisionsLeft != null && (
              <p className="olr-left">
                {outOfRevisions
                  ? tr('Đã dùng hết lượt nhờ AI sửa dàn ý này. Bạn vẫn sửa tay được.')
                  : `${revisionsLeft} ${tr('lần nhờ AI sửa còn lại')}`}
              </p>
            )}
          </div>

          <div className="olr-card olr-source">
            <h2><FileText size={17} /> {tr('Yêu cầu ban đầu')}</h2>
            <p>{prompt}</p>
            {fileName && <span className="olr-file"><FileText size={13} /> {fileName}</span>}
          </div>

          <button type="button" className="btn btn-primary olr-approve" onClick={approve} disabled={!ready || revising}>
            <Sparkles size={16} /> {tr('Tạo slide theo dàn ý')}
          </button>
        </aside>
      </div>
      {contextMenu}
    </div>
  );
}
