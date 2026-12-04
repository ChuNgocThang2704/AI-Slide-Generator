import { useCallback, useState } from 'react';
import { ContextMenu } from './ContextMenu';

/**
 * Wires a ContextMenu to a component: `openMenu(event, items)` from an onContextMenu handler (or a "⋯" button),
 * then render `contextMenu` anywhere in the tree.
 */
export function useContextMenu({ ariaLabel } = {}) {
  const [state, setState] = useState(null);
  const close = useCallback(() => setState(null), []);

  const openMenu = useCallback((event, items) => {
    event.preventDefault();
    event.stopPropagation();
    let { clientX: x, clientY: y } = event;
    // Opened from the keyboard (context-menu key / Shift+F10) or a button: anchor to the element instead.
    if (!x && !y && event.currentTarget?.getBoundingClientRect) {
      const rect = event.currentTarget.getBoundingClientRect();
      x = rect.left;
      y = rect.bottom;
    }
    setState({ x, y, items, key: Date.now() });
  }, []);

  const contextMenu = state ? (
    <ContextMenu key={state.key} x={state.x} y={state.y} items={state.items} onClose={close} ariaLabel={ariaLabel} />
  ) : null;

  return { openMenu, closeMenu: close, contextMenu, isMenuOpen: Boolean(state) };
}
