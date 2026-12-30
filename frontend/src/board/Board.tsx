import { ComponentType, DragEvent, FormEvent, KeyboardEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api';
import { EMBEDDED, MOST, allOf, gather } from '../cards/gather';
import { CloseButton, IconButton, IconLink } from '../icons';
import { tr } from '../lang';
import { MarkLink, markLink, outward } from '../reader/links';
import { openAddress } from '../reader/ReadingNote';
import type { Board as Listed, BoardFile, BoardJoined } from '../types';
import { Dialog, ErrorNote, Loading, useAction } from '../ui';
import type { Drawing, default as Canvas } from './Canvas';
import { MARK_TYPE, Picked, pickedIn } from './drag';
import { Scene, strange } from './scene';

/**
 * A drawing of Excalidraw in the place of the second view, whose file is in the user's vault (`services/boards.py`). It is written only when
 * asked for. If it was also changed in Obsidian, saving joins the two versions, and says what came: undoing puts back the file as it was, and
 * here what was drawn, still to be saved.
 *
 * It belongs to the Reader and not to a work, so it stays as it is from one work to another: `useBoard` makes the element where it is drawn, and
 * the screen of each work puts that element in its place (`BoardPlace`).
 */
const OPEN = 'cotejo.quadro';

type File = Omit<BoardFile, 'scene' | 'behind'>;
/** One that is open: a new object is drawn again. */
interface Opened { file: File; scene: Scene; saved: boolean; view?: ReturnType<Drawing['view']>; joined?: Joined }
/** What was joined, with what was here before: its text and the revision it began with. */
interface Joined { told: BoardJoined; mine: string; revision: string }

/** What was not saved when the user left the Reader. */
let held: Opened | null = null;
let unsaved = false;
addEventListener('beforeunload', (e) => { if (unsaved && Date.now() - outward.at > 1000) e.preventDefault(); });

/** What the screen of a work does with the board, and what it gives for the board to use. */
export interface BoardUse {
  shown: boolean;
  /** Whether there is a drawing that takes cards. */
  ready: boolean;
  host: HTMLElement;
  toggle: () => void;
  put: (what: Picked) => void;
  save: () => void;
  /** Goes to a highlight or a citation, from the address of its card. */
  follow: React.RefObject<((address: string) => void) | null>;
  /** After it is written. */
  written: React.RefObject<(() => void) | null>;
}
/** What came from the vault, where Obsidian and the devices (`services/board_sync.py`) also write, in one line; empty when nothing did. */
function toldOf({ came, changed, gone, twice, kept }: BoardJoined) {
  return [
    came > 0 && (came === 1 ? tr`1 elemento veio do cofre` : tr`${came} elementos vieram do cofre`),
    changed > 0 && (changed === 1 ? tr`1 mudou com o que foi feito lá` : tr`${changed} mudaram com o que foi feito lá`),
    gone > 0 && (gone === 1 ? tr`1 foi excluído lá` : tr`${gone} foram excluídos lá`),
    twice > 0 && (twice === 1 ? tr`1 texto ficou em duas versões, lado a lado` : tr`${twice} textos ficaram em duas versões, lado a lado`),
    kept > 0 && (kept === 1 ? tr`1 excluído de um lado ficou, porque mudou no outro` : tr`${kept} excluídos de um lado ficaram, porque mudaram no outro`),
  ].filter(Boolean).join('; ');
}

type Acts = Pick<BoardUse, 'put' | 'save'> & { close: () => void };

export function useBoard(allowed: boolean): { use: BoardUse; board: React.ReactNode } {
  const [shown, setShown] = useState(() => !!held || sessionStorage.getItem(OPEN) !== null);
  const [ready, setReady] = useState(false);
  const host = useMemo(() => Object.assign(document.createElement('div'), { className: 'min-h-0 min-w-0 grid' }), []);
  const acts = useRef<Acts | null>(null);
  const follow = useRef<((address: string) => void) | null>(null);
  const written = useRef<(() => void) | null>(null);
  const show = (on: boolean) => { if (on) sessionStorage.setItem(OPEN, sessionStorage.getItem(OPEN) ?? ''); else sessionStorage.removeItem(OPEN); setShown(on); };
  const on = shown && allowed;
  return {
    use: { shown: on, ready: on && ready, host, toggle: () => (on ? acts.current?.close() : show(true)), put: (what) => acts.current?.put(what), save: () => acts.current?.save(), follow, written },
    board: on && createPortal(<Board acts={acts} follow={follow} written={written} onReady={setReady} onClose={() => show(false)} />, host),
  };
}

/** Where the board goes in the screen. */
export function BoardPlace({ host }: { host: HTMLElement }) {
  const place = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { place.current!.append(host); return () => host.remove(); }, [host]);
  return <div ref={place} className="grid min-h-0 min-w-0" />;
}

function Board({ acts, follow, written, onReady, onClose }: Pick<BoardUse, 'follow' | 'written'> & { acts: React.RefObject<Acts | null>; onReady: (ready: boolean) => void; onClose: () => void }) {
  const [opened, setOpened] = useState<Opened | null>(held);
  const [list, setList] = useState<{ folder: string; boards: Listed[] } | null>(null);
  const [dirty, setDirty] = useState(!!held);
  const [clash, setClash] = useState<'changed' | 'behind' | 'broken' | 'gone' | null>(null);
  /** What the user asked for with something still to be saved. */
  const [leaving, setLeaving] = useState<{ then: () => void; only?: 'undo' } | null>(null);
  const [over, setOver] = useState(false);
  const [note, setNote] = useState('');
  const [failed, setFailed] = useState('');
  const { busy, error, run, clear } = useAction();
  const [Drawn, setDrawn] = useState<typeof Canvas | null>(null);
  const [drawing, setDrawing] = useState<Drawing | null>(null);
  const root = useRef<HTMLElement>(null);

  // The letters come from this program, and not from the address Excalidraw would ask.
  useEffect(() => {
    (window as { EXCALIDRAW_ASSET_PATH?: string }).EXCALIDRAW_ASSET_PATH = '/excalidraw/';
    import('./Canvas').then((m) => setDrawn(() => m.default as ComponentType<never> as typeof Canvas), () => setFailed(tr`Não consegui carregar o Excalidraw. Recarregue a página.`));
  }, []);
  const look = () => api.boards().then(setList);

  const kinds = useMemo(() => (opened ? strange(opened.scene) : []), [opened]);
  const locked = kinds.length > 0;
  const ready = !!drawing && !locked;
  useEffect(() => { onReady(ready); return () => onReady(false); }, [ready]);
  useEffect(() => { unsaved = dirty; }, [dirty]);

  const show = ({ scene, behind, ...file }: BoardFile, view?: Opened['view'], joined?: Joined) => {
    sessionStorage.setItem(OPEN, String(file.id));
    setClash(null);
    setDirty(false);
    setNote('');
    clear();
    setOpened({ file, scene: JSON.parse(scene!), saved: true, view, joined });
  };
  const open = (id: number) => run(async () => show(await api.board(id)));
  const leave = () => { sessionStorage.setItem(OPEN, ''); setOpened(null); setDirty(false); setClash(null); clear(); look().catch(() => {}); };
  /** Does what would lose what was drawn only after the user says what to do with it. */
  const careful = (then: () => void) => (dirty ? setLeaving({ then }) : then());

  useEffect(() => {
    held = null;
    run(async () => {
      const { boards } = await api.boards().then((l) => { setList(l); return l; });
      const id = Number(sessionStorage.getItem(OPEN));
      if (!opened && boards.some((b) => b.id === id)) show(await api.board(id));
    });
  }, []);

  const latest = useRef({ opened, dirty, drawing });
  latest.current = { opened, dirty, drawing };
  // What was not saved waits here while the user is in another screen of the program.
  useEffect(() => () => {
    const { opened, dirty } = latest.current;
    if (opened && dirty && kept.current) held = { file: opened.file, scene: JSON.parse(kept.current.take().text), saved: false, view: kept.current.view() };
    unsaved = !!held;
  }, []);
  /** The drawing, also when it is going away. */
  const kept = useRef<Drawing | null>(null);
  const receive = (d: Drawing | null) => { if (d) kept.current = d; setDrawing(d); };

  const saving = useRef<Promise<boolean> | null>(null);
  /** Writes it, and says whether it did. `anyway`: also when nothing was drawn, to join it to what is in the file. */
  const save = (anyway = false): Promise<boolean> => {
    const { opened, drawing } = latest.current;
    if (!opened || !drawing || locked || !(dirty || anyway)) return Promise.resolve(!dirty);
    return (saving.current ??= (async () => {
      let done = false;
      await run(async () => {
        const { text, written: settle } = drawing.take();
        const { revision, ask, joined } = await api.saveBoard({ id: opened.file.id, scene: text, revision: opened.file.revision });
        if (ask) return setClash(ask);
        written.current?.();
        if (joined) {
          // What was drawn meanwhile is not in it: with the revision it had, saving again joins it too.
          if (latest.current.opened !== opened || !settle()) { setDirty(true); return setNote(tr`Você desenhou enquanto o quadro era juntado. Salve de novo.`); }
          root.current?.querySelector<HTMLElement>('.excalidraw-wysiwyg')?.blur(); // a text being written is closed first: Excalidraw fails if it goes away open
          show({ ...opened.file, revision, scene: joined.scene, behind: false }, drawing.view(), toldOf(joined) ? { told: joined, mine: text, revision: opened.file.revision } : undefined);
          done = true;
          return;
        }
        opened.file.revision = revision; // the same drawing goes on, and is not drawn again
        settle();
        if (opened.joined) setOpened((o) => (o === opened ? { ...o, joined: undefined } : o));
        setClash(null);
        done = true;
      });
      saving.current = null;
      return done;
    })());
  };
  /** What was here before joining goes back to the screen, and the file to what it was, if nobody changed it since. */
  const undo = ({ told, mine, revision }: Joined) => run(async () => {
    const { file } = opened!;
    const { ask } = await api.saveBoard({ id: file.id, scene: told.theirs, revision: file.revision, back: true });
    setOpened({ file: { ...file, revision }, scene: JSON.parse(mine), saved: false, view: kept.current?.view() });
    setDirty(true);
    setClash(ask === 'gone' ? 'gone' : 'changed');
    if (ask === 'changed') setNote(tr`O arquivo mudou de novo no cofre e ficou como está. Aqui voltou o que era seu.`);
    written.current?.();
  });
  const saveCopy = (text = drawing!.take().text) => run(async () => {
    show(await api.makeBoard({ copy_of: opened!.file.id, scene: text }), drawing!.view());
    written.current?.();
    look().catch(() => {});
  });

  // Back from Obsidian, the file may be another.
  useEffect(() => {
    const back = async () => {
      const { opened, drawing } = latest.current;
      if (!opened || !drawing || saving.current) return;
      const { id, revision } = opened.file;
      const there = await api.board(id, revision).catch((e: Error & { status?: number }) => (e.status === 404 ? 'gone' as const : null));
      const now = latest.current;
      if (!there || now.opened !== opened || opened.file.revision !== revision || saving.current) return;
      if (there === 'gone') setClash('gone');
      else if (there.scene === null) { if (there.name !== opened.file.name) setOpened({ ...opened, file: { ...opened.file, name: there.name, place: there.place, url: there.url } }); }
      else if (now.dirty || there.behind) setClash(now.dirty ? 'changed' : 'behind');
      else show(there, now.drawing?.view());
    };
    addEventListener('focus', back);
    return () => removeEventListener('focus', back);
  }, []);

  const put = ({ marks = [], citations = [] }: Picked, at?: { x: number; y: number }) => {
    const many = marks.length + citations.length;
    if (!many) return;
    if (locked) return setNote(tr`Este quadro só pode ser visto aqui.`);
    if (!drawing) return setNote(tr`Escolha ou crie um quadro antes.`);
    if (many > MOST) return setNote(tr`São muitos para um desenho só. Escolha até ${MOST}, por uma obra ou um código, por exemplo.`);
    setNote('');
    run(async () => {
      const { works, left } = await api.cards(marks, citations);
      const cards = allOf(works);
      if (!cards.length) return setNote(tr`Um destaque sem texto nem comentário não vira cartão.`);
      const { drawn, without } = await gather(works);
      if (latest.current.drawing !== drawing) return setNote(tr`O quadro mudou, e nada foi posto nele.`);
      drawing.put(drawn, at);
      if (at) root.current!.querySelector<HTMLElement>('.excalidraw')?.focus(); // so that Ctrl+Z is of the board
      setNote([
        cards.length === 1 ? tr`1 cartão posto no quadro.` : tr`${cards.length} cartões postos no quadro.`,
        left > 0 && (left === 1 ? tr`Um destaque sem texto nem comentário ficou de fora.` : tr`${left} destaques sem texto nem comentário ficaram de fora.`), without, cards.some((c) => c.embedded) && EMBEDDED,
      ].filter(Boolean).join(' '));
    });
  };
  useEffect(() => { const timer = setTimeout(() => setNote(''), 5000); return () => clearTimeout(timer); }, [note]);
  const close = () => careful(() => { latest.current.dirty = false; onClose(); });
  acts.current = { put, save, close };

  const takes = (e: DragEvent) => e.dataTransfer.types.includes(MARK_TYPE);
  const drops = {
    onDragOverCapture: (e: DragEvent) => { if (!takes(e)) return; e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'copy'; setOver(true); },
    onDragLeave: (e: DragEvent<HTMLElement>) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); },
    onDropCapture: (e: DragEvent) => { setOver(false); if (!takes(e)) return; e.preventDefault(); e.stopPropagation(); put(pickedIn(e), { x: e.clientX, y: e.clientY }); },
  };
  const keys = (e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 's') { e.preventDefault(); e.stopPropagation(); save(); }
  };
  const goTo = (mark: MarkLink) => follow.current?.(markLink(mark));
  const toAddress = (address: string) => {
    if (address.startsWith(`${location.origin}/#/leitor?`)) follow.current?.(address);
    else if (/^(https?|zotero|obsidian|mailto):/i.test(address)) openAddress(address);
    else setNote(tr`Este link só abre no Obsidian.`);
  };

  const file = opened?.file;
  return (
    <section ref={root} data-board aria-label={tr`Quadro`} className={`relative flex flex-col min-h-0 min-w-0 ${over ? 'outline-2 -outline-offset-2 outline-accent' : ''}`} onKeyDownCapture={keys} {...drops}>
      <div className="flex flex-wrap items-center gap-1.5 px-2 py-1 border-b border-line text-xs">
        <select className="input flex-1 min-w-24 w-0" aria-label={tr`Quadro`} value={file?.id ?? ''} disabled={busy} onChange={(e) => { const id = Number(e.target.value); careful(() => (id ? open(id) : leave())); }}>
          <option value="">{file ? tr`Novo ou outro quadro…` : tr`Nenhum quadro aberto`}</option>
          {file && !list?.boards.some((b) => b.id === file.id) && <option value={file.id}>{file.name}</option>}
          {list?.boards.map((b) => <option key={b.id} value={b.id}>{b.id === file?.id ? file.name : b.name}</option>)}
        </select>
        {file && <span className="text-muted">{locked ? tr`só para ver` : busy ? '…' : dirty ? tr`não salvo` : tr`salvo`}</span>}
        {file && !locked && <IconButton picture="save" className={dirty ? 'btn-primary' : ''} name={tr`Salvar`} hint={tr`Grava o quadro no cofre do Obsidian (Ctrl+S)`} disabled={busy || !dirty} onClick={() => save()} />}
        {file && <IconLink picture="obsidian" name={tr`Abrir no Obsidian`} hint={dirty ? tr`Como está no cofre, sem o que falta salvar` : tr`Se mudar nos dois, as versões são juntadas ao salvar aqui`} href={file.url} />}
        <CloseButton name={tr`Fechar o quadro`} onClick={close} />
      </div>
      {(error || failed) && <div className="px-3 pt-2"><ErrorNote>{error || failed}</ErrorNote></div>}
      {clash && (
        <div role="alert" className="px-3 py-2 border-b border-line text-xs flex flex-wrap items-center gap-2">
          <p className="basis-full">{{
            gone: tr`O arquivo deste quadro não está mais na pasta das notas. O que você vê continua aqui, sem salvar.`,
            changed: tr`O arquivo deste quadro também mudou no cofre. Ao salvar, as duas versões são juntadas.`,
            behind: tr`O arquivo mudou no cofre e não tem o que você salvou aqui por último. Isso acontece quando o Obsidian grava por cima a versão que tinha aberta.`,
            broken: tr`O arquivo deste quadro no cofre está incompleto ou não é um desenho. Nada foi gravado por cima dele.`,
          }[clash]}</p>
          {!locked && (clash === 'changed' || clash === 'behind') && <button className="btn btn-primary" disabled={busy || !drawing} onClick={() => save(true)}>{tr`Juntar e salvar`}</button>}
          {!locked && <button className={`btn ${clash === 'gone' || clash === 'broken' ? 'btn-primary' : ''}`} disabled={busy || !drawing} onClick={() => saveCopy()} title={tr`Um arquivo novo, com o que está nesta tela`}>{tr`Salvar como cópia`}</button>}
          {clash === 'broken' ? null : clash !== 'gone' ? <button className="btn" disabled={busy} onClick={() => open(file!.id)} title={tr`O que você desenhou aqui e não salvou se perde`}>{tr`Abrir a versão do cofre`}</button> : <button className="btn" disabled={busy} onClick={leave}>{tr`Fechar sem salvar`}</button>}
        </div>
      )}
      {opened?.joined && !clash && (
        <div role="status" className="px-3 py-2 border-b border-line text-xs flex flex-wrap items-center gap-2">
          <p className="basis-full">{tr`O quadro também tinha mudado no cofre, e as duas versões foram juntadas: ${toldOf(opened.joined.told)}.`}</p>
          <button className="btn" disabled={busy || !kept.current} onClick={() => { const { joined } = opened; if (dirty) setLeaving({ then: () => undo(joined!), only: 'undo' }); else undo(joined!); }} title={tr`O arquivo volta a ser como estava no cofre, e aqui volta o que você tinha, sem salvar`}>{tr`Desfazer`}</button>
          <button className="btn" disabled={busy} onClick={() => { const { mine } = opened.joined!; careful(() => saveCopy(mine)); }} title={tr`Um arquivo novo, com o que estava aqui antes de juntar`}>{tr`Salvar como cópia`}</button>
          <CloseButton name={tr`Fechar o aviso`} onClick={() => setOpened({ ...opened, joined: undefined })} />
        </div>
      )}
      {locked && <p className="px-3 py-2 border-b border-line text-xs">{tr`Este quadro tem elementos que o Excalidraw do Cotejo ainda não conhece (${kinds.join(', ')}). Para não perder nada, aqui ele só pode ser visto. Mude-o no Obsidian.`}</p>}
      {opened && Drawn ? (
        <div className="flex-1 min-h-0 relative quadro">
          <Drawn key={keyOf(opened)} scene={opened.scene} view={opened.view} saved={opened.saved} locked={locked} onReady={receive} onDirty={setDirty} onMark={goTo} onAddress={toAddress} />
        </div>
      ) : opened || !list ? (!error && !failed && <Loading />) : <Choose list={list} busy={busy} onOpen={open} onMake={(name) => run(async () => { show(await api.makeBoard({ name })); look().catch(() => {}); })} />}
      <p role="status" className={note ? 'absolute z-20 bottom-20 left-1/2 -translate-x-1/2 w-max max-w-[calc(100%-2rem)] card shadow-lg px-3 py-1.5 text-xs pointer-events-none' : 'sr-only'}>{note}</p>
      {leaving && (
        <Dialog title={leaving.only ? tr`Desfazer a junção?` : tr`Salvar o quadro antes?`} onClose={() => setLeaving(null)}>
          <p className="mb-4">{leaving.only ? tr`O que você desenhou depois de juntar se perde.` : tr`“${file?.name}” tem mudanças que não foram salvas.`}</p>
          <div className="flex flex-wrap gap-2">
            {clash !== 'gone' && clash !== 'broken' && !leaving.only && <button data-first className="btn btn-primary" disabled={busy} onClick={async () => { const { then } = leaving; const done = await save(); setLeaving(null); if (done) then(); }}>{tr`Salvar`}</button>}
            <button className="btn btn-danger" disabled={busy} onClick={() => { const { then } = leaving; setLeaving(null); then(); }}>{leaving.only ? tr`Desfazer` : tr`Descartar as mudanças`}</button>
          </div>
        </Dialog>
      )}
    </section>
  );
}

const numbers = new WeakMap<Scene, number>();
let last = 0;
/** One for each time a drawing is read, and the same when only the name of its file changed. */
const keyOf = ({ scene }: Opened) => { if (!numbers.has(scene)) numbers.set(scene, ++last); return numbers.get(scene); };

/** To begin a board, or open one of those there are. */
function Choose({ list, busy, onOpen, onMake }: { list: { folder: string; boards: Listed[] }; busy: boolean; onOpen: (id: number) => void; onMake: (name: string) => void }) {
  const make = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); onMake(String(new FormData(e.currentTarget).get('name'))); };
  return (
    <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-5">
      <form onSubmit={make}>
        <label className="label" htmlFor="nome-do-quadro">{tr`Novo quadro`}</label>
        <div className="flex gap-2">
          <input id="nome-do-quadro" className="input flex-1 min-w-0" name="name" required maxLength={100} placeholder={tr`Nome`} autoComplete="off" />
          <button className="btn btn-primary" disabled={busy}>{tr`Criar`}</button>
        </div>
        <p className="text-xs text-muted mt-2">{tr`Um desenho do Excalidraw na pasta “${list.folder}” do seu cofre, que o Obsidian também abre. Arraste destaques e citações para ele, e clique em um cartão para a página ir até o trecho.`}</p>
      </form>
      {list.boards.length > 0 && (
        <section>
          <h3 className="label">{tr`Abrir`}</h3>
          <ul>
            {list.boards.map((b) => (
              <li key={b.id}><button className="row w-full text-left px-2 py-1.5" disabled={busy} onClick={() => onOpen(b.id)}>{b.name}{b.place !== '.' && <span className="text-xs text-muted"> · {b.place}</span>}</button></li>
            ))}
          </ul>
        </section>
      )}
      <p className="text-xs text-muted">{tr`Aqui só abrem os quadros criados no Cotejo. Os seus outros desenhos ficam como estão.`}</p>
    </div>
  );
}
