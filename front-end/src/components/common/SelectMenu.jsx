import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, ChevronDown } from 'lucide-react';
import './SelectMenu.css';

const GAP = 6;
const MAX_LIST = 280;

/**
 * A drop-down in the app's own style, replacing the browser's <select>, whose open list cannot be themed.
 *
 * - `options`: [{ value, label }], labels already translated. `icon`: a lucide component before the value.
 * - `size`: 'md' (42px, page toolbars), 'sm' (36px, filters and forms), 'xs' (compact, slide toolbars).
 * - `bare`: no border or background of its own, for a wrapper that already draws the box.
 * - `keepFocus`: pressing the trigger does not take focus, so a text selection in the slide editor survives.
 *
 * The open list is rendered into <body> at a fixed position, so a scaled slide or a clipped panel cannot cut it
 * off; it opens upwards when there is no room below. Keyboard: arrows, Home/End, Enter/Space, Escape, Tab.
 */
export default function SelectMenu({
  value, options, onChange, icon: Icon, ariaLabel, title, disabled = false, className = '',
  size = 'md', bare = false, align = 'start', keepFocus = false,
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [place, setPlace] = useState(null);
  const triggerRef = useRef(null);
  const listRef = useRef(null);
  const listId = useId();
  const current = options.find((option) => String(option.value) === String(value)) || options[0];

  const measure = useCallback(() => {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const below = window.innerHeight - rect.bottom - GAP - 8;
    const above = rect.top - GAP - 8;
    const up = below < Math.min(MAX_LIST, options.length * 38 + 12) && above > below;
    setPlace({
      top: up ? undefined : rect.bottom + GAP,
      bottom: up ? window.innerHeight - rect.top + GAP : undefined,
      left: align === 'end' ? undefined : Math.max(8, rect.left),
      right: align === 'end' ? Math.max(8, window.innerWidth - rect.right) : undefined,
      minWidth: rect.width,
      maxHeight: Math.max(120, Math.min(MAX_LIST, up ? above : below)),
    });
  }, [align, options.length]);

  useLayoutEffect(() => { if (open) measure(); }, [open, measure]);

  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => {
      if (!triggerRef.current?.contains(event.target) && !listRef.current?.contains(event.target)) setOpen(false);
    };
    const reflow = (event) => {
      if (listRef.current?.contains(event.target)) return;
      setOpen(false);
    };
    document.addEventListener('pointerdown', close, true);
    window.addEventListener('scroll', reflow, true);
    window.addEventListener('resize', measure);
    return () => {
      document.removeEventListener('pointerdown', close, true);
      window.removeEventListener('scroll', reflow, true);
      window.removeEventListener('resize', measure);
    };
  }, [open, measure]);

  useEffect(() => {
    if (open) listRef.current?.querySelector(`[data-index="${active}"]`)?.scrollIntoView({ block: 'nearest' });
  }, [open, active, place]);

  const show = () => {
    setActive(Math.max(0, options.findIndex((option) => String(option.value) === String(value))));
    setOpen(true);
  };
  const pick = (option) => {
    setOpen(false);
    if (option && String(option.value) !== String(value)) onChange(option.value);
  };
  const onKeyDown = (event) => {
    if (disabled) return;
    if (!open) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(event.key)) { event.preventDefault(); show(); }
      return;
    }
    if (event.key === 'ArrowDown') { event.preventDefault(); setActive((i) => Math.min(options.length - 1, i + 1)); }
    else if (event.key === 'ArrowUp') { event.preventDefault(); setActive((i) => Math.max(0, i - 1)); }
    else if (event.key === 'Home') { event.preventDefault(); setActive(0); }
    else if (event.key === 'End') { event.preventDefault(); setActive(options.length - 1); }
    else if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); pick(options[active]); }
    else if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); setOpen(false); }
    else if (event.key === 'Tab') setOpen(false);
  };
  // The list lives in <body>, but React still bubbles its events to this component's ancestors (the slide canvas
  // starts a marquee on pointerdown); stop them here and never let the list take focus.
  const swallow = (event) => { event.preventDefault(); event.stopPropagation(); };

  const classes = ['select-menu', `select-menu--${size}`, bare && 'select-menu--bare', open && 'is-open',
    disabled && 'is-disabled', className].filter(Boolean).join(' ');

  return (
    <div className={classes}>
      <button
        ref={triggerRef}
        type="button"
        className="select-menu-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-label={ariaLabel ? `${ariaLabel}: ${current?.label || ''}` : undefined}
        title={title}
        disabled={disabled}
        onMouseDown={keepFocus ? (event) => event.preventDefault() : undefined}
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={onKeyDown}
      >
        {Icon && <Icon size={size === 'xs' ? 12 : 15} className="select-menu-icon" aria-hidden="true" />}
        <span className="select-menu-value">{current?.label}</span>
        <ChevronDown size={size === 'xs' ? 12 : 15} className="select-menu-chevron" aria-hidden="true" />
      </button>
      {open && place && createPortal(
        <ul
          ref={listRef}
          id={listId}
          className={`select-menu-list select-menu-list--${size}`}
          role="listbox"
          aria-label={ariaLabel}
          aria-activedescendant={`${listId}-${active}`}
          style={place}
          onPointerDown={swallow}
          onMouseDown={swallow}
        >
          {options.map((option, index) => {
            const selected = String(option.value) === String(value);
            return (
              <li
                key={option.value}
                id={`${listId}-${index}`}
                data-index={index}
                role="option"
                aria-selected={selected}
                className={`select-menu-option${index === active ? ' is-active' : ''}${selected ? ' is-selected' : ''}`}
                style={option.style}
                onPointerEnter={() => setActive(index)}
                onClick={(event) => { event.stopPropagation(); pick(option); }}
              >
                <span>{option.label}</span>
                {selected && <Check size={size === 'xs' ? 12 : 14} aria-hidden="true" />}
              </li>
            );
          })}
        </ul>,
        document.body,
      )}
    </div>
  );
}
