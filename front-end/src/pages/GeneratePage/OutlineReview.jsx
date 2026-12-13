import { useEffect, useRef, useState } from 'react';
import {
  ArrowLeft, ArrowUp, ArrowDown, Trash2, Plus, GripVertical, Sparkles, Loader2, FileText, ListChecks,
  ArrowUpToLine, ArrowDownToLine, Copy, Send, UserRound,
} from 'lucide-react';
import { projectService } from '../../services/documentService';
import { useAuthStore, useUIStore } from '../../store';
import { useI18n } from '../../i18n/I18nContext';
import { useContextMenu } from '../../components/common/useContextMenu';
import { moveOutlineSlideTo, nextOutlineKey, toOutlineSlides } from '../../utils/outlineOrder';

// Vai trò của từng slide trong dàn ý, hiện cho người dùng khi duyệt.
const OUTLINE_ROLE_LABELS = {
  learning_objectives: 'Mục tiêu',
  worked_example: 'Ví dụ có lời giải',
  demonstration: 'Minh họa',
  practice: 'Bài tập',
  knowledge_check: 'Kiểm tra',
  summary: 'Tổng kết',
};

// Các yêu cầu sửa khó làm tay; bấm nhãn chỉ điền vào ô yêu cầu, người dùng vẫn sửa được.
const REVISION_SUGGESTIONS = [
  'Thêm 1 slide bài tập sau phần ví dụ',
  'Thêm 1 slide ví dụ minh họa',
  'Rút gọn bớt 2 slide',
  'Gộp các slide trùng ý',
];

// Lời AI báo lại sau một lần sửa dàn ý: slide nào được thêm, bỏ, và dàn ý giờ có bao nhiêu slide.
function revisionReply(before, after, tr) {
  const titles = (list) => list.map((slide) => slide.title.trim()).filter(Boolean);
  const old = new Set(titles(before));
  const next = new Set(titles(after));
  const added = titles(after).filter((title) => !old.has(title));
  const removed = titles(before).filter((title) => !next.has(title));
  const parts = [];
  if (added.length) parts.push(`${tr('thêm')} ${added.map((title) => `“${title}”`).join(', ')}`);
  if (removed.length) parts.push(`${tr('bỏ')} ${removed.map((title) => `“${title}”`).join(', ')}`);
  const head = parts.length ? `${tr('Mình đã sửa dàn ý')}: ${parts.join('; ')}.` : tr('Mình đã sửa lại nội dung các slide theo yêu cầu.');
  return `${head} ${tr('Dàn ý giờ có {n} slide, bạn xem lại trước khi tạo slide nhé.').replace('{n}', String(after.length))}`;
}

// Số slide tối đa của một dàn ý trên giao diện.
const MAX_SLIDES = 40;

/**
 * Bước duyệt dàn ý, ở trang riêng: bên trái là danh sách slide (sửa, thêm, xóa, kéo đổi thứ tự), bên phải là ô nhờ AI
 * sửa những thay đổi khó làm tay. Slide bìa và slide kết luôn đứng đầu và cuối.
 * `draft` là { taskId, deckTitle, slides: [{ key, source_index, title, purpose, role }], reducedFromSlides }.
 * `reducedFromSlides` > 0 khi tài liệu chỉ đủ dữ kiện cho ít slide hơn số người dùng xin: báo ngay ở đây.
 */
export default function OutlineReview({ draft, setDraft, prompt, fileName, onBack, onApprove }) {
  const { tr } = useI18n();
  const { addToast } = useUIStore();
  const user = useAuthStore((state) => state.user);
  // Một dòng chỉ kéo được khi đang giữ tay cầm, để các ô chữ bên trong vẫn bôi chọn chữ bình thường.
  // `gap` là vị trí slide đang kéo sẽ rơi vào (hiện thành một vạch phía trên dòng đó).
  const [drag, setDrag] = useState({ armed: null, from: null, gap: null });
  const [request, setRequest] = useState('');
  const [revising, setRevising] = useState(false);
  // Khung chat với AI: tin nhắn đầu là lời AI kèm dàn ý (mạch bài, giới hạn của nguồn, gợi ý), sau đó là các yêu cầu
  // sửa của người dùng và lời AI báo lại đã sửa gì.
  const [thread, setThread] = useState(() => (draft.assistantMessage ? [{ from: 'ai', ...draft.assistantMessage }] : []));
  // Lời đầu tiên của AI hiện từ đầu; chỉ cuộn xuống khi có tin mới, và chỉ cuộn trong khung chat.
  const threadBox = useRef(null);
  useEffect(() => {
    const box = threadBox.current;
    if (box && (thread.length > 1 || revising)) box.scrollTop = box.scrollHeight;
  }, [thread, revising]);
  // AI còn được sửa dàn ý này mấy lần (máy chủ đếm và giới hạn); null khi chưa biết.
  const [revisionsLeft, setRevisionsLeft] = useState(null);
  const outOfRevisions = revisionsLeft === 0;
  const { openMenu, contextMenu } = useContextMenu({ ariaLabel: tr('Thao tác với slide trong dàn ý') });

  const slides = draft.slides;
  const last = slides.length - 1;
  const ready = slides.length >= 2 && slides.every((slide) => slide.title.trim());

  // Các thao tác sửa danh sách: bìa (đầu) và kết (cuối) không được đổi chỗ hay xóa.
  // update: sửa một trường của slide thứ index.
  const update = (index, field, value) => setDraft((current) => ({
    ...current,
    slides: current.slides.map((slide, i) => (i === index ? { ...slide, [field]: value } : slide)),
  }));
  // move: đổi chỗ slide với slide bên cạnh (step = -1 lên, +1 xuống).
  const move = (index, step) => setDraft((current) => {
    const target = index + step;
    const end = current.slides.length - 1;
    if (index <= 0 || index >= end || target <= 0 || target >= end) return current;
    const next = [...current.slides];
    [next[index], next[target]] = [next[target], next[index]];
    return { ...current, slides: next };
  });
  // remove: xóa slide (không xóa được bìa và kết).
  const remove = (index) => setDraft((current) => ({
    ...current,
    slides: current.slides.filter((_, i) => i !== index || i === 0 || i === current.slides.length - 1),
  }));
  // insertAt: chèn slide vào vị trí position (luôn nằm giữa bìa và kết), tối đa MAX_SLIDES slide.
  const insertAt = (position, slide = { source_index: null, title: '', purpose: '', role: '' }) => setDraft((current) => {
    if (current.slides.length >= MAX_SLIDES) return current;
    const next = [...current.slides];
    const at = Math.max(1, Math.min(position, next.length - 1));
    next.splice(at, 0, { ...slide, key: nextOutlineKey() });
    return { ...current, slides: next };
  });
  // add: thêm slide trống ngay trước slide kết.
  const add = () => insertAt(slides.length - 1);
  // duplicate: nhân bản slide ngay bên dưới nó.
  const duplicate = (index) => {
    const { title, purpose, role } = slides[index];
    insertAt(index + 1, { source_index: null, title, purpose, role });
  };

  // Bấm chuột phải vào một dòng (trừ trong ô chữ, nơi menu của trình duyệt mới hữu ích).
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
  // drop: thả slide đang kéo vào vị trí `gap`.
  const drop = () => {
    if (drag.from != null && drag.gap != null) {
      setDraft((current) => ({ ...current, slides: moveOutlineSlideTo(current.slides, drag.from, drag.gap) }));
    }
    setDrag({ armed: null, from: null, gap: null });
  };
  // dragOver: tính vị trí rơi theo nửa trên hoặc nửa dưới của dòng đang rê chuột qua.
  const dragOver = (event, index) => {
    if (drag.from == null) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    const rect = event.currentTarget.getBoundingClientRect();
    const below = event.clientY > rect.top + rect.height / 2;
    const gap = Math.max(1, Math.min(last, below ? index + 1 : index));
    if (gap !== drag.gap) setDrag((current) => ({ ...current, gap }));
  };

  // Duyệt dàn ý: mọi slide phải có tiêu đề mới cho đi tiếp sang bước viết bài.
  const approve = () => {
    if (!ready) {
      addToast(tr('Slide nào cũng cần có tiêu đề'), 'error');
      return;
    }
    onApprove();
  };

  // AI sửa dàn ý đúng như đang hiện trên màn hình, gồm cả chỗ người dùng tự sửa, và trả về cả dàn ý mới.
  const revise = async (text) => {
    const instruction = String(text ?? request).trim();
    if (instruction.length < 3) {
      addToast(tr('Hãy nhập yêu cầu sửa dàn ý.'), 'error');
      return;
    }
    // Slide không có tiêu đề sẽ bị mất trên đường gửi sang AI nên bắt đặt tên trước.
    if (!ready) {
      addToast(tr('Slide nào cũng cần có tiêu đề'), 'error');
      return;
    }
    setRevising(true);
    setThread((current) => [...current, { from: 'user', text: instruction }]);
    setRequest('');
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
      if (Number.isInteger(result?.revisionsLeft)) setRevisionsLeft(result.revisionsLeft);
      setThread((current) => [...current, { from: 'ai', text: revisionReply(slides, next, tr) }]);
    } catch (error) {
      const reason = error.message || tr('AI chưa sửa được dàn ý theo yêu cầu này.');
      setThread((current) => [...current, { from: 'ai', text: reason, failed: true }]);
      setRequest(instruction);
    } finally {
      setRevising(false);
    }
  };

  const aiSuggestions = thread.find((item) => item.from === 'ai' && item.suggestions?.length)?.suggestions || [];
  // Gợi ý đã gửi thì không hiện lại.
  const sent = new Set(thread.filter((item) => item.from === 'user').map((item) => item.text));
  const chips = (aiSuggestions.length ? aiSuggestions : REVISION_SUGGESTIONS.map((text) => tr(text)))
    .filter((text) => !sent.has(text));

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
          {draft.reducedFromSlides > 0 && (
            <p className="olr-notice" role="status">
              {tr('Tài liệu không đủ dữ kiện cho {n} slide như bạn yêu cầu, nên dàn ý được rút lại để không phải lặp ý hay bịa thêm nội dung. Bạn vẫn có thể tự thêm slide, hoặc tải tài liệu đầy đủ hơn.')
                .replace('{n}', String(draft.reducedFromSlides))}
            </p>
          )}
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
          <div className="olr-card olr-chat">
            <h2><Sparkles size={17} /> {tr('Trợ lý dàn ý')}</h2>
            <div className="olr-thread" aria-live="polite" ref={threadBox}>
              {thread.map((item, index) => (item.from === 'user' ? (
                <div key={index} className="olr-msg is-user">
                  <div className="olr-msg-body">{item.text}</div>
                  <span className="olr-avatar is-user" aria-hidden="true">
                    {user?.avatar ? <img src={user.avatar} alt="" /> : <UserRound size={14} />}
                  </span>
                </div>
              ) : (
                <div key={index} className={`olr-msg is-ai${item.failed ? ' is-failed' : ''}`}>
                  <span className="olr-avatar" aria-hidden="true"><Sparkles size={14} /></span>
                  <div className="olr-msg-body">
                    {item.intro && <p>{item.intro}</p>}
                    {item.overview?.length > 0 && <ul>{item.overview.map((line) => <li key={line}>{line}</li>)}</ul>}
                    {item.source_notes?.length > 0 && (
                      <>
                        <p className="olr-msg-label">{tr('Giới hạn của nguồn')}</p>
                        <ul>{item.source_notes.map((line) => <li key={line}>{line}</li>)}</ul>
                      </>
                    )}
                    {item.suggestions?.length > 0 && <p className="olr-msg-label">{tr('Bạn có thể nhờ mình:')}</p>}
                    {item.text && <p>{item.text}</p>}
                  </div>
                </div>
              )))}
              {revising && (
                <div className="olr-msg is-ai">
                  <span className="olr-avatar" aria-hidden="true"><Sparkles size={14} /></span>
                  <div className="olr-msg-body"><Loader2 size={14} className="spin" /> {tr('AI đang sửa dàn ý...')}</div>
                </div>
              )}
            </div>
            <div className="olr-chips">
              {chips.map((text) => (
                <button key={text} type="button" disabled={revising || outOfRevisions || !ready} onClick={() => revise(text)}>
                  {text}
                </button>
              ))}
            </div>
            <div className="olr-compose">
              <textarea
                className="olr-request"
                value={request}
                onChange={(event) => setRequest(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); revise(); }
                }}
                placeholder={tr('Nhắn cho AI cách sửa dàn ý, ví dụ: thêm 2 slide bài tập, bỏ phần lịch sử')}
                rows={2}
                maxLength={1000}
                disabled={revising || outOfRevisions}
                aria-label={tr('Yêu cầu sửa dàn ý')}
              />
              <button type="button" className="olr-send" onClick={() => revise()}
                disabled={revising || outOfRevisions || !request.trim()} title={tr('Gửi yêu cầu')} aria-label={tr('Gửi yêu cầu')}>
                {revising ? <Loader2 size={16} className="spin" /> : <Send size={16} />}
              </button>
            </div>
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
