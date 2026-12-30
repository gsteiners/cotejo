import { MouseEvent, useRef } from 'react';
import { tr } from '../lang';
import { LINKS } from '../route';

/** How a passage that opens in the Reader looks. In a map taken away as a page there is nothing to open. */
export const OPENS = LINKS ? 'cursor-pointer hover:bg-raised' : '';

/**
 * Makes a passage open where its link does: `link` is the `ref` of the link of its page, and `passage` goes in what is clicked.
 *
 * A click on the passage is one on the link, with the same keys, so a window with one area (`openOutside`) treats both alike. The passage is
 * not a link itself: browsers do not let the words of one be selected by dragging. Selecting them, to copy, is not a click.
 */
export function useOpening() {
  const link = useRef<HTMLAnchorElement>(null);
  const onClick = (e: MouseEvent) => {
    const selection = getSelection();
    if (selection?.toString() && selection.containsNode(e.currentTarget, true)) return;
    const { ctrlKey, metaKey, shiftKey } = e;
    link.current?.dispatchEvent(new window.MouseEvent('click', { bubbles: true, cancelable: true, view: window, ctrlKey, metaKey, shiftKey }));
  };
  return { link, passage: LINKS ? { onClick, title: tr`Abrir no Leitor` } : {} };
}
