import { MouseEvent, ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { lift, toggleMark, wrapIn } from 'prosemirror-commands';
import { liftListItem, wrapInList } from 'prosemirror-schema-list';
import { Command, EditorState, Transaction } from 'prosemirror-state';
import { EditorView } from 'prosemirror-view';
import { Refused, api } from '../api';
import { useShared } from '../App';
import { Picture, named } from '../icons';
import { LOCALE, tr } from '../lang';
import { href } from '../route';
import { announce, useChanges } from '../sync';
import { ReadingNotes, WorkDetail, zoteroLink } from '../types';
import { ErrorNote, Loading, useAction } from '../ui';
import { alike, begin, blank, blockAt, bring, hasMark, isInside, linkAt, pasted, read, schema, setBlock, setLink, write } from './noteSchema';
import { outward } from './links';

/**
 * The notes of a work in Zotero, and the reading note, the only one that is written here: see `services/reading_notes.py`.
 *
 * The Reader keeps what is being written (`useReadingNote`), as the panel shows other things meanwhile and the note must be found as it
 * was, with its cursor. It is saved a moment after each change, one request at a time, over the `revision` that was read. If it is not that
 * any more, because of another window or of Zotero, both texts are shown and the user chooses. What could not be saved is kept in the browser.
 */

const PAUSE = 800;
/** Browsers take up to 64 KiB, counting everything, in a request that outlives the page. */
const SHORT = 50_000;
const kept = (work: number) => `cotejo.nota.${work}`;
interface Draft { key: string; revision: number; html: string }
const draftOf = (work: number): Draft | null => { try { return JSON.parse(localStorage.getItem(kept(work)) ?? 'null'); } catch { return null; } };

const NOTHING = { key: '', revision: 0 };

export function useReadingNote(work: WorkDetail) {
  const { outbox, watchOutbox } = useShared();
  const [data, setData] = useState<ReadingNotes | null>(null);
  const [error, setError] = useState('');
  /** What is written here, when the server has another text over the one it began from. */
  const [apart, setApart] = useState<string | null>(null);
  const [saved, setSaved] = useState<'yes' | 'no' | 'failed'>('yes');
  /** The text in the editor; null while there is no note. `doc` counts the times it was changed from outside the editor. */
  const state = useRef<EditorState | null>(null);
  const [doc, setDoc] = useState(0);
  const over = useRef(NOTHING);
  const dirty = useRef(false);
  const apartNow = useRef<string | null>(null);
  const now = useRef<ReadingNotes | null>(null);
  const alive = useRef(true);
  const timer = useRef(0);
  const last = useRef<Promise<unknown>>(Promise.resolve());
  /** The cursor goes to the note when it is opened to be written, or was in it before. */
  const focus = useRef(false);

  /** One thing at a time: an answer never finds that another one has already changed what it is about. */
  const queue = <T,>(work: () => Promise<T>): Promise<T> => {
    const mine = last.current.then(work);
    last.current = mine.catch(() => {});
    return mine;
  };
  const put = (s: EditorState | null) => { state.current = s; setDoc((n) => n + 1); };
  const setAside = (html: string | null) => { apartNow.current = html; setApart(html); };
  const forget = () => { localStorage.removeItem(kept(work.id)); setSaved('yes'); };
  const keep = () => { if (state.current) localStorage.setItem(kept(work.id), JSON.stringify({ ...over.current, html: write(state.current.doc) } satisfies Draft)); };

  /** What the server has. What was not saved yet stays in the editor, and the server refuses it if it is over another text. */
  const take = (found: ReadingNotes) => {
    now.current = found;
    setData(found);
    setError('');
    const { mine } = found;
    if (dirty.current || apartNow.current != null) return;
    if (state.current && over.current.key === (mine?.key ?? '') && over.current.revision === (mine?.revision ?? 0)) return;
    const first = !state.current && !over.current.key;
    over.current = mine ? { key: mine.key, revision: mine.revision } : NOTHING;
    put(mine && !mine.locked ? begin(read(mine.html)) : null);
    const draft = first ? draftOf(work.id) : null;
    if (!draft) return;
    if (alike(draft.html, mine?.html ?? '')) forget();
    else if (draft.key === over.current.key && draft.revision === over.current.revision && !mine?.locked) { put(begin(read(draft.html))); change(); }
    else setAside(draft.html);
  };
  const load = () => queue(async () => {
    try { take(await api.readingNotes(work.id)); } catch (e) { setError((e as Error).message); }
  });

  const save = (leaving = false) => queue(async () => {
    clearTimeout(timer.current);
    if (!dirty.current || !state.current || apartNow.current != null) return;
    dirty.current = false;
    const html = write(state.current.doc);
    try {
      const mine = await api.saveReadingNote(work.id, { ...over.current, html }, leaving && html.length < SHORT);
      over.current = { key: mine.key, revision: mine.revision };
      if (now.current) { now.current = { ...now.current, mine }; setData(now.current); }
      setError('');
      if (!dirty.current) forget();
      if (alive.current) watchOutbox();
      announce({ what: 'notes', work: work.id });
    } catch (e) {
      dirty.current = true;
      keep();
      if (!alive.current) return;
      if (!(e instanceof Refused) || e.status !== 409) {
        setSaved('failed');
        setError((e as Error).message);
        if (!(e instanceof Refused)) timer.current = window.setTimeout(save, 8000); // the program may come back
        return;
      }
      const found = await api.readingNotes(work.id).catch(() => null);
      if (!found) { timer.current = window.setTimeout(save, 8000); return; }
      dirty.current = false;
      setAside(write(state.current!.doc));
      take(found);
    }
  });
  /** Called at each change of the text. */
  const change = () => {
    dirty.current = true;
    setSaved('no');
    clearTimeout(timer.current);
    timer.current = window.setTimeout(save, PAUSE);
  };
  const apply = (t: Transaction) => {
    if (!state.current) return;
    state.current = state.current.apply(t);
    if (t.docChanged) change();
  };

  const latest = useRef({ load, save });
  latest.current = { load, save };
  const wanted = !!data;
  useEffect(() => {
    alive.current = true;
    const leave = () => { if (dirty.current) { keep(); latest.current.save(true); } };
    const back = () => { if (now.current) latest.current.load(); };
    const hidden = () => { if (document.hidden) leave(); };
    addEventListener('pagehide', leave);
    addEventListener('focus', back);
    document.addEventListener('visibilitychange', hidden);
    return () => {
      removeEventListener('pagehide', leave);
      removeEventListener('focus', back);
      document.removeEventListener('visibilitychange', hidden);
      leave();
      alive.current = false;
    };
  }, []);
  useChanges((c) => { if (c.what === 'notes' && c.work === work.id && wanted) load(); });
  // Zotero received it, or it stopped on the way.
  const pending = useRef({ waiting: 0, stuck: '' });
  useEffect(() => {
    const was = pending.current;
    pending.current = { waiting: outbox?.notes.waiting ?? 0, stuck: JSON.stringify(outbox?.notes.stuck ?? []) };
    if (now.current && (pending.current.waiting < was.waiting || pending.current.stuck !== was.stuck)) latest.current.load();
  }, [outbox]);

  /** The note to write on, made if there is none. What stops it is for the user. */
  const ready = async (): Promise<EditorState> => {
    if (!now.current) await load();
    const found = now.current;
    if (!found) throw new Error(tr`As notas desta obra não puderam ser lidas.`);
    if (!found.in_zotero) throw new Error(tr`As notas ficam no Zotero, e esta obra não veio de lá.`);
    if (apartNow.current != null || found.mine?.clash) throw new Error(tr`Escolha antes com qual das duas versões da nota ficar.`);
    if (found.mine?.locked) throw new Error(tr`A nota de leitura tem partes feitas no Zotero que o editor daqui não conhece. Leve o trecho por lá.`);
    if (!state.current) put(begin(blank(work.title)));
    focus.current = true;
    return state.current!;
  };
  return {
    data, error, apart, saved, state, doc, focus, load, apply,
    begin: () => ready().then(() => {}, (e) => setError(e.message)),
    /** To go on writing, if there is a note already. */
    goOn: () => { focus.current = true; if (state.current) setDoc((n) => n + 1); },
    /** Brings a highlight to where the cursor is, and says what the user should know about it. */
    bring: async (highlight: number): Promise<string> => {
      const { works } = await api.cards([highlight]);
      const card = works[0].items[0];
      const current = await ready();
      apply(bring(current, { text: card.text, said: card.said, href: zoteroLink({ zotero_key: card.file }, { page: card.page, annotation: card.highlight }) }));
      setDoc((n) => n + 1);
      return card.embedded ? tr`Trecho levado para a nota. Quando as anotações do PDF forem importadas no Zotero, o link passa a abrir só a página.` : tr`Trecho levado para a nota.`;
    },
    /** Between the text here and the one that was saved over it. */
    settle: (side: 'mine' | 'theirs') => queue(async () => {
      const mine = apartNow.current!;
      const found = await api.readingNotes(work.id);
      setAside(null);
      over.current = NOTHING;
      state.current = null;
      forget();
      take(found);
      if (side === 'theirs') return;
      if (found.mine?.locked) { setAside(mine); keep(); throw new Error(tr`A outra versão tem partes feitas no Zotero que o editor daqui não conhece. Copie o que escreveu aqui e continue por lá.`); }
      put(begin(read(mine)));
      change();
    }),
    /** Between here and Zotero. */
    choose: async (side: 'mine' | 'theirs') => {
      await save();
      await queue(async () => { const key = now.current!.mine!.key; take(await api.chooseReadingNote(work.id, key, side)); });
      watchOutbox();
      announce({ what: 'notes', work: work.id });
    },
  };
}
type Note = ReturnType<typeof useReadingNote>;

// --------------------------------------------------------------------------- the screen

const inZotero = (key: string) => `zotero://select/library/items/${key}`;
/** Zotero writes its dates in UTC, without saying so. */
const dayOf = (modified: string) => { const d = new Date(`${modified.replace(' ', 'T')}Z`); return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString(LOCALE); };

/** The tab of the notes. `onFollow` opens an address of a note: one of a highlight, or any other. */
export function NotesPanel({ note, onFollow }: { note: Note; onFollow: (address: string) => void }) {
  const { data, error, apart } = note;
  const { outbox, watchOutbox } = useShared();
  const { busy, error: refused, run } = useAction();
  useEffect(() => { note.load(); }, []);
  if (!data) return <Loading error={error} />;
  if (!data.in_zotero) return <p className="text-muted p-4">{tr`As notas ficam no Zotero, e esta obra não veio de lá.`}</p>;
  const { mine, others } = data;
  const writing = !!note.state.current;
  const status = note.saved === 'failed' ? tr`Ainda não foi salva. O texto está guardado neste navegador.` : note.saved === 'no' ? tr`Salvando…`
    : !mine || mine.problem ? '' : !mine.waiting ? tr`Salva no Zotero.` : outbox?.state === 'ready' ? tr`Salva aqui. Vai ao Zotero quando você parar de escrever.`
      : outbox?.state === 'closed' ? tr`Salva aqui. Vai ao Zotero quando ele abrir.` : tr`Salva aqui. O Zotero precisa de você para recebê-la.`;
  return (
    <div className="flex flex-col min-h-0 flex-1 overflow-y-auto">
      <ErrorNote>{error || refused || data.error}</ErrorNote>
      {apart != null ? (
        <Versions busy={busy} says={tr`A nota mudou em outra janela, ou no Zotero, enquanto você escrevia aqui.`} mine={apart} mineName={tr`O que você escreveu aqui`} theirs={mine?.html ?? ''} theirsName={tr`A outra versão`}
          onChoose={(side) => run(() => note.settle(side))} onFollow={onFollow} />
      ) : mine?.clash ? (
        <Versions busy={busy} says={mine.clash.gone ? tr`Esta nota foi excluída no Zotero, e você a mudou aqui.` : tr`Esta nota mudou aqui e no Zotero.`} mine={mine.html} mineName={tr`Aqui`} theirs={mine.clash.gone ? null : mine.clash.html} theirsName={tr`No Zotero`}
          onChoose={(side) => run(() => note.choose(side))} onFollow={onFollow} />
      ) : mine?.locked ? (
        <section className="p-3 border-b border-line shrink-0">
          <p className="text-xs text-muted mb-3">{tr`Esta nota ganhou no Zotero algo que o editor daqui não conhece, como uma tabela ou uma imagem. Para não perder nada, ela continua a ser escrita lá.`} <a className="link" href={inZotero(mine.key)}>{tr`Abrir no Zotero`}</a></p>
          <Shown html={mine.html} onFollow={onFollow} />
        </section>
      ) : writing ? (
        <section className="flex flex-col grow shrink-0 min-h-64">
          <Editor key={note.doc} note={note} onFollow={onFollow} />
          {mine?.problem && (
            <div className="px-3 pt-2 text-xs">
              <p className="text-[#ffb4b4]">{tr`O Zotero recusou a nota: ${mine.problem}`}</p>
              <span className="flex flex-wrap gap-1.5 mt-2">
                <button className="btn" disabled={busy} onClick={() => run(async () => watchOutbox(await api.retryHighlights()))}>{tr`Tentar de novo`}</button>
                {mine.there && <button className="btn btn-danger" disabled={busy} onClick={() => run(() => note.choose('theirs'))}>{tr`Voltar ao que está no Zotero`}</button>}
              </span>
            </div>
          )}
          <p className="sticky bottom-0 flex gap-x-3 px-3 py-2 text-xs text-muted bg-page border-y border-line">
            <span role="status" className="flex-1">{status}</span>
            {mine?.there && <a className="link" href={inZotero(mine.key)}>{tr`Abrir no Zotero`}</a>}
          </p>
        </section>
      ) : (
        <section className="p-3 border-b border-line shrink-0">
          <button className="btn btn-primary" onClick={() => note.begin()}>{tr`Escrever a nota de leitura`}</button>
          <p className="text-xs text-muted mt-2">{tr`Ela fica no Zotero, junto da obra, e pode ser aberta e continuada lá. Os trechos destacados vêm para ela com a referência e um link.`}</p>
        </section>
      )}
      {others.length > 0 && (
        <section className="p-3 shrink-0">
          <h3 className="font-semibold">{tr`Notas feitas no Zotero`}</h3>
          <p className="text-xs text-muted mb-2">{tr`Só para ler. Para mudá-las, abra-as no Zotero.`}</p>
          {others.some((n) => n.reading) && <p className="border border-line rounded px-3 py-2 my-2">{tr`Esta obra tem mais de uma nota de leitura. Vale a primeira que foi criada, e as outras ficam só para ler. Junte-as no Zotero, se quiser.`}</p>}
          {others.map((n) => (
            <details key={n.key} open={others.length === 1 && !mine && !writing} className="border-t border-line py-1.5">
              <summary className="text-sm">{n.title || tr`Nota sem título`} <span className="text-xs text-muted">{dayOf(n.modified)}</span></summary>
              <p className="my-2"><a className="link text-xs" href={inZotero(n.key)}>{tr`Abrir no Zotero`}</a></p>
              <Shown html={n.html} onFollow={onFollow} />
            </details>
          ))}
        </section>
      )}
    </div>
  );
}

/** A note as it is, with nothing to change. Its HTML has only what the server lets through. */
function Shown({ html, onFollow }: { html: string; onFollow: (address: string) => void }) {
  const inside = useMemo(() => ({ __html: html }), [html]);
  const follow = (e: MouseEvent) => {
    const a = (e.target as HTMLElement).closest('a');
    if (a) { e.preventDefault(); onFollow(a.getAttribute('href')!); }
  };
  return html ? <div className="note" onClick={follow} dangerouslySetInnerHTML={inside} /> : <p className="text-muted text-xs">{tr`Vazia`}</p>;
}

/** Two texts of the same note, between which only the user can choose. */
function Versions({ says, mine, mineName, theirs, theirsName, busy, onChoose, onFollow }: {
  says: string; mine: string; mineName: string; /** null, it was deleted there. */ theirs: string | null; theirsName: string; busy: boolean; onChoose: (side: 'mine' | 'theirs') => void; onFollow: (address: string) => void;
}) {
  return (
    <section className="p-3 border-b border-line shrink-0">
      <p className="mb-1">{says}</p>
      <p className="text-xs text-muted">{tr`Nada foi apagado ainda. Se quiser algo das duas, copie da que não vai ficar antes de escolher.`}</p>
      {([['mine', mineName, mine], ['theirs', theirsName, theirs]] as const).map(([side, name, html]) => (
        <article key={side} className="border border-line rounded p-3 mt-3">
          <div className="flex items-center gap-2 mb-2">
            <h3 className="font-semibold flex-1">{name}</h3>
            <button className="btn" disabled={busy} onClick={() => onChoose(side)}>{html == null ? tr`Deixar excluída` : tr`Ficar com esta`}</button>
          </div>
          {html == null ? <p className="text-xs">{tr`Excluída`}</p> : <Shown html={html} onFollow={onFollow} />}
        </article>
      ))}
    </section>
  );
}

// --------------------------------------------------------------------------- the editor

function Editor({ note, onFollow }: { note: Note; onFollow: (address: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const [, setTurn] = useState(0);
  /** The address being written; null when the field is closed. */
  const [link, setAddress] = useState<string | null>(null);
  const [problem, setProblem] = useState('');
  const field = useRef<HTMLInputElement>(null);
  const follow = useRef(onFollow);
  follow.current = onFollow;

  useEffect(() => {
    const v = new EditorView(box.current!, {
      state: note.state.current!,
      attributes: { class: 'note', id: 'nota-de-leitura', role: 'textbox', 'aria-multiline': 'true', 'aria-label': tr`Nota de leitura`, spellcheck: 'true' },
      clipboardParser: pasted,
      // The bars above and under it stay in sight.
      scrollThreshold: { top: 60, bottom: 60, left: 0, right: 0 },
      scrollMargin: { top: 70, bottom: 70, left: 0, right: 0 },
      dispatchTransaction(t) {
        note.apply(t);
        v.updateState(note.state.current!);
        setTurn((n) => n + 1);
      },
      handleKeyDown(_, e) {
        if (e.key !== 'Escape') return false;
        v.dom.blur(); // from there on the keys are of the Reader again
        return true;
      },
      handleClick(_, __, e) {
        const address = (e.target as HTMLElement).closest('a')?.getAttribute('href');
        if (!address || !(e.ctrlKey || e.metaKey || isMark(address))) return false;
        follow.current(address);
        return true;
      },
    });
    view.current = v;
    if (note.focus.current) {
      v.focus();
      v.dispatch(v.state.tr.scrollIntoView());
    }
    note.focus.current = false;
    return () => { note.focus.current ||= v.hasFocus(); v.destroy(); };
  }, []);

  const state = note.state.current!;
  const run = (command: Command) => { const v = view.current!; command(v.state, v.dispatch, v); v.focus(); };
  const list = (type: 'bullet_list' | 'ordered_list') => run(isInside(state, type) ? liftListItem(schema.nodes.list_item) : wrapInList(schema.nodes[type]));
  const openLink = () => { setProblem(''); setAddress(linkAt(state)?.href ?? ''); setTimeout(() => field.current?.select(), 0); };
  const closeLink = () => { setAddress(null); view.current!.focus(); };
  const keepLink = () => {
    const { change, problem: wrong } = setLink(view.current!.state, link!);
    if (!change) return setProblem(wrong!);
    view.current!.dispatch(change);
    closeLink();
  };
  const button = (name: string, picture: ReactNode, pressed: boolean, onClick: () => void) => (
    // The editor must not lose what is selected in it.
    <button className="btn btn-icon" {...named(name)} aria-pressed={pressed} onMouseDown={(e) => e.preventDefault()} onClick={onClick}>{picture}</button>
  );
  const block = blockAt(state);
  return (
    <>
      <div className="sticky top-0 z-10 bg-page border-b border-line px-3 py-2" role="toolbar" aria-label={tr`Formatação`}>
        <div className="flex flex-wrap items-center gap-1">
          <select className="input" aria-label={tr`Tipo de parágrafo`} value={block} onChange={(e) => run(setBlock(Number(e.target.value)))}>
            <option value="0">{tr`Texto`}</option>
            <option value="1">{tr`Título`}</option>
            <option value="2">{tr`Seção`}</option>
            <option value="3">{tr`Subseção`}</option>
            {Number(block) > 3 && <option value={block}>{tr`Título ${block}`}</option>}
          </select>
          {button(tr`Negrito (Ctrl+B)`, <b>{tr`N##negrito`}</b>, hasMark(state, 'strong'), () => run(toggleMark(schema.marks.strong)))}
          {button(tr`Itálico (Ctrl+I)`, <i className="font-serif">I</i>, hasMark(state, 'em'), () => run(toggleMark(schema.marks.em)))}
          {button(tr`Lista`, <Picture name="list" />, isInside(state, 'bullet_list'), () => list('bullet_list'))}
          {button(tr`Lista numerada`, '1.', isInside(state, 'ordered_list'), () => list('ordered_list'))}
          {button(tr`Citação em bloco`, '❝', isInside(state, 'blockquote'), () => run(isInside(state, 'blockquote') ? lift : wrapIn(schema.nodes.blockquote)))}
          {button(tr`Link`, <Picture name="link" />, link != null || hasMark(state, 'link'), () => (link == null ? openLink() : closeLink()))}
        </div>
        {link != null && (
          <form className="flex gap-1.5 mt-2" onSubmit={(e) => { e.preventDefault(); keepLink(); }}>
            <input ref={field} className="input flex-1 min-w-0" aria-label={tr`Endereço do link`} placeholder="https://" value={link} onChange={(e) => setAddress(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); closeLink(); } }} />
            <button className="btn">{link.trim() ? tr`Pôr` : tr`Tirar`}</button>
          </form>
        )}
        {link != null && <ErrorNote>{problem}</ErrorNote>}
      </div>
      <div ref={box} className="grow flex flex-col p-3" />
    </>
  );
}

// --------------------------------------------------------------------------- the addresses in a note

/** The keys of the highlight an address is of, in Zotero (`zoteroLink`) or here (`markLink`). */
export function markIn(address: string): { highlight: string; file: string } | null {
  const there = /^zotero:\/\/open-pdf\/library\/items\/([A-Z0-9]{8})\?(.*)$/.exec(address);
  const highlight = there && new URLSearchParams(there[2]).get('annotation');
  if (highlight) return { highlight, file: there[1] };
  const [page, asked] = address.split('?');
  const params = new URLSearchParams(asked);
  return page === `${location.origin}/${href('leitor')}` && params.has('destaque') ? { highlight: params.get('destaque')!, file: params.get('arquivo') ?? '' } : null;
}
const isMark = (address: string) => !!markIn(address);

/** Opens any other address: a page in a tab of its own, and what is of another program in it. */
export function openAddress(address: string) {
  if (!/^https?:/i.test(address)) outward.at = Date.now();
  Object.assign(document.createElement('a'), { href: address, rel: 'noopener noreferrer', ...(/^https?:/i.test(address) ? { target: '_blank' } : {}) }).click();
}
