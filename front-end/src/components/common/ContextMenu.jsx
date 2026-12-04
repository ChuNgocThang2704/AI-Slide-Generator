import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import './ContextMenu.css';

const EDGE = 8;

const isActionable = (item) => item && item.type !== 'separator' && !item.disabled;

/**
 * A right-click menu in the app's own style.
 *
 * `items`: [{ id, label, icon, shortcut, danger, disabled, onSelect }] or { type: 'separator' }; labels already
 * translated. Hidden items are simply left out of the list by the caller (falsy entries are ignored).
 * The menu is rendered into <body> at the pointer and moved back inside the window when it would overflow.
 * It closes on a click outside, scroll, resize, blur or Escape. Keyboard: arrows, Home/End, Enter/Space, Tab.
 */
export function ContextMenu({ x, y, items, onClose, ariaLabel }) {
  const menuRef = useRef(null);
  const list = (items || []).filter(Boolean);
  const actionable = list.map((item, index) => (isActionable(item) ? index : -1)).filter((index) => index >= 0);
  const [active, setActive] = useState(actionable[0] ?? -1);
  const [place, setPlace] = useState({ left: x, top: y, ready: false });

  useLayoutEffect(() => {
    const rect = menuRef.current?.getBoundingClientRect();
    if (!rect) return;
    const left = Math.max(EDGE, Math.min(x, window.innerWidth - rect.width - EDGE));
    const top = y + rect.height + EDGE > window.innerHeight
      ? Math.max(EDGE, y - rect.height)
      : y;
    setPlace({ left, top, ready: true });
  }, [x, y]);

  useEffect(() => {
    menuRef.current?.focus({ preventScroll: true });
    const outside = (event) => {
      if (!menuRef.current?.contains(event.target)) onClose();
    };
    const dismiss = () => onClose();
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('contextmenu', outside, true);
    window.addEventListener('scroll', dismiss, true);
    window.addEventListener('resize', dismiss);
    window.addEventListener('blur', dismiss);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      document.removeEventListener('contextmenu', outside, true);
      window.removeEventListener('scroll', dismiss, true);
      window.removeEventListener('resize', dismiss);
      window.removeEventListener('blur', dismiss);
    };
  }, [onClose]);

  const run = (item) => {
    if (!isActionable(item)) return;
    onClose();
    item.onSelect?.();
  };

  const step = (direction) => {
    if (!actionable.length) return;
    const position = actionable.indexOf(active);
    const next = position < 0
      ? (direction > 0 ? 0 : actionable.length - 1)
      : (position + direction + actionable.length) % actionable.length;
    setActive(actionable[next]);
  };

  const handleKeyDown = (event) => {
    event.stopPropagation();
    if (event.key === 'ArrowDown') { event.preventDefault(); step(1); }
    else if (event.key === 'ArrowUp') { event.preventDefault(); step(-1); }
    else if (event.key === 'Home') { event.preventDefault(); setActive(actionable[0] ?? -1); }
    else if (event.key === 'End') { event.preventDefault(); setActive(actionable[actionable.length - 1] ?? -1); }
    else if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); run(list[active]); }
    else if (event.key === 'Escape' || event.key === 'Tab') { event.preventDefault(); onClose(); }
  };

  return createPortal(
    <div
      ref={menuRef}
      className="context-menu"
      role="menu"
      aria-label={ariaLabel}
      tabIndex={-1}
      style={{ left: place.left, top: place.top, visibility: place.ready ? 'visible' : 'hidden' }}
      onKeyDown={handleKeyDown}
      onContextMenu={(event) => event.preventDefault()}
    >
      {list.map((item, index) => {
        if (item.type === 'separator') {
          return <div key={`separator-${index}`} className="context-menu-separator" role="separator" />;
        }
        const Icon = item.icon;
        return (
          <button
            key={item.id || index}
            type="button"
            role="menuitem"
            tabIndex={-1}
            className={`context-menu-item${item.danger ? ' is-danger' : ''}${index === active ? ' is-active' : ''}`}
            disabled={item.disabled}
            onPointerEnter={() => { if (isActionable(item)) setActive(index); }}
            onClick={() => run(item)}
          >
            <span className="context-menu-icon">{Icon ? <Icon size={15} /> : null}</span>
            <span className="context-menu-label">{item.label}</span>
            {item.shortcut && <kbd className="context-menu-shortcut">{item.shortcut}</kbd>}
          </button>
        );
      })}
    </div>,
    document.body,
  );
}

export default ContextMenu;
