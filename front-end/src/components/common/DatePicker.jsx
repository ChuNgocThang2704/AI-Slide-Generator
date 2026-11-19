import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';
import './DatePicker.css';

const pad = (n) => String(n).padStart(2, '0');
const toIso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parseIso = (value) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value || '');
  if (!m) return null;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return Number.isNaN(d.getTime()) ? null : d;
};
const sameDay = (a, b) => a && b && a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const addMonths = (d, n) => {
  const target = new Date(d.getFullYear(), d.getMonth() + n, 1);
  const last = new Date(target.getFullYear(), target.getMonth() + 1, 0).getDate();
  return new Date(target.getFullYear(), target.getMonth(), Math.min(d.getDate(), last));
};

/**
 * A date field in the app's own style, replacing <input type="date"> (whose calendar is the operating system's).
 * `value` and `onChange` use 'YYYY-MM-DD', like the native input, so callers and the API keep the same format.
 * The field shows dd/mm/yyyy in Vietnamese and mm/dd/yyyy in English. The calendar opens in <body>; click the
 * month title to jump by year (handy for a date of birth). Keyboard: arrows move a day/week, PageUp/PageDown a
 * month, Enter picks, Escape closes. `min`/`max` (ISO) disable days outside the range.
 */
export default function DatePicker({ value, onChange, ariaLabel, disabled = false, min, max, clearable = false, className = '', size = 'md' }) {
  const { tr, locale } = useI18n();
  const selected = parseIso(value);
  const minDate = parseIso(min);
  const maxDate = parseIso(max);
  const [open, setOpen] = useState(false);
  const [view, setView] = useState('days');
  const [cursor, setCursor] = useState(() => selected || new Date());
  const [place, setPlace] = useState(null);
  const triggerRef = useRef(null);
  const panelRef = useRef(null);

  const monthName = useMemo(() => new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }), [locale]);
  const weekdays = useMemo(() => {
    const fmt = new Intl.DateTimeFormat(locale, { weekday: 'narrow' });
    // Weeks start on Monday (5 Jan 2026 is a Monday).
    return Array.from({ length: 7 }, (_, i) => fmt.format(new Date(2026, 0, 5 + i)));
  }, [locale]);
  const fullDate = useMemo(() => new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }), [locale]);
  const shown = selected
    ? (locale.startsWith('vi')
      ? `${pad(selected.getDate())}/${pad(selected.getMonth() + 1)}/${selected.getFullYear()}`
      : `${pad(selected.getMonth() + 1)}/${pad(selected.getDate())}/${selected.getFullYear()}`)
    : (locale.startsWith('vi') ? 'dd/mm/yyyy' : 'mm/dd/yyyy');

  const outOfRange = useCallback((d) => (minDate && d < minDate) || (maxDate && d > maxDate), [minDate, maxDate]);

  const measure = useCallback(() => {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const height = 340;
    const up = window.innerHeight - rect.bottom < height + 14 && rect.top > window.innerHeight - rect.bottom;
    setPlace({
      top: up ? undefined : rect.bottom + 6,
      bottom: up ? window.innerHeight - rect.top + 6 : undefined,
      left: Math.max(8, Math.min(rect.left, window.innerWidth - 296)),
    });
  }, []);
  useLayoutEffect(() => { if (open) measure(); }, [open, measure]);

  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => {
      if (!triggerRef.current?.contains(event.target) && !panelRef.current?.contains(event.target)) setOpen(false);
    };
    const onScroll = (event) => { if (!panelRef.current?.contains(event.target)) setOpen(false); };
    document.addEventListener('pointerdown', close, true);
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', measure);
    return () => {
      document.removeEventListener('pointerdown', close, true);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', measure);
    };
  }, [open, measure]);

  const show = () => {
    setCursor(selected || (maxDate && new Date() > maxDate ? maxDate : new Date()));
    setView('days');
    setOpen(true);
  };
  const pick = (d) => {
    if (outOfRange(d)) return;
    setOpen(false);
    onChange(toIso(d));
    triggerRef.current?.focus();
  };

  const onKeyDown = (event) => {
    if (disabled) return;
    if (!open) {
      if (['ArrowDown', 'Enter', ' '].includes(event.key)) { event.preventDefault(); show(); }
      return;
    }
    const move = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key];
    if (view === 'days' && move) { event.preventDefault(); setCursor((c) => addDays(c, move)); }
    else if (event.key === 'PageUp') { event.preventDefault(); setCursor((c) => addMonths(c, event.shiftKey ? -12 : -1)); }
    else if (event.key === 'PageDown') { event.preventDefault(); setCursor((c) => addMonths(c, event.shiftKey ? 12 : 1)); }
    else if ((event.key === 'Enter' || event.key === ' ') && view === 'days') { event.preventDefault(); pick(cursor); }
    else if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); setOpen(false); }
    else if (event.key === 'Tab') setOpen(false);
  };

  // Six weeks starting on the Monday on or before the 1st of the cursor's month.
  const first = new Date(cursor.getFullYear(), cursor.getMonth(), 1);
  const start = addDays(first, -((first.getDay() + 6) % 7));
  const days = Array.from({ length: 42 }, (_, i) => addDays(start, i));
  const today = new Date();
  const yearStart = cursor.getFullYear() - (cursor.getFullYear() % 12);

  return (
    <div className={`date-picker date-picker--${size}${open ? ' is-open' : ''} ${className}`.trim()}>
      <button
        ref={triggerRef}
        type="button"
        className={`date-picker-trigger${selected ? '' : ' is-empty'}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`${ariaLabel || tr('Chọn ngày')}: ${selected ? fullDate.format(selected) : tr('chưa chọn')}`}
        disabled={disabled}
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={onKeyDown}
      >
        <span className="date-picker-value">{shown}</span>
        <CalendarDays size={size === 'sm' ? 14 : 15} aria-hidden="true" />
      </button>
      {open && place && createPortal(
        <div
          ref={panelRef}
          className="date-picker-panel"
          role="dialog"
          aria-label={ariaLabel || tr('Chọn ngày')}
          style={place}
          onPointerDown={(event) => { event.preventDefault(); event.stopPropagation(); }}
        >
          <div className="date-picker-head">
            <button type="button" className="date-picker-nav" aria-label={tr(view === 'days' ? 'Tháng trước' : 'Các năm trước')}
              onClick={() => setCursor((c) => addMonths(c, view === 'days' ? -1 : -144))}>
              <ChevronLeft size={16} />
            </button>
            <button type="button" className="date-picker-title" onClick={() => setView((v) => (v === 'days' ? 'years' : 'days'))}>
              {view === 'days' ? monthName.format(cursor) : `${yearStart} – ${yearStart + 11}`}
            </button>
            <button type="button" className="date-picker-nav" aria-label={tr(view === 'days' ? 'Tháng sau' : 'Các năm sau')}
              onClick={() => setCursor((c) => addMonths(c, view === 'days' ? 1 : 144))}>
              <ChevronRight size={16} />
            </button>
          </div>

          {view === 'days' ? (
            <div className="date-picker-grid" role="grid">
              {weekdays.map((d, i) => <span key={`w${i}`} className="date-picker-weekday" aria-hidden="true">{d}</span>)}
              {days.map((d) => {
                const other = d.getMonth() !== cursor.getMonth();
                const off = outOfRange(d);
                return (
                  <button
                    key={toIso(d)}
                    type="button"
                    role="gridcell"
                    tabIndex={-1}
                    aria-selected={sameDay(d, selected)}
                    aria-label={fullDate.format(d)}
                    disabled={off}
                    className={`date-picker-day${other ? ' is-other' : ''}${sameDay(d, today) ? ' is-today' : ''}${sameDay(d, selected) ? ' is-selected' : ''}${sameDay(d, cursor) ? ' is-cursor' : ''}`}
                    onClick={() => pick(d)}
                  >
                    {d.getDate()}
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="date-picker-years">
              {Array.from({ length: 12 }, (_, i) => yearStart + i).map((year) => (
                <button key={year} type="button"
                  className={`date-picker-year${year === cursor.getFullYear() ? ' is-selected' : ''}`}
                  onClick={() => { setCursor((c) => new Date(year, c.getMonth(), 1)); setView('days'); }}>
                  {year}
                </button>
              ))}
            </div>
          )}

          <div className="date-picker-foot">
            <button type="button" disabled={outOfRange(new Date(today.getFullYear(), today.getMonth(), today.getDate()))}
              onClick={() => pick(new Date(today.getFullYear(), today.getMonth(), today.getDate()))}>{tr('Hôm nay')}</button>
            {clearable && selected && (
              <button type="button" onClick={() => { setOpen(false); onChange(''); }}>{tr('Xóa')}</button>
            )}
          </div>
        </div>,
        document.body,
      )}
    </div>
  );
}
