import type { CardWork } from './cards/draw';
import { tr } from './lang';
import type { MarkLink } from './reader/links';

import type { PagesByQuality } from './types';
import type {
  AgesMap, ApudMap, Area, AiModel, AiOpinions, AiProgress, Answer, AskKind, Asked, AuthorDetail, Balance, Board, BoardFile, BoardSaved, BookBy, BookMap, BookSearch, Bootstrap, Box, Bridge, Bundle, Captioned, Figure, ExchangeLook, Originals, ChapterPlace, ChapterWords, SharedParagraph, Through, Checking, CitationLimit, Cited, CitedDetail, CitedPlace, ClaimChoices, ClaimOf, CitedSummary, CitedTogether, Closed, CodedPassages, CodeLimit, CodeMatrix, CodeQuestion, CodeTree, CodesTogether, Correction, CouplingMap, Coverage, CrossReadings, CitedPerson, PersonPlace, CurrentDetail, CurrentNode, CurrentsCrossed, DaySums, Dissertation, DocumentInfo, Excerpts, FocusMap, FoundHit, FoundPlace, Gaps, Goal, LineMarkSaid, LinePassages, LineSaid, ThroughLine, GoalParagraph, GoalSaid, GroupBy, Highlight,
  HighlightChange, HighlightEdit, Hypothesis, InVault, JoinGroup, Ledger, MapFilters, MapPassages, MatrixBy, Maxqda, MaxqdaApplied, MaxqdaProgress, MyNote, NetworkMap, Note, NoteWish, ObsidianNote, ObsidianWritten, OldHighlights, Outbox, PageContent, People, Place, Reading, ReadingNotes, Redoable, RescanOffer, Rescans, Review, Scope, Score, ScoreOf, SelectedWords, Settings, SharedBoards, SharedUniverse, Signed, Side, Snapshot, SourceMatrix, SourceSides, SourcesMap, StaleTexts, StreamEvent, Suggestion, Support, SyncResult, Tablet, TabletAction, TabletProgress, CheckedPage, TextAnswer, TextCheck, TextMarks, TextQualities, ThemesBy, ThemesMap, Told, Translation, Tried, Universe, UnusedCodes, Vocabulary, VocabularyBy, VocabularyKind, VocabularyPassages, WaitingTexts, Work, WorkDetail, WorkGroup, ZoteroItem, ZoteroOverview, Program, Update,
} from './types';

/** The server refused what was asked. */
export class Refused extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

async function send(url: string, method: string, body?: unknown, signal?: AbortSignal, keepalive = false): Promise<Response> {
  const isForm = body instanceof FormData;
  let res: Response;
  try {
    res = await fetch(url, {
      method,
      signal,
      keepalive,
      headers: body && !isForm ? { 'Content-Type': 'application/json' } : undefined,
      body: isForm ? body : body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new Error(tr`O programa não respondeu. Veja se o Cotejo continua aberto.`);
  }
  if (!res.ok) {
    const { detail } = await res.json().catch(() => ({ detail: null }));
    throw new Refused(typeof detail === 'string' ? detail : tr`O pedido falhou (erro ${res.status}).`, res.status);
  }
  return res;
}

const call = async <T>(url: string, method = 'GET', body?: unknown): Promise<T> => (await send(url, method, body)).json();

/** A list goes as the same parameter many times. */
const query = (params: object) =>
  new URLSearchParams(Object.entries(params).flatMap(([k, v]) => (Array.isArray(v) ? v : [v]).filter((x) => x || x === 0).map((x) => [k, String(x)]))).toString();

async function stream(url: string, body: unknown, onEvent: (ev: StreamEvent) => void, signal: AbortSignal): Promise<void> {
  const res = await send(url, 'POST', body, signal);
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  for (let buffer = ''; ; ) {
    const { value, done } = await reader.read();
    if (done) return;
    const blocks = (buffer + value).split('\n\n');
    buffer = blocks.pop()!;
    blocks.forEach((b) => onEvent(JSON.parse(b.slice(5))));
  }
}

export const api = {
  bootstrap: (collection: string) => call<Bootstrap>(`/api/bootstrap?${query({ collection })}`),
  program: () => call<Program>('/api/program'),
  /** Once a day it waits for GitHub to answer. */
  update: () => call<Update>('/api/program/update'),
  lookForUpdate: () => call<Update>('/api/program/update/look', 'POST'),
  downloadUpdate: () => call<Update>('/api/program/update/download', 'POST'),
  installUpdate: (force: boolean) => call<Update & { doing: string[] }>('/api/program/update/install', 'POST', { force }),
  stopProgram: (force: boolean) => call<{ stopping: boolean; doing: string[] }>('/api/program/stop', 'POST', { force }),
  showDataFolder: () => call<{ opened: boolean }>('/api/program/folder', 'POST'),
  works: (params: Record<string, string | number | boolean | null>) => call<{ items: Work[]; types: string[]; author_ids: number[]; also?: string[]; suggestion?: string; broader?: string }>(`/api/works?${query(params)}`),
  /** Every passage of a work that answers to the search of the library. */
  foundIn: (id: number, asked: { q: string; place: FoundPlace; wide: boolean }) => call<{ marks: FoundHit[]; pages: FoundHit[]; left_out: number }>(`/api/works/${id}/found?${query(asked)}`),
  prepareSearch: () => call('/api/search/ready'),
  work: (id: number) => call<WorkDetail>(`/api/works/${id}`),
  star: (id: number) => call(`/api/works/${id}/star`, 'POST'),
  highlights: (id: number) => call<{ items: Highlight[]; undoable: HighlightEdit | null; redoable: Redoable | null }>(`/api/works/${id}/highlights`),
  reextract: (id: number, document_id?: number) => call<{ events_created: number }>(`/api/works/${id}/reextract?${query({ document_id })}`, 'POST'),
  deleteWork: (id: number) => call<{ title: string; citations_removed: number; pdf_removed: boolean }>(`/api/works/${id}`, 'DELETE'),
  starWorks: (works: number[], starred: boolean) => call('/api/works/starred', 'PUT', { works, starred }),
  textQuality: () => call<TextQualities>('/api/text-quality'),
  measureText: (work: number) => call<TextQualities>(`/api/works/${work}/text-quality`, 'POST'),
  /** The pages of a scanned PDF, from the worst text to the best, and the comparing of all of them with their pictures. */
  pagesByQuality: (work: number) => call<PagesByQuality>(`/api/works/${work}/text-quality/pages`),
  checkPages: (work: number) => call<TextQualities>(`/api/works/${work}/text-quality/pages`, 'POST'),
  pausePages: (work: number, paused: boolean) => call<TextQualities>(`/api/works/${work}/text-quality/pages`, 'PATCH', { paused }),
  rescans: () => call<Rescans>('/api/ocr'),
  rescanOffer: (work: number) => call<RescanOffer>(`/api/works/${work}/ocr`),
  /** Without `pages`, the whole book. */
  rescan: (work: number, with_model: boolean, pages: number[] | null) => call<Rescans>(`/api/works/${work}/ocr`, 'POST', { with_model, pages }),
  /** Which pages are those that the user names, as `16-17, 110`. */
  pagesNamed: (work: number, said: string) => call<{ pages: number[]; unknown: string[] }>(`/api/works/${work}/ocr/chosen?${new URLSearchParams({ said })}`),
  pauseRescan: (work: number, paused: boolean) => call<Rescans>(`/api/works/${work}/ocr/pause`, 'POST', { paused }),
  dropRescan: (work: number) => call<Rescans>(`/api/works/${work}/ocr`, 'DELETE'),
  rescanned: (work: number) => `/api/works/${work}/ocr/copy`,
  /** Checking that copy: the doubts, a page, and the highlights whose text would be another. */
  textCheck: (work: number) => call<TextCheck>(`/api/works/${work}/ocr/check`),
  /** The words of the copy where a stretch of a page of the work is, and what was corrected and its file does not have yet. */
  textSelected: (work: number, page: number, start: number, end: number) => call<SelectedWords>(`/api/works/${work}/ocr/words?${query({ page, start, end })}`),
  textWaiting: (work: number) => call<WaitingTexts>(`/api/works/${work}/ocr/fixes`),
  textPage: (work: number, page: number) => call<CheckedPage>(`/api/works/${work}/ocr/pages/${page}`),
  textMarks: (work: number) => call<TextMarks>(`/api/works/${work}/ocr/marks`),
  /** What the words in a place are; with the text that is there, that they are right. Without `note`, the number of the note after them stays. */
  sayOfText: (work: number, page: number, boxes: Box[], text: string, note?: number) => call<TextAnswer>(`/api/works/${work}/ocr/fixes`, 'POST', { page, boxes, text, note }),
  takeBackOfText: (work: number, fix: number) => call<TextAnswer>(`/api/works/${work}/ocr/fixes/${fix}`, 'DELETE'),
  /** The copy in the place of the PDF of Zotero and, with `back`, the original again. It goes on in the background: see `watchExchange`. */
  lookAtExchange: (work: number, back: boolean) => call<ExchangeLook>(`/api/works/${work}/ocr/exchange?${query({ back: back ? 1 : 0 })}`),
  exchange: (work: number) => call<Rescans>(`/api/works/${work}/ocr/exchange`, 'POST'),
  undoExchange: (work: number) => call<Rescans>(`/api/works/${work}/ocr/exchange`, 'DELETE'),
  originals: () => call<Originals>('/api/originals'),
  deleteOriginal: (id: number) => call<Originals>(`/api/originals/${id}`, 'DELETE'),
  writeText: (work: number) => call(`/api/works/${work}/ocr/write`, 'POST'),
  /** They go to the reading queue, and the answer does not wait for them. */
  rereadWorks: (works: number[]) => call<{ queued: number; reading: Reading }>('/api/works/reread', 'POST', { works }),
  deleteWorks: (works: number[]) => call<{ deleted: number }>('/api/works/delete', 'POST', { works }),
  author: (id: number) => call<AuthorDetail>(`/api/authors/${id}`),

  document: (id: number) => call<DocumentInfo>(`/api/documents/${id}`),
  setProfile: (id: number, systems: Record<string, boolean>) => call(`/api/documents/${id}/profile`, 'PUT', { systems }),
  page: (id: number, page: number) => call<PageContent>(`/api/documents/${id}/pages/${page}`),
  search: (id: number, q: string) => call<BookSearch>(`/api/documents/${id}/search?${query({ q })}`),
  quote: (id: number, start: Place, end: Place) => call<{ text: string; with_reference: string }>(`/api/documents/${id}/quote`, 'POST', { start, end }),
  /** `source` is the language the user says it is in; empty leaves it to the translator, and null to the program. */
  translate: (id: number, start: Place, end: Place, source: string | null) => call<Translation>(`/api/documents/${id}/translate`, 'POST', { start, end, source }),
  createHighlight: (document_id: number, body: { start: Place; end: Place; kind: string; color: string; comment?: string; codes?: string[]; essential?: boolean }) => call<HighlightChange>(`/api/documents/${document_id}/highlights`, 'POST', body),
  updateHighlight: (id: number, body: { kind?: string; color?: string; comment?: string; passage?: { start: Place; end: Place }; box?: Box }) => call<HighlightChange>(`/api/highlights/${id}`, 'PATCH', body),
  createCrop: (document_id: number, body: { page: number; box: Box; color: string }) => call<HighlightChange>(`/api/documents/${document_id}/crops`, 'POST', body),
  /** The picture of a crop. With its area, it is another address when the crop changes. */
  cropImage: (id: number, area: Area, width: number) => `/api/highlights/${id}/image?width=${width}&v=${area.join('_')}`,
  deleteHighlight: (id: number) => call<HighlightChange>(`/api/highlights/${id}`, 'DELETE'),
  /** Many of a work, as one change. */
  deleteHighlights: (ids: number[]) => call<HighlightChange>('/api/highlights/delete', 'POST', { ids }),
  setEssential: (ids: number[], on: boolean) => call<HighlightChange>('/api/highlights/essential', 'POST', { ids, on }),
  /** Old highlights that stay as they are or, if not `kept`, that are to be gone over. */
  reviewHighlights: (ids: number[], kept: boolean) => call<HighlightChange>('/api/highlights/review', 'POST', { ids, kept }),
  oldHighlights: () => call<OldHighlights>('/api/old-highlights'),
  setOldHighlights: (since: string | null) => call<OldHighlights>('/api/old-highlights', 'PUT', { since }),
  /** Where a highlight is now, by the keys of Zotero; `highlight` is null when only its file is here. */
  followLink: (key: string, file: string) => call<{ work_id: number; document_id: number; highlight: number | null }>(`/api/highlight-links/${encodeURIComponent(key)}?${query({ file })}`),
  cards: (ids: number[], citations: number[] = []) => call<{ works: CardWork[]; left: number }>('/api/excerpts/cards', 'POST', { ids, citations }),
  /** The same for a citation, by the name its card keeps. */
  followCitation: (name: string, file: string) => call<{ work_id: number; document_id: number; citation: number | null }>(`/api/citation-links?${query({ name, file })}`),
  openLink: (link: MarkLink) => call('/api/highlight-links/open', 'POST', link),
  undoHighlight: (edit: number) => call<HighlightChange>(`/api/highlight-edits/${edit}/undo`, 'POST'),
  redoHighlight: (edit: number) => call<HighlightChange>(`/api/highlight-edits/${edit}/redo`, 'POST'),
  /** Puts codes, by name, and takes them off, by key. */
  codeHighlights: (ids: number[], body: { add?: string[]; remove?: string[] }) => call<HighlightChange>('/api/highlight-codes', 'POST', { ids, ...body }),
  /** The highlights whose text is not that of the PDF any more, and giving some of them the one it has there now. */
  staleTexts: (work: number) => call<StaleTexts>(`/api/works/${work}/highlight-texts`),
  updateTexts: (ids: number[]) => call<HighlightChange>('/api/highlights/texts', 'POST', { ids }),
  joins: (work: number) => call<JoinGroup[]>(`/api/works/${work}/joins`),
  joinHighlights: (work: number, groups: number[][]) => call<HighlightChange & { left: number }>(`/api/works/${work}/joins`, 'POST', { groups }),
  readingNotes: (work: number) => call<ReadingNotes>(`/api/works/${work}/reading-notes`),
  /** `leaving` is for when the page is being closed: the browser then finishes the request, if it is short. */
  saveReadingNote: (work: number, body: { key: string; html: string; revision: number }, leaving = false): Promise<MyNote> =>
    send(`/api/works/${work}/reading-note`, 'PUT', body, undefined, leaving).then((r) => r.json()),
  chooseReadingNote: (work: number, key: string, side: 'mine' | 'theirs') => call<ReadingNotes>(`/api/works/${work}/reading-notes/${key}/choose`, 'POST', { side }),
  /** The note of a work in Obsidian, and what may go in it. */
  obsidianNote: (work: number) => call<ObsidianNote>(`/api/works/${work}/obsidian`),
  writeObsidianNote: (work: number, body: { keys: string[]; reading_note: boolean; over: string }) => call<ObsidianWritten>(`/api/works/${work}/obsidian`, 'POST', body),
  /** In which drawings and notes of the vault its highlights are. */
  drawings: (work: number) => call<InVault>(`/api/works/${work}/drawings`),
  boards: () => call<{ folder: string; boards: Board[] }>('/api/boards'),
  board: (id: number, seen = '') => call<BoardFile>(`/api/boards/${id}?${query({ seen })}`),
  /** A new one or, with `copy_of`, one with what was drawn over another. */
  makeBoard: (body: { name: string } | { copy_of: number; scene: string }) => call<BoardFile>('/api/boards', 'POST', body),
  saveBoard: (body: { id: number; scene: string; revision: string; back?: boolean }) => call<BoardSaved>('/api/boards', 'PUT', body),
  outbox: () => call<Outbox>('/api/highlight-queue'),
  askZotero: () => call<Outbox>('/api/highlight-queue/permission', 'POST'),
  retryHighlights: () => call<Outbox>('/api/highlight-queue/retry', 'POST'),
  chooseHighlight: (key: string, side: 'mine' | 'theirs') => call<Outbox>(`/api/highlight-queue/${key}/choose`, 'POST', { side }),
  giveUpHighlight: (key: string) => call<Outbox>(`/api/highlight-queue/${key}`, 'DELETE'),
  note: (id: number) => call<Note>(`/api/notes/${id}`),
  /** A picture of an EPUB, or the figure of a page of a PDF, as wide as it is asked for. */
  figure: (id: number, { name, page, box, turn }: Figure, width = 1200) =>
    box ? `/api/documents/${id}/pages/${page}/figure?${new URLSearchParams([...box.map((v) => ['box', `${v}`]), ['turn', `${turn}`], ['width', `${width}`]])}` : `/api/documents/${id}/picture?${new URLSearchParams({ name })}`,
  /** Those whose caption is in each of these highlights (`h12`) and citations (`c345`). */
  captioned: (ids: string[]) => call<Record<string, Captioned>>('/api/figures', 'POST', { ids }),
  /** Says where the figure of one of them is in a PDF; without `area` it is taken off, with `more` it is one more part of it, and with `automatic` it is what the program finds. */
  setFigure: (body: { id: string; caption: [page: number, offset: number] | null; part?: number | null; more?: boolean; area?: { page: number; box: Box }; automatic?: boolean }) => call<Record<string, Captioned>>('/api/figures', 'PUT', body),
  /** A piece of a page of a PDF. */
  pagePiece: (id: number, page: number, box: Box, width: number) => `/api/documents/${id}/pages/${page}/figure?${new URLSearchParams([...box.map((v) => ['box', `${v}`]), ['width', `${width}`]])}`,
  pageImage: (id: number, page: number, width: number) => `/api/documents/${id}/pages/${page}/image?width=${width}`,
  suggestions: (work: number, q: string) => call<Suggestion[]>(`/api/works/${work}/suggestions?${query({ q })}`),
  confirmCitation: (id: number) => call<Correction>(`/api/citations/${id}/confirm`, 'POST'),
  rejectCitation: (id: number) => call<Correction>(`/api/citations/${id}/reject`, 'POST'),
  updateCitation: (id: number, body: Partial<Cited> & { everywhere: boolean }) => call<Correction>(`/api/citations/${id}`, 'PATCH', body),
  resizeCitation: (id: number, document_id: number, start: Place, end: Place) => call<Correction>(`/api/citations/${id}/passage`, 'PUT', { document_id, start, end }),
  correctNote: (id: number, wish: NoteWish) => call<Correction>(`/api/citations/${id}/note`, 'PATCH', wish),
  /** The same by the note itself, which may have no citation. */
  correctLoneNote: (id: number, wish: NoteWish) => call<Correction>(`/api/notes/${id}`, 'PATCH', wish),
  splitCitation: (id: number, at: Place | null) => call<Correction>(`/api/citations/${id}/split`, 'POST', { at }),
  mergeCitation: (id: number, other_id: number) => call<Correction>(`/api/citations/${id}/merge`, 'POST', { other_id }),
  createCitation: (work: number, body: Cited & { document_id: number; start: Place; end: Place }) => call<Correction>(`/api/works/${work}/citations`, 'POST', body),
  acceptSuggestion: (id: number, everywhere = false) => call<Correction>(`/api/opinions/${id}/accept`, 'POST', { everywhere }),
  dismissSuggestion: (id: number) => call<AiOpinions>(`/api/opinions/${id}/dismiss`, 'POST'),
  opinions: (work: number) => call<AiOpinions>(`/api/works/${work}/opinions`),
  ai: () => call<AiProgress>('/api/ai'),
  startAi: (work_id = 0) => call<AiProgress>('/api/ai/start', 'POST', { work_id }),
  /** Those of Ollama. */
  aiModels: () => call<AiModel[]>('/api/ai/models'),
  /** Those that a key of a service may use: the one just typed or, without it, the one that is saved. */
  modelsOf: (provider: string, key: string) => call<(AiModel & { label: string })[]>('/api/ai/models', 'POST', { provider, key }),
  createFromNote: (note: number, body: Partial<Cited>) => call<Correction>(`/api/notes/${note}/citations`, 'POST', body),
  checking: (work: number) => call<Checking>(`/api/works/${work}/checking`),
  sayComment: (work: number, note: number, is_comment: boolean) => call<Checking>(`/api/works/${work}/notes/${note}/comment`, 'PUT', { is_comment }),
  forgetLost: (work: number, figures: number[], comments: string[]) => call<Checking>(`/api/works/${work}/checking/forget`, 'POST', { figures, comments }),
  setClosed: (work: number, closed: boolean) => call<Checking>(`/api/works/${work}/closed`, 'PUT', { closed }),
  /** The works that were closed, by id. */
  closed: () => call<Record<number, Closed>>('/api/closed'),
  /** What was known the last time; `lookTablet` asks. */
  tablet: () => call<Tablet>('/api/tablet'),
  lookTablet: () => call<Tablet>('/api/tablet/look', 'POST'),
  tabletProgress: () => call<TabletProgress>('/api/tablet/progress'),
  startTablet: (action: TabletAction, works: number[]) => call<TabletProgress>('/api/tablet', 'POST', { action, works }),
  tabletBoards: () => call<SharedBoards>('/api/tablet/boards'),
  /** Writes in the vault: only on the user's click. */
  syncTabletBoards: () => call<SharedBoards>('/api/tablet/boards', 'POST'),
  chooseTabletBoard: (key: string, keep: boolean) => call<SharedBoards>(`/api/tablet/boards/${key}`, 'POST', { keep }),
  tabletRequests: () => call<Asked>('/api/tablet/requests'),
  bringTabletRequests: (said: object) => call<Asked>('/api/tablet/requests', 'POST', said),
  applyTabletRequests: () => call<Asked>('/api/tablet/requests/apply', 'POST'),
  chooseTabletRequest: (id: string, side: 'tablet' | 'here') => call<Asked>(`/api/tablet/requests/${id}/choose`, 'POST', { side }),
  maxqda: (collection = '') => call<Maxqda>(`/api/maxqda?${query({ collection })}`),
  maxqdaProgress: () => call<MaxqdaProgress>('/api/maxqda/progress'),
  maxqdaProjects: () => call<{ path: string; saved_at: string }[]>('/api/maxqda/projects'),
  exportMaxqda: (works: number[], unused: boolean, collection: string) => call<MaxqdaProgress>('/api/maxqda', 'POST', { works, unused, collection }),
  openMaxqda: (id: number) => call(`/api/maxqda/${id}/open`, 'POST'),
  applyMaxqda: (id: number, project: string, in_place: boolean) => call<MaxqdaApplied>(`/api/maxqda/${id}/apply`, 'POST', { project, in_place }),
  mostCited: (q: string) => call<{ total: number; sources: CitedSummary[] }>(`/api/cited?${query({ q })}`),
  /** By any of its citations. */
  citedPlace: (event: number) => call<CitedPlace>(`/api/citations/${event}/place`),
  citedWork: (event: number) => call<CitedDetail>(`/api/cited/${event}`),
  correctEverywhere: (ids: number[], cited: Partial<Cited>) => call<{ edit_id: number; citations: number; works: number; example: number }>('/api/cited', 'POST', { ids, ...cited }),
  undoCorrection: (id: number) => call<Correction>(`/api/corrections/${id}/undo`, 'POST'),
  redoCorrection: (id: number) => call<Correction>(`/api/corrections/${id}/redo`, 'POST'),

  createBundle: (name: string) => call<Bundle>('/api/bundles', 'POST', { name }),
  deleteBundle: (id: number) => call(`/api/bundles/${id}`, 'DELETE'),
  putInBundle: (id: number, work_id: number, note = '') => call<Bundle>(`/api/bundles/${id}/items`, 'PUT', { work_id, note }),
  putManyInBundle: (id: number, works: number[]) => call<Bundle>(`/api/bundles/${id}/items`, 'POST', { works }),
  removeFromBundle: (id: number, workId: number) => call<Bundle>(`/api/bundles/${id}/items/${workId}`, 'DELETE'),
  exportBundle: (id: number) => call<{ name: string; markdown: string; bibtex: string }>(`/api/bundles/${id}/export`),

  /** Those with citations, whom the maps of authors can start from. */
  citingAuthors: (scope: Scope) => call<{ id: number; name: string; cites: number; ids?: number[] }[]>(`/api/universe?${query(scope)}`),
  universe: (id: number, limit: Scope) => call<Universe>(`/api/universe/${id}?${query(limit)}`),
  shared: (a: number, b: number, limit: Scope) => call<SharedUniverse>(`/api/universe/${a}/shared/${b}?${query(limit)}`),
  ledger: (source: number, target: { thinker_id: number | null; name: string }, limit: Scope) =>
    call<Ledger>(`/api/ledger/${source}?${query({ target_thinker_id: target.thinker_id, target_author_name: target.name, ...limit })}`),
  /** The same the other way: who was cited, by the `thinker_id` of `CitesBack`, and the author they may cite back. */
  ledgerBack: (source: number, author: number, limit: Scope) => call<Ledger>(`/api/ledger/${source}?${query({ target_thinker_id: author, by_name: 'true', ...limit })}`),
  streamMemo: (body: { kind: string; source_thinker_id: number; target_thinker_id?: number | null }, on: (ev: StreamEvent) => void, signal: AbortSignal) =>
    stream('/api/memos/stream', body, on, signal),

  mapFilters: () => call<MapFilters>('/api/maps/filters'),
  mapPassages: (ids: number[]) => call<MapPassages>('/api/maps/passages', 'POST', { ids }),
  network: (scope: Scope) => call<NetworkMap>(`/api/maps/network?${query(scope)}`),
  coupling: (scope: Scope, least: number) => call<CouplingMap>(`/api/maps/coupling?${query({ ...scope, least })}`),
  groups: (scope: Scope, by: GroupBy) => call<{ groups: WorkGroup[] }>(`/api/maps/groups?${query({ ...scope, by })}`),
  apud: (scope: Scope) => call<ApudMap>(`/api/maps/apud?${query(scope)}`),
  /** The codes in the rows are those of the scope; with `each`, every code there is under them. */
  codeMatrix: (scope: Scope, by: MatrixBy, each: boolean) => call<CodeMatrix>(`/api/maps/matrix?${query({ ...scope, by, each: String(each) })}`),
  codesTogether: (scope: Scope, near: 'highlight' | 'page', each: boolean) => call<CodesTogether>(`/api/maps/together?${query({ ...scope, near, each: String(each) })}`),
  ages: (scope: Scope) => call<AgesMap>(`/api/maps/ages?${query(scope)}`),
  /** With `whole`, here and below, all the rows and not only the first. */
  crossReadings: (scope: Scope, kind: 'work' | 'primary', q: string, whole = false) => call<CrossReadings>(`/api/maps/cross?${query({ ...scope, kind, q, whole })}`),
  sources: (scope: Scope) => call<SourcesMap>(`/api/maps/sources?${query(scope)}`),
  /** With `single`, also the sources that only one work cites. */
  sourceMatrix: (scope: Scope, by: MatrixBy, single: boolean, whole = false) => call<SourceMatrix>(`/api/maps/source-matrix?${query({ ...scope, by, single, whole })}`),
  themes: (scope: Scope, by: ThemesBy, whole = false) => call<ThemesMap>(`/api/maps/themes?${query({ ...scope, by, whole })}`),
  bookMap: (work: number, by: BookBy, split: string, limit: CitationLimit) => call<BookMap>(`/api/maps/book/${work}?${query({ by, split, ...limit })}`),
  focus: (event: number) => call<FocusMap>(`/api/maps/focus/${event}`),
  focusStart: (work_id: number) => call<{ event_id: number }>(`/api/maps/focus?${query({ work_id })}`),

  currents: () => call<CurrentNode[]>('/api/currents'),
  current: (id: number) => call<CurrentDetail>(`/api/currents/${id}`),
  createCurrent: (body: { name: string; parent_id: number | null; names?: string[] }) => call<CurrentDetail>('/api/currents', 'POST', body),
  updateCurrent: (id: number, body: Partial<CurrentNode>) => call<CurrentDetail>(`/api/currents/${id}`, 'PATCH', body),
  deleteCurrent: (id: number) => call(`/api/currents/${id}`, 'DELETE'),
  addToCurrent: (id: number, names: string[]) => call<CurrentDetail>(`/api/currents/${id}/members`, 'POST', { names }),
  removeFromCurrent: (id: number, name: string) => call<CurrentDetail>(`/api/currents/${id}/members?${query({ name })}`, 'DELETE'),
  /** Cited authors with a name like this, and those with a work here. */
  findPeople: (q: string) => call<CitedPerson[]>(`/api/currents/people?${query({ q })}`),
  /** The names already joined to this one, and those near it, which may be of somebody else. */
  samePeople: (name: string) => call<{ name: string; also: string[]; near: CitedPerson[] }>(`/api/same-people?${query({ name })}`),
  comparePeople: (a: string, b: string) => call<{ a: Signed; b: Signed }>(`/api/same-people/compare?${query({ a, b })}`),
  joinPeople: (body: { a: string; b: string; shown: string }) => call<{ name: string; also: string[] }>('/api/same-people', 'POST', body),
  separatePeople: (name: string) => call(`/api/same-people?${query({ name })}`, 'DELETE'),
  suggestedPeople: (id: number) => call<CitedPerson[]>(`/api/currents/${id}/suggestions`),
  citedTogether: (scope: Scope, by: 'author' | 'work', whole = false) => call<CitedTogether>(`/api/maps/cocitation?${query({ ...scope, by, whole })}`),
  crossCurrents: (a: number, b: number, scope: Scope) => call<CurrentsCrossed>(`/api/maps/currents?${query({ ...scope, a, b })}`),

  vocabulary: (scope: Scope, kind: VocabularyKind, by: VocabularyBy, notes: boolean) => call<Vocabulary>(`/api/vocabulary?${query({ ...scope, kind, by, notes: String(notes) })}`),
  /** Puts in the list the suggestions it does not have. */
  startVocabulary: (kind: VocabularyKind) => call(`/api/vocabulary/start?${query({ kind })}`, 'POST'),
  addVocabulary: (body: { kind: VocabularyKind; name: string; variants: string[] }) => call(`/api/vocabulary`, 'POST', body),
  updateVocabulary: (id: number, body: { kind: VocabularyKind; name: string; variants: string[] }) => call(`/api/vocabulary/${id}`, 'PUT', body),
  deleteVocabulary: (id: number) => call(`/api/vocabulary/${id}`, 'DELETE'),
  /** What these ways of writing would find, before they are saved. */
  tryVocabulary: (way: string[], notes: boolean) => call<Tried>(`/api/vocabulary/try?${query({ way, notes: String(notes) })}`),
  vocabularyPassages: (id: number, work_id: number, notes: boolean) => call<VocabularyPassages>(`/api/vocabulary/${id}/passages?${query({ work_id, notes: String(notes) })}`),

  codes: () => call<CodeTree>('/api/codes'),
  createCode: (name: string) => call<CodeTree>('/api/codes', 'POST', { name }),
  /** With `children`, the colour goes also to the codes under it. */
  describeCode: (key: string, body: { color?: string; memo?: string; children?: boolean; pinned?: boolean }) => call<CodeTree>('/api/codes', 'PATCH', { key, ...body }),
  renameCode: (key: string, to: string) => call<CodeTree>('/api/codes/rename', 'POST', { key, to }),
  /** Inside another, by its path, or at the first level, with none; with `join`, they become one with it. */
  moveCodes: (keys: string[], to: string, join: boolean) => call<CodeTree>('/api/codes/move', 'POST', { keys, to, join }),
  deleteCodes: (keys: string[]) => call<CodeTree>('/api/codes/delete', 'POST', { keys }),
  undoCode: (edit: number) => call<CodeTree>(`/api/codes/undo/${edit}`, 'POST'),
  redoCode: (edit: number) => call<CodeTree>(`/api/codes/redo/${edit}`, 'POST'),
  marks: (ids: number[]) => call<CodedPassages>('/api/codes/marks', 'POST', { ids }),
  codedPassages: (question: CodeQuestion) => call<CodedPassages>('/api/codes/passages', 'POST', question),

  hypotheses: () => call<Hypothesis[]>('/api/hypotheses'),
  createHypothesis: (body: { title: string; claim: string }) => call<Hypothesis>('/api/hypotheses', 'POST', body),
  updateHypothesis: (id: number, body: Partial<Hypothesis>) => call<Hypothesis>(`/api/hypotheses/${id}`, 'PATCH', body),
  deleteHypothesis: (id: number) => call(`/api/hypotheses/${id}`, 'DELETE'),
  setEvidence: (id: number, event_id: number, side: Side | null) => call<Hypothesis>(`/api/hypotheses/${id}/evidence`, 'POST', { event_id, side }),

  /** Many highlights at once; those already there stay where they are. */
  addHighlights: (id: number, ids: number[], side: Side, origin: string) => call<{ hypothesis: Hypothesis; added: string[]; already: number }>(`/api/hypotheses/${id}/highlights`, 'POST', { ids, side, origin }),
  removeHighlights: (id: number, highlights: string[]) => call<Hypothesis>(`/api/hypotheses/${id}/highlights/remove`, 'POST', { highlights }),

  ask: (kind: AskKind, text: string, where: { collection: string } & Partial<ClaimOf>, on: (ev: StreamEvent) => void, signal: AbortSignal) => stream('/api/ask/stream', { kind, text, ...where }, on, signal),
  /** The authors, and the works of one of them or of all. */
  claimChoices: (author: string) => call<ClaimChoices>(`/api/ask/choices?${new URLSearchParams({ author })}`),
  askHistory: () => call<(Answer & { id: number; role: string })[]>('/api/ask/history'),
  clearAskHistory: () => call('/api/ask/history', 'DELETE'),

  bridge: (a: string, b: string, limit: CitationLimit, whole = false) => call<Bridge>(`/api/bridge?${query({ a, b, ...limit, whole })}`),
  coverage: (scope: Scope) => call<Coverage>(`/api/coverage?${query(scope)}`),
  gaps: (scope: Scope, whole = false) => call<Gaps>(`/api/gaps?${query({ ...scope, whole })}`),
  excerpts: (params: CodeLimit & { work_id?: number; collection?: string; q?: string; highlights: boolean; passages: boolean }) => call<Excerpts>(`/api/excerpts?${query({ ...params, highlights: String(params.highlights), passages: String(params.passages) })}`),
  /** With `cites`, the document also says what each excerpt cites. */
  exportExcerpts: async (title: string, ids: string[], cites: boolean) => (await send('/api/excerpts/export', 'POST', { title, ids, cites })).blob(),
  dissertation: () => call<Dissertation>('/api/dissertation'),
  chooseDissertation: (body: { folder?: string; order?: string[]; off?: string[]; divide?: string }) => call<Dissertation>('/api/dissertation', 'PUT', body),
  dissertationPeople: (against = 0) => call<People>(`/api/dissertation/people?${query({ against })}`),
  /** The snapshots there are, after the program keeps that of the week, if it is time. */
  snapshots: () => call<Snapshot[]>('/api/dissertation/snapshots/weekly', 'POST'),
  /** The same sums for the text of now; null when a file cannot be read. */
  snapshotNow: () => call<DaySums | null>('/api/dissertation/snapshots/now'),
  keepSnapshot: (label: string) => call<Snapshot[]>('/api/dissertation/snapshots', 'POST', { label }),
  renameSnapshot: (id: number, label: string) => call<Snapshot[]>(`/api/dissertation/snapshots/${id}`, 'PUT', { label }),
  bringSnapshots: (folder: string, on: boolean) => call<Dissertation>('/api/dissertation/snapshots/bring', 'POST', { folder, on }),
  deleteSnapshot: (id: number) => call<Snapshot[]>(`/api/dissertation/snapshots/${id}`, 'DELETE'),
  /** What is to be done in the dissertation, after the program looks for where each is in the text of now. */
  goals: () => call<Goal[]>('/api/dissertation/goals/follow', 'POST'),
  createGoal: (said: GoalSaid & { title: string }) => call<Goal[]>('/api/dissertation/goals', 'POST', said),
  changeGoal: (id: number, said: GoalSaid) => call<Goal[]>(`/api/dissertation/goals/${id}`, 'PATCH', said),
  deleteGoal: (id: number) => call<Goal[]>(`/api/dissertation/goals/${id}`, 'DELETE'),
  exportGoals: async (title: string, ids: number[]) => (await send('/api/dissertation/goals/export', 'POST', { title, ids })).blob(),
  goalParagraphs: (chapter: string, q: string) => call<{ total: number; items: GoalParagraph[] }>(`/api/dissertation/goals/paragraphs?${query({ chapter, q })}`),
  /** The paragraph that has this text, or the heading of this section. */
  goalPlace: (of: { chapter: string; text?: string; section?: string }) => call<GoalParagraph>('/api/dissertation/goals/place', 'POST', of),
  personPlaces: (key: string) => call<PersonPlace[]>(`/api/dissertation/people/places?${query({ key })}`),
  sayOfPerson: (name: string, what: 'hidden' | 'known' | 'twice' | 'added', on: boolean) => call('/api/dissertation/people', 'POST', { name, what, on }),
  dissertationWords: (kind: VocabularyKind, notes: boolean, against = 0) => call<ChapterWords>(`/api/dissertation/words?${query({ kind, notes: String(notes), against })}`),
  dissertationWordPlaces: (id: number, chapter: string, notes: boolean) => call<{ chapter: string; places: ChapterPlace[] }[]>(`/api/dissertation/words/${id}?${query({ chapter, notes: String(notes) })}`),
  dissertationThrough: (id: number, chapter: string, notes: boolean) => call<Through>(`/api/dissertation/words/${id}/through?${query({ chapter, notes: String(notes) })}`),
  dissertationSharedParagraphs: (id: number, by: string, chapter: string, notes: boolean) => call<SharedParagraph[]>(`/api/dissertation/words/${id}/through/paragraphs?${query({ by, chapter, notes: String(notes) })}`),
  throughLines: () => call<ThroughLine[]>('/api/dissertation/through-lines/follow', 'POST'),
  createLine: (said: LineSaid & { name: string }) => call<ThroughLine[]>('/api/dissertation/through-lines', 'POST', said),
  changeLine: (id: number, said: LineSaid) => call<ThroughLine[]>(`/api/dissertation/through-lines/${id}`, 'PATCH', said),
  deleteLine: (id: number) => call<ThroughLine[]>(`/api/dissertation/through-lines/${id}`, 'DELETE'),
  /** Where what the line is about is in the chapters, and which model may be asked of the roles. Asks it nothing. */
  linePassages: (id: number) => call<LinePassages>(`/api/dissertation/through-lines/${id}/passages`),
  markLine: (id: number, said: Required<Pick<LineMarkSaid, 'role' | 'place'>>) => call<ThroughLine[]>(`/api/dissertation/through-lines/${id}/marks`, 'POST', said),
  changeLineMark: (id: number, said: LineMarkSaid) => call<ThroughLine[]>(`/api/dissertation/through-lines/marks/${id}`, 'PATCH', said),
  deleteLineMark: (id: number) => call<ThroughLine[]>(`/api/dissertation/through-lines/marks/${id}`, 'DELETE'),
  /** These passages go to the model, which must be the one that the user saw. */
  suggestRoles: (id: number, model: string, places: NonNullable<LineMarkSaid['place']>[]) => call<{ suggested: number; left_out: number; lines: ThroughLine[] }>(`/api/dissertation/through-lines/${id}/suggest`, 'POST', { model, places }),
  discardSuggestions: (id: number) => call<ThroughLine[]>(`/api/dissertation/through-lines/${id}/suggestions`, 'DELETE'),
  dissertationScore: (of: ScoreOf, notes: boolean) => call<Score>(`/api/dissertation/score?${query({ of, notes: String(notes) })}`),
  dissertationScorePlaces: (of: ScoreOf, key: string, section: string, notes: boolean) => call<ChapterPlace[]>(`/api/dissertation/score/places?${query({ of, key, section, notes: String(notes) })}`),
  dissertationSupport: () => call<Support>('/api/dissertation/support'),
  dissertationBalance: () => call<Balance>('/api/dissertation/support/balance'),
  dissertationSources: (chapter: string, whole = false) => call<SourceSides>(`/api/dissertation/support/sources?${query({ chapter, whole: whole ? 'true' : '' })}`),
  dissertationCodes: (codes: CodeLimit, chapter: string) => call<UnusedCodes>(`/api/dissertation/support/codes?${query({ ...codes, chapter })}`),
  reviews: () => call<{ id: number; name: string; reviewed_at: string }[]>('/api/manuscripts'),
  review: (id: number) => call<Review>(`/api/manuscripts/${id}`),
  reviewChapter: (file: File) => { const form = new FormData(); form.set('file', file); return call<Review>('/api/manuscripts', 'POST', form); },
  dismissFinding: (id: number, key: string, dismissed: boolean) => call<string[]>(`/api/manuscripts/${id}/dismiss`, 'POST', { key, dismissed }),
  forgetReview: (id: number) => call(`/api/manuscripts/${id}`, 'DELETE'),

  zotero: () => call<ZoteroOverview>('/api/zotero'),
  zoteroItems: (q: string, collection: string) => call<{ total: number; items: ZoteroItem[] }>(`/api/zotero/items?${query({ q, collection })}`),
  zoteroImport: (body: { items?: string[]; collections?: string[]; reading_only: boolean }) => call<SyncResult>('/api/zotero/import', 'POST', body),
  measureItems: (items: string[]) => call<TextQualities>('/api/zotero/text-quality', 'POST', { items }),
  zoteroSync: () => call<SyncResult>('/api/zotero/sync', 'POST'),
  zoteroUnfollow: (key: string) => call(`/api/zotero/collections/${key}`, 'DELETE'),
  reading: () => call<Reading>('/api/reading'),
  pauseReading: (paused: boolean) => call<Reading>('/api/reading/pause', 'POST', { paused }),
  retryReading: () => call<Reading>('/api/reading/retry', 'POST'),

  importPdf: (form: FormData) =>
    call<{ work_id: number; title: string; citation_extraction: { events_created: number } }>('/api/ingest/pdf', 'POST', form),
  importBibtex: (bibtex: string) => call<{ imported_count: number }>('/api/ingest/bibtex', 'POST', { bibtex }),
  importOpenAlex: (body: { query: string; entity_type: string; max_works: number; harvest_citations: boolean }) =>
    // `citing_searched`: of how many works it is known who cites them. `problem`: why it is not known of all those asked for.
    call<{ works_added: number; citing_searched: number; citing_edges_added: number; problem: string; thinker_name: string }>('/api/ingest/openalex', 'POST', body),
  settings: () => call<Settings>('/api/settings'),
  saveSettings: (body: Partial<Settings>) => call<Settings>('/api/settings', 'POST', body),
};
