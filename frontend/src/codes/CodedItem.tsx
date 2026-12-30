import { DragEvent, MouseEvent, useRef, useState } from 'react';
import { copyCard } from '../cards/CopyCards';
import { tr } from '../lang';
import { CaptionedFigures } from '../reader/Captioned';
import { CropPicture } from '../reader/CropPicture';
import { href, LINKS } from '../route';
import { Code, CodedPassages, CodeTree, pageLabel } from '../types';
import { useAction } from '../ui';
import { Chip, find } from './shared';

type Item = CodedPassages['groups'][number]['items'][number];
/** Changing the codes of a highlight: those being dragged from the tree, dropping them on it, and taking one off. */
export interface EditCodes { dragged: Code[]; onAdd: (item: Item, codes: Code[]) => void; onRemove: (item: Item, path: string) => void }

/** A highlight with its codes, wherever they are listed. With `edit`, it takes those dragged over it, and each can be taken off. */
export function CodedItem({ item: i, tree, edit: given }: { item: Item; tree: CodeTree | null; edit?: EditCodes }) {
  const link = useRef<HTMLAnchorElement>(null);
  const [over, setOver] = useState(false);
  const { busy, error, run } = useAction();
  const [copied, setCopied] = useState('');
  const edit = i.embedded ? undefined : given; // Zotero does not let one inside the PDF file be changed
  const codes = edit?.dragged.filter((c) => !i.codes.some((p) => p.toLowerCase() === c.key)) ?? [];
  /**
   * A click on the passage is one on the link of its page, with the same keys, so the window of codes treats both alike. The passage is
   * not a link itself: browsers do not let the words of one be selected by dragging. Selecting them, to copy, is not a click.
   */
  const open = (e: MouseEvent) => {
    const selection = getSelection();
    if (selection?.toString() && selection.containsNode(e.currentTarget, true)) return;
    const { ctrlKey, metaKey, shiftKey } = e;
    link.current!.dispatchEvent(new window.MouseEvent('click', { bubbles: true, cancelable: true, view: window, ctrlKey, metaKey, shiftKey }));
  };
  return (
    <article className={`border-t border-line py-2.5 mt-2 ${codes.length && over ? 'rounded bg-accent/20 outline outline-1 outline-accent' : ''}`}
      onDragOver={(e: DragEvent) => { if (!codes.length) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; setOver(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }}
      onDrop={(e) => { setOver(false); if (!codes.length) return; e.preventDefault(); edit!.onAdd(i, codes); }}>
      <CaptionedFigures id={i.id} about={i.text} on={!i.area} />
      {i.text && <p className="quote cursor-pointer rounded-r hover:bg-raised" style={{ borderLeft: `3px solid ${i.color || 'var(--color-line)'}`, paddingLeft: 10 }} title={LINKS ? tr`Abrir no Leitor` : undefined} onClick={open}>{i.text}</p>}
      {i.area && <div className="cursor-pointer rounded-r hover:bg-raised" style={{ borderLeft: `3px solid ${i.color || 'var(--color-line)'}`, paddingLeft: 10 }} title={LINKS ? tr`Abrir no Leitor` : undefined} onClick={open}><CropPicture id={Number(i.id.slice(1))} area={i.area} width={420} className="max-h-60" /></div>}
      {i.comment && <p className="mt-1 whitespace-pre-wrap">{i.comment}</p>}
      {i.cites && <p className="text-xs text-muted mt-1">{tr`Cita ${i.cites}`}</p>}
      <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
        <a ref={link} className="link text-xs mr-1" href={href('leitor', i.work_id, { h: i.id.slice(1) })}>{i.page_num || i.printed_page ? pageLabel(i) : tr`Abrir no Leitor`}</a>
        {(i.text || i.comment || i.area) && <button className="link text-xs mr-1 saved:hidden" disabled={busy} onClick={() => run(async () => { setCopied(await copyCard(Number(i.id.slice(1)))); setTimeout(() => setCopied(''), 5000); })} title={tr`Para colar no Excalidraw, com links para voltar ao trecho`}>{tr`Copiar como cartão`}</button>}
        {i.codes.map((p) => <Chip key={p} path={p} code={find(tree, p.toLowerCase())} onRemove={edit && (() => edit.onRemove(i, p))} />)}
      </div>
      <p role="status" className={copied || error ? 'text-xs text-muted mt-1' : 'sr-only'}>{error || copied}</p>
    </article>
  );
}
