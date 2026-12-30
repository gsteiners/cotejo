import { DragEvent, ReactNode, useEffect, useRef, useState } from 'react';
import { Chip, find, isCode, isEssential, keyOf, pathOf } from '../codes/shared';
import { IconButton, IconLink, Picture } from '../icons';
import { tr } from '../lang';
import { CodeTree, HIGHLIGHT_COLORS, HIGHLIGHT_KINDS, Highlight, WorkFile, zoteroLink } from '../types';
import { ErrorNote } from '../ui';
import { CaptionedFigures, ofMark } from './Captioned';
import { CropPicture } from './CropPicture';
import { PanelBar } from './PanelBar';

export const placeLabel = (h: Highlight, file: WorkFile) =>
  h.page_label ? `p. ${h.page_label}` : file.format === 'pdf' && h.page_num ? tr`p. ${h.page_num} do PDF` : file.format.toUpperCase();
export const onText = (h: Highlight) => h.kind === 'highlight' || h.kind === 'underline';

/** The eight colours of Zotero; the keys 1 to 8 choose them. */
export function Colors({ value, disabled, onPick }: { value?: string; disabled?: boolean; onPick: (color: string) => void }) {
  return (
    <span className="inline-flex gap-1.5" role="group" aria-label={tr`Cor`}>
      {Object.entries(HIGHLIGHT_COLORS).map(([c, name], i) => (
        <button key={c} disabled={disabled} className={`w-6 h-6 rounded ${c === value ? 'ring-2 ring-strong' : 'hover:ring-2 hover:ring-muted'} disabled:opacity-50`} style={{ background: c }}
          title={tr`${name} (tecla ${i + 1})`} aria-label={name} aria-pressed={c === value} onClick={() => onPick(c)} />
      ))}
    </span>
  );
}

/** One of the user's highlights, and what can be changed in it. */
export function HighlightPanel({ highlight: h, file, position, busy, error, onChange, onDelete, onList, onStep, onShow, onCopy, onCopyLink, onCopyCard, onBoard, onLift, onNote, codes, last, onCode, onUncode, onRepeat, onEssential, onReview, left, onJoinNext, figure, children }: {
  highlight: Highlight;
  file: WorkFile;
  position: string;
  busy: boolean;
  error: string;
  onChange: (body: { kind?: string; color?: string; comment?: string }) => void;
  onDelete: () => void;
  onList: () => void;
  onStep: (by: number) => void;
  onShow: () => void;
  onCopy: () => void;
  onCopyLink: () => void;
  onCopyCard: () => void;
  /** Puts it in the board beside the page, or begins to drag it there; absent when there is none. */
  onBoard?: () => void;
  onLift?: (e: DragEvent) => void;
  /** Takes it to the reading note. */
  onNote: () => void;
  codes: CodeTree | null;
  /** The code used last, to put again. */
  last?: string;
  onCode: () => void;
  onUncode: (key: string) => void;
  onRepeat: () => void;
  onEssential: () => void;
  /** Leaves an old one as it is or, if not, has it gone over again. */
  onReview: (kept: boolean) => void;
  /** Going over the old ones, how many are left in the work. */
  left?: number;
  /** Absent when there is no other highlight after this one. */
  onJoinNext?: () => void;
  /** The button that draws its figure; absent when it cannot be drawn. */
  figure?: ReactNode;
  /** The citations it holds. */
  children?: ReactNode;
}) {
  const [comment, setComment] = useState(h.comment);
  useEffect(() => setComment(h.comment), [h.comment]);
  const save = useRef(() => {});
  save.current = () => { if (comment !== h.comment) onChange({ comment }); };
  useEffect(() => () => save.current(), []); // the panel may close while the comment is being written
  const locked = !!h.embedded;
  const essential = h.tags.some(isEssential);

  return (
    <div className="flex flex-col min-h-0 flex-1">
      <PanelBar position={position} previous={tr`Destaque anterior (K)`} next={tr`Próximo destaque (J)`} onList={onList} onStep={onStep} />
      {left !== undefined && (
        <p className="text-xs px-3 py-2 border-b border-line bg-raised/50">
          {left === 1 ? tr`Revisão: falta 1 nesta obra.` : tr`Revisão: faltam ${left} nesta obra.`} <span className="text-muted">{tr`E codifica, S é essencial, M mantém assim, X exclui e J passa adiante. G junta com o seguinte, e C comenta sem sair daqui.`}</span>
        </p>
      )}
      <div className="overflow-y-auto flex-1 p-3 space-y-4">
        <p className="text-xs text-muted">{essential ? '★ ' : ''}{HIGHLIGHT_KINDS[h.kind]} · {placeLabel(h, file)}{h.review === 'todo' ? tr` · a rever` : h.kept ? tr` · mantido na revisão` : ''}{h.waiting ? tr` · ainda não está no Zotero` : ''}</p>
        <ErrorNote>{error}</ErrorNote>
        {h.area && <div className="border-l-4 pl-3" style={{ borderColor: h.color || 'var(--color-line)' }}><CropPicture id={h.id} area={h.area} width={560} className="max-h-[60vh]" /></div>}
        <CaptionedFigures {...ofMark(h)} className="max-h-[50vh]" />
        {h.text && <blockquote className="quote border-l-4 pl-3" style={{ borderColor: h.color || 'var(--color-line)' }}>{h.text}</blockquote>}
        {locked ? (
          <p className="text-xs text-muted">{tr`Este destaque está dentro do arquivo PDF, feito em outro programa, e por enquanto só pode ser visto aqui. Para poder mudá-lo, importe as anotações do arquivo no Zotero e depois sincronize.`}</p>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <Colors value={h.color} onPick={(color) => color !== h.color && onChange({ color })} />
            {onText(h) && <IconButton picture={h.kind === 'underline' ? 'marker' : 'underline'} name={h.kind === 'underline' ? tr`Trocar por destaque` : tr`Trocar por sublinhado`} onClick={() => onChange({ kind: h.kind === 'underline' ? 'highlight' : 'underline' })} />}
          </div>
        )}
        <div>
          <p className="label">{tr`Códigos`}</p>
          <div className="flex flex-wrap gap-1.5 items-center">
            {h.tags.filter(isCode).map((t) => <Chip key={t} path={pathOf(t)} code={find(codes, keyOf(t))} onRemove={locked ? undefined : () => onUncode(keyOf(t))} />)}
            {!locked && <button className="btn btn-icon btn-primary" disabled={busy} onClick={onCode} title={tr`Tecla E`}><Picture name="code" />{tr`Codificar`}</button>}
            {!locked && last && !h.tags.some((t) => isCode(t) && pathOf(t) === last) && <IconButton picture="again" className="max-w-full" name={tr`Aplicar de novo ${last} (tecla R)`} disabled={busy} onClick={onRepeat}><span className="truncate">{last}</span></IconButton>}
          </div>
        </div>
        {!locked && (
          <div className="flex flex-wrap gap-1.5">
            <IconButton picture="star" full={essential} name={essential ? tr`Tirar a marca de essencial (tecla S)` : tr`Marcar como essencial (tecla S)`} hint={tr`É uma etiqueta que também aparece no Zotero`} pressed={essential} disabled={busy} onClick={onEssential} />
            {h.review === 'todo' && <IconButton picture="keep" name={tr`Manter assim`} hint={tr`O destaque antigo continua valendo, como está (tecla M)`} disabled={busy} onClick={() => onReview(true)} />}
            {(h.review === 'new' || !!h.kept) && <IconButton picture="later" name={tr`Pôr a rever`} hint={tr`Põe este destaque entre os antigos, para rever`} disabled={busy} onClick={() => onReview(false)} />}
          </div>
        )}
        {children}
        <div>
          <label className="label" htmlFor="comentario">{tr`Comentário`}</label>
          <textarea id="comentario" className="field min-h-24" rows={Math.min(14, Math.max(4, comment.split('\n').length + 1))} value={comment} readOnly={locked} onChange={(e) => setComment(e.target.value)}
            onBlur={() => save.current()} onKeyDown={(e) => { if (e.key === 'Escape' || (e.key === 'Enter' && (e.ctrlKey || e.metaKey))) { e.stopPropagation(); e.currentTarget.blur(); } }} />
          {comment !== h.comment && <p className="text-xs text-muted mt-1">{tr`Salvo ao sair do campo.`}</p>}
        </div>
        {h.tags.some((t) => !isCode(t) && !isEssential(t)) && <div><p className="label">{tr`Outras etiquetas`}</p><p className="text-xs">{h.tags.filter((t) => !isCode(t) && !isEssential(t)).join(' · ')}</p></div>}
        <div className="flex flex-wrap gap-1.5">
          <IconButton picture="show" name={tr`Ver na página`} onClick={onShow} />
          {figure}
          {(h.text || h.comment) && <IconButton picture="note" name={tr`Levar para a nota`} hint={tr`O trecho, com a referência e um link, onde está o cursor da nota de leitura (tecla N)`} disabled={busy} onClick={onNote} />}
          {h.text && <IconButton picture="reference" name={tr`Copiar com referência`} onClick={onCopy} />}
          {onBoard && <IconButton picture="board" name={tr`Pôr no quadro`} hint={tr`Como cartão, no quadro ao lado (tecla Q). Também dá para arrastar este botão até o lugar`} draggable onDragStart={onLift} onClick={onBoard} />}
          {(h.text || h.comment || h.area) && <IconButton picture="card" name={tr`Copiar como cartão`} hint={tr`Para colar no Excalidraw, com links para voltar ao trecho (tecla Q)`} onClick={onCopyCard} />}
          <IconButton picture="link" name={tr`Copiar link`} hint={tr`Para colar em um esquema ou em uma nota: abre este destaque no Cotejo, mesmo que a obra seja importada de novo`} onClick={onCopyLink} />
          {!locked && onJoinNext && <IconButton picture="join" name={tr`Juntar com o seguinte…`} hint={tr`Tecla G`} disabled={busy} onClick={onJoinNext} />}
          <IconLink picture="zotero" name={tr`Abrir no Zotero`} href={zoteroLink(file, { page: file.format === 'pdf' ? h.page_num : 0, annotation: h.zotero_key })} />
          {!locked && <IconButton picture="trash" className="btn-danger ml-auto" name={tr`Excluir`} hint={tr`Vai para a lixeira do Zotero (tecla X)`} disabled={busy} onClick={onDelete} />}
        </div>
        {!locked && onText(h) && <p className="text-xs text-muted">{tr`Para mudar o trecho, arraste as pontas dele na página ou marque outro.`}</p>}
        {!locked && h.area && <p className="text-xs text-muted">{tr`Para mudar o recorte, arraste as bordas dele na página.`}</p>}
      </div>
    </div>
  );
}
