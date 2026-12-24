import {useEffect, type RefObject} from 'react';

const OPEN_EVENT = 'chatter:popover-open';

/**
 * Shared dismissal for anchored popovers: outside pointer, Esc (focus returns to
 * the trigger) and mutual exclusion, so only one popover is open at a time.
 */
export function usePopover(id: string, open: boolean, close: () => void, anchor: RefObject<HTMLElement | null>) {
  useEffect(() => {
    if (!open) return;
    document.dispatchEvent(new CustomEvent(OPEN_EVENT, {detail: id}));
    const other = (event: Event) => {if ((event as CustomEvent).detail !== id) close();};
    const pointer = (event: PointerEvent) => {if (!anchor.current?.contains(event.target as Node)) close();};
    const key = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.preventDefault(); event.stopPropagation(); close();
      anchor.current?.querySelector<HTMLButtonElement>('button')?.focus();
    };
    document.addEventListener(OPEN_EVENT, other);
    document.addEventListener('pointerdown', pointer);
    document.addEventListener('keydown', key);
    return () => {
      document.removeEventListener(OPEN_EVENT, other);
      document.removeEventListener('pointerdown', pointer);
      document.removeEventListener('keydown', key);
    };
  }, [id, open, close, anchor]);
}
