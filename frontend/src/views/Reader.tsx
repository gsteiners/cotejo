import { CSSProperties, DragEvent, ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { BoardPlace, BoardUse, useBoard } from '../board/Board';
import { liftCitation, liftMarks } from '../board/drag';
import { CardsDialog, copyCard } from '../cards/CopyCards';
import { ObsidianDialog } from './ObsidianNote';
import { CodePicker } from '../codes/CodePicker';
import { find, isEssential, keysOf } from '../codes/shared';
import { CloseButton, IconButton, Picture, named } from '../icons';
import { tr } from '../lang';
import { Appearance, useLook, usePanelsOpen } from '../reader/Appearance';
import { Arrival } from '../reader/Arrival';
import { BareNotePanel, BesideButton, CitationPanel, CitedForm, MissingPanel, NoteCorrection, NoteTools } from '../reader/CitationPanel';
import { figuresChanged, ofCitation, ofMark, useCaptioned } from '../reader/Captioned';
import { ClosingDialog } from '../reader/Closing';
import { CommentsShown, Writing } from '../reader/Comments';
import { Correct, WaitingWords } from '../reader/Correct';
import { DocumentView, nameOf } from '../reader/DocumentView';
import { UsedIn, useDrawings } from '../reader/Drawings';
import { Held } from '../reader/Held';
import { Colors, HighlightPanel, placeLabel, onText } from '../reader/HighlightPanel';
import { MarkLink, linkIn, markLink } from '../reader/links';
import { LostThings } from '../reader/Lost';
import { TextsDialog } from '../reader/Texts';
import { ALL_MARKS, DeleteDialog, HighlightList, JoinDialog, MarkFilter, NO_CODE, TO_REVIEW, WITHOUT_CODE, passes, useFollowing } from '../reader/Marks';
import { Outline, Strip } from '../reader/Overview';
import { PageBox } from '../reader/PageBox';
import { LEAST, Target } from '../reader/PdfPages';
import { Peek, usePeek } from '../reader/Peek';
import { ProfileFields, howItCites } from '../reader/Profile';
import { NotesPanel, markIn, openAddress, useReadingNote } from '../reader/ReadingNote';
import { Search } from '../reader/Search';
import { Thumbs } from '../reader/Thumbs';
import { Trail } from '../reader/Trail';
import { Tool } from '../reader/Tool';
import { Translation } from '../reader/Translation';
import { ExchangeDialog } from './Exchange';
import { trailOf } from './Found';
import { useRescans } from './Rescan';
import { Chosen, DivisionButtons, Opened, Second } from '../reader/Second';
import { Direction, Splitter, usePanels } from '../reader/Splitter';
import { Point, Range, before, beginningOf, calledAt, citedKey, doubtsOf, forgetPages, highlightsAt, isAway, loadPage, noteRange, passageOf, pageNow, plainText, refreshPage, usePassage, whatIsAt, whereLeft } from '../reader/text';
import { useZoom } from '../reader/zoom';
import { go, goInPlace, href, useRoute } from '../route';
import { Left, around, comeBack, stepNow, takeStep, useTurn, useWhere } from '../steps';
import { openWindow } from '../popout';
import { IDLE, announce, tellReader, useChanges, useOrders, useTellReader } from '../sync';
import { AiSuggestion, BareNote, Box, Checking, Citation, Cited, Correction, HIGHLIGHT_COLORS, HIGHLIGHT_KINDS, Highlight, HighlightChange, HighlightEdit, Note, NoteWish, PageContent, Redoable, STANCES, StaleTexts, Undoable, WorkDetail, WorkFile, pageLabel, yearLabel, zoteroLink } from '../types';
import { Dialog, Empty, ErrorNote, Loading, Tabs, useAction, useData } from '../ui';

const LAST = 'cotejo.leitor';

/** The tab that brought a highlight or a citation here has closed. If this one is still behind another, it is opened in a tab of its own. */
function comeForward(link: MarkLink) {
  let seen = !document.hidden;
  const look = () => { seen ||= !document.hidden; };
  document.addEventListener('visibilitychange', look);
  setTimeout(() => {
    document.removeEventListener('visibilitychange', look);
    if (!seen) api.openLink(link).catch(() => {});
  }, 1000);
}

export function Reader() {
  const { id, params } = useRoute();
  const link = id ? null : linkIn(params);
  return link ? <Arrival key={link.citation || link.highlight} link={link} /> : <Opening />;
}

function Opening() {
  const { id } = useRoute();
  const { obsidian } = useShared();
  const { use, board } = useBoard(!!obsidian); // here, as it goes on from one work to another
  const { data, error } = useData(() => api.works({ sort: 'title', held: true }), []);
  const readable = data?.items ?? [];
  useEffect(() => {
    if (id) localStorage.setItem(LAST, id);
    else if (readable.length) goInPlace('leitor', (readable.find((w) => String(w.id) === localStorage.getItem(LAST)) ?? readable.find((w) => w.has_file) ?? readable[0]).id);
  }, [id, data]);
  // For the window of codes, which shows what is open here and asks for passages.
  useEffect(() => { tellReader(IDLE); return () => tellReader(null); }, [id]);
  useOrders((o) => {
    if (o.do !== 'open' || !o.to.startsWith('#/leitor/')) return;
    location.hash = o.to;
    window.focus();
    if (o.link) comeForward(o.link);
    return '';
  });

  if (!data) return <Loading error={error} />;
  if (!id && !readable.length) return <Empty title={tr`Nenhum arquivo para ler`}>{tr`Importe um PDF ou traga uma obra do Zotero, e ela abre aqui, ao lado das citações.`}</Empty>;
  const picker = (
    <select className="input flex-1 min-w-40" aria-label={tr`Obra`} value={id} onChange={(e) => go('leitor', e.target.value)}>
      {!readable.some((w) => String(w.id) === id) && <option value={id}>{tr`Escolha uma obra`}</option>}
      {readable.map((w) => <option key={w.id} value={w.id}>{w.title} ({yearLabel(w.year)})</option>)}
    </select>
  );
  return id ? <>{board}<Book key={id} id={Number(id)} picker={picker} board={use} readable={(w) => readable.some((r) => r.id === w && r.has_file)} /></> : null;
}

function Book({ id, picker, board, readable }: { id: number; picker: ReactNode; board: BoardUse; readable: (work: number) => boolean }) {
  const { reading, outbox, exchanged } = useShared();
  // Read again when the queue moves on, as this may be the work it has just finished, and when a PDF was exchanged.
  const [version, setVersion] = useState(forgetPages);
  const first = useRef(true);
  useEffect(() => { if (first.current) first.current = false; else setVersion(forgetPages()); }, [reading?.read, exchanged]);
  const work = useData(() => api.work(id), [id, version]);
  const highlights = useData(() => api.highlights(id), [id, version]);
  useChanges((c) => {
    if (c.what === 'marks' && (!c.work || c.work === id)) highlights.reload();
    else if (c.what === 'citations') { work.reload(); highlights.reload(); } // these say what can be redone
    else if (c.what === 'text' && c.work === id) setVersion(forgetPages());
  });
  // Zotero gives, with what it receives, what it had of new in the same highlight.
  const pending = (outbox?.waiting ?? 0) + (outbox?.stuck.length ?? 0);
  const before = useRef(pending);
  useEffect(() => { if (pending < before.current) highlights.reload(); before.current = pending; }, [pending]);
  if (!work.data || !highlights.data) return <><div className="flex px-3 py-2 border-b border-line">{picker}</div><Loading error={work.error || highlights.error} /></>;
  return <Desk work={work.data} marks={highlights.data} picker={picker} board={board} readable={readable} version={version} onWork={work.set} onMarks={highlights.set} onReread={() => setVersion(forgetPages())} />;
}

const SHOW = { all: tr`Todas`, marked: tr`Nos meus destaques`, coded: tr`Nos trechos codificados`, doubtful: tr`A conferir`, suggested: tr`Com sugestão da IA`, nowhere: tr`Sem posição`, reviewed: tr`Revistas por você`, sample: tr`Amostra para o gabarito` };
type Show = keyof typeof SHOW;
/** What the address may ask to see: `#/leitor/2?f=destaques`. */
const ASKED: Record<string, Show> = { conferir: 'doubtful', destaques: 'marked', codificados: 'coded' };
/** Where a citation stays after it is checked; from the other queues it leaves. */
const STAYS: Show[] = ['all', 'reviewed', 'marked', 'coded'];
const UNDO: Record<Undoable['action'], string> = {
  confirm: tr`a confirmação`, update: tr`a correção`, resize: tr`a mudança de trecho`, split: tr`a divisão`, merge: tr`a junção`, reject: tr`a exclusão`, create: tr`a citação criada`, note: tr`a correção da nota`,
};
const UNDO_MARK: Record<HighlightEdit['action'], string> = { create: tr`o destaque criado`, update: tr`a mudança no destaque`, delete: tr`a exclusão do destaque`, code: tr`a mudança nos códigos`, join: tr`a junção de destaques`, text: tr`a atualização do texto dos destaques`, essential: tr`a mudança nos essenciais`, review: tr`a revisão de destaques` };
const LAST_COLOR = 'cotejo.cor';
const DIRECTION = 'cotejo.divisao';
const COMMENTS = 'cotejo.comentarios';
const PALE = 'cotejo.apagados';
const SIDE = 'cotejo.lateral';
/** What can be done to a passage or to a highlight, while the panel is closed. */
const BAR = 'absolute bottom-12 left-1/2 -translate-x-1/2 z-20 card shadow-lg px-2 py-1.5 flex flex-wrap justify-center items-center gap-1 w-max max-w-[calc(100%-1rem)]';
const LINE = <span className="w-px h-5 bg-line mx-1" />;
/** Whether a file of the works can be shown: the text of an EPUB is kept once it is read. */
const rangeIn = (written: string | null): Range | null => {
  const [a, b, c, d] = (written ?? '').split('.').map(Number);
  return a && c && b >= 0 && d > 0 ? [[a, b], [c, d]] : null;
};
const showable = (d: WorkFile) => (d.format === 'pdf' && d.found) || (d.format === 'epub' && (d.found || d.status === 'read'));
/** What was selected last, in the page or in the lists, which open there when it is let go of. */
const lastSeen = { citation: 0, mark: 0 };
/** `redoable` is of the citations too: whatever changes them says here what can be redone. */
type Marks = { items: Highlight[]; undoable: HighlightEdit | null; redoable: Redoable | null };
const hasCard = (h: Highlight) => !!(h.text || h.comment || h.area);
const looks = (h: Highlight) => [h.text, h.comment, h.color, h.kind, h.sort_index, h.area].join('|');

function Desk({ work, marks: all, picker, board, readable, version, onWork, onMarks, onReread }: {
  work: WorkDetail; marks: Marks; picker: ReactNode; board: BoardUse; /** Whether a work has a PDF or an EPUB. */ readable: (work: number) => boolean; version: number; onWork: (w: WorkDetail) => void; onMarks: (m: Marks) => void; onReread: () => void;
}) {
  const highlights = all.items;
  const { params } = useRoute();
  const { refresh, watchReading, review, watchReview, outbox, watchOutbox, codes, watchCodes, obsidian } = useShared();
  const isDoubtful = useMemo(() => doubtsOf(work.ai), [work.ai]);
  const suggestions = useMemo(() => new Map(work.ai.suggestions.filter((s) => s.event_id).map((s) => [s.event_id, s])), [work.ai]);
  const missing = useMemo(() => work.ai.suggestions.filter((s) => s.kind === 'add'), [work.ai]);
  const absent = missing.find((s) => s.id === Number(params.get('s'))) ?? null;
  // The model may be reading this very work.
  const latest = useRef(work);
  latest.current = work;
  useEffect(() => {
    if (review?.on && work.ai.read < work.ai.total) api.opinions(work.id).then((ai) => onWork({ ...latest.current, ai }), () => {});
  }, [review?.waiting]);
  const selected = work.citations.find((c) => c.id === Number(params.get('c'))) ?? null;
  const marked = highlights.find((h) => h.id === Number(params.get('h'))) ?? null;
  useEffect(() => {
    if (selected) lastSeen.citation = selected.id;
    if (marked) lastSeen.mark = marked.id;
  }, [selected?.id, marked?.id]);
  // What is in the highlights: it depends on the citations, on the highlights and on what Zotero has received.
  const [checking, setChecking] = useState<Checking | null>(null);
  const waiting = (outbox?.waiting ?? 0) + (outbox?.stuck.length ?? 0);
  const asked = useRef(0);
  const settleChecking = (c: Checking) => { asked.current++; setChecking(c); };
  useEffect(() => {
    const mine = ++asked.current;
    const timer = setTimeout(() => api.checking(work.id).then((c) => mine === asked.current && setChecking(c), () => {}), checking ? 150 : 0);
    return () => clearTimeout(timer);
  }, [work.citations, highlights, waiting]);
  const inMarks = useMemo(() => {
    const inside = { marked: new Set<number>(), coded: new Set<number>() };
    for (const h of highlights) for (const c of checking?.marks[h.id]?.citations ?? []) { inside.marked.add(c); if (keysOf(h).length) inside.coded.add(c); }
    return inside;
  }, [checking, highlights]);
  const bare = useMemo(() => (checking?.notes ?? []).filter((n) => !n.is_comment), [checking]);
  const comments = (checking?.notes ?? []).filter((n) => n.is_comment);
  const lone = checking?.notes.find((n) => n.id === Number(params.get('n'))) ?? null;
  const main = work.documents.find((d) => d.is_main);
  const files = work.documents.filter((d) => d.format === 'pdf' || d.format === 'epub');
  const file = files.find((d) => d.id === (marked?.document_id ?? (Number(params.get('d')) || selected?.document_id))) ?? main ?? files[0];
  const canShow = !!file && showable(file);
  const { data: doc, error: docError } = useData(() => (canShow ? api.document(file.id) : Promise.resolve(null)), [file?.id, canShow, version]);

  // ------------------------------------------------------------- filters

  const [show, setShow] = useState<Show>(ASKED[params.get('f') ?? ''] ?? 'all');
  const [q, setQ] = useState(params.get('q') ?? '');
  const [stance, setStance] = useState('');
  const [only, setOnly] = useState<MarkFilter>(params.get('rever') ? TO_REVIEW : ALL_MARKS);
  const words = useMemo(() => q.toLowerCase().split(/\s+/).filter(Boolean), [q]);
  const matches = (text: string) => words.every((w) => text.toLowerCase().includes(w));
  const kinds: Record<Show, (c: Citation) => boolean> = { all: () => true, marked: (c) => inMarks.marked.has(c.id), coded: (c) => inMarks.coded.has(c.id), doubtful: isDoubtful, suggested: (c) => !c.review && suggestions.has(c.id), nowhere: (c) => !c.start_page, reviewed: (c) => !!c.review, sample: (c) => work.sample.ids.includes(c.id) };
  const citations = useMemo(
    () => work.citations.filter((c) => kinds[show](c) && (!stance || c.stance === stance) && matches(`${c.cited_author_name} ${c.cited_title} ${c.quote_passage} ${c.note_text}`)),
    [work, words, stance, show, isDoubtful, inMarks],
  );
  const { drawn: inDrawings, usesOf, lookAgain } = useDrawings(work.id, !!obsidian && !!work.zotero_key, highlights.length);
  const marks = useMemo(() => highlights.filter((h) => passes(h, only, inDrawings) && matches(`${h.text} ${h.comment} ${h.tags.join(' ')}`)), [highlights, words, only, inDrawings]);
  const onFile = useMemo(() => citations.filter((c) => c.document_id === file?.id), [citations, file?.id]);

  // ------------------------------------------------------------- where we are

  const [tab, setTab] = useState<'citations' | 'missing' | 'bare' | 'highlights' | 'notes'>(params.get('nota') ? 'notes' : params.get('s') ? 'missing' : params.get('n') ? 'bare' : marked || params.get('rever') || (!params.get('f') && !work.citations.length && highlights.length) ? 'highlights' : 'citations');
  const [page, setPage] = useState(1);
  const [target, setTarget] = useState<Target | null>(null);
  const [note, setNote] = useState<Note | null>(null);
  /** The note whose ends can be dragged, instead of those of the passage, and the citation that was selected then, or 0: with another one it does not count. */
  const [holding, setHolding] = useState<{ note: number; citation: number } | null>(null);
  const heldNote = note && !marked && holding?.note === note.id && holding.citation === (selected?.id ?? 0) ? note : null;
  const [selection, setSelection] = useState<Range | null>(null);
  /** The selection being translated: another one is not, until it is asked for. */
  const [toTranslate, setTranslating] = useState<Range | null>(null);
  const translating = selection && toTranslate === selection ? toTranslate : null;
  /** The selection whose words are being corrected, as with the translation. What was typed there is not lost by selecting something else. */
  const [toCorrect, setCorrecting] = useState<Range | null>(null);
  const correcting = selection && toCorrect === selection ? toCorrect : null;
  const typed = useRef(false);
  const view = useRef<HTMLDivElement>(null);
  const [creating, setCreating] = useState(false);
  /** The note a citation is being written from, when the program read none in it. */
  const [fromNote, setFromNote] = useState<number | null>(null);
  const [mode, setMode] = useState<'edit' | 'merge' | null>(null);
  const [found, setFound] = useState<Range | null>(null);
  const [trail, setTrail] = useState(() => trailOf(work.id));
  /** A stretch of the text asked for in the address, as `t=page.offset.page.offset`: a word found in a map. */
  const pointed = useMemo(() => rangeIn(params.get('t')), [params.get('t')]);
  const held = usePassage(marked && onText(marked) && !marked.embedded ? marked : null, version);
  const goingTo = useRef<Target | 'stay' | null>(null);
  const opened = useRef<number | undefined>(undefined);
  const turn = useTurn();
  /** What was selected when the page last went somewhere. */
  const chosen = useRef('');
  const jump = (p: number, offset: number | null) => setTarget({ place: [p, offset] });
  /** A jump the user asked for, and may want to come back from. */
  const leap = (p: number, offset: number | null) => { takeStep(); jump(p, offset); };
  /** The step in which the user goes from one answer of the search, or from one thumbnail, to another: all of them are one jump, until the page is moved by hand. */
  const seeking = useRef(0);
  const byHand = () => { seeking.current = 0; };
  const seek = (p: number, offset: number | null) => {
    if (stepNow() !== seeking.current) takeStep();
    seeking.current = stepNow();
    jump(p, offset);
  };

  /** Going through a list stays in the same step of the browser, but the first of them leaves the place where the reading was. */
  const leaves = (to: Target | 'stay' | null) => to !== 'stay' && !selected && !marked && !absent && !lone && !params.get('rever');
  const select = (c: Citation | null, to: Target | 'stay' | null = null, inPlace = false) => {
    goingTo.current = to;
    (inPlace && !leaves(to) ? goInPlace : go)('leitor', work.id, c ? { c: c.id } : { d: file?.is_main ? null : file?.id });
  };
  const selectMark = (h: Highlight, to: 'stay' | null = null, inPlace = false) => {
    goingTo.current = to;
    (inPlace && !leaves(to) ? goInPlace : go)('leitor', work.id, { h: h.id });
  };
  const showMark = (m: Highlight) => loadPage(m.document_id, m.page_num, version).then(async (p) => {
    const its = (x: typeof p) => x.highlights.find((y) => y.id === m.id);
    // One that was just brought back is not yet in the page we have.
    const h = its(p) ?? its(await api.page(m.document_id, m.page_num));
    setTarget({ place: [m.page_num, h?.start ?? null], y: h?.boxes?.[0]?.[1] });
  }, () => {});
  const leapToMark = (m: Highlight) => { takeStep(); showMark(m); };
  useEffect(() => {
    let mine = true;
    const left = comeBack(work.id);
    // Who comes back goes to where they were, and not to what is selected there.
    const back = left && left.document === file?.id ? left.target : null;
    const to = back ?? goingTo.current;
    goingTo.current = null;
    if (back) setTarget(back);
    const now = [selected?.id, marked?.id, absent?.id, lone?.id].join();
    const other = now !== chosen.current;
    chosen.current = now;
    setMode(null);
    setFromNote(null);
    if (!to) setHolding(null);
    if (marked) {
      setNote(null);
      setTab((t) => (t === 'notes' ? t : 'highlights')); // who is writing the note goes back to it
      if (!to) showMark(marked);
    } else if (selected) {
      const passage = passageOf(selected);
      if (to && to !== 'stay') setTarget(to);
      else if (!to && passage) jump(...passage[0]);
      if (!selected.note_id) setNote(null);
      else api.note(selected.note_id).then((n) => {
        if (!mine) return;
        setNote(n);
        if (!to && !passage) jump(n.start_page, n.start_pos);
      }, () => mine && setNote(null));
      if (!to && !passage && !selected.note_id) jump(selected.page_num, null);
    } else if (absent) {
      api.note(absent.note_id).then((n) => {
        if (!mine) return;
        setNote(n);
        if (to) return;
        if (n.marker_page) jump(n.marker_page, n.marker_start);
        else jump(...beginningOf(n));
      }, () => mine && setNote(null));
    } else if (lone) {
      setTab('bare');
      api.note(lone.id).then((n) => { if (mine) setNote(n); }, () => mine && setNote(null));
      if (!to) jump(lone.marker_page, lone.marker_start);
    } else {
      if (!to || (back && other)) setNote(null);
      const left = file && opened.current !== file.id ? whereLeft(file) : null;
      if (back) { /* already on the way */ } else if (pointed) jump(...pointed[0]);
      else if (Number(params.get('p'))) jump(Number(params.get('p')), null);
      else if (left) setTarget(left);
      else if (opened.current !== file?.id) setTarget(null);
    }
    opened.current = file?.id;
    return () => { mine = false; };
  }, [selected?.id, selected?.note_id, marked?.id, absent?.id, lone?.id, params.get('p'), params.get('t'), file?.id, turn]);

  /** A click outside what is selected goes back to the lists. A form being filled in the panel stays, as a slip would lose it, and of a selected passage only that is let go, as with Esc. */
  const letGo = () => {
    if (selection || mode || document.querySelector('[data-writing]')) return;
    if (selected || marked || absent || lone) select(null, 'stay');
    setNote(null);
  };
  /** Shows a note, with what cites it. `hold` puts the handles in it, to correct where it begins and ends. `again` chooses it even if it seems to be chosen. */
  const openNote = (n: Note, to: Target | 'stay', hold: boolean, again = false) => {
    const cited = selected?.note_id === n.id ? selected : work.citations.find((c) => c.note_id === n.id);
    setHolding(hold ? { note: n.id, citation: cited?.id ?? 0 } : null);
    if (cited && (again || cited.id !== selected?.id)) { setNote(n); return select(cited, to); }
    const step = stepNow();
    if (!cited) {
      const known = checking?.notes.find((x) => x.id === n.id);
      if (known) { if (again || known !== lone) selectBare(known, to); }
      else if (again || selected || marked || lone) select(null, to);
      setNote(n);
    }
    if (to === 'stay') return;
    if (stepNow() === step) takeStep(); // the address did not change
    setTarget(to);
  };
  /** The note that the last click was on, if it chose it or found it already chosen: only then the second of a double click goes to where it is called. */
  const clicked = useRef<{ note: Note; /** It went on to a highlight, which a fast second click comes before the screen knows. */ left: boolean } | null>(null);
  const onTwice = (elsewhere?: (to: Target) => void) => {
    if (!clicked.current) return false;
    const { note: n, left } = clicked.current;
    clicked.current = null;
    const to: Target = { place: [n.marker_page, n.marker_start] };
    if (n.marker_page) {
      openNote(n, elsewhere ? 'stay' : to, false, left);
      elsewhere?.(to);
    } else say(tr`A chamada desta nota não foi encontrada no texto.`);
    return true;
  };
  /** A click in the pages. `elsewhere` goes to a place in the second view, when the click was there: the first one stays where it is. */
  const onPageClick = (content: PageContent, offset: number | null, point?: Point, elsewhere?: (to: Target) => void) => {
    const at = offset == null ? null : whatIsAt(content, offset, onFile);
    // The number that calls a note goes to the note. Anywhere else the highlights come first, and clicking again brings what is under them.
    const calls = offset != null && !!calledAt(content, offset);
    const over = showHighlights && !calls ? highlightsAt(content, offset, point).map((x) => highlights.find((h) => h.id === x.id)).filter((h) => !!h) : [];
    const here = [...over.map((h) => ({ h, c: null })), ...(at?.citations ?? []).map((c) => ({ h: null, c })), ...(at?.note ? [{ h: null, c: null }] : [])];
    clicked.current = null;
    if (!here.length) return letGo();
    const now = here.findIndex(({ h, c }) => (h ? h === marked : c ? c === selected && !heldNote : heldNote?.id === at!.note!.id));
    const next = here[(now + 1) % here.length];
    if (at?.note && !calls && (!next.h || heldNote?.id === at.note.id)) clicked.current = { note: at.note, left: !!next.h };
    // With the panel closed a highlight stays in the page, with what can be done to it under it; the rest is only told in the panel.
    if (next.h) return next.h !== marked && selectMark(next.h, 'stay');
    setPanel(true);
    if (next.c) {
      setHolding(null);
      return next.c !== selected && select(next.c, 'stay');
    }
    if (!at?.note) return;
    const to: Target | null = calls && at.to ? { place: at.to } : null;
    openNote(at.note, to && !elsewhere ? to : 'stay', true);
    if (to) elsewhere?.(to);
  };

  // ------------------------------------------------------------- corrections

  const { busy, error, run } = useAction();
  const latestMarks = useRef(all);
  latestMarks.current = all;
  /** A change in the highlights. It never waits for another one, or a comment could be lost. */
  const mark = (change: () => Promise<HighlightChange>, then?: (r: HighlightChange) => void) => run(async () => {
    const r = await change();
    const order = (h: Highlight) => (h.document_id === main?.id ? -1 : h.document_id);
    const coded = [...latestMarks.current.items.filter((h) => r.keys.includes(h.zotero_key)), ...r.changed].some((h) => h.tags.length);
    const items = [...latestMarks.current.items.filter((h) => !r.keys.includes(h.zotero_key)), ...r.changed]
      .sort((a, b) => order(a) - order(b) || a.page_num - b.page_num || (a.sort_index < b.sort_index ? -1 : a.sort_index > b.sort_index ? 1 : a.id - b.id));
    latestMarks.current = { items, undoable: r.undoable, redoable: r.redoable };
    onMarks(latestMarks.current);
    watchOutbox();
    announce({ what: 'marks', work: work.id });
    if (coded) watchCodes(); // before or after: undoing a code may leave none
    then?.(r);
  });
  // The pages on the screen follow the list, whoever changed it.
  const drawn = useRef(highlights);
  useEffect(() => {
    const old = new Map(drawn.current.map((h) => [h.id, h]));
    const stale = new Set<string>();
    const touch = (h: Highlight) => { for (const n of [h.page_num, h.page_num + 1]) stale.add(`${h.document_id}/${n}`); };
    for (const h of highlights) {
      const was = old.get(h.id);
      if (!was || looks(was) !== looks(h)) { touch(h); if (was) touch(was); }
      old.delete(h.id);
    }
    old.forEach(touch);
    drawn.current = highlights;
    for (const s of stale) { const [d, n] = s.split('/').map(Number); refreshPage(d, n, version).catch(() => {}); }
  }, [highlights]);

  const highlight = (kind: string, color = localStorage.getItem(LAST_COLOR) ?? '#ffd400', code?: string, then?: (h: Highlight) => void, essential = false) => {
    if (!selection || !shown?.in_zotero || busy) return;
    localStorage.setItem(LAST_COLOR, color);
    return mark(() => api.createHighlight(shown.id, { start: selection[0], end: selection[1], kind, color, codes: code ? [code] : [], essential }), (r) => { setSelection(null); selectMark(r.changed[0], 'stay', true); then?.(r.changed[0]); });
  };
  // ------------------------------------------------------------- comments, written beside the passage

  const [writing, setWriting] = useState<Writing | null>(null);
  /** The comment is of a passage that is not a highlight yet, which nothing else may take meanwhile. */
  const fresh = !!writing && !writing.id;
  const [showComments, setShowComments] = useState(() => localStorage.getItem(COMMENTS) !== 'nao');
  const toggleComments = () => { localStorage.setItem(COMMENTS, showComments ? 'nao' : 'sim'); setShowComments(!showComments); };
  /** Between asking for the field and having it, a letter would be a shortcut, and `X` deletes. */
  const opening = useRef(false);
  const writeOn = async (h: Highlight) => {
    opening.current = true;
    const there = await loadPage(h.document_id, h.page_num, version).then((p) => p.highlights.find((x) => x.id === h.id), () => undefined);
    opening.current = false;
    if (!there || (!there.boxes && there.start == null)) { // it has no place in the page
      setPanel(true);
      return void setTimeout(() => document.getElementById('comentario')?.focus(), 30);
    }
    const area = view.current?.getBoundingClientRect();
    const line = view.current?.querySelector(`[data-mark~="${h.id}"]`)?.getBoundingClientRect();
    if (!area || !line || line.bottom < area.top || line.top > area.bottom) leapToMark(h);
    setWriting({ id: h.id, range: null, turn: 0 });
  };
  const finishWriting = (text: string, away: boolean) => {
    const w = writing!;
    const close = () => setWriting((now) => (now === w ? null : now));
    const h = highlights.find((x) => x.id === w.id);
    if (!away) view.current?.querySelector<HTMLElement>('[tabindex]')?.focus({ preventScroll: true });
    if (w.id ? !h || h.embedded || text === h.comment : !text.trim()) return close();
    // What could not be saved goes back to the field.
    const send = (sent: Promise<HighlightChange>) => () => sent.catch((e) => { setWriting({ ...w, draft: text, turn: w.turn + 1 }); throw e; });
    if (w.id) mark(send(api.updateHighlight(w.id, { comment: text })), close);
    else mark(send(api.createHighlight(file!.id, { start: w.range![0], end: w.range![1], kind: 'highlight', color: localStorage.getItem(LAST_COLOR) ?? '#ffd400', comment: text })), (r) => {
      close();
      setSelection((s) => (s === w.range ? null : s));
      if (!away) selectMark(r.changed[0], 'stay', true);
    });
  };
  const comment = () => {
    if (selection) setWriting({ id: null, range: selection, turn: 0 });
    else if (marked?.embedded && !marked.comment) say(tr`Este destaque está dentro do arquivo PDF, e só pode ser visto.`);
    else if (marked) writeOn(marked);
  };

  /** The mouse draws a rectangle on a page, to keep a map or a table that has no text. */
  const [cropping, setCropping] = useState(false);
  const toggleCropping = () => {
    if (!shown) return;
    if (cannotCrop) return say(cannotCrop);
    setSelection(null);
    setFraming(null);
    setCropping(!cropping);
  };
  const crop = (page: number, box: Box) => {
    if (Math.min(box[2] - box[0], box[3] - box[1]) < LEAST) return say(tr`O recorte é pequeno demais. Desenhe um retângulo maior.`);
    setCropping(false);
    mark(() => api.createCrop(shown!.id, { page, box, color: localStorage.getItem(LAST_COLOR) ?? '#ffd400' }), (r) => { setShowHighlights(true); selectMark(r.changed[0], 'stay', true); });
  };
  useEffect(() => setCropping(false), [file?.id]);

  /** The figure of what is selected, by its caption, and which of them the mouse is drawing: usually there is one, or none yet. After the last comes another part of it. */
  const captioned = selected ? ofCitation(selected) : marked ? ofMark(marked) : null;
  const figured = useCaptioned(captioned ?? { id: '', about: '', on: false });
  const [framing, setFraming] = useState<number | null>(null);
  const framed = framing === null ? null : figured?.figures[framing] ?? null;
  const more = framing && !framed ? figured?.figures.at(-1) : undefined;
  /** What was just drawn, until it comes back from the server. */
  const [drawing, setDrawing] = useState<{ page: number; box: Box } | null>(null);
  useEffect(() => {
    const drawn = drawing && figured ? figured.figures.findIndex((f) => f.page === drawing.page && f.box!.every((v, i) => Math.abs(v - drawing.box[i]) < 1)) : -1;
    if (framing !== null && drawn >= 0) setFraming(drawn);
    else if (framing && !framed) setFraming(0); // one of the parts was taken off
    setDrawing(null);
  }, [figured]);
  useEffect(() => { setFraming(null); setDrawing(null); }, [captioned?.id, file?.id]);
  const showFrame = (n: number) => {
    setCropping(false);
    setSelection(null);
    setFraming(n);
    const f = figured?.figures[n];
    const [num, offset] = f ? [f.page!, null] : (selected ? passageOf(selected) : held)?.[0] ?? [page, null];
    const area = view.current!.getBoundingClientRect();
    const sheet = view.current!.querySelector(`[data-page="${num}"]`)?.getBoundingClientRect();
    const top = sheet && sheet.top + (f ? (f.box![1] * sheet.width) / shown!.pages[num - 1].width : 0);
    const seen = !!sheet && (f ? top! >= area.top && top! < area.bottom - 80 : sheet.bottom > area.top && sheet.top < area.bottom);
    if (seen) return;
    takeStep();
    setTarget(f ? { place: [num, null], y: Math.max(0.01, f.box![1]) } : { place: [num, offset] });
  };
  const about = framed ?? more;
  const saveFigure = (change: { area?: { page: number; box: Box }; automatic?: boolean }) => run(async () => {
    setDrawing(change.area ?? null);
    try {
      await api.setFigure({ id: captioned!.id, caption: about ? [about.caption_page!, about.caption![0]] : null, part: framed?.part, more: !!more, ...change });
    } catch (e) {
      setDrawing(null);
      throw e;
    }
    figuresChanged();
  });
  const drawFigure = (page: number, box: Box) => {
    if (Math.min(box[2] - box[0], box[3] - box[1]) < LEAST) return say(tr`A área é pequena demais. Desenhe um retângulo maior.`);
    saveFigure({ area: { page, box } });
  };

  const changeMark = (body: Parameters<typeof api.updateHighlight>[1]) => {
    const h = marked!;
    if (body.color) localStorage.setItem(LAST_COLOR, body.color);
    return mark(() => api.updateHighlight(h.id, body), () => { if (body.passage) setSelection(null); });
  };
  const deleteMark = () => {
    if (busy || marked!.embedded) return;
    const next = sequence ? nextInSequence() : null;
    mark(() => api.deleteHighlight(marked!.id), () => (sequence ? onward(next) : select(null, 'stay', true)));
  };
  /** The neighbour in the list; the selected highlight may have just left it, as when it gets a code. */
  const nextMark = (by: number) => {
    const at = marked ? highlights.indexOf(marked) : -1;
    const places = marks.map((h) => highlights.indexOf(h));
    return marks[by > 0 ? places.findIndex((p) => p > at) : places.findLastIndex((p) => p < at)] ?? null;
  };
  /** What comes up when the selected one has been dealt with. Going over the old ones, it begins again at the top until none is left; coding, one said to stay as it is needs no code. */
  const nextInSequence = () => {
    if (sequence === 'review') return nextMark(1) ?? marks.find((h) => h !== marked) ?? null;
    const at = highlights.indexOf(marked!);
    return marks.find((h) => highlights.indexOf(h) > at && !h.kept) ?? null;
  };
  const stepMark = (by: number) => { const next = nextMark(by); if (next) selectMark(next, null, true); };

  // ------------------------------------------------------------- codes

  const [picked, setPicked] = useState<Set<number>>(new Set());
  /** What the palette is open for: some highlights, or the passage just marked. */
  const [coding, setCoding] = useState<number[] | 'selection' | null>(null);
  const [joining, setJoining] = useState<{ ids: number[] | null } | null>(null);
  /** The highlights whose text is not that of the PDF, which takes a second or two to know the first time: only for who has the list open. */
  const [texts, setTexts] = useState<StaleTexts | null>(null);
  const [updating, setUpdating] = useState(false);
  useEffect(() => {
    if (tab !== 'highlights') return;
    let gone = false;
    const timer = setTimeout(() => api.staleTexts(work.id).then((t) => { if (!gone) setTexts(t); }, () => {}), 300);
    return () => { gone = true; clearTimeout(timer); };
  }, [work.id, highlights, tab === 'highlights', version]);
  /** One highlight after another: those without a code, or the old ones still to go over. */
  const [sequence, setSequence] = useState<'code' | 'review' | null>(null);
  const lastCode = find(codes, codes?.recent[0] ?? '')?.path;
  const codesOn = (ids: number[]) => {
    const each = highlights.filter((h) => ids.includes(h.id)).map((h) => new Set(keysOf(h)));
    return new Set([...(each[0] ?? [])].filter((k) => each.every((s) => s.has(k))));
  };
  /** Its citations that nobody has checked. */
  const uncheckedIn = (h: Highlight) => (checking?.marks[h.id]?.citations ?? []).filter((id) => work.citations.some((c) => c.id === id && !c.review));
  const onward = (next: Highlight | null) => { if (next) selectMark(next, null, true); else { setSequence(null); select(null, 'stay', true); if (sequence === 'review') say(tr`Não há mais nada para rever com este filtro.`); } };
  /**
   * Puts a code, or takes it off when all have it. With many, puts them all. Coding in sequence, the next highlight without a code comes up; one with
   * citations to check stays until they are.
   */
  const putCode = (ids: number[], path: string | string[], again = false) => {
    if (busy) return;
    const paths = [path].flat();
    const key = paths[0].toLowerCase();
    const off = paths.length === 1 && codesOn(ids).has(key);
    const next = sequence && !again && !off && ids.length === 1 && !uncheckedIn(highlights.find((h) => h.id === ids[0])!).length ? nextInSequence() : undefined;
    mark(() => api.codeHighlights(ids, off ? { remove: [key] } : { add: paths }), () => {
      if (!again && ids.length > 1) setPicked(new Set());
      if (next !== undefined) onward(next);
    });
  };
  const saying = useRef(0);
  const say = (text: string) => { clearTimeout(saying.current); setCopied(text); saying.current = window.setTimeout(() => setCopied(''), 4000); };
  /** Codes dragged from the window of codes. They are only put on, never taken off, and what is selected here stays so. */
  const dropCode = (id: number, paths: string[]) => {
    const h = highlights.find((x) => x.id === id);
    if (!h) return;
    if (busy) return say(tr`O Leitor ainda está gravando a mudança anterior.`);
    if (h.embedded) return say(tr`Este destaque está dentro do arquivo PDF, e só pode ser visto.`);
    const missing = paths.filter((p) => !keysOf(h).includes(p.toLowerCase()));
    const name = (missing[0] ?? paths[0]).split('/').join(' › ');
    if (!missing.length) return say(paths.length > 1 ? tr`O destaque já tem estes códigos.` : tr`O destaque já tem o código “${name}”.`);
    if (h === marked) return putCode([id], missing); // which also goes on, when coding in sequence
    mark(() => api.codeHighlights([id], { add: missing }), () => say(missing.length > 1 ? tr`${missing.length} códigos foram aplicados ao destaque.` : tr`“${name}” foi aplicado ao destaque.`));
  };
  const codeSelection = (path: string, again = false) => highlight('highlight', undefined, path, (h) => { if (again) setCoding([h.id]); });
  const openCodes = () => {
    if (fresh) return say(tr`Termine o comentário antes de codificar.`);
    if (aim && !locked) setCoding(aim);
  };
  const repeatCode = (path = lastCode) => {
    if (!path) return;
    if (fresh) return say(tr`Termine o comentário antes de codificar.`);
    if (selection) codeSelection(path);
    else if (marked && !marked.embedded && !keysOf(marked).includes(path.toLowerCase())) putCode([marked.id], path);
  };
  const begin = (which: 'code' | 'review', filter: MarkFilter, among: Highlight[]) => {
    setOnly(filter);
    setSequence(which);
    const queue = among.filter((h) => passes(h, filter, inDrawings) && (which === 'review' || !h.kept));
    const next = queue.find((h) => h.document_id === file?.id && h.page_num >= page) ?? queue[0];
    if (next) selectMark(next, null, true);
  };
  const startSequence = (among = marks) => begin('code', { ...WITHOUT_CODE, colors: among === marks ? only.colors : [], review: among === marks ? only.review : '', essential: among === marks && only.essential, drawn: among === marks ? only.drawn : '' }, among);
  /** Those of the filter that are still to go over or, if none is, those of the whole work. */
  const startOver = () => {
    const some = marks.some((h) => h.review === 'todo');
    if (!some) setQ('');
    begin('review', some ? { ...only, review: 'todo' } : TO_REVIEW, some ? marks : highlights);
  };
  const filterMarks = (f: MarkFilter) => { setOnly(f); setPicked(new Set()); if (sequence === 'review' ? f.review !== 'todo' : f.coded !== NO_CODE) setSequence(null); };

  // ------------------------------------------------------------- the essential ones, and going over the old ones

  /** What a key acts on when no passage is selected: the open highlight, or those ticked in the list. */
  const chosenMarks = () => (marked ? [marked.id] : selected || absent || lone ? [] : ticked);
  const inside = tr`Este destaque está dentro do arquivo PDF, e só pode ser visto.`;
  /** Makes a change to some highlights. Going over them one by one, the next comes up, unless this one is to `stay`. */
  const settle = (ids: number[], change: () => Promise<HighlightChange>, stay = false) => {
    if (busy) return;
    const next = sequence === 'review' && !stay && ids.length === 1 && ids[0] === marked?.id ? nextInSequence() : undefined;
    mark(change, () => { if (ids.length > 1) setPicked(new Set()); if (next !== undefined) onward(next); });
  };
  /** Marks them or, when all are, takes the mark off. */
  const setEssential = (ids: number[], stay = false) => {
    const on = !highlights.filter((h) => ids.includes(h.id)).every((h) => h.tags.some(isEssential));
    settle(ids, () => api.setEssential(ids, on), stay || !on);
  };
  const keep = (ids: number[], kept = true) => settle(ids, () => api.reviewHighlights(ids, kept), !kept);
  const [deleting, setDeleting] = useState<number[] | null>(null);
  const deleteMany = () => mark(() => api.deleteHighlights(deleting!), () => { setDeleting(null); setPicked(new Set()); });
  useEffect(() => {
    if (!params.get('rever')) return;
    setTab('highlights');
    setQ('');
    setPicked(new Set());
    begin('review', TO_REVIEW, highlights);
  }, [params.get('rever')]);
  const [paler, setPaler] = useState(() => localStorage.getItem(PALE) !== 'nao');
  const pale = useMemo(() => new Set(paler ? highlights.filter((h) => h.review === 'todo').map((h) => h.id) : []), [highlights, paler]);
  const following1 = marked && onText(marked) && !marked.embedded ? highlights[highlights.indexOf(marked) + 1] : undefined;
  const joinable = following1 && onText(following1) && !following1.embedded && following1.document_id === marked!.document_id ? following1 : undefined;
  const join = (groups: number[][]) => mark(() => api.joinHighlights(work.id, groups).then((r) => {
    if (r.left) { setCopied(tr`${r.left} não puderam ser juntados.`); setTimeout(() => setCopied(''), 4000); }
    return r;
  }), (r) => { setJoining(null); setPicked(new Set()); if (groups.length === 1 && marked) selectMark(r.changed[0], 'stay', true); });

  const closeTranslation = useCallback(() => setTranslating(null), []);
  const translate = () => {
    if (correcting && typed.current) return;
    setCorrecting(null);
    setTranslating(translating ? null : selection);
  };

  // ------------------------------------------------------------- the text of a scanned PDF

  const { data: texted, reload: lookAtTexts } = useData(() => api.textWaiting(work.id), [work.id, version]);
  const [putting, setPutting] = useState(false);
  const toPages = () => view.current?.querySelector<HTMLElement>('[tabindex]')?.focus({ preventScroll: true });
  const closeCorrecting = useCallback(() => { setCorrecting(null); toPages(); }, []);
  /** Only the file of the citations has its text done again. */
  const correctable = !!texted?.offered && !!file?.is_main && canShow;
  const correctText = () => {
    if (!selection || !correctable) return;
    if (selection[0][0] !== selection[1][0]) return say(tr`Para corrigir o texto, selecione palavras de uma página só.`);
    typed.current = false;
    setTranslating(null);
    setCorrecting(correcting ? null : selection);
  };
  const [copied, setCopied] = useState('');
  const copy = (text: () => Promise<string>) => run(async () => {
    await navigator.clipboard.writeText(await text());
    setCopied(tr`Copiado.`);
    setTimeout(() => setCopied(''), 1600);
  });
  const copyWithReference = (range: Range) => copy(async () => (await api.quote(file!.id, ...range)).with_reference);
  const chosenText = () => {
    const [from, to] = selection!;
    return Promise.all(Array.from({ length: to[0] - from[0] + 1 }, (_, i) => loadPage(file!.id, from[0] + i, version))).then((contents) => plainText(contents, selection!));
  };
  /** The highlights to copy as cards, when there are many. */
  const [carding, setCarding] = useState<number[] | null>(null);
  /** The note in Obsidian is being chosen, with these besides what it would have. */
  const [noting, setNoting] = useState<number[] | null>(null);
  const cardOf = (id: number) => (board.ready ? board.put({ marks: [id] }) : copyAsCard(id));
  const copyAsCard = (id: number, citation = false) => run(async () => {
    setCopied(await copyCard(id, citation));
    clearTimeout(saying.current);
    saying.current = window.setTimeout(() => setCopied(''), 5000);
  });
  /** What is selected as a card, in the board that is open or in the clipboard: a passage is highlighted first, as the card goes by the highlight. */
  const inZotero = (c: Citation) => !!work.documents.find((d) => d.id === c.document_id)?.zotero_key;
  const toCards = () => {
    if (selection) highlight('highlight', undefined, undefined, (h) => { cardOf(h.id); });
    else if (marked) { if (hasCard(marked)) cardOf(marked.id); }
    else if (selected) { if (!inZotero(selected)) say(tr`Só a citação de um arquivo do Zotero vira cartão.`); else if (board.ready) board.put({ citations: [selected.id] }); else copyAsCard(selected.id, true); }
    else if (ticked.length === 1) cardOf(ticked[0]);
    else if (ticked.length) { if (board.ready) board.put({ marks: ticked }); else setCarding(ticked); }
  };
  // ------------------------------------------------------------- the reading note

  const readingNote = useReadingNote(work);
  const openNotes = () => {
    setPanel(true);
    setTab('notes');
    if (selected || marked || absent || lone) select(null, 'stay', true);
    setNote(null);
  };
  useEffect(() => { if (params.get('nota')) openNotes(); }, [params.get('nota')]);
  const bringToNote = (id: number) => run(async () => {
    const said = await readingNote.bring(id);
    setTab('notes');
    select(null, 'stay', true); // always: it may be a highlight made since this was called
    say(panel ? said : tr`${said} A tecla N abre a nota.`); // who reads with the panel closed goes on reading
  });
  /** What is selected goes to the note: a passage is highlighted first, as what is there goes by the highlight. */
  const toNote = async () => {
    if (!selection && !marked) { openNotes(); return readingNote.goOn(); }
    if (!selection && marked!.area && !marked!.comment) return say(tr`Um recorte só vai para a nota de leitura quando tem um comentário.`);
    opening.current = true;
    let id = !selection && (marked!.text || marked!.comment) ? marked!.id : 0;
    if (selection) await highlight('highlight', undefined, undefined, (h) => { id = h.id; });
    if (id) await bringToNote(id);
    setTimeout(() => { opening.current = false; }, 50); // the field gets the cursor once it is drawn
  };
  /** An address in a note, or in a card of the board. A highlight or a citation of this work is shown without leaving the note; the one of a card is chosen too. */
  const follow = (address: string, choose = false) => {
    const asked = markIn(address);
    if (!asked) return openAddress(address);
    if (asked.citation) return void run(async () => {
      const at = await api.followCitation(asked.citation!, asked.file);
      const c = at.work_id === work.id ? work.citations.find((x) => x.id === at.citation) : undefined;
      if (c) { if ((choose ? c === selected : c.document_id === file?.id) && c.start_page) leap(c.start_page, c.start_pos); else select(c); return; }
      if (at.citation) return go('leitor', at.work_id, { c: at.citation });
      go('leitor', at.work_id, { d: at.document_id, p: asked.page || null });
      if (at.work_id === work.id) say(tr`Esta citação não existe mais. Ela estava nesta página.`);
    });
    const show = (h: Highlight) => ((choose ? h === marked : h.document_id === file?.id) ? leapToMark(h) : selectMark(h));
    const here = highlights.find((h) => h.zotero_key === asked.highlight);
    if (here) return show(here);
    run(async () => {
      const at = await api.followLink(asked.highlight, asked.file);
      const joined = highlights.find((h) => h.id === at.highlight);
      if (joined) show(joined);
      else if (at.work_id !== work.id) go('leitor', at.work_id, { h: at.highlight, d: at.highlight ? null : at.document_id });
      else say(tr`Este destaque não existe mais.`);
    });
  };
  useEffect(() => {
    board.follow.current = (address) => { if (!fresh) follow(address, true); };
    board.written.current = lookAgain;
    return () => { board.follow.current = board.written.current = null; };
  });
  /** Begins to drag highlights to the board. */
  const lift = (e: DragEvent, ids: number[]) => liftMarks(e, highlights.filter((h) => ids.includes(h.id)));
  const liftMarked = board.ready && marked && hasCard(marked) ? (e: DragEvent) => lift(e, [marked.id]) : undefined;
  const liftSelected = board.ready && selected && inZotero(selected) ? (e: DragEvent) => liftCitation(e, selected) : undefined;
  const correct = (change: () => Promise<Correction>, then?: (r: Correction) => void) => !busy && run(async () => {
    const r = await change();
    const touched = new Set([...r.removed, ...r.changed.map((c) => c.id)]);
    const all = [...work.citations.filter((c) => !touched.has(c.id)), ...r.changed].sort((a, b) => a.page_num - b.page_num || a.end_pos - b.end_pos || a.id - b.id);
    onWork({ ...work, citations: all, undoable: r.undoable, ai: r.ai });
    latestMarks.current = { ...latestMarks.current, redoable: r.redoable };
    onMarks(latestMarks.current);
    announce({ what: 'citations' });
    setMode(null);
    setSelection(null);
    setCreating(false);
    setFromNote(null);
    then?.(r);
    if (all.length !== work.citations.length) refresh();
  });
  /** The notes of the pages were changed, and the one that is open with them, though it may keep its id. The page stays where it is, and so do the handles. */
  const noteChanged = (id: number | null, now?: Citation) => {
    onReread();
    if (selected && now?.id === selected.id && id !== selected.note_id) goingTo.current = 'stay'; // or it would go to the passage
    if (heldNote) setHolding(id ? { note: id, citation: now?.id ?? 0 } : null);
    if (id) api.note(id).then(setNote, () => setNote(null));
  };
  const correctNote = (wish: NoteWish) => correct(() => (selected ? api.correctNote(selected.id, wish) : api.correctLoneNote(note!.id, wish)), (r) => {
    // One without a citation may have taken in another that has it.
    const now = r.changed.find((c) => (selected ? c.id === selected.id : c.note_id === r.note_id));
    if (!selected && now) select(now, 'stay', true);
    else if (lone && lone.id !== r.note_id) select(null, 'stay', true);
    noteChanged(r.note_id!, now);
  });
  const noteTools: NoteTools = {
    held: !!heldNote, onWish: correctNote,
    onHold: (on) => { setHolding(on ? { note: note!.id, citation: selected?.id ?? 0 } : null); if (on) leap(...beginningOf(note!)); },
  };
  /** The neighbour in the list; the selected citation may have just left it. */
  const neighbour = (by: number) => {
    const at = selected ? work.citations.indexOf(selected) : -1;
    const places = citations.map((c) => work.citations.indexOf(c));
    const i = by > 0 ? places.findIndex((p) => p > at) : places.findLastIndex((p) => p < at);
    return citations[i] ?? null;
  };
  const step = (by: number) => { const next = neighbour(by); if (next) select(next, null, true); };
  const inHighlights = show === 'marked' || show === 'coded';
  /** What comes after dealing with the selected citation. In the highlights the ones already checked are in the list too, and are skipped. */
  const nextToCheck = () => {
    if (!inHighlights) return neighbour(1);
    const at = selected ? work.citations.indexOf(selected) : -1;
    const left = citations.filter((c) => !c.review && c !== selected);
    return left.find((c) => work.citations.indexOf(c) > at) ?? left[0] ?? null;
  };
  /** In the queue of what is to be checked, dealing with a citation brings the next one. */
  const following = (change: (id: number) => Promise<Correction>) => {
    const next = nextToCheck();
    const leaves = change === api.rejectCitation;
    correct(() => change(selected!.id), () => { if (inHighlights || !STAYS.includes(show) || leaves) select(next, null, true); });
  };
  const confirm = () => following(api.confirmCitation);
  const reject = () => following(api.rejectCitation);
  const suggestion = selected ? suggestions.get(selected.id) : undefined;
  const mistake = (c: Citation, s: AiSuggestion) => JSON.stringify([c.cited_author_name, c.cited_title, s.cited]);
  const alike = useMemo(() => (selected && suggestion
    ? work.citations.filter((c) => c.id !== selected.id && !c.review && suggestions.get(c.id)?.kind === suggestion.kind && mistake(c, suggestions.get(c.id)!) === mistake(selected, suggestion)).length : 0), [work, selected, suggestion]);
  const accept = (everywhere = false) => {
    const next = nextToCheck();
    const leaves = suggestion!.kind === 'reject';
    correct(() => api.acceptSuggestion(suggestion!.id, everywhere), () => { if (inHighlights || !STAYS.includes(show) || leaves) select(next, null, true); });
  };

  // The notes in the highlights where the program read no citation.
  const selectBare = (n?: BareNote | null, to: Target | 'stay' | null = null) => { goingTo.current = to; (to && to !== 'stay' ? go : goInPlace)('leitor', work.id, { n: n?.id }); };
  const bareAfter = (by: number) => { const list = checking?.notes ?? []; const rest = by > 0 ? list.slice(list.indexOf(lone!) + 1) : list.slice(0, list.indexOf(lone!)).reverse(); return rest.find((n) => !n.is_comment) ?? null; };
  const stepBare = (by: number) => { const next = bareAfter(by); if (next) selectBare(next); };
  const createFrom = (n: { id: number }, { everywhere: _, ...cited }: Cited & { everywhere?: boolean }, then?: (r: Correction) => void) =>
    api.createFromNote(n.id, cited).then((r) => { correct(() => Promise.resolve(r), then); });
  const sayComment = (n: BareNote, is: boolean) => !busy && run(async () => {
    const next = n === lone && is ? bareAfter(1) : undefined;
    settleChecking(await api.sayComment(work.id, n.id, is));
    if (next !== undefined) selectBare(next, next ? null : 'stay');
  });

  // The citations of the selected highlight, dealt with there. In the sequence, the last one brings the next highlight.
  const checkHere = (c: Citation, change: Promise<Correction>) => change.then((r) => {
    const next = sequence && keysOf(marked!).length && uncheckedIn(marked!).every((id) => id === c.id) ? nextInSequence() : undefined;
    correct(() => Promise.resolve(r), () => { if (next !== undefined) onward(next); });
  });

  const [closing, setClosing] = useState(false);
  const forgetLost = (figures: number[], comments: string[]) => run(async () => settleChecking(await api.forgetLost(work.id, figures, comments)));
  const setClosed = (closed: boolean) => run(async () => { settleChecking(await api.setClosed(work.id, closed)); if (closed) setClosing(false); });

  // What only the model saw. The suggestions of a note are made again when it changes, so the next one is known by what it says.
  const selectMissing = (s?: AiSuggestion | null) => goInPlace('leitor', work.id, { s: s?.id });
  const stepMissing = (by: number) => { const next = missing[missing.indexOf(absent!) + by]; if (next) selectMissing(next); };
  const afterMissing = (now: AiSuggestion[]) => {
    const wanted = missing[missing.indexOf(absent!) + 1];
    selectMissing(wanted && now.find((s) => s.kind === 'add' && s.note_id === wanted.note_id && s.cited.cited_author_name === wanted.cited.cited_author_name && s.cited.cited_title === wanted.cited.cited_title));
  };
  const createMissing = () => correct(() => api.acceptSuggestion(absent!.id), (r) => afterMissing(r.ai.suggestions));
  const dismissMissing = () => !busy && run(async () => { const ai = await api.dismissSuggestion(absent!.id); onWork({ ...work, ai }); afterMissing(ai.suggestions); });

  const markIsLast = !!all.undoable && (!work.undoable || all.undoable.at >= work.undoable.at);
  const correctionLabel = (e: Pick<Undoable, 'action' | 'works'>) => (e.works > 1 ? tr`a correção em ${e.works} obras` : UNDO[e.action]);
  const undoLabel = markIsLast ? UNDO_MARK[all.undoable!.action] : work.undoable && correctionLabel(work.undoable);
  /** What was undone, or redone, is shown. */
  const showMarks = (r: HighlightChange) => { if (r.changed.length > 10) return; if (r.changed[0]) selectMark(r.changed[0], null, true); else if (marked) select(null, 'stay', true); };
  const showCorrected = (ofNote: boolean) => (r: Correction) => {
    const back = r.changed.find((c) => c.id === selected?.id) ?? r.changed[0];
    if (!ofNote || (back ? back.id !== selected?.id || !heldNote : !note)) select(back ?? null, null, true);
    if (ofNote) noteChanged(back ? back.note_id : r.note_id ?? note?.id ?? null, back);
  };
  const undo = () => markIsLast ? !busy && mark(() => api.undoHighlight(all.undoable!.id), showMarks) : work.undoable && correct(() => api.undoCorrection(work.undoable!.id), showCorrected(work.undoable.action === 'note'));
  const again = all.redoable;
  const redoLabel = again && (again.of === 'highlights' ? UNDO_MARK[again.action] : correctionLabel(again));
  const redo = () => !again ? undefined : again.of === 'highlights' ? !busy && mark(() => api.redoHighlight(again.id), showMarks) : correct(() => api.redoCorrection(again.id), showCorrected(again.action === 'note'));
  const splitAt = selection && selected && passageOf(selected) && before(passageOf(selected)![0], selection[0]) && before(selection[0], passageOf(selected)![1]) ? selection[0] : null;
  const split = (at: Range[0] | null) => correct(() => api.splitCitation(selected!.id, at), () => setMode('edit'));

  const startReview = (which: 'doubtful' | 'marked' | 'coded') => {
    setShow(which); setQ(''); setStance(''); setTab('citations'); setClosing(false); setPanel(true);
    const queue = work.citations.filter((c) => !c.review && kinds[which](c));
    select(queue.find((c) => c.page_num >= page) ?? queue[0], null, true);
  };

  const onKey = useRef<(e: KeyboardEvent) => void>(() => {});
  onKey.current = (e) => {
    const key = e.key.toLowerCase();
    const at = e.target as HTMLElement;
    if (at.closest('[data-board], .excalidraw')) return; // the board has its own
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && key === 's' && board.shown && !at.closest('dialog')) {
      e.preventDefault();
      return board.save();
    }
    if ((e.ctrlKey || e.metaKey) && key === 'f' && shown && !at.closest('dialog')) {
      e.preventDefault();
      setAside(true);
      return void setTimeout(() => document.querySelector<HTMLInputElement>('#busca-no-texto')?.select(), 30);
    }
    // The browser would make the whole program larger, and not the page.
    const zooming = e.key === '+' || e.key === '=' ? 1 : e.key === '-' ? -1 : e.key === '0' ? 0 : null;
    if ((e.ctrlKey || e.metaKey) && !e.altKey && zooming !== null && shown && !at.closest('dialog, textarea, input:not([type=checkbox]), [contenteditable=true]')) {
      e.preventDefault();
      return zooming ? zoom.step(zooming) : zoom.to(1);
    }
    // The shortcuts of the QDA Codes plugin, also while writing a comment.
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && !at.closest('dialog') && (key === 'e' || key === 'd' || /^Digit[1-9]$/.test(e.code))) {
      e.preventDefault();
      if (key === 'e') openCodes();
      else repeatCode(key === 'd' ? undefined : find(codes, codes?.pinned[Number(e.code.slice(5)) - 1] ?? '')?.path ?? '');
      return;
    }
    // The browser does the same, but skips the steps in which nothing was clicked or typed.
    if (e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && (key === 'arrowleft' || key === 'arrowright') && !at.closest('dialog, input:not([type=checkbox]), textarea, select, [contenteditable=true]')) {
      e.preventDefault();
      return key === 'arrowleft' ? history.back() : history.forward();
    }
    if (opening.current && !e.ctrlKey && !e.metaKey && !e.altKey) return e.preventDefault();
    if (e.altKey || at.closest('dialog') || at.closest('[contenteditable=true]') || (key !== 'escape' && at.closest('input, textarea, select'))) return;
    if (e.ctrlKey || e.metaKey) {
      if (e.shiftKey ? key === 'z' : key === 'y') redo();
      else if (e.shiftKey) return;
      else if (key === 'c' && selection && getSelection()?.isCollapsed !== false) copy(chosenText);
      else if (key === 'z') undo();
      else return;
    } else if (key === 'e' && !creating && (selection || marked || (picked.size && tab === 'highlights' && !selected))) openCodes();
    else if (key === 'r' && (selection || marked)) repeatCode();
    else if (key === 'q' && !creating && (aim || selected)) toCards();
    else if (key === 'n' && !creating && !fresh && (!selection || shown?.in_zotero)) toNote();
    else if (key === 'c' && !creating && (selection ? shown?.in_zotero : marked)) comment();
    else if (key === 's' && !creating && !fresh && (selection ? shown?.in_zotero : chosenMarks().length)) {
      if (selection) highlight('highlight', undefined, undefined, undefined, true);
      else if (marked?.embedded) say(inside);
      else setEssential(chosenMarks(), e.shiftKey);
    } else if (key === 'm' && !selection && !creating && !fresh && chosenMarks().length) {
      const ids = chosenMarks().filter((id) => byId.get(id)?.review === 'todo');
      if (ids.length) keep(ids);
      else if (marked && sequence === 'review') onward(nextInSequence()); // a comment had already settled it
      else if (marked) say(marked.embedded ? inside : marked.review ? tr`Este destaque não está entre os que faltam rever.` : tr`Para rever os destaques antigos, diga antes na Biblioteca quando começaram as leituras novas.`);
    } else if (key === 'g' && marked && !selection && !creating && !fresh && joinable) setJoining({ ids: [marked.id, joinable.id] });
    else if (key === 'j') (lone ? stepBare : absent ? stepMissing : marked ? stepMark : step)(1);
    else if (key === 'k') (lone ? stepBare : absent ? stepMissing : marked ? stepMark : step)(-1);
    else if (key === 'i' && !creating && !fresh && shown) toggleCropping();
    else if (key === 'p' && paged) {
      const closes = aside && side === 'pages';
      toggleSide('pages');
      setTimeout(() => (closes ? view.current?.querySelector<HTMLElement>('[tabindex]') : document.getElementById('miniaturas'))?.focus({ preventScroll: true }), 30);
    }
    else if (key === 'escape') { if (cropping) setCropping(false); else if (framing !== null) setFraming(null); else if (creating) setCreating(false); else if (fromNote) setFromNote(null); else if (selection) setSelection(null); else if (mode) setMode(null); else if (selected || marked || note || absent || lone) { select(null, 'stay'); setNote(null); } }
    else if (lone && key === 'e') setFromNote(lone.id);
    else if (lone && key === 'x') { if (!lone.is_comment) sayComment(lone, true); }
    else if (absent && key === 'a') createMissing();
    else if (absent && key === 'x') dismissMissing();
    else if (selection && !creating && key === 't') translate();
    else if (key === 'o' && selection && !creating && !fresh && correctable) correctText();
    else if (selection && !creating && (key === 'h' || key === 'u')) highlight(key === 'h' ? 'highlight' : 'underline');
    else if (selection && !creating && /^[1-8]$/.test(key)) highlight('highlight', Object.keys(HIGHLIGHT_COLORS)[Number(key) - 1]);
    else if (marked && !marked.embedded && /^[1-8]$/.test(key)) changeMark({ color: Object.keys(HIGHLIGHT_COLORS)[Number(key) - 1] });
    else if (marked && !marked.embedded && onText(marked) && (key === 'h' || key === 'u')) changeMark({ kind: key === 'h' ? 'highlight' : 'underline' });
    else if (marked && key === 'x') deleteMark();
    else if (key === 'x' && !selection && !creating && chosenMarks().length) setDeleting(chosenMarks());
    else if (!selected || mode) return;
    else if (key === 'a') { if (suggestion && !selected.review) accept(); }
    else if (key === 'c') { if (selected.review !== 'confirmed') confirm(); }
    else if (key === 'e') setMode('edit');
    else if (key === 'x') reject();
    else return;
    e.preventDefault();
  };
  useEffect(() => {
    const listen = (e: KeyboardEvent) => onKey.current(e);
    addEventListener('keydown', listen);
    return () => removeEventListener('keydown', listen);
  }, []);

  // ------------------------------------------------------------- the screen

  const { aside, panel, focus, setAside, setPanel, toggle, toggleFocus } = usePanelsOpen([...params.keys()].some((k) => k !== 'd' && k !== 'p' && k !== 't'));
  /** What the left panel shows. An EPUB has no pages to show in small. */
  const paged = canShow && file.format === 'pdf';
  const [lastSide, setSide] = useState<'contents' | 'pages'>(() => (localStorage.getItem(SIDE) === 'paginas' ? 'pages' : 'contents'));
  const side = paged ? lastSide : 'contents';
  const toggleSide = (to: typeof side) => {
    if (aside && side === to) return toggle('aside');
    localStorage.setItem(SIDE, to === 'pages' ? 'paginas' : 'sumario');
    setSide(to);
    if (!aside) toggle('aside');
  };
  const { widths, setWidth, columns, halves } = usePanels();
  const [look, setLook] = useLook();
  // The second view: what it shows, and on which side it was last.
  const [second, setSecond] = useState<Opened | null>(null);
  const [direction, setDirection] = useState<Direction>(() => (localStorage.getItem(DIRECTION) === 'below' ? 'below' : 'beside'));
  /** The board has the same place. A second view goes over it, and gives it back when it is closed. */
  const division = second || board.shown ? direction : null;
  const divide = (to: Direction | null) => {
    if (!to) return second ? setSecond(null) : board.toggle();
    localStorage.setItem(DIRECTION, to);
    setDirection(to);
    if (division) return;
    const left = whereLeft(shown!); // kept a moment after the scrolling stops, so it may still be of another page
    setSecond({ document: shown!.id, work: null, target: left?.place[0] === page ? left : { place: [page, null] }, note: null });
  };
  const noteBeside = (n: Note) => setSecond({ document: n.document_id, work: null, target: { place: beginningOf(n) }, note: n });
  /** The work a citation is of, at the page it says. Without one, or when it is not in the file, where the reading was left. */
  const workBeside = (c: Citation) => run(async () => {
    const id = c.cited_work_id!;
    const [{ title, documents }, at] = await Promise.all([api.work(id), api.citedPlace(c.id)]);
    const d = documents.find((x) => x.is_main && showable(x)) ?? documents.find(showable);
    if (!d) throw new Error(tr`O arquivo da obra citada não está no caminho indicado.`);
    const there = at.page_num > 0 && at.document_id === d.id;
    const remarks = at.page_num && !there ? [tr`Este não é o arquivo em que o programa leu as páginas, e não sei onde fica a que esta citação indica.`] : at.remarks;
    setSecond({ document: d.id, work: { id, title }, target: there ? { place: [at.page_num, null] } : whereLeft(d), note: null, remarks });
  });
  // What is being written, and what went wrong, are only shown in the panel.
  useEffect(() => { if (error || mode || fromNote || creating) setPanel(true); }, [error, mode, fromNote, creating]);
  const [showHighlights, setShowHighlights] = useState(true);
  /** The colours of the highlights of each page, for the thumbnails. */
  const colored = useMemo(() => {
    const pages = new Map<number, string[]>();
    for (const h of showHighlights ? highlights : []) if (h.document_id === file?.id && !pages.get(h.page_num)?.includes(h.color)) pages.set(h.page_num, [...(pages.get(h.page_num) ?? []), h.color]);
    return pages;
  }, [highlights, file?.id, showHighlights]);
  const [rereading, setRereading] = useState(false);
  const doubtful = work.citations.filter(isDoubtful).length;
  const nowhere = work.citations.filter((c) => !c.start_page).length;
  const counts: Record<Show, number> = { all: work.citations.length, marked: work.citations.filter(kinds.marked).length, coded: work.citations.filter(kinds.coded).length, doubtful, suggested: work.citations.filter(kinds.suggested).length, nowhere, reviewed: work.citations.filter((c) => c.review).length, sample: work.citations.filter(kinds.sample).length };
  const toCheck = work.citations.filter((c) => !c.review && inMarks.marked.has(c.id)).length;
  const shown = canShow && doc?.id === file.id ? doc : null;
  /** What has handles at its ends, and what to do when they are dragged. */
  const passage = heldNote ? (heldNote.document_id === shown?.id ? noteRange(heldNote) : null) : selected && selected.document_id === shown?.id ? passageOf(selected) : held;
  const resize = (r: Range) => heldNote ? correctNote({ passage: { document_id: shown!.id, start: r[0], end: r[1] } }) : marked ? changeMark({ passage: { start: r[0], end: r[1] } }) : correct(() => api.resizeCitation(selected!.id, shown!.id, ...r));
  const cropped = marked?.area && !marked.embedded ? marked.id : null;
  const alsoThere: Chosen = {
    citations: onFile, isDoubtful, selected: selected?.document_id === shown?.id ? selected : null, note: note?.document_id === shown?.id ? note : null, passage, noteHeld: !!heldNote, marked: marked?.id ?? null, pale,
    crop: cropped, onReshape: (box) => changeMark({ box }), onResize: resize,
    free: () => !creating && !mode && !fromNote && !document.querySelector('[data-writing]'), onClick: onPageClick, onTwice, onAway: letGo,
  };
  const cannotCrop = !shown ? '' : shown.format !== 'pdf' ? tr`Só dá para recortar páginas de PDF.` : !shown.in_zotero ? tr`Os destaques ficam no Zotero, e este arquivo não veio de lá.` : '';
  const outline = framing === null ? null : drawing ?? (framed && { page: framed.page!, box: framed.box! });
  const figureButton = captioned?.on && shown?.format === 'pdf' && shown.id === (selected ?? marked)!.document_id && (
    <IconButton picture="figure" name={figured?.figures.length ? tr`Ajustar a figura` : tr`Juntar uma figura`} pressed={framing !== null} disabled={busy} onClick={() => (framing === null ? showFrame(0) : setFraming(null))}
      hint={figured?.figures.length ? tr`Mudar as bordas da figura deste trecho, desenhá-la de novo ou tirá-la` : tr`Desenhar na página a figura ou a tabela deste trecho. Ela fica só no Cotejo, e no Zotero nada muda`} />
  );
  const byId = useMemo(() => new Map(highlights.map((h) => [h.id, h])), [highlights]);
  const commented = highlights.some((h) => h.document_id === file?.id && h.comment.trim());
  const beside: CommentsShown = {
    marks: byId, show: !showComments || !showHighlights ? 'none' : focus ? 'marks' : 'text', writing, onDone: finishWriting,
    onOpen: (h) => { if (h !== marked) selectMark(h, 'stay'); writeOn(h); },
  };
  const zoom = useZoom(shown?.format === 'pdf');
  const here = useRef<(() => Target | null) | null>(null);
  useWhere(() => {
    const target = here.current?.();
    const at = target && shown?.pages[target.place[0] - 1];
    return at ? { work: work.id, document: shown.id, target, label: shown.format === 'epub' ? nameOf(shown, at) : pageLabel(at) } : null;
  });
  const { peek, over, hold, close: closePeek } = usePeek();
  useEffect(closePeek, [selection, writing, target, shown?.id]);

  /** What a code would go to now: the passage just marked, the selected highlight, or those ticked in the list. */
  const ticked = tab === 'highlights' ? marks.filter((h) => picked.has(h.id)).map((h) => h.id) : [];
  const aim: number[] | 'selection' | null = selection ? 'selection' : marked ? [marked.id] : ticked.length ? ticked : null;
  const locked = aim === 'selection' ? (shown?.in_zotero ? '' : tr`Os destaques ficam no Zotero, e este arquivo não veio de lá.`) : aim && marked?.embedded ? tr`Este destaque está dentro do arquivo PDF, e só pode ser visto.` : '';
  const aimKey = aim === 'selection' ? `${file?.id}:${selection}` : `${aim}`;
  const aimText = aim === 'selection' ? shown && plainText(pagesOf(shown.id, selection!, version), selection!) : aim && aim.length === 1 && (highlights.find((h) => h.id === aim[0])?.text || marked?.comment || (marked?.area && file ? `${HIGHLIGHT_KINDS.image} · ${placeLabel(marked, file)}` : ''));
  // A citation or a comment being written keeps the passage, and the code would take it away.
  useTellReader({
    work: work.id, title: work.title, sequence: !!sequence, busy, error, undo: markIsLast ? { id: all.undoable!.id, label: undoLabel || '' } : null, redo: again?.of === 'highlights' ? { id: again.id, label: redoLabel || '' } : null,
    aim: aim && !creating && !fresh ? { key: aimKey, marks: aim === 'selection' ? 0 : aim.length, text: (aimText || '').slice(0, 300), color: aim !== 'selection' && marked ? marked.color : '', codes: aim === 'selection' ? [] : [...codesOn(aim)], locked } : null,
  });
  useOrders((o) => {
    if (o.do === 'open') {
      if (!creating) setSelection(null);
      if (marked && o.to === href('leitor', work.id, { h: marked.id })) leapToMark(marked);
      else if (selected && o.to === href('leitor', work.id, { c: selected.id })) {
        if (selected.start_page) leap(selected.start_page, selected.start_pos);
        else if (note) leap(...beginningOf(note));
        else leap(selected.page_num, null);
      } else if (o.to === location.hash) { // the address does not change, so nothing else would move the page
        if (pointed) leap(...pointed[0]);
        else if (Number(params.get('p'))) leap(Number(params.get('p')), null);
      }
      return;
    }
    if (busy) return tr`O Leitor ainda está gravando a mudança anterior.`;
    if (o.do === 'undo') {
      if (!markIsLast || all.undoable!.id !== o.id) return tr`Já houve outra mudança no Leitor. Desfaça por lá.`;
      undo();
      return '';
    }
    if (o.do === 'redo') {
      if (again?.of !== 'highlights' || again.id !== o.id) return tr`Já houve outra mudança no Leitor. Refaça por lá.`;
      redo();
      return '';
    }
    if (!aim || locked || creating || fresh || aimKey !== o.aim) return tr`O que estava selecionado mudou no Leitor. Nada foi aplicado.`;
    if (aim === 'selection') codeSelection(o.path);
    else if (codesOn(aim).has(o.path.toLowerCase()) !== o.on) putCode(aim, o.path, o.stay || aim.length > 1); // those ticked stay so, for the next code
    return '';
  });
  const [systems, setSystems] = useState<Record<string, boolean>>({});
  const reread = () => run(async () => {
    if (Object.keys(systems).length) await api.setProfile(file!.id, systems);
    await api.reextract(work.id, file!.id);
    setRereading(false);
    setSystems({});
    onReread();
    watchReading();
    watchReview();
    await refresh();
  });
  const index = selected ? citations.indexOf(selected) : -1;

  return (
    <div className="h-full flex flex-col">
      <div className="flex flex-wrap items-center gap-2 px-3 py-2 border-b border-line">
        <IconButton picture="contents" name={tr`Sumário`} hint={tr`Os capítulos, a busca no texto e os filtros das citações`} pressed={aside && side === 'contents'} onClick={() => toggleSide('contents')} />
        {paged && <IconButton picture="pages" name={tr`Páginas`} hint={tr`As miniaturas das páginas, para achar uma pelo aspecto e ir até ela (tecla P)`} pressed={aside && side === 'pages'} onClick={() => toggleSide('pages')} />}
        {picker}
        {files.length > 1 && (
          <select className="input max-w-36" aria-label={tr`Arquivo`} value={file?.id} onChange={(e) => go('leitor', work.id, { d: e.target.value })}>
            {files.map((d) => <option key={d.id} value={d.id}>{d.name}{d.is_main ? tr` (o das citações)` : ''}</option>)}
          </select>
        )}
        {shown?.format === 'pdf' && <PageBox pages={shown.pages} page={page} onGo={(p) => leap(p, null)} />}
        {shown && <Steps work={work.id} />}
        {shown && (
          <span className="inline-flex">
            <button className="btn rounded-r-none" onClick={() => zoom.step(-1)} disabled={!zoom.canStep(-1)} {...named(tr`Diminuir (Ctrl+−, ou Ctrl e a roda do mouse)`)}>−</button>
            <button className="btn rounded-none border-x-0 w-14 px-0 tabular-nums" onClick={() => zoom.to(1)} data-tip={tr`Voltar a 100% (Ctrl+0)`}>{Math.round(zoom.zoom * 100)}%</button>
            <button className="btn rounded-l-none" onClick={() => zoom.step(1)} disabled={!zoom.canStep(1)} {...named(tr`Aumentar (Ctrl++, ou Ctrl e a roda do mouse)`)}>+</button>
          </span>
        )}
        {shown?.format === 'pdf' && <IconButton picture="fit" name={tr`Ajustar à largura`} hint={tr`A página ocupa toda a coluna, e acompanha quando ela muda de largura`} pressed={zoom.fit} onClick={zoom.toggleFit} />}
        {shown && <Appearance look={look} onLook={setLook} epub={shown.format === 'epub'} focus={focus} onFocus={toggleFocus} />}
        {shown && commented && <IconButton picture="comments" name={tr`Comentários`} hint={showComments ? tr`Esconder os comentários que estão ao lado da página` : tr`Mostrar seus comentários ao lado da página ou, sem espaço, uma marca na margem`} pressed={showComments} onClick={toggleComments} />}
        {shown && !cannotCrop && <IconButton picture="crop" name={tr`Recortar`} hint={tr`Guardar uma área da página como imagem: um mapa, uma tabela, uma gravura (tecla I)`} pressed={cropping} onClick={toggleCropping} />}
        {(shown || board.shown) && <DivisionButtons value={division} onChange={divide} />}
        {obsidian && <IconButton picture="board" name={tr`Quadro`} hint={tr`Um desenho do Excalidraw ao lado da página, guardado no seu cofre do Obsidian`} pressed={board.shown} onClick={() => { if (board.shown && second) setSecond(null); else board.toggle(); }} />}
        <IconButton picture="undo" name={undoLabel ? tr`Desfazer ${undoLabel} (Ctrl+Z)` : tr`Nada para desfazer`} disabled={!undoLabel || busy} onClick={undo} />
        <IconButton picture="redo" name={redoLabel ? tr`Refazer ${redoLabel} (Ctrl+Shift+Z)` : tr`Nada para refazer`} disabled={!redoLabel || busy} onClick={redo} />
        <div className="flex flex-wrap items-center gap-2 ml-auto">
        {inMarks.marked.size > 0 && <button className="btn btn-primary" disabled={!toCheck} onClick={() => startReview('marked')} title={tr`Uma de cada vez, só as citações que caem nos seus destaques`}>{tr`Conferir nos destaques ${toCheck || ''}`}</button>}
        <button className={`btn ${inMarks.marked.size ? '' : 'btn-primary'}`} disabled={!doubtful} onClick={() => startReview('doubtful')} title={tr`Uma de cada vez, só as citações em que o programa tem dúvida`}>{tr`Conferir dúvidas ${doubtful || ''}`}</button>
        {checking && highlights.length > 0 && <IconButton picture="done" name={!checking.closing.closed_at ? tr`Fechar a obra` : checking.closing.reopened ? tr`Obra reaberta` : tr`Obra fechada`} hint={checking.closing.reopened ? tr`Reabriu: ${checking.closing.reopened}` : checking.closing.closed_at ? undefined : tr`O que falta codificar e conferir para dar esta obra por terminada`} onClick={() => setClosing(true)}>{!!checking.closing.closed_at && (checking.closing.reopened ? tr`Obra reaberta` : tr`Obra fechada`)}</IconButton>}
        <IconButton picture="codesWindow" name={tr`Códigos em janela`} hint={tr`A árvore de códigos em uma janela ao lado, para codificar o que está selecionado aqui sem cobrir a página`} onClick={() => openWindow('codigos')} />
        <IconButton picture="panel" name={tr`Painel`} hint={panel ? tr`Esconder as citações e os destaques, para só ler` : tr`Mostrar as citações e os destaques`} pressed={panel} onClick={() => toggle('panel')} />
        </div>
      </div>

      {trail && <Trail trail={trail} page={page} onClose={() => setTrail(null)} />}
      <div className="flex-1 min-h-0 grid max-lg:overflow-y-auto lg:grid-cols-(--columns)" style={{ '--columns': columns(aside, panel, division), '--left': `${widths.left}px`, '--right': `${widths.right}px` } as CSSProperties}>
        {aside && (
          <div className="flex flex-col min-h-0 min-w-0 max-lg:h-80">
            {shown ? (
              <Search key={side} doc={shown} page={page} onFound={(r) => { setFound(r); if (r) seek(...r[0]); }}>
                {side === 'pages' ? <Thumbs key={shown.id} doc={shown} page={page} look={look} marks={colored} onGo={(p) => seek(p, null)} /> : <Outline doc={shown} citations={onFile} page={page} onGo={leap} />}
              </Search>
            ) : <div className="flex-1" />}
            {side === 'contents' && <div className="border-t border-line p-3 space-y-2">
              <input className="input w-full" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr`Filtrar por autor, obra ou texto`} aria-label={tr`Filtrar`} />
              <select className="input w-full" aria-label={tr`Quais citações`} value={show} onChange={(e) => setShow(e.target.value as Show)}>
                {(Object.keys(SHOW) as Show[]).map((k) => <option key={k} value={k}>{SHOW[k]} ({counts[k]})</option>)}
              </select>
              <select className="input w-full" aria-label={tr`Atitude`} value={stance} onChange={(e) => setStance(e.target.value)}>
                <option value="">{tr`Qualquer atitude`}</option>
                {Object.entries(STANCES).map(([k, s]) => <option key={k} value={k}>{s.label}</option>)}
              </select>
              {shown?.profile && <button className="link text-xs text-left" onClick={() => setRereading(true)}>{howItCites(shown.profile)}</button>}
              {review?.on && work.ai.read < work.ai.total && (
                <p className="text-xs text-muted">{tr`A IA leu ${work.ai.read} das ${work.ai.total} notas desta obra.`} <button className="link" onClick={() => api.startAi(work.id).then(watchReview, () => {})}>{tr`Ler esta primeiro`}</button></p>
              )}
              {highlights.length > 0 && <label className="flex gap-2 text-xs text-muted"><input type="checkbox" checked={showHighlights} onChange={(e) => setShowHighlights(e.target.checked)} />{tr`Mostrar meus destaques`}</label>}
              {highlights.some((h) => h.review === 'todo') && <label className="flex gap-2 text-xs text-muted"><input type="checkbox" checked={paler} disabled={!showHighlights} onChange={(e) => { localStorage.setItem(PALE, e.target.checked ? 'sim' : 'nao'); setPaler(e.target.checked); }} />{tr`Mais claros, os que faltam rever`}</label>}
            </div>}
          </div>
        )}
        {aside && <Splitter side="left" width={widths.left} second={division} onChange={setWidth} />}

        <div className="flex flex-col min-h-0 min-w-0 max-lg:h-[70vh]">
          {file && canShow && (file.status !== 'read' || (!!work.reading_only && !!file.is_main)) && (
            <p className="text-xs text-muted px-3 py-2 border-b border-line">
              {file.is_main ? whyNoCitations(work, file) : tr`As citações desta obra vêm de outro arquivo.`}{' '}
              {file.status !== 'reading' && <button className="link" onClick={() => setRereading(true)}>{tr`Ler as citações deste arquivo`}</button>}
            </p>
          )}
          <div className="flex-1 min-h-0 grid" style={halves(division)}>
          <div ref={view} className="relative flex flex-col min-h-0 min-w-0" onWheelCapture={byHand} onPointerDownCapture={byHand} onKeyDownCapture={byHand}>
          {shown ? (
            <DocumentView key={shown.id} doc={shown} version={version} look={look} citations={onFile} isDoubtful={isDoubtful} selected={selected?.document_id === shown.id ? selected : null} note={note?.document_id === shown.id ? note : null}
              passage={passage} noteHeld={!!heldNote} onTwice={() => onTwice()} found={found ?? pointed} target={target} selection={selection} showHighlights={showHighlights} marked={marked?.id ?? null} pale={pale} zoom={zoom.zoom} fit={zoom.fit} onZoom={zoom.by} onFits={zoom.setFits} onPageChange={setPage}
              corrected={file!.is_main ? texted?.waiting : undefined} onSelection={(s) => { if (correcting && typed.current) return; setSelection(s); if (!s) setCreating(false); }} onClick={(...at) => onPageClick(...at)} onAway={letGo} onCode={dropCode} comments={beside} here={here} onPeek={selection || writing || cropping || framing !== null ? undefined : over}
              onLift={liftMarked ?? liftSelected} cropping={cropping || framing !== null} onCrop={framing === null ? crop : drawFigure} area={outline} crop={cropped} onReshape={(box) => (outline ? drawFigure(outline.page, box) : changeMark({ box }))} onResize={resize} />
          ) : canShow ? <Loading error={docError} /> : <NoPages work={work} file={file} />}
          {cropping && <p className={`${BAR} pointer-events-none text-xs`} role="status">{tr`Arraste para desenhar o recorte. Esc desiste.`}</p>}
          {framing !== null && (
            <div className={BAR} role="toolbar" aria-label={tr`Figura do trecho`}>
              <span className="text-xs px-1" role="status">{outline ? tr`Arraste as bordas, ou desenhe a figura de novo.` : more ? tr`Arraste para desenhar a outra parte.` : tr`Arraste para desenhar a figura.`}</span>
              {framed && figured!.figures.length > 1 && <button className="btn" onClick={() => showFrame((framing + 1) % figured!.figures.length)}>{tr`Seguinte (${framing + 1} de ${figured!.figures.length})`}</button>}
              {framed && <button className="btn" disabled={busy} onClick={() => setFraming(figured!.figures.length)} title={tr`Para uma tabela ou uma figura que continua em outra página`}>{tr`Juntar outra parte`}</button>}
              {(framed?.automatic || (!about && figured?.left_out)) && <button className="btn" disabled={busy} onClick={() => saveFigure({ automatic: true })} title={tr`A que o Cotejo acha pela legenda`}>{tr`Usar a automática`}</button>}
              {framed && <button className="btn" disabled={busy} onClick={() => saveFigure({})}>{figured!.figures.length > 1 ? tr`Tirar esta` : tr`Tirar a figura`}</button>}
              <button className="btn btn-primary" onClick={() => setFraming(null)} title="Esc">{tr`Pronto`}</button>
            </div>
          )}
          {!panel && !writing && selection && shown && (
            <div className={BAR} role="toolbar" aria-label={tr`Trecho marcado`}>
              {shown.in_zotero && <><Colors disabled={busy} onPick={(c) => highlight('highlight', c)} />{LINE}<Tool picture="code" main name={tr`Codificar (tecla E)`} disabled={busy} onClick={() => setCoding('selection')} /><Tool picture="comment" name={tr`Comentar (tecla C)`} disabled={busy} onClick={comment} /><Tool picture="note" name={tr`Levar para a nota de leitura (tecla N)`} disabled={busy} onClick={toNote} />{board.ready && <Tool picture="board" name={tr`Destacar e pôr no quadro (tecla Q)`} disabled={busy} onClick={toCards} />}</>}
              <Tool picture="cite" name={tr`Citar: criar uma citação neste trecho`} disabled={busy} onClick={() => setCreating(true)} />
              <Tool picture="translate" name={tr`Traduzir o trecho (tecla T)`} pressed={!!translating} onClick={translate} />
              {correctable && <Tool picture="pencil" name={tr`Corrigir o texto do PDF (tecla O)`} pressed={!!correcting} disabled={busy} onClick={correctText} />}
              {LINE}
              <Tool picture="panel" name={tr`Abrir o painel, para sublinhar ou copiar com referência`} onClick={() => setPanel(true)} />
              <Tool picture="close" name={tr`Cancelar (Esc)`} onClick={() => setSelection(null)} />
            </div>
          )}
          {!panel && !writing && !selection && !cropping && framing === null && marked && shown && (
            <div className={BAR} role="toolbar" aria-label={tr`Destaque`}>
              {!marked.embedded && <><Colors value={marked.color} disabled={busy} onPick={(color) => color !== marked.color && changeMark({ color })} />{LINE}<Tool picture="code" main name={tr`Codificar (tecla E)`} disabled={busy} onClick={() => setCoding([marked.id])} />
                <Tool picture="star" name={marked.tags.some(isEssential) ? tr`Tirar a marca de essencial (tecla S)` : tr`Marcar como essencial (tecla S)`} pressed={marked.tags.some(isEssential)} disabled={busy} onClick={() => setEssential([marked.id])} />
                {marked.review === 'todo' && <Tool picture="keep" name={tr`Manter este destaque antigo como está (tecla M)`} disabled={busy} onClick={() => keep([marked.id])} />}</>}
              {(!marked.embedded || marked.comment) && <Tool picture="comment" name={marked.embedded ? tr`Ver o comentário (tecla C)` : tr`Comentar (tecla C)`} onClick={comment} />}
              {held && <Tool picture="cite" name={tr`Citar: criar uma citação neste trecho`} disabled={busy} onClick={() => { setSelection(held); setCreating(true); }} />}
              {(marked.text || marked.comment) && <Tool picture="note" name={tr`Levar para a nota de leitura (tecla N)`} disabled={busy} onClick={toNote} />}
              {board.ready ? hasCard(marked) && <Tool picture="board" name={tr`Pôr no quadro (tecla Q). Também dá para arrastar`} disabled={busy} onClick={toCards} onLift={liftMarked} />
                : marked.area && <Tool picture="card" name={tr`Copiar como cartão (tecla Q)`} disabled={busy} onClick={toCards} />}
              {LINE}
              <Tool picture="panel" name={tr`Abrir o painel, com tudo sobre o destaque`} onClick={() => setPanel(true)} />
              <Tool picture="close" name={tr`Soltar o destaque (Esc)`} onClick={() => select(null, 'stay')} />
            </div>
          )}
          </div>
          {division && <Splitter key={direction} side={direction} width={widths[direction]} onChange={setWidth} />}
          {second ? <Second opened={second} version={version} look={look} showHighlights={showHighlights} chosen={second.document === shown?.id ? alsoThere : null} onClose={() => setSecond(null)} /> : board.shown && <BoardPlace host={board.host} />}
          </div>
        </div>

        {panel && <Splitter side="right" width={widths.right} second={division} onChange={setWidth} />}
        {panel && <aside className="flex flex-col min-h-0 min-w-0 max-lg:h-[70vh]">
          {selection && shown && (
            <Selected doc={shown.id} version={version} range={selection} onClose={creating ? undefined : () => setSelection(null)}>
              {creating ? (
                <CitedForm work={work.id} onCancel={() => setCreating(false)} onSave={({ everywhere: _, ...cited }) =>
                  api.createCitation(work.id, { ...cited, document_id: shown.id, start: selection[0], end: selection[1] }).then((r) => { correct(() => Promise.resolve(r), () => { setTab('citations'); select(r.changed[0], 'stay'); }); })} />
              ) : (
                <>
                {shown.in_zotero ? (
                  <div className="flex flex-wrap items-center gap-2 mb-3">
                    <Colors disabled={busy} onPick={(c) => highlight('highlight', c)} />
                    <IconButton picture="underline" name={tr`Sublinhar`} hint={tr`Com a última cor usada (tecla U)`} disabled={busy} onClick={() => highlight('underline')} />
                  </div>
                ) : <p className="text-xs text-muted mb-3">{tr`Os destaques ficam no Zotero, e este arquivo não veio de lá.`}</p>}
                <div className="flex flex-wrap gap-1.5">
                  {shown.in_zotero && <>
                    <button className="btn btn-icon btn-primary" disabled={busy} onClick={() => setCoding('selection')} title={tr`Destaca com a última cor usada e aplica um código (tecla E)`}><Picture name="code" />{tr`Codificar`}</button>
                    <IconButton picture="comment" name={tr`Comentar`} hint={tr`Destaca com a última cor usada e escreve o comentário (tecla C)`} disabled={busy} onClick={comment} />
                  </>}
                  <IconButton picture="reference" name={tr`Copiar com referência`} hint={tr`Ctrl+C copia só o texto`} disabled={busy} onClick={() => copyWithReference(selection)} />
                  {shown.in_zotero && (board.ready ? <IconButton picture="board" name={tr`Pôr no quadro`} hint={tr`Destaca com a última cor usada e põe o cartão no quadro ao lado (tecla Q)`} disabled={busy} onClick={toCards} />
                    : <IconButton picture="card" name={tr`Copiar como cartão`} hint={tr`Destaca com a última cor usada e copia para colar no Excalidraw (tecla Q)`} disabled={busy} onClick={toCards} />)}
                  {shown.in_zotero && <IconButton picture="note" name={tr`Levar para a nota`} hint={tr`Destaca com a última cor usada e leva o trecho, com a referência e um link, para onde está o cursor da nota de leitura (tecla N)`} disabled={busy} onClick={toNote} />}
                  <IconButton picture="translate" name={tr`Traduzir o trecho (tecla T)`} pressed={!!translating} onClick={translate} />
                  {correctable && <IconButton picture="pencil" name={tr`Corrigir o texto do PDF (tecla O)`} hint={tr`O que o programa lê nestas palavras, quando não é o que está impresso`} pressed={!!correcting} disabled={busy} onClick={correctText} />}
                  <IconButton picture="cite" name={tr`Nova citação`} hint={tr`Diz que obra é citada neste trecho`} onClick={() => setCreating(true)} />
                  {marked && !marked.embedded && onText(marked) && <button className="btn" disabled={busy} onClick={() => changeMark({ passage: { start: selection[0], end: selection[1] } })}>{tr`Usar como trecho deste destaque`}</button>}
                  {selected && <button className="btn" disabled={busy} onClick={() => correct(() => api.resizeCitation(selected.id, shown.id, ...selection))}>{tr`Usar como trecho desta citação`}</button>}
                  {selected && <button className="btn" disabled={busy} title={tr`O texto da nota de rodapé ou do fim, com o número. As citações dela vão junto`} onClick={() => correctNote({ passage: { document_id: shown.id, start: selection[0], end: selection[1] } })}>{tr`Usar como nota desta citação`}</button>}
                  {splitAt && <button className="btn" disabled={busy} onClick={() => split(splitAt)}>{tr`Dividir a partir daqui`}</button>}
                </div>
                </>
              )}
            </Selected>
          )}
          {selected && !creating ? (
            <CitationPanel work={work} citation={selected} note={note?.id === selected.note_id ? note : null} citations={citations} position={index < 0 ? tr`fora do filtro (${citations.length})` : tr`${index + 1} de ${citations.length}`}
              figure={figureButton} suggestion={suggestion} agreed={work.ai.agrees.includes(selected.id)} alike={alike} onAccept={accept}
              mode={mode} busy={busy} error={error} onMode={setMode} onSelect={(c) => select(c, c ? null : 'stay')} onStep={step} onConfirm={confirm} onReject={reject} onSplit={() => split(null)}
              {...(inZotero(selected) && { onCopyCard: () => copyAsCard(selected.id, true), ...(board.ready && { onBoard: toCards, onLift: liftSelected }) })}
              noteTools={noteTools} onNoteBeside={noteBeside} onWorkBeside={selected.cited_work_id && selected.cited_work_id !== work.id && readable(selected.cited_work_id) ? () => workBeside(selected) : undefined}
              onMerge={(o) => correct(() => api.mergeCitation(selected.id, o.id))}
              onShow={(what) => what === 'passage' ? leap(selected.start_page, selected.start_pos) : what === 'note' ? leap(...beginningOf(note!)) : leap(note!.marker_page, note!.marker_start)}
              onSave={(body) => api.updateCitation(selected.id, body).then((r) => {
                const next = nextToCheck();
                correct(() => Promise.resolve(r), () => { if (inHighlights || !STAYS.includes(show)) select(next, null, true); });
              })} />
          ) : marked && !creating ? (
            <HighlightPanel key={marked.id} highlight={marked} file={files.find((d) => d.id === marked.document_id) ?? work.documents.find((d) => d.id === marked.document_id)!} busy={busy} error={error}
              position={marks.includes(marked) ? tr`${marks.indexOf(marked) + 1} de ${marks.length}` : tr`fora do filtro (${marks.length})`}
              onChange={(body) => changeMark(body)} onDelete={deleteMark} onList={() => { setSequence(null); select(null, 'stay'); }} onStep={stepMark} onShow={() => leapToMark(marked)}
              codes={codes} last={lastCode} onCode={() => setCoding([marked.id])} onUncode={(key) => mark(() => api.codeHighlights([marked.id], { remove: [key] }))} onRepeat={() => repeatCode()}
              onEssential={() => setEssential([marked.id])} onReview={(kept) => keep([marked.id], kept)} left={sequence === 'review' ? highlights.filter((h) => h.review === 'todo').length : undefined}
              onJoinNext={joinable && (() => setJoining({ ids: [marked.id, joinable.id] }))}
              figure={figureButton} onCopyCard={() => copyAsCard(marked.id)} onBoard={liftMarked && (() => board.put({ marks: [marked.id] }))} onLift={liftMarked} onNote={toNote}
              onCopyLink={() => { const f = work.documents.find((d) => d.id === marked.document_id)!; copy(async () => markLink({ highlight: marked.zotero_key, file: f.zotero_key, page: f.format === 'pdf' ? marked.page_num : 0 })); }}
              onCopy={() => copy(async () => (held ? (await api.quote(marked.document_id, ...held)).with_reference : marked.text))}>
              <Held work={work.id} citations={work.citations.filter((c) => checking?.marks[marked.id]?.citations.includes(c.id))} bare={bare.filter((n) => checking?.marks[marked.id]?.missed.includes(n.id))} suggestions={suggestions}
                same={(c) => work.citations.filter((o) => o.id !== c.id && citedKey(o) === citedKey(c)).length} busy={busy}
                onConfirm={(c) => !busy && run(() => checkHere(c, api.confirmCitation(c.id)))} onReject={(c) => !busy && run(() => checkHere(c, api.rejectCitation(c.id)))}
                onSave={(c, body) => checkHere(c, api.updateCitation(c.id, body))} onCreate={createFrom} onComment={(n) => sayComment(n, true)} />
              <UsedIn uses={usesOf(marked.zotero_key)} />
            </HighlightPanel>
          ) : lone && !creating ? (
            <BareNotePanel work={work.id} bare={lone} note={note?.id === lone.id ? note : null} position={lone.is_comment ? tr`só comentário` : tr`${bare.indexOf(lone) + 1} de ${bare.length}`} busy={busy} error={error}
              creating={fromNote === lone.id} onCreating={(on) => setFromNote(on ? lone.id : null)} onStep={stepBare} onClose={() => selectBare(null, 'stay')} format={file?.format} noteTools={noteTools} onNoteBeside={noteBeside} onComment={(is) => sayComment(lone, is)}
              onShow={(what) => what === 'note' ? leap(...beginningOf(note!)) : leap(lone.marker_page, lone.marker_start)}
              onCreate={(body) => { const next = bareAfter(1); return createFrom(lone, body, () => selectBare(next, next ? null : 'stay')); }} />
          ) : absent && !creating ? (
            <MissingPanel suggestion={absent} note={note?.id === absent.note_id ? note : null} position={tr`${missing.indexOf(absent) + 1} de ${missing.length}`} busy={busy} error={error}
              onStep={stepMissing} onClose={() => selectMissing(null)} onAccept={createMissing} onDismiss={dismissMissing} format={file?.format} onNoteBeside={noteBeside}
              onShow={(what) => what === 'note' ? leap(...beginningOf(note!)) : leap(note!.marker_page, note!.marker_start)} />
          ) : !creating && (
            <>
              <ErrorNote>{error}</ErrorNote>
              {texted && <WaitingWords work={work.id} now={texted} onPut={() => { setSelection(null); setPutting(true); }} />}
              {checking && <LostThings lost={checking.lost} busy={busy} onPage={(p) => leap(p, null)} onForget={forgetLost} />}
              {note && (
                <div className={`p-3 border-b border-line overflow-y-auto shrink-0 ${fromNote === note.id || heldNote ? 'max-h-[75%]' : 'max-h-48'}`}>
                  <p className="text-xs text-muted mb-1">{tr`Nota ${note.number === '?' ? tr`sem número legível` : note.number}. Nenhuma citação foi lida nela.`}</p>
                  <p className="text-xs mb-2">{note.text}</p>
                  <div className="flex flex-wrap gap-x-3 mb-2">{isAway(note, file?.format) && <BesideButton onClick={() => noteBeside(note)} />}<NoteCorrection note={note} busy={busy} {...noteTools} /></div>
                  {fromNote === note.id ? <CitedForm key={note.id} work={work.id} about={note.text.slice(0, 120)} onCancel={() => setFromNote(null)} onSave={(body) => createFrom(note, body, (r) => select(r.changed[0], 'stay'))} />
                    : <button className="btn" onClick={() => setFromNote(note.id)}>{tr`Criar citação…`}</button>}
                </div>
              )}
              <div className="px-3 py-2 border-b border-line">
                <Tabs value={tab} onChange={setTab} pictures={{ citations: ['quotes', citations.length], missing: ['spark', missing.length], bare: ['bare', bare.length], highlights: ['marker', marks.length], notes: ['note'] }}
                  options={{ citations: tr`Citações`, ...(missing.length || tab === 'missing' ? { missing: tr`Só a IA viu` } : {}), ...(checking?.notes.length || tab === 'bare' ? { bare: tr`Notas sem citação` } : {}), highlights: tr`Meus destaques`, notes: tr`Notas` } as Record<typeof tab, string>} />
              </div>
              {tab === 'notes' ? <NotesPanel note={readingNote} onFollow={follow} /> : tab === 'missing' ? (
                <div className="overflow-y-auto flex-1">
                  {!missing.length && <p className="text-muted p-4">{tr`Não há mais nenhuma citação que só a IA tenha visto nesta obra.`}</p>}
                  {missing.map((s) => (
                    <a key={s.id} className="row block border-b border-line px-3 py-2 rounded-none" href={href('leitor', work.id, { s: s.id })}>
                      <span className="block font-medium truncate">{s.cited.cited_author_name}</span>
                      <span className="block text-xs text-muted truncate">{s.cited.cited_title}{s.cited.cited_year ? `, ${s.cited.cited_year}` : ''}</span>
                    </a>
                  ))}
                </div>
              ) : tab === 'bare' ? (
                <div className="overflow-y-auto flex-1">
                  <p className="text-xs text-muted px-3 py-2 border-b border-line">{bare.length ? tr`Notas chamadas nos seus destaques em que nenhuma citação foi reconhecida. Podem ser só comentário.` : tr`Não há mais nenhuma nota para ver nos seus destaques.`}</p>
                  {bare.map((n) => <BareRow key={n.id} work={work.id} note={n} />)}
                  {comments.length > 0 && <details><summary className="text-xs text-muted px-3 py-2">{tr`Só comentário (${comments.length})`}</summary>{comments.map((n) => <BareRow key={n.id} work={work.id} note={n} />)}</details>}
                </div>
              ) : tab === 'citations' ? (
                <CitationList work={work} citations={citations} page={page} isDoubtful={isDoubtful} onLift={board.ready ? (e, c) => (inZotero(c) ? liftCitation(e, c) : e.preventDefault()) : undefined}>
                  {!citations.length && <p className="text-muted p-4">{work.citations.length ? (show === 'doubtful' && !doubtful ? tr`Não há mais nada para conferir nesta obra.` : inHighlights && !counts[show] ? tr`Nenhuma citação cai nesses trechos.` : tr`Nenhuma citação com esse filtro.`) : whyNoCitations(work, main)}</p>}
                </CitationList>
              ) : (
                <HighlightList work={work} all={highlights} marks={marks} latest={lastSeen.mark} drawn={inDrawings} doc={file?.id} page={page} q={q} onQuery={setQ} filter={only} onFilter={filterMarks} picked={picked} onPicked={setPicked}
                  busy={busy} texts={texts} onTexts={() => setUpdating(true)} onCode={setCoding} onDropCode={dropCode} onSequence={() => startSequence()} onReview={startOver} onEssential={setEssential} onKeep={keep} onDelete={setDeleting} onJoin={(ids) => setJoining({ ids: ids ?? null })} onCards={(ids) => (ids.length === 1 ? copyAsCard(ids[0]) : setCarding(ids))} onBoard={board.ready ? (marks) => board.put({ marks }) : undefined} onLift={board.ready ? lift : undefined} onObsidian={obsidian && work.zotero_key ? setNoting : undefined}>
                  {!marks.length && <p className="text-muted p-4">{highlights.length ? tr`Nenhum destaque com esse filtro.` : work.zotero_key ? tr`Nenhum destaque ainda. Marque um trecho na página e escolha uma cor.` : tr`Os destaques ficam no Zotero, e esta obra não veio de lá.`}</p>}
                </HighlightList>
              )}
            </>
          )}
        </aside>}
      </div>
      <p role="status" className={copied ? 'fixed bottom-14 left-1/2 -translate-x-1/2 card px-4 py-2 z-20' : 'sr-only'}>{copied}</p>
      {translating && shown && <Translation key={String(translating)} doc={shown.id} range={translating} view={view} onClose={closeTranslation} />}
      {correcting && shown && (
        <Correct key={String(correcting)} work={work.id} doc={shown} range={correcting} inPlace={!!texted?.in_place} view={view} onTyped={(now) => { typed.current = now; }} onClose={closeCorrecting}
          onDone={(said) => { typed.current = false; setSelection(null); toPages(); lookAtTexts(); say(said); }} />
      )}
      {putting && <PutInZotero work={work.id} again={!!texted?.in_place} onClose={() => { setPutting(false); lookAtTexts(); }} />}
      {shown && <Strip doc={shown} citations={onFile} selected={selected} page={page} onGo={leap} />}
      {peek && <Peek key={peek.note.id} called={peek} citations={work.citations.length ? work.citations.filter((c) => c.note_id === peek.note.id) : null} onHold={() => hold(peek.note.id)} onLeave={() => over(null)} onClose={closePeek}
        onCitation={(c) => { closePeek(); setPanel(true); if (c !== selected) select(c, 'stay'); }} />}

      {coding && (
        <CodePicker several applied={coding === 'selection' ? undefined : codesOn(coding)} onClose={() => setCoding(null)}
          title={coding === 'selection' ? tr`Codificar o trecho` : coding.length === 1 ? tr`Codificar o destaque` : tr`Codificar ${coding.length} destaques`}
          onPick={(path, again) => { if (!again) setCoding(null); if (coding === 'selection') codeSelection(path, again); else putCode(coding, path, again); }} />
      )}
      {joining && (
        <JoinDialog work={work.id} given={joining.ids && highlights.filter((h) => joining.ids!.includes(h.id))} page={page} doc={file?.id} version={version} busy={busy} error={error} onJoin={join} onClose={() => setJoining(null)} />
      )}

      {updating && texts && (
        <TextsDialog work={work} texts={texts} highlights={highlights} busy={busy} error={error} onClose={() => setUpdating(false)}
          onUpdate={(ids) => mark(() => api.updateTexts(ids), () => { setUpdating(false); setPicked(new Set()); })} />
      )}
      {deleting && <DeleteDialog marks={highlights.filter((h) => deleting.includes(h.id))} busy={busy} error={error} onDelete={deleteMany} onClose={() => setDeleting(null)} />}
      {carding && <CardsDialog ids={carding} asked={only.codes} onClose={() => setCarding(null)} />}
      {noting && <ObsidianDialog work={work.id} extra={noting} onClose={() => { setNoting(null); lookAgain(); }} />}

      {closing && checking && (
        <ClosingDialog checking={checking} unchecked={work.citations.filter((c) => !c.review).length - checking.closing.pending.length} busy={busy} error={error} onClose={() => setClosing(false)} onClosed={setClosed}
          onSequence={() => { setClosing(false); setPanel(true); setQ(''); setTab('highlights'); startSequence(highlights.filter((h) => checking.closing.uncoded.includes(h.id))); }}
          onCheck={() => startReview('coded')} onBare={() => { setClosing(false); setPanel(true); setTab('bare'); selectBare(null, 'stay'); }} onList={() => { setClosing(false); setPanel(true); select(null, 'stay'); }} />
      )}

      {rereading && file && (
        <Dialog title={shown?.profile ? tr`Como esta obra cita` : tr`Ler as citações deste arquivo?`} onClose={() => { setRereading(false); setSystems({}); }}>
          <p>{work.citations.length ? tr`As citações atuais desta obra são substituídas pelas deste arquivo. As que você confirmou ou corrigiu ficam.` : tr`O programa vai procurar as notas e as citações no texto.`}</p>
          {shown?.profile && <ProfileFields profile={shown.profile} said={systems} onChange={setSystems} />}
          <ErrorNote>{error}</ErrorNote>
          <button className="btn btn-primary mt-4" disabled={busy} onClick={reread}>{busy ? tr`Lendo…` : shown?.profile ? tr`Ler de novo` : tr`Ler`}</button>
        </Dialog>
      )}
    </div>
  );
}

/** The corrections go to the file of Zotero. It is open as long as the user wants, also after there is nothing left to put there. */
function PutInZotero({ work, again, onClose }: { work: number; again: boolean; onClose: () => void }) {
  const known = useRescans();
  const [first] = useState(again); // once it is done the file is a copy of ours, and the window goes on saying what it did
  return <ExchangeDialog id={work} back={false} again={first} known={known} onClose={onClose} />;
}

/** Back to where the last jump was made from, and forward again: the same steps as those of the browser. */
function Steps({ work }: { work: number }) {
  const { back, ahead } = around();
  const placeOf = (step: { left?: Left } | null) => (step?.left?.work === work ? step.left.label : '');
  const [to, on] = [placeOf(back), placeOf(ahead)];
  return (
    <span className="inline-flex" role="group" aria-label={tr`Voltar e avançar`}>
      <IconButton picture="back" className="rounded-r-none" name={to ? tr`Voltar ao ponto de onde você saiu: ${to} (Alt+←)` : tr`Voltar à tela anterior (Alt+←)`} disabled={!back} onClick={() => history.back()} />
      <IconButton picture="ahead" className="rounded-l-none border-l-0" name={on ? tr`Avançar de novo: ${on} (Alt+→)` : tr`Avançar (Alt+→)`} disabled={!ahead} onClick={() => history.forward()} />
    </span>
  );
}

function whyNoCitations(work: WorkDetail, main?: WorkFile) {
  if (!main) return tr`As citações são lidas de PDF ou de EPUB, e esta obra não tem nenhum dos dois.`;
  if (work.reading_only && main.status !== 'error') return tr`Esta obra está no acervo só para leitura: as citações não foram extraídas.${main.status === 'read' ? '' : tr` O texto dela ainda está na fila para ser lido.`}`;
  if (main.status === 'pending') return tr`As citações desta obra ainda não foram lidas: ela está na fila.`;
  if (main.status === 'reading') return tr`As citações desta obra estão sendo lidas agora.`;
  if (main.status === 'error') return tr`As citações não foram lidas. ${main.error}`;
  return tr`Nenhuma citação foi encontrada nesta obra.`;
}

function NoPages({ work, file }: { work: WorkDetail; file?: WorkFile }) {
  if (file) return <Empty title={tr`Arquivo não encontrado`}>{tr`O arquivo não está no caminho indicado. As citações e os destaques continuam ao lado.`}</Empty>;
  return (
    <Empty title={tr`Esta obra não tem PDF nem EPUB`}>
      {work.documents.length ? work.documents.filter((d) => d.zotero_key).map((d) => <a key={d.id} className="btn" href={zoteroLink(d)}>{tr`Abrir o ${d.format.toUpperCase()} no Zotero`}</a>) : tr`Só a referência está no acervo.`}
    </Empty>
  );
}

/** The pages of a range that were already fetched. */
const pagesOf = (doc: number, range: Range, version: number) =>
  Array.from({ length: range[1][0] - range[0][0] + 1 }, (_, i) => pageNow(doc, range[0][0] + i, version)).filter((p) => !!p);

/** What the user has just marked on the page. */
function Selected({ doc, version, range, onClose, children }: { doc: number; version: number; range: Range; onClose?: () => void; children: ReactNode }) {
  const contents = pagesOf(doc, range, version);
  return (
    <div className="p-3 border-b border-line bg-raised/50 overflow-y-auto max-h-full">
      {onClose && <CloseButton name={tr`Cancelar (Esc)`} className="float-right ml-2" onClick={onClose} />}
      <p className="text-xs text-muted mb-1">{tr`Trecho marcado`}</p>
      <p className="quote line-clamp-4 mb-3">{plainText(contents, range)}</p>
      {children}
    </div>
  );
}

const BareRow = ({ work, note: n }: { work: number; note: BareNote }) => (
  <a className="row block border-b border-line px-3 py-2 rounded-none" href={href('leitor', work, { n: n.id })}>
    <span className="block font-medium">{tr`Nota ${n.number}`}</span>
    <span className="text-xs text-muted line-clamp-2">{n.text}</span>
  </a>
);

function CitationList({ work, citations, page, isDoubtful, onLift, children }: { work: WorkDetail; citations: Citation[]; page: number; isDoubtful: (c: Citation) => boolean; /** Begins to drag one to the board. */ onLift?: (e: DragEvent, c: Citation) => void; children: ReactNode }) {
  const list = useFollowing(citations, page, lastSeen.citation);
  return (
    <div ref={list} className="overflow-y-auto flex-1">
      {children}
      {citations.map((c) => (
        <a key={c.id} data-id={c.id} className="row block border-b border-line px-3 py-2 rounded-none" style={{ contentVisibility: 'auto', containIntrinsicSize: 'auto 54px' }}
          href={href('leitor', work.id, { c: c.id })} onDragStart={onLift && ((e) => onLift(e, c))}>
          <span className="flex gap-2 items-baseline">
            <span className="font-medium flex-1 truncate">{c.cited_author_name || tr`Autor não identificado`}</span>
            <span className="text-muted text-xs whitespace-nowrap max-w-32 truncate">{pageLabel(c)}</span>
          </span>
          <span className="flex gap-2 text-xs text-muted">
            <span className="truncate flex-1">{c.cited_title}{c.cited_year ? `, ${c.cited_year}` : ''}</span>
            <span className="whitespace-nowrap">{[c.review ? tr`revista` : isDoubtful(c) && tr`a conferir`, !c.start_page && tr`sem posição`].filter(Boolean).join(' · ')}</span>
          </span>
        </a>
      ))}
    </div>
  );
}
