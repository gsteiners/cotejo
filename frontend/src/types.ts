import { Language, tr } from './lang';

/** Everything that has no hue of its own in a chart. */
const GREY = 'var(--color-grey)';
// One hue, further from the surface the more a source weighs: see the themes in `index.css`.
export const DEPTHS: Record<string, { label: string; color: string }> = {
  central: { label: 'Central', color: 'var(--ramp-5)' },
  substantive: { label: tr`Substantiva`, color: 'var(--ramp-4)' },
  supporting: { label: tr`De apoio`, color: 'var(--ramp-3)' },
  passing: { label: tr`De passagem`, color: 'var(--ramp-2)' },
  undetermined: { label: tr`Sem avaliação`, color: GREY },
};

/** What is cited, when it is not a work of the bibliography. */
export const SOURCE_KINDS: Record<string, { label: string }> = {
  work: { label: tr`Obra` },
  archive: { label: tr`Documento de arquivo` },
  letter: { label: tr`Carta ou ofício` },
  newspaper: { label: tr`Jornal` },
  'periodical piece': { label: tr`Texto de jornal ou revista` },
  report: { label: tr`Relatório` },
  law: { label: tr`Legislação` },
  parliament: { label: tr`Debates do parlamento` },
  'court case': { label: tr`Processo judicial` },
  diary: { label: tr`Diário ou memórias` },
  photograph: { label: tr`Fotografia` },
  map: { label: tr`Mapa ou planta` },
  painting: { label: tr`Pintura` },
  image: { label: tr`Outro documento imagético` },
};

/** The ways a document may cite, as in the profile the program makes of it. */
export const SYSTEMS: Record<string, string> = {
  footnote: tr`Notas de rodapé`,
  chapter: tr`Notas no fim do capítulo`,
  endnote: tr`Notas no fim do livro`,
  linked: tr`Notas com link`,
  author_date: tr`Autor e data no texto`,
  numeric: tr`Números entre colchetes`,
};
export const LANGUAGES: Record<string, string> = { PT: tr`português`, EN: tr`inglês`, ES: tr`espanhol`, FR: tr`francês`, DE: tr`alemão`, IT: tr`italiano` };

// Three hues that colour-blind readers can tell apart, in every theme; everything else is grey.
export const STANCES: Record<string, { label: string; color: string }> = {
  builds_on: { label: tr`Apoia-se`, color: '#338ced' },
  criticizes: { label: tr`Critica`, color: '#e76624' },
  evidence: { label: tr`Usa como fonte`, color: '#00a888' },
  comparison: { label: tr`Compara`, color: GREY },
  cites: { label: tr`Cita`, color: GREY },
};

/** The colours of Zotero, so that a highlight made here looks the same there and on the tablet. */
export const HIGHLIGHT_COLORS: Record<string, string> = {
  '#ffd400': tr`Amarelo`, '#ff6666': tr`Vermelho`, '#5fb236': tr`Verde`, '#2ea8e5': tr`Azul`, '#a28ae5': tr`Roxo`, '#e56eee': 'Magenta', '#f19837': tr`Laranja`, '#aaaaaa': tr`Cinza`,
};
/** The colours of codes, the same as in the QDA Codes plugin. */
export const CODE_COLORS: Record<string, string> = {
  '#e5484d': tr`Vermelho`, '#f76b15': tr`Laranja`, '#e8a317': tr`Âmbar`, '#30a46c': tr`Verde`, '#12a594': tr`Turquesa`, '#3b82f6': tr`Azul`, '#6366f1': tr`Índigo`, '#a855f7': tr`Roxo`, '#ec4899': tr`Rosa`, '#64748b': tr`Cinza`, '#9a6b4b': tr`Marrom`,
};
export const HIGHLIGHT_KINDS: Record<string, string> = { highlight: tr`Destaque`, underline: tr`Sublinhado`, note: tr`Nota`, image: tr`Recorte`, ink: tr`Desenho`, text: tr`Texto escrito na página` };

export const WORK_TYPES: Record<string, string> = { book: tr`Livro`, chapter: tr`Capítulo`, article: tr`Artigo`, thesis: tr`Tese`, other: tr`Outro` };

export const HYPOTHESIS_STATUS: Record<string, string> = {
  active: tr`Em aberto`,
  sharpened: tr`Refinada`,
  contested: tr`Contestada`,
  proven: tr`Confirmada`,
  killed: tr`Descartada`,
};

export const yearLabel = (year: number) => (year ? String(year) : 's.d.');
/** The number printed on the page is the one to cite; the PDF's own count is the fallback. An EPUB may only tell chapter and paragraph. */
export const pageLabel = (p: { page_num: number; printed_page?: string }) =>
  !p.printed_page ? tr`p. ${p.page_num} do PDF` : p.printed_page.includes('§') ? p.printed_page : `p. ${p.printed_page}`;

/** Opens a file in Zotero, at a page or at one of the user's own annotations. */
export const zoteroLink = (file: { zotero_key: string }, at: { page?: number; annotation?: string } = {}) => {
  const q = new URLSearchParams();
  if (at.page) q.set('page', String(at.page));
  if (at.annotation) q.set('annotation', at.annotation);
  return `zotero://open-pdf/library/items/${file.zotero_key}${q.size ? `?${q}` : ''}`;
};

export interface Author {
  id: number;
  name: string;
  /** All the records of who has many names: an address may have any of them. */
  ids?: number[];
  works: number;
  cites: number;
  cited_by: number;
}

export interface Work {
  id: number;
  bib_key: string;
  title: string;
  authors: string;
  year: number;
  venue: string;
  work_type: string;
  language: string;
  zotero_key: string;
  url: string;
  held: number;
  starred: number;
  has_file: number;
  /** 1 when only its text was read, because the user does not want its citations. */
  reading_only: number;
  declared_ref_count: number;
  extracted_ref_count: number;
  verification_status: string;
  cites: number;
  cited_by: number;
  /** The file its citations come from. */
  main_document?: number | null;
  /** Why it answers to a search. */
  found?: WorkFound;
}

/** Where the search of the library looks: everywhere, or in one place. */
export type FoundPlace = '' | 'title' | 'marks' | 'comments' | 'text' | 'notes';

/** A passage in pieces, each with whether it is what was looked for. */
export type FoundHit = { parts: [text: string, found: boolean][]; page_num: number; printed_page: string } & (
  | { kind: 'mark'; id: number; color: string; in_comment: boolean; codes: string[] }
  | { kind: 'page'; document_id: number; start: Place; end: Place; in_note: boolean }
);

export interface WorkFound {
  named: ('title' | 'author' | 'other')[];
  /** How many highlights and pages have all the words. */
  marks: number;
  pages: number;
  /** The words are in the text, but not together on a page. */
  apart: boolean;
  /** Its pages are files of an EPUB, which are chapters. */
  chapters: boolean;
  /** The title and the authors with what was looked for, if it is there. */
  title: FoundHit['parts'] | null;
  authors: FoundHit['parts'] | null;
  /** Some of the passages, for the first works, if they were asked for. */
  hits: FoundHit[];
}

export interface Citation {
  id: number;
  cited_work_id: number | null;
  cited_thinker_id: number | null;
  cited_author_name: string;
  cited_title: string;
  cited_year: number;
  cited_zotero_key: string;
  /** `work`, or the kind of primary source: see SOURCE_KINDS. */
  cited_kind: string;
  stance: string;
  engagement_depth: string;
  page_num: number;
  printed_page: string;
  document_id: number | null;
  /** Where the passage is; start_page is 0 when it was not found in the text. */
  start_page: number;
  start_pos: number;
  end_page: number;
  end_pos: number;
  note_id: number | null;
  confidence: 'high' | 'medium' | 'low';
  /** Empty while nobody has looked at it. */
  review: '' | 'confirmed' | 'corrected' | 'created';
  section_name: string;
  quote_passage: string;
  note_text: string;
  explanation: string;
  resolved: number;
}

/** A page and an offset in its text: every place in a document is one of these. */
export type Place = [page: number, offset: number];

export interface PageInfo {
  page_num: number;
  printed_page: string;
  width: number;
  height: number;
  /** Characters in its text. */
  length: number;
}

export interface OutlineEntry {
  level: number;
  title: string;
  page_num: number;
  offset: number;
}

/** How a document cites: the systems whose citations count, with how many there are of each, and those the program saw and left out. */
export interface Profile {
  language: string;
  systems: Record<string, number>;
  unused: Record<string, number>;
  /** Entries in its bibliography, and abbreviations it explains. */
  bibliography: number;
  siglas: number;
}

export interface DocumentInfo {
  id: number;
  work_id: number;
  format: string;
  is_read: boolean;
  /** Its highlights are kept in Zotero, so only a file that came from there can have them. */
  in_zotero: boolean;
  profile: Profile | null;
  pages: PageInfo[];
  outline: OutlineEntry[];
}

export interface Note {
  document_id: number;
  id: number;
  number: string;
  /** `footnote`, or one of those that are away from the foot of the page. */
  kind: string;
  text: string;
  start_page: number;
  start_pos: number;
  /** Its stretches of text: a note may go on in the following pages. */
  parts: [start: Place, end: Place][];
  marker_page: number;
  marker_start: number;
  marker_end: number;
}

export type Box = [x0: number, y0: number, x1: number, y1: number];
/** A box from the bottom of the page, as Zotero keeps it. */
export type Area = Box;

/** A picture of an EPUB. */
export interface Figure {
  /** The paragraph it comes before, by its offset in the text of the page, or its place in the line when it is `inline`. */
  at: number;
  inline: boolean;
  /** In pixels, 16 to an `em`. */
  width: number;
  height: number;
  /** What the book says that it is, or nothing. */
  alt: string;
  /** Its file inside the book, or nothing in a PDF, where it is a part of a page. */
  name: string;
  /** The page of a PDF that it is in. */
  page?: number;
  /** In a PDF, where it is there, in points, and whether it is read upwards (1) or downwards (-1). */
  box?: Box;
  turn?: number;
  /** Where its caption is in the text of the page, when it is known. In a PDF the page of the caption may be another one. */
  caption: [start: number, end: number] | null;
  caption_page?: number;
  /** Which of the areas that the user drew it is, and whether the program finds a figure by itself there too. */
  part?: number | null;
  automatic?: boolean;
}
/** The pictures whose caption is in a highlight or in a citation. */
export interface Captioned {
  document_id: number;
  figures: Figure[];
  /** The caption of a figure that the program finds and the user took off. */
  left_out: [page: number, offset: number] | null;
}

export interface PageContent {
  page_num: number;
  text: string;
  /** In a PDF, the place in the text and the box, in points, of each word. */
  words: [start: number, end: number, ...box: Box][];
  /** In an EPUB, how the text is formatted. */
  format: { title: string; marks: [start: number, end: number, kind: string][]; breaks: [offset: number, label: string][] } | null;
  /** Those of an EPUB, in their order. */
  pictures?: Figure[];
  /** The text without the running head and foot, and the notes that are taken out of it. */
  body?: [start: number, end: number];
  holes?: [start: number, end: number][];
  notes: Note[];
  highlights: { id: number; kind: string; color: string; comment: string; text: string; boxes?: Box[]; start?: number; end?: number }[];
}

export interface Undoable {
  id: number;
  action: 'confirm' | 'update' | 'resize' | 'split' | 'merge' | 'reject' | 'create' | 'note';
  at: string;
  /** In how many works it was made, and will be undone. */
  works: number;
}

/** What redoing would do in a work: the last thing that was undone there, in the citations or in the highlights, if nothing came after. */
export type Redoable = { id: number; /** In how many works it was undone, and will be redone. */ works: number } & ({ of: 'citations'; action: Undoable['action'] } | { of: 'highlights'; action: HighlightEdit['action'] });

/** What a correction, or undoing one, did to the citations of the work. */
/** What the language model read in a note and the program did not. */
export interface AiSuggestion {
  id: number;
  note_id: number;
  /** The citation it is about; none for `add`. */
  event_id: number | null;
  kind: 'fix' | 'reject' | 'add';
  cited: Partial<Cited> & { begins?: string };
}
export interface AiOpinions {
  /** Notes of the work, and how many the model has read. */
  total: number;
  read: number;
  /** Citations it read in the same way as the program. */
  agrees: number[];
  suggestions: AiSuggestion[];
}
export interface AiProgress {
  on: boolean;
  running: boolean;
  waiting: number;
  works: number;
  /** Why it stopped. */
  problem: string;
}
export interface Correction {
  ai: AiOpinions;
  changed: Citation[];
  removed: number[];
  undoable: Undoable | null;
  redoable: Redoable | null;
  /** The note as it is now, when it is a note that was corrected. */
  note_id?: number;
}

/** How the note of a citation is corrected: it is one with a neighbour, it is what was marked in the page, or what was typed. */
export type NoteWish = { join: 'before' | 'after' } | { passage: { document_id: number; start: Place; end: Place } } | { number: string; text: string };

/** A note called in a highlight and where the program read no citation. */
export interface BareNote {
  id: number;
  number: string;
  text: string;
  marker_page: number;
  marker_start: number;
  /** The user said so, or rejected what had been read in it. */
  is_comment: boolean;
}

/** When a work was closed, and why it is open again: `reopened` is empty while it stays closed. */
export interface Closed { closed_at: string; reopened: string }

/** A work to be taken to MAXQDA. `why` says what changed since the last time or, in one still open, why it is so. */
export interface MaxqdaWork { id: number; title: string; author: string; year: number; marks: number; why: string; taken_at: string; documents: string[] }
export interface MaxqdaProgress { running: boolean; done: number; total: number; doing: string; error: string }
export interface MaxqdaApplied {
  at: string;
  project: string;
  /** The project as it was before, when it was changed in its place. */
  backup: string;
  matched: number; created: number; memos_created: number; memos_preserved: number; docs_grouped: number;
  unmatched_count: number; orphans_count: number;
  up_to_date: boolean;
  left: { tipo: string; documento: string; pagina: string; codigos: string; trecho: string }[];
}
export interface MaxqdaExport {
  id: number;
  made_at: string;
  folder: string;
  /** Whether the folder still has what is needed to give the codes. */
  there: boolean;
  documents: { work_id: number; name: string; marks: number }[];
  problems: { work_id: number; title: string; what: string; highlight_id: number; text: string }[];
  /** Documents of MAXQDA to delete before importing the new ones. */
  replaced: string[];
  applied: MaxqdaApplied | null;
}
export interface Maxqda {
  new: MaxqdaWork[]; changed: MaxqdaWork[]; same: MaxqdaWork[]; open: MaxqdaWork[];
  synced_at: string;
  /** Whether the program that makes the documents is in its folder. */
  tool: boolean;
  exports: MaxqdaExport[];
  progress: MaxqdaProgress;
}

/** `here`, in the tablet; `behind`, there, with something newer in Koofr; `waiting`, only in Koofr; empty, in neither. */
export type TabletState = 'here' | 'behind' | 'waiting' | '';
export type TabletAction = 'send' | 'update' | 'remove';
export interface TabletWork { id: number; title: string; author: string; year: number; size: number; state: TabletState; /** Empty if it is not in Koofr. */ sent_at: string }
export interface TabletProgress {
  running: boolean; action: TabletAction | '';
  /** The one that is going: how many went before it, and how much of it went, from 0 to 1. */
  work: number; title: string; done: number; total: number; part: number;
  /** What came of it, when it ended. A work that had not changed is in neither. */
  error: string; sent: number[]; failed: { work: number; title: string; what: string }[];
}
export interface Tablet {
  /** Whether the program that prepares the books is in its folder. */
  tool: boolean;
  looked_at: string;
  /** When the tablet said what it has. */
  told_at: string;
  works: TabletWork[];
  /** Corrections of citations asked there that wait here. */
  asked: number;
  /** Old highlights that were said there to stay as they are, or no longer, and that is not known here yet. */
  kept: number;
  /** Figures adjusted there that are not so here yet, and those of books that are not here. */
  figures: number; figures_nowhere: number;
  /** Bytes in Koofr. */
  used: number;
  progress: TabletProgress;
}

/**
 * A board that goes to the devices: `came`, one of them changed it; `goes`, it changed here; `both`; `ask`, it was deleted in the vault and somebody
 * changed it without knowing; empty, all have the same.
 */
export interface SharedBoard { key: string; name: string; gone: boolean; state: 'came' | 'goes' | 'both' | 'ask' | ''; problem: string }
/** `ready` is false without a folder of the notes. The rest is of the last synchronising: how many were made and changed in the vault, and what did not work. */
export interface SharedBoards { ready: boolean; boards: SharedBoard[]; made?: number; changed?: number; failed?: { name: string; what: string }[]; error?: string }

interface AskedCited { author: string; title: string; year: number; kind: string }
type AskedCitation = AskedCited & { page_num: number; printed_page: string; review: Citation['review']; quote_passage: string; note_text: string };
/** A correction asked in the tablet: `ready` to be made, to `undo` as it was taken back there, to `choose` as the citation is not as it was, or of a book that is `nowhere` here. */
export interface AskedItem {
  id: string; state: 'ready' | 'undo' | 'choose' | 'nowhere'; problem: string; withdrawn: boolean; what: 'confirm' | 'reject' | 'update' | 'resize' | 'create' | 'note'; /** Of `note`: what was asked, `was` having the note as it was there. */ note: { join: 'before' | 'after' } | { number: string; text: string } | null; /** Of `resize`: what the passage said, and what it says now; of `create`, `was` is empty. */ passage: { was: string; text: string } | null;
  work_id: number | null; book: string; event_id: number | null;
  /** How many citations it is about, how many are as they were, how many are not here any more, and how many changed, with the first of them. */
  count: number; fits: number; missing: number; changed_count: number; changed: (AskedCitation & { id: number })[];
  was: AskedCitation; cited: AskedCited | null;
}
export interface AskedDone { id: string; at: string; edit_id: number; work_id: number; book: string; what: AskedItem['what']; count: number; event_id: number | null; was: AskedCitation; now: AskedCitation | null }
export interface Asked { /** When the tablet wrote them. */ at: string; items: AskedItem[]; done: AskedDone[]; /** As in `Tablet`. */ kept: number; figures: number; figures_nowhere: number; applied?: number; /** How many old highlights that changed. */ reviewed?: number; /** How many figures were adjusted, and how many have a caption that is not in the text any more. */ framed?: number; unplaced?: number }

/** What there is to check in the highlights of a work, by the id of each highlight. */
export interface Checking {
  marks: Record<number, { citations: number[]; missed: number[] }>;
  /** Highlights whose passage is not in the text the citations were read from. */
  unplaced: number[];
  notes: BareNote[];
  /** What the user said of figures and of notes that are not in the text any more: the caption of each figure with the ids of its areas, and `drawn` when it was not taken off. */
  lost: { figures: { ids: number[]; page: number; text: string; drawn: boolean }[]; comments: { key: string; number: string }[] };
  /** What is missing to close it: highlights without a code, citations not checked in those that have one, changes Zotero has not received. */
  closing: Closed & { marks: number; uncoded: number[]; pending: number[]; unsent: number; reading: boolean };
}

export interface Cited {
  cited_work_id: number | null;
  cited_author_name: string;
  cited_title: string;
  cited_year: number;
  cited_zotero_key: string;
  cited_kind?: string;
  stance?: string;
  engagement_depth?: string;
}

export interface Suggestion {
  work_id: number | null;
  zotero_key: string;
  title: string;
  year: number;
  author: string;
  source: 'acervo' | 'obra' | 'zotero';
}

export interface WorkFile {
  id: number;
  source: 'upload' | 'zotero';
  zotero_key: string;
  format: string;
  is_main: number;
  status: 'pending' | 'reading' | 'read' | 'error' | 'stored';
  error: string;
  name: string;
  found: boolean;
}

export interface Highlight {
  id: number;
  document_id: number;
  zotero_key: string;
  kind: string;
  text: string;
  comment: string;
  color: string;
  page_num: number;
  page_label: string;
  sort_index: string;
  /** Of a crop: its rectangle in the coordinates of the file, which changes with it. */
  area: Area | null;
  tags: string[];
  /** It is inside the PDF file, made by another program, and Zotero does not let it be changed. */
  embedded: number;
  /** Where it stands for who goes over the old ones: made since the new readings began, still to go over, gone over, or inside the PDF. Empty while the user has not said when they began. */
  review: '' | 'new' | 'todo' | 'done' | 'inside';
  /** The user went over it and left it as it is. */
  kept: number;
  /** Zotero has not received it as it is here. */
  waiting: number;
}

export interface HighlightEdit {
  id: number;
  action: 'create' | 'update' | 'delete' | 'code' | 'join' | 'essential' | 'review' | 'text';
  at: string;
}

/** The highlights from before the new readings, which began on the day `since`: in each work, how many are still to go over and how many are inside a PDF. `looking`, how many PDFs are still to be looked inside. */
export interface OldHighlights { since: string; works: Record<number, { todo: number; inside: number }>; looking: number }

/** What a change did: a key that is not among the changed ones is of a highlight that was deleted. */
export interface HighlightChange {
  changed: Highlight[];
  keys: string[];
  undoable: HighlightEdit | null;
  redoable: Redoable | null;
}

/** A highlight whose text is not that of the PDF. */
export interface StaleText {
  id: number;
  page_num: number;
  color: string;
  /** Its text and that of the PDF, in stretches: whether the other has it too. */
  was: [string, boolean][];
  now: [string, boolean][];
  /** Only spaces, hyphens, signs or the numbers of the notes are different. */
  small: boolean;
  /** Why it is not to change unless the user says so: they wrote it, may have written it, or the lengths are too different. */
  doubt: '' | 'edited' | 'unknown' | 'length';
}
export interface StaleTexts { changed: StaleText[]; same: number }

/** Highlights that look like pieces of one, in the order of the text. */
export interface JoinGroup {
  ids: number[];
  document_id: number;
  page_num: number;
  color: string;
  pieces: string[];
  /** A sentence is cut between two of them. */
  cut: boolean;
}

export interface Code {
  key: string;
  /** `theme/subtheme`, as the user wrote it. */
  path: string;
  color: string;
  memo: string;
  /** Highlights with this very code, with it or one under it, and in works of Zotero that are not here. */
  own: number;
  total: number;
  elsewhere: number;
  /** In how many works the `total` is, and how many of them are in the work that has most. */
  works: number;
  most: number;
}
export interface CodeTree {
  /** In order, each after the one it is under. */
  codes: Code[];
  pinned: string[];
  recent: string[];
  undoable: { id: number; action: 'create' | 'describe' | 'rename' | 'join' | 'delete'; label: string; at: string } | null;
  redoable: CodeTree['undoable'];
  synced: boolean;
  /** The code that was just made or changed. */
  key: string;
}
export interface CodeQuestion extends Scope { every: string[]; some: string[]; none: string[]; branch: boolean; work_id?: number }
export interface CodedPassages {
  total: number;
  groups: { work: MapWork; total: number; items: (Omit<Excerpt, 'tags'> & { codes: string[] })[] }[];
  /** In how many currents of the first level the works are, and how many are in none. Null without currents, or with one chosen in the filter; it only comes in the search by codes. */
  currents?: { count: number; without: number } | null;
}

interface HighlightVersion { text: string; area: Area | null; comment: string; color: string; kind: string; tags: string[] }

/** The changes in the highlights that go to Zotero. */
/** The note written here. `there`, Zotero already has it; `clash`, how it is there, when both sides changed it. */
export interface MyNote {
  key: string;
  html: string;
  /** It has something, made in Zotero, that the editor here would lose. */
  locked: boolean;
  revision: number;
  there: boolean;
  waiting: boolean;
  clash: { gone: boolean; html: string } | null;
  problem: string;
}
export interface ReadingNotes {
  in_zotero: boolean;
  /** Why the notes could not be read there. */
  error: string;
  mine: MyNote | null;
  /** Those made in Zotero, only to be seen. `modified` is in UTC. */
  others: { key: string; title: string; modified: string; html: string; /** Another reading note of the work, as each device may have begun one. */ reading: boolean }[];
}

export interface Outbox {
  waiting: number;
  /** The reading notes on their way, and those the user must settle. */
  notes: { waiting: number; stuck: { key: string; problem: string; work_id: number | null; title: string }[] };
  /** Whether codes, besides those on highlights, wait too. */
  codes: boolean;
  state: 'ready' | 'closed' | 'disabled' | 'permission' | 'error';
  message: string;
  /** What the user must settle: both sides changed it, or Zotero refused it. None on a side means deleted there. */
  stuck: {
    key: string;
    highlight_id: number | null;
    work_id: number | null;
    title: string;
    problem: string;
    text: string;
    both: boolean;
    mine: HighlightVersion | null;
    theirs: HighlightVersion | null;
    clashes: ('passage' | 'kind' | 'color' | 'comment')[];
  }[];
}

export interface BookSearch {
  total: number;
  hits: { start: Place; end: Place; page_num: number; printed_page: string; before: string; match: string; after: string }[];
}

export interface WorkDetail extends Work {
  doi: string;
  people: { id: number | null; name: string; role: string }[];
  documents: WorkFile[];
  citations: Citation[];
  undoable: Undoable | null;
  ai: AiOpinions;
  /** Picked by chance, to measure how well the program reads. */
  sample: { ids: number[]; done: number; total: number };
  cited_in: { id: number; work_id: number; title: string; year: number; page_num: number; printed_page: string; quote_passage: string }[];
}

export interface Bundle {
  id: number;
  name: string;
  description: string;
  items: (Work & { note: string })[];
}

/** A collection of Zotero; `works` counts those of the collections inside it too. */
export interface Collection { key: string; name: string; level: number; works: number }

/** The program itself. `closable`: it was opened with no terminal, and is closed from the screen. `lost_port` is the usual one, when another program has it. */
export interface Program { version: string; folder: string; closable: boolean; lost_port: number | null }

/** A new version, if `version` is not null. Only what came in a package (`installed`) looks for one, and `able` is whether it can install it from here. */
export interface Update {
  installed: boolean;
  /** Whether it looks for one each day. */
  on: boolean;
  looked_at: string | null;
  version: string | null;
  notes: string;
  size: number;
  able: boolean;
  page: string;
  /** `shown`: the package is open in the program that the system has for it. */
  state: '' | 'downloading' | 'ready' | 'installing' | 'shown';
  done: number;
  total: number;
  problem: string;
}

export interface Bootstrap {
  /** That of the program. A server from before there were two says nothing, and is in Portuguese. */
  language?: Language;
  /** Where the program runs, for the instructions that are of each. A server from before there were two says nothing, and is on Windows. */
  system?: 'windows' | 'linux';
  /** The program was changed since the server started. A server from before this was told says nothing. */
  outdated?: boolean;
  counts: { works: number; held: number; citations: number; hypotheses: number };
  /** Of the collection asked for. */
  in_focus: { key: string; works: number; citations: number } | null;
  /** Those with works, each after the one it is in. */
  collections: Collection[];
  authors: Author[];
  /** Another whenever two names are joined or separated, and empty with none joined (`components/SamePerson.tsx`). */
  people: string;
  bundles: Bundle[];
  ai: boolean;
  /** Whether there is a folder for the notes in Obsidian. */
  obsidian?: boolean;
}

export interface Memo {
  id: number;
  title: string;
  content_markdown: string;
  model_used: string;
  updated_at: string;
}

/**
 * Whether who an author cites has cited the author back, in `works` of theirs that were read. `earlier` of these are older than all of the
 * author's; `listed` are only in the final bibliography; `outside`, they do cite, but nothing passes the filters. None: it is not known.
 */
export interface CitesBack { thinker_id: number; events: number; listed: number; works: number; earlier: number; outside: boolean }

export interface UniverseNode {
  key: string;
  thinker_id: number | null;
  name: string;
  events: number;
  texts_count: number;
  works_cited: number;
  first_year: number;
  deepest_engagement: string;
  stances: Record<string, number>;
  dominant_stance: string;
  top_work_title: string;
  /** The other names of who has many. */
  also?: string[];
  /** Only in the list of who an author cites. */
  back?: CitesBack | null;
}

export interface Universe {
  thinker: { id: number; name: string };
  /** `shown_persons` are the first ones of `nodes`. After them come, of the others, only those of whom `back` is known. */
  summary: { total_events: number; checked_events: number; total_references: number; total_persons: number; shown_persons: number; texts_held: number };
  nodes: UniverseNode[];
  essay: Memo | null;
}

export interface SharedPerson {
  key: string;
  thinker_id: number | null;
  name: string;
  a_events: number;
  a_depth: string;
  b_events: number;
  b_depth: string;
  min_events: number;
  log_ratio: number;
}

export interface SharedUniverse {
  thinker_a: { id: number; name: string };
  thinker_b: { id: number; name: string };
  summary_a: Universe['summary'];
  summary_b: Universe['summary'];
  cross_citations: { a_cites_b_events: number; b_cites_a_events: number };
  jaccard: { persons_pct: number; shared_persons_total: number };
  same_works: boolean;
  only_a: UniverseNode[];
  only_b: UniverseNode[];
  shared_persons: SharedPerson[];
  essay: Memo | null;
}

export interface Ledger {
  source: { id: number; name: string };
  target_name: string;
  total_events: number;
  /** How many of these are only in the final bibliography. */
  listed: number;
  texts: {
    work_id: number;
    title: string;
    year: number;
    events: { id: number; cited_title: string; cited_year: number; stance: string; page_num: number; printed_page: string; quote_passage: string; explanation: string }[];
  }[];
  /** Of the other way. */
  cited_back: CitesBack | null;
  /** Of this one, when it is the way back, with the works that were read. */
  answer: CitesBack | null;
  read: { id: number; title: string; year: number }[];
  memo: Memo | null;
}

export interface AuthorDetail {
  id: number;
  name: string;
  /** The names that the user joined to this one, and the ways of writing them that came along, as with initials. */
  also: string[];
  alike: string[];
  affiliation: string;
  works: Work[];
  coauthors: { id: number | null; name: string; works: number }[];
  currents: { id: number; name: string; color: string }[];
  most_cited: UniverseNode[];
  /** `named` is how the work writes the name, to look for it there. */
  cited_in: { work_id: number; title: string; year: number; citations: number; named: string }[];
  memos: Memo[];
}

export interface CurrentNode {
  id: number;
  name: string;
  description: string;
  color: string;
  parent_id: number | null;
  authors: number;
  children: CurrentNode[];
}

export interface CurrentDetail extends Omit<CurrentNode, 'authors' | 'children'> {
  /** Without an `id` are those who are only cited, with no work here. `works` are the ones that cite them. */
  members: { id: number | null; name: string; school_id: number; school_name: string; works: number; citations: number }[];
  citing_works: { work_id: number; title: string; year: number; citations: number }[];
}

/** An author there is to put in a current, and how many works cite them; in a suggestion, `with_it` of these also cite the current. */
/** What there is under a name: the works here, the first of those that are cited, and how many citations, in how many works. */
export interface Signed {
  name: string;
  names: string[];
  here: MapWork[];
  cited: { title: string; year: number; works: number; citations: number }[];
  all_cited: number;
  works: number;
  citations: number;
}
export interface CitedPerson { name: string; works: number; citations: number; with_it?: number }

/** Which works cite two currents: `sides` has whom each cites of the first and of the second. */
export interface CurrentsCrossed {
  currents: { id: number; name: string; authors: number; uncited: string[] }[];
  /** They are in both currents, and stay out. */
  in_both: string[];
  read: number;
  works: (MapWork & {
    sides: { name: string; sources: { key: string; title: string; year: number; ids: number[] }[] }[][];
    /** Whether the author of the work is in each of them. */
    wrote: boolean[];
    /** The pages, or the notes, that cite both, and in how many of them one note does. */
    near: { places: number; same_note: number; ids: number[] };
  })[];
  reviewed: Reviewed;
}

export interface Evidence {
  /** Null for a highlight. */
  event_id: number | null;
  /** The key of a highlight in Zotero, its id here while it is there, and the code or codes it was found by. */
  highlight?: string;
  highlight_id?: number | null;
  origin?: string;
  comment?: string;
  work_id: number;
  title: string;
  year: number;
  page_num: number;
  printed_page: string;
  quote: string;
}

export type Side = 'supports' | 'contradicts';

export interface Hypothesis {
  id: number;
  code: string;
  title: string;
  claim: string;
  falsification_criterion: string;
  competing_explanations: string;
  status: string;
  kill_reason: string;
  supports: Evidence[];
  contradicts: Evidence[];
}

export interface Passage extends Omit<Evidence, 'event_id'> {
  /** None for a page found by its words, which has no citation. */
  event_id: number | null;
  section_name: string;
  cited: { author: string; title: string }[];
  /** The page the user named, whole. These come first. */
  indicated?: boolean;
}

/** Whose a claim is. An author or a work wins over the collection in focus. */
export interface ClaimOf { author: string; work_id: number | null; page: string }
export interface ClaimChoices { authors: string[]; works: { id: number; title: string; year: number; author: string }[]; problem: string }

/** Where a citation leads in the work it cites. */
export interface CitedPlace {
  work_id: number;
  /** The file `page_num` is of. */
  document_id: number | null;
  /** As the citation says it. */
  page: string;
  /** 0 when the Reader cannot go to it. */
  page_num: number;
  /** Why it cannot, or that it did, and whether the edition is another. */
  remarks: string[];
}

export interface Answer {
  text: string;
  model_used: string;
  passages: Passage[];
  /** The name of the collection it was looked for in; empty for all the library. */
  collection?: string;
  /** The author or the work it was looked for in, when one was chosen. */
  only?: string;
  /** Why a page that was named is not among the passages. */
  remarks?: string[];
  /** Only in the answers of before, which also listed works without a passage. */
  works?: { work_id: number; title: string; year: number; excerpt: string }[];
}

export interface StreamEvent extends Partial<Answer> {
  type: 'step' | 'heartbeat' | 'text_delta' | 'done' | 'error';
  title?: string;
  status?: string;
  detail?: string;
  delta?: string;
  seconds?: number;
}

export interface ZoteroCollection {
  key: string;
  name: string;
  parent_key: string | null;
  items: number;
}

export interface ZoteroOverview {
  folder: string;
  items: number;
  collections: ZoteroCollection[];
  followed: { key: string; name: string; reading_only: number }[];
  synced_at: string;
}

export interface ZoteroItem {
  key: string;
  title: string;
  authors: string;
  year: number;
  work_type: string;
  bib_key: string;
  tags: string[];
  formats: string[];
  work_id: number | null;
}

interface Named { work_id: number; title: string }

export interface SyncResult {
  added: Named[];
  updated: (Named & { changes: string[] })[];
  unchanged: number;
  gone: Named[];
}

/** The queue that reads the citations of each file. */
export interface Reading {
  paused: boolean;
  reading: string;
  waiting: number;
  read: number;
  errors: (Named & { id: number; path: string; error: string })[];
  missing: (Named & { id: number; path: string })[];
}

export interface AiModel {
  name: string;
  /** Whether it reads pictures. */
  sees: boolean;
}

export interface Settings {
  /** Empty until the program is first opened. */
  language: Language | '';
  /** The model of the texts: `none`, `ollama`, `claude`, `gemini` or `openai`. */
  llm_provider: string;
  llm_model: string;
  /** That of the pictures: as above, or `same`. */
  vision_provider: string;
  vision_model: string;
  /** Of these, of `deepl_key` and of `openalex_key`: sent when it is typed; what comes is only `1`, when there is one. */
  claude_key: string;
  gemini_key: string;
  openai_key: string;
  ollama_base_url: string;
  /** `1` when Ollama is opened with the program. */
  ollama_start: string;
  /** `1` when the model also reads the notes. */
  ai_review: string;
  /** What translates in the Reader: `none`, `ollama` or `deepl`. */
  translator: string;
  translator_model: string;
  /** What it translates into; empty, the language of the interface. */
  translator_target: string;
  deepl_key: string;
  openalex_key: string;
  zotero_dir: string;
  zotero_attachments: string;
  /** Where the notes of the works go, in a vault of Obsidian; empty when there is none. */
  obsidian_dir: string;
  /** `1` when the text of the PDFs is measured by itself, and `0` when it is not. */
  text_quality: string;
  /** `1` when an installed program looks for new versions each day, and `0` when it does not. */
  updates: string;
  /** Where the languages of Tesseract are; empty, where its installer puts them. */
  tessdata_dir: string;
}

/** `notes`: only they are bad. `digital`: it was never on paper, and there is nothing to compare. */
export type TextState = 'good' | 'notes' | 'fair' | 'bad' | 'none' | 'digital';

/** How much the text of a PDF agrees with its pictures, from 0 to 1. */
export interface TextQuality {
  /** Empty when it could not be measured, and `problem` says why. */
  state: TextState | '';
  score?: number | null;
  notes?: number | null;
  pages: { page_num: number; printed_page: string; score: number; notes: boolean }[];
  problem: string;
}

export interface TextQualities {
  on: boolean;
  /** Why nothing can be measured. */
  problem: string;
  /** Of Tesseract, as it calls them: `por`, `eng`… */
  languages: string[];
  folder: string;
  measuring: string;
  waiting: number;
  running: boolean;
  /** The items of Zotero, and the works, still in the queue. */
  queue: string[];
  queued_works: number[];
  works: Record<number, TextQuality>;
  /** By their keys in Zotero, those the user asked about. */
  items: Record<string, TextQuality>;
  by_page: Record<number, PagesOfWork>;
}

/** The comparing of all the pages of a work with their pictures. */
export interface PageCheck {
  state: 'waiting' | 'working' | 'done' | 'failed';
  paused: boolean;
  problem: string;
  ended_at: string;
  /** 0 until the file is opened. */
  pages: number;
  done: number;
  seconds_left: number | null;
  /** It waits for a text that is being done again. */
  held: boolean;
  bad: number;
  fair: number;
  /** Those that could not be compared. */
  left_out: number;
}

/** `seem_bad`: by their words alone or, once compared, by their pictures. */
export interface PagesOfWork { seem_bad: { page_num: number; printed_page: string }[]; check: PageCheck | null }

export interface PageQuality {
  page_num: number;
  printed_page: string;
  /** How much its text agrees with its picture, from 0 to 1. */
  score: number | null;
  /** There is no score. */
  why: '' | 'digital' | 'few' | 'unsure' | 'failed';
  checked: boolean;
  seems_bad: boolean;
}

export interface PagesByQuality { title: string; document_id: number; pages: PageQuality[]; check: PageCheck | null }

/** Parts of the words that match the pictures: in the pages measured, in those of notes among them, and in all, as the reader that writes nothing reads them. */
interface Agreement { score: number | null; notes: number | null; all: number | null }

interface TextCites { citations: number; sure: number; notes: number; called: number }

export interface PageName { page_num: number; printed_page: string }

/** The copy of a PDF with its text done again. */
export interface RescanResult {
  pages: number;
  redone: number;
  size: number;
  changes: number;
  doubts: number;
  /** Numbers of notes in the text. */
  called: number;
  before: Agreement;
  after: Agreement;
  judge: 'model' | 'windows' | '';
  /** Those whose new text came out worse, and that stayed as they were, and those that could not be done; not in a result of before this was looked at. */
  worse?: PageName[];
  left?: PageName[];
  marks: number;
  marks_placed: number;
  /** What the citation engine finds in the original and in the copy; none in a work that is only read. `missing` are the notes called nowhere, and the pages between which their numbers should be. */
  cites: { before: TextCites; after: TextCites & { missing: { number: number; page: number; first: number; last: number }[] } } | null;
}

/** Where a doubt is: in a highlight, in a citation, against what the others read, or none of these. */
export type DoubtGroup = 'mark' | 'cited' | 'against' | 'other';

export interface Doubt {
  id: string;
  page_num: number;
  boxes: Box[];
  text: string;
  /** Another reader saw there the number of a note: the word, and that number. */
  note: [text: string, number: number] | null;
  /** What would be written if another reader was right. */
  options: string[];
  model: string;
  windows: string;
  group: DoubtGroup;
  /** What the user said of it. */
  fix: number | null;
}

/** What the user said of some words of the copy. */
export interface TextFix {
  id: number;
  page_num: number;
  boxes: Box[];
  was: string;
  text: string;
  /** The number of the note called after them; 0, none. */
  note: number;
  /** They are right as they were. */
  kept: boolean;
  /** The text was done again, and there is no such place any more. */
  lost: boolean;
}

export interface TextCheck {
  title: string;
  document_id: number;
  result: RescanResult;
  pages: [num: number, printed: string, width: number, height: number][];
  /** The pages whose text is new; the others have that of before. */
  redone: number[];
  doubts: Doubt[];
  fixes: TextFix[];
  /** The pages in which the copy does not have yet what the user said. */
  behind: number;
  /** Whether the PDF in Zotero is already one of these copies, and the pages in which it does not have yet what the user said. */
  in_place: boolean;
  unsent: number;
  marks: number;
}

/** After saying something of a page, or taking it back: all that was said of it, and of each of its doubts. */
export interface TextAnswer { page_num: number; fix: number | null; fixes: TextFix[]; behind: number; unsent: number; doubts: Record<string, number | null> }

export interface TextWord { row: number; box: Box; text: string; note: number; changed: boolean; doubt: boolean; fix: number | null }
export interface CheckedPage { page_num: number; /** Without this, its words are those of before, and are only seen. */ redone: boolean; words: TextWord[]; fixes: TextFix[] }

/** What the Reader selects, in the copy. */
export interface SelectedWords { redone: boolean; words: TextWord[] }
/** `offered`: the text of the PDF can be corrected, or done again, as it was not born with it. `in_place`: the file is already a copy of ours. */
export interface WaitingTexts { offered: boolean; in_place: boolean; waiting: TextFix[] }

export interface TextMark {
  id: number;
  page_num: number;
  color: string;
  embedded: boolean;
  /** The text of now and that of the copy, in stretches: whether the other has it too. */
  was: [string, boolean][];
  now: [string, boolean][];
  places: { page_num: number; box: Box }[];
}
export interface TextMarks { changed: TextMark[]; same: number }

export interface Rescan {
  title: string;
  /** The one of Ollama that reads the pages too; empty when there is none. */
  model: string;
  /** `refused`: it cannot be done, or was not worth it. `failed`: it may go on from where it stopped. */
  state: 'waiting' | 'working' | 'ready' | 'refused' | 'failed';
  paused: boolean;
  problem: string;
  /** Only some pages were asked for. */
  chosen: boolean;
  /** How many are done again in the copy that was accepted, which stays while others are asked for. */
  copied: number;
  doing: '' | 'looking' | 'reading' | 'building' | 'checking' | 'counting';
  pages: number;
  done: number;
  seconds_left: number | null;
  /** Whether that comes from the pages already read, and not from what is usual. */
  measured: boolean;
  /** How many things the user said of its words. */
  fixes: number;
  /** The pages in which the copy that is in Zotero does not have them yet. */
  unsent: number;
  /** The file is another one since the copy was made. */
  outdated: boolean;
  /** The file in the library is this copy. */
  in_place: boolean;
  result: RescanResult | null;
}

/** The steps of putting a copy in the place of the PDF of Zotero and, with `back`, of bringing the original again. */
export type ExchangeStep = 'preparing' | 'keeping' | 'placing' | 'replacing' | 'reading' | 'back_placing' | 'back_replacing' | 'back_reading';
export interface Exchange {
  /** Empty when nothing is being done. */
  state: ExchangeStep | '';
  running: boolean;
  /** It stopped there, and may go on. */
  halfway: boolean;
  back: boolean;
  /** Why the last one, or the last return, was not made. */
  problem: string;
  /** The one in force. Without `kept` it cannot be undone: the user deleted the original. */
  done: { at: string; size: number; kept: boolean } | null;
}
/** What there is to know before the last click. With `blocks`, it cannot be done. */
export interface ExchangeLook { back: boolean; /** The PDF in Zotero is already a copy of ours. */ again: boolean; title: string; file: string; size: number; new_size: number; blocks: { id: string; message: string }[]; warnings: { id: string; message: string }[] }
export interface Originals {
  folder: string;
  size: number;
  /** `needed`: without it, the exchange cannot be undone, nor the text corrected. `work_id` is null when the work is not here any more. */
  items: { id: number; title: string; work_id: number | null; at: string; size: number; needed: boolean; busy: boolean }[];
}

export interface Rescans {
  problem: string;
  running: boolean;
  works: Record<number, Rescan>;
  exchanges: Record<number, Exchange>;
}

export interface RescanOffer {
  problem: string;
  windows: boolean;
  /** Empty when there is none that reads pictures. */
  model: string;
  /** Who gets the pictures of the pages; empty when the model is on this computer. */
  service: string;
  pages: number;
  size: number;
  /** How long each page takes. */
  page_seconds: number;
  page_seconds_with_model: number;
  /** And, whatever is read, the comparing of the whole copy with the original. */
  rest_seconds: number;
  /** The pages that seem bad, those that the copy has already, and those that were asked for and could not be done yet. */
  bad: number[];
  done: number[];
  asked: number[];
  printed: Record<number, string>;
}

export interface ObsidianMark {
  id: number;
  zotero_key: string;
  text: string;
  comment: string;
  color: string;
  codes: string[];
  /** The page to cite, as it is to be shown. */
  page: string;
  essential: boolean;
  embedded: boolean;
  review: Highlight['review'];
  area: Area | null;
  /** It is in the note. */
  there: boolean;
  /** It goes in the note when nobody says otherwise, as it is essential or has a code or a comment. */
  usual: boolean;
  /** What to begin with: those that are there, and the usual ones the user did not leave out before. */
  chosen: boolean;
}
export interface ObsidianPlace { name: string; place: string; url: string }
export interface ObsidianNote {
  note: ObsidianPlace | null;
  folder: string;
  /** Other notes with the marks of this work. */
  others: string[];
  /** Passages in the note whose highlights no longer exist. */
  gone: number;
  reading_note: boolean;
  with_note: boolean;
  marks: ObsidianMark[];
}
/**
 * `ask` is what stopped it: what would be lost of what was changed between the marks. Of the pictures of the crops, `left` are those that are
 * not in the note any more and were not deleted, `kept` those the user changed, which are not written again, and `missing` how many could
 * not be drawn.
 */
export interface ObsidianWritten { note: ObsidianPlace; wrote: boolean; ask: { seen: string; lost: string[] } | null; left: ObsidianPlace[]; kept: ObsidianPlace[]; missing: number }

/** A drawing made here, in the vault. */
export interface Board extends ObsidianPlace { id: number }
/** As it is in its file, whose digest is `revision`; `scene` is null when it is still the one that was seen. `behind`: who wrote it did not have that one. */
export interface BoardFile extends Board { revision: string; scene: string | null; behind: boolean }
/**
 * What was written when the file had changed in Obsidian: both versions in one. `theirs` is what the file had, and the numbers are of what came
 * from there, of the texts that are now twice and of what one side had deleted and stays.
 */
export interface BoardJoined { scene: string; theirs: string; came: number; changed: number; gone: number; twice: number; kept: number }
/** `ask` is why nothing was written: the file is not there, is not a drawing or, when undoing, is not what was written. */
export interface BoardSaved { revision: string; ask: '' | 'changed' | 'gone' | 'broken'; joined: BoardJoined | null }

/**
 * The drawings and notes of the vault where the highlights of a work are, and by the key of each highlight, which of the `files` and what
 * goes after `#^` to open them at that place, if anything.
 */
export interface InVault { files: (ObsidianPlace & { drawing: boolean })[]; marks: Record<string, [file: number, at: string][]> }

/** With one or a few words comes the translation of their sentence too. */
export interface Translation { text: string; translation: string; sentence: string; source: string; target: string; engine: string }

export type AskKind = 'question' | 'claim' | 'hypothesis';

/** Only what has some of these codes or, with `match`, all of them. A code stands also for those under it. */
export interface CodeLimit { code?: string[]; match?: 'and' }
/** Which citations count: of the codes, only those the user has checked, only those with a stance (see STANCES). */
export interface CitationLimit extends CodeLimit { reviewed?: boolean; stance?: string }
/** What a map can be limited to; empty values do not count. */
export interface Scope extends CitationLimit { collection?: string; current?: number; year_from?: number; year_to?: number }

export interface MapFilters {
  collections: Collection[];
  currents: CurrentNode[];
  years: [from: number, to: number];
}

export interface MapWork {
  id: number;
  title: string;
  year: number;
  /** The first of its authors. */
  author: string;
}

/** A citation as the maps show it. */
/** How many of the citations of a map the user has reviewed. */
export interface Reviewed { citations: number; checked: number }

export interface MapPassage {
  id: number;
  work_id: number;
  cited_author_name: string;
  cited_title: string;
  cited_year: number;
  cited_kind: string;
  stance: string;
  page_num: number;
  printed_page: string;
  section_name: string;
  quote_passage: string;
  context_before: string;
  context_after: string;
  note_text: string;
  review: Citation['review'];
}

export interface MapPassages {
  works: MapWork[];
  passages: MapPassage[];
}

export interface NetworkMap {
  nodes: (MapWork & { was_read: number; cites: number; cited_by: number })[];
  edges: { source: number; target: number; ids: number[]; stances: Record<string, number> }[];
  reviewed: Reviewed;
}

/** Which works cite the same works. Only the pairs with enough in common, and what they share. */
export interface CouplingMap {
  /** `references` is how many works each cites, and `coupled` with how many others it is tied. */
  nodes: (NetworkMap['nodes'][number] & { references: number; coupled: number })[];
  sources: { key: string; author: string; title: string; year: number; by_work: { work: number; ids: number[] }[] }[];
  /** `shared` are positions in `sources`. */
  edges: { source: number; target: number; shared: number[] }[];
  /** The most that two works have in common, whatever the least asked for. */
  most: number;
  reviewed: Reviewed;
}

export type GroupBy = 'collection' | 'current';
/** Works together: by collection or current. The key is empty for those in none; `more` is whether there are others inside it. */
export interface WorkGroup { key: string; label: string; works: number[]; more: boolean }

/** `library`, with its file; `record`, here without it; `zotero`; or nowhere. */
export type Whereabouts = 'library' | 'record' | 'zotero' | '';
export interface ApudSource { key: string; kind: string; author: string; title: string; year: number; where: Whereabouts; work_id: number | null; zotero_key: string }
/** What is cited through another work. A pair points at its original and its intermediary by position. */
export interface ApudMap {
  total: number;
  originals: ApudSource[];
  vias: ApudSource[];
  pairs: { original: number; via: number; works: number[]; ids: number[] }[];
  /** Those that cite. */
  works: MapWork[];
  reviewed: Reviewed;
}

/** The words and places counted in the text of the works. */
export type VocabularyKind = 'term' | 'place';
export type VocabularyBy = 'work' | GroupBy;
interface Form { form: string; count: number }
export interface VocabularyEntry {
  id: number;
  name: string;
  /** The ways it is written. */
  variants: string[];
  /** By the id of the work; those without it are not here. */
  counts: Record<number, number>;
  forms: Form[];
}
export interface Vocabulary {
  works: (MapWork & { words: number })[];
  columns: WorkGroup[];
  rows: VocabularyEntry[];
  /** How many works have no text to count. */
  unread: number;
}
export interface Tried { total: number; works: number; forms: Form[]; all_forms: number }
export interface VocabularyPassages {
  total: number;
  hits: { start: Place; end: Place; page_num: number; printed_page: string; in_note: boolean; before: string; match: string; after: string }[];
}

/** The tables of codes count highlights, and `marks` are their ids. */
export type MatrixBy = 'work' | GroupBy;
export interface CodeMatrix {
  highlights: number;
  works: MapWork[];
  columns: (WorkGroup & { highlights: number })[];
  /** `share` is of the coded highlights of the column. */
  rows: { key: string; marks: number[]; cells: { column: number; marks: number[]; share: number }[] }[];
}
interface CodeCount { key: string; count: number; marks: number[] }
export interface CodesTogether {
  highlights: number;
  /** Those whose page is not known. */
  lost: number;
  rows: CodeCount[];
  /** The codes that come with no other. */
  alone: CodeCount[];
  /** Each pair once, with `row` before `column`. */
  cells: { row: number; column: number; count: number; marks: number[] }[];
}

export interface AgesMap {
  /** `median` is of the years cited, each work once; `unknown` are the citations without a year. */
  works: (MapWork & { median: number; sources: number; unknown: number; years: { year: number; sources: number; ids: number[] }[] })[];
  undated: MapWork[];
  reviewed: Reviewed;
}

export type BookBy = 'author' | 'work' | 'primary';

export interface BookMap {
  reviewed: Reviewed;
  work: MapWork;
  /** The ways to divide it: `1` to `3` are depths of the outline, then `secoes` and `paginas`. */
  splits: string[];
  split: string;
  /** `page` is 0 in the row of the citations whose place is not known. */
  chapters: { title: string; level: number; page: number; offset: number; count: number }[];
  columns: { key: string; label: string; detail: string; year: number; count: number; first: number }[];
  all_columns: number;
  cells: { row: number; column: number; ids: number[]; critical: number }[];
  total: number;
}

export interface FocusMap {
  centre: MapPassage;
  work: MapWork;
  note: MapPassage[];
  paragraph: MapPassage[];
  same: MapPassage[];
  elsewhere: (MapWork & { ids: number[] })[];
}

export interface CrossReadings {
  total: number;
  /** `inner` counts what several works share inside it, in an archive; `citing` are the ids of the works. */
  sources: { key: string; author: string; title: string; year: number; works: number; citing: number[]; ids: number[]; inner: number }[];
  works: MapWork[];
  reviewed: Reviewed;
}

/** Who, or what, is cited in the same notes. `cited` has only those of the pairs that came. */
export interface CitedTogether {
  /** How many works have citations, how many of them have a pair, how many pairs there are, and how many are in two works or more. */
  read: number;
  joining: number;
  total: number;
  shared: number;
  /** An author has no title. `works` are those of other authors that cite it, alone or not. */
  cited: { key: string; author: string; title: string; year: number; works: number }[];
  /** `a` and `b` are positions in `cited`; `citing`, the ids of the works; `places`, in how many notes or pages. */
  pairs: { a: number; b: number; citing: number[]; places: number; ids: number[] }[];
  /** `person` is the name to show of an author who signed it with another. */
  works: (MapWork & { person?: string })[];
  reviewed: Reviewed;
}

export type ThemesBy = 'author' | 'work' | 'primary';

/** Whom each code cites. */
export interface ThemesMap {
  reviewed: Reviewed;
  /** Of the highlights with these codes: how many there are, how many have a citation, and how many were not found in the text. */
  highlights: number;
  citing: number;
  lost: number;
  citations: { work: number; primary: number };
  /** The first codes; with one chosen, those right under it, and itself for what is in none of them; with many, they themselves. */
  columns: { key: string; highlights: number; ids: number[] }[];
  /** Those without a citation of this kind. */
  silent: { key: string; highlights: number }[];
  total: number;
  /** `depth` is that of a fund or series in its archive, and `year` that of a work. */
  rows: { key: string; label: string; detail: string; year: number; works: number; depth: number; ids: number[]; cells: { column: number; ids: number[] }[] }[];
}

export interface SourceNode {
  key: string;
  label: string;
  /** Whether it gathers sources the references do not tell apart: two works under it do not share one. */
  vague: boolean;
  level: string;
  count: number;
  works: [work_id: number, count: number][];
  /** Its own citations, without those of its children. */
  ids: number[];
  children: SourceNode[];
}

export interface SourcesMap {
  reviewed: Reviewed;
  tree: SourceNode[];
  works: MapWork[];
  total: number;
}

/** A row counts also what is in those inside it, which come after it with more `depth`; its key is that of the tree. */
export interface SourceRow {
  key: string;
  label: string;
  kind: string;
  level: string;
  depth: number;
  works: number;
  count: number;
  /** `share` is of all the citations of primary sources of the column. */
  cells: { column: number; ids: number[]; share: number }[];
}
export interface SourceMatrix {
  reviewed: Reviewed;
  works: MapWork[];
  /** Of how many works with citations these are. */
  read: number;
  citations: number;
  /** The citations in no row, as nothing in their references has a name. */
  vague: number;
  /** The collection whose parts are the columns; empty for the first ones. */
  level: string;
  columns: (WorkGroup & { count: number })[];
  /** How many sources there are, without those inside others, and how many at least two works cite. */
  total: number;
  shared: number;
  rows: SourceRow[];
}

/** A work that others cite, whether or not it is in the library. */
export interface CitedWork {
  key: string;
  author: string;
  title: string;
  year: number;
  works: number;
  ids: number[];
}
/** The same, with the ids of the works that cite it. */
export interface SharedWork extends CitedWork { citing: number[] }

/** One of the most cited works, with how many of its citations were checked and in how many ways it was written. */
export interface CitedSummary extends CitedWork { checked: number; spellings: number }
export interface CitedDetail extends Omit<CitedSummary, 'spellings'> {
  /** `key` begins with `w` for a work of the library, and with `z` for one of Zotero. */
  spellings: { key: string; author: string; title: string; year: number; ids: number[]; works: number; checked: number }[];
  /** Others that may be the same work. */
  near: CitedSummary[];
}

export interface Bridge {
  reviewed: Reviewed;
  /** `read` are the works with citations, and `counted` those with some that the filters let in. */
  a: { works: number; read: number; counted: number };
  b: { works: number; read: number; counted: number };
  /** Left out, as they would make the two sides look alike. */
  in_both: MapWork[];
  /** Those of both sides, but the ones left out. */
  works: (MapWork & { in_a: boolean })[];
  /** `a` and `b` count the works of each side that cite it. */
  shared: (SharedWork & { a: number; b: number })[];
  all_shared: number;
  only: { total: number; sources: SharedWork[] }[];
  authors: { key: string; name: string; a: number; b: number; titles: number; citing: number[]; ids: number[] }[];
  all_authors: number;
  links: { source: number; target: number; ids: number[]; from_a: boolean }[];
}

export interface Gaps {
  reviewed: Reviewed;
  total: number;
  sources: CitedWork[];
  /** Whether Zotero could be read, to leave out what is there. */
  zotero: boolean;
}

/** How much of what is cited of each author the user has. `here`, `zotero` and `missing` count citations. */
export interface Coverage {
  reviewed: Reviewed;
  authors: CoveredAuthor[];
  /** Citations with a single name, which are in no author. */
  nameless: number;
  zotero: boolean;
}
export type Holding = 'here' | 'zotero' | 'missing';
export interface CoveredAuthor extends Record<Holding, number> {
  key: string;
  name: string;
  works: number;
  citations: number;
  sources: { key: string; title: string; year: number; works: number; ids: number[]; place: Holding }[];
  /** Those that do not say which work. */
  vague: { ids: number[] };
}

export interface Chapter { key: string; name: string; file: string; words: number; citations: number }
/** The folder of the dissertation, read where it is. */
export interface Dissertation {
  folder: string;
  /** The folder that was chosen is not there any more. */
  missing: boolean;
  files: { name: string; on: boolean; error: string; chapters: number }[];
  chapters: Chapter[];
  references: number;
  /** Changes when any of the files does. */
  version: string;
  is_example: boolean;
  /** Where the example is, or empty. */
  example: string;
  /** A folder that is gone, whose snapshots (`count`), goals and through lines may be of this dissertation. */
  left: { folder: string; count: number; goals: number; lines: number } | null;
}
export type GoalState = 'todo' | 'done' | 'dropped';
/** A paragraph of the text, or a heading, by its beginning. */
export interface GoalParagraph { chapter: string; at: number; section: string; heading: boolean; excerpt: string }
/**
 * Where a goal is now. `like`: its beginning was written again, and this is the one that has most of it. `lost`: there is none, and `excerpt` is what there
 * was. `unread` and `off`: its file cannot be read now, or is not among the chapters. `before` is the beginning when the user tied it.
 */
export interface GoalPlace extends GoalParagraph { how: 'here' | 'like' | 'lost' | 'unread' | 'off'; before: string; maybe: GoalParagraph[] }
/** Something to do in the dissertation. Without a chapter it is of all of it or, if `missing` says why, of one that is not seen. */
export interface Goal {
  id: number;
  title: string;
  note: string;
  state: GoalState;
  chapter: string;
  chapter_name: string;
  missing: '' | 'lost' | 'unread' | 'off';
  place: GoalPlace | null;
  code: { key: string; path: string; gone: boolean } | null;
  hypothesis: { id: number; title: string; gone: boolean } | null;
  created_at: string;
  updated_at: string;
  /** When it was done or set aside. */
  closed_at: string;
}
/** What the user says of a goal: only what is here changes. */
export interface GoalSaid { title?: string; note?: string; state?: GoalState; chapter?: string; place?: { chapter: string; at: number; text: string } | null; code?: string; hypothesis_id?: number | null }
/** What a passage does in a through line. */
export type LineRole = 'planted' | 'developed' | 'resumed' | 'closed';
/** A passage of a through line. Until it is `reviewed` it is only a suggestion of the AI. `share` is where in its chapter it is, from 0 to 1, or null if it was not found. */
export interface LineMark {
  id: number;
  role: LineRole;
  note: string;
  source: 'user' | 'ai';
  reviewed: boolean;
  ai_reason: string;
  chapter: string;
  chapter_name: string;
  place: GoalPlace;
  share: number | null;
}
export type LineKind = 'term' | 'place' | 'person' | 'code' | 'hypothesis';
/** An idea that goes through the dissertation. `anchor` is what it is about, and `loose` the marks that nothing takes up: see services/through_lines.py. */
export interface ThroughLine {
  id: number;
  name: string;
  note: string;
  anchor: { kind: LineKind; key: string; name: string; gone: boolean } | null;
  marks: LineMark[];
  loose: { marks: number[]; /** What would take it up is a mark whose passage was not found. */ missing: boolean; /** Or a suggestion that was not reviewed. */ suggested: boolean } | null;
}
/** A paragraph that has what a line is about: `said`, by its words, or `used`, by what it cites. `count` is in how many places of it. */
export interface LinePassage extends GoalParagraph { note: number; before: string; hit: string; after: string; by: 'said' | 'used'; count: number; mark: number | null }
/** `ai` is the model that may be asked of the roles, and its service, empty for one of this computer. `most` is how many passages it takes at once. */
export interface LinePassages { items: LinePassage[]; ai: { model: string; name: string; service: string } | null; most: number }
type PlaceSaid = { chapter: string; at: number; text: string };
/** What the user says of a line, or of a mark: only what is here changes. */
export interface LineSaid { name?: string; note?: string; anchor?: { kind: LineKind; key: string } | null }
export interface LineMarkSaid { role?: LineRole; note?: string; place?: PlaceSaid }
export type Told = '' | 'role' | 'after' | 'dates';
export interface NamedPerson {
  key: string;
  name: string;
  forms: { form: string; count: number }[];
  /** Someone the dissertation cites. */
  is_author: boolean;
  /** What the user said, as it was said, or empty: that no introduction is needed, and that it is not a person. */
  known: string;
  hidden: string;
  counts: Record<string, number>;
  total: number;
  first: string;
  /** Which of the places tells who it is, or -1. */
  told_at: number;
  told: Told;
  returns: { at: number; words: number }[];
  /** How many times they are in the notes and citations of each chapter: `counts` and `total` are only of the text. */
  apart: Record<string, number>;
  /** Where the text says another time who they are, and where it had said it before, `words` ago. */
  again: { at: number; first: number; words: number }[];
  /** That this is no problem, as the user said it, or empty. */
  twice: string;
  /** Only when a snapshot was asked for; null for who nobody looked for then. */
  before?: Before | null;
}
/** `cited` are the authors who are only in notes and citations: with no count, no first time and no introduction. */
export interface People { chapters: Chapter[]; people: NamedPerson[]; cited: NamedPerson[]; added: string[]; far: number; against?: Against }
/** How much there was of each thing on a day: see services/snapshots.py. */
export interface Snapshot extends DaySums { id: number; at: string; made_by: 'user' | 'program'; label: string }
/** The sums of a day. Null is what nobody counted then. `citations` are those of sources and those of works. */
export interface DaySums { words: number; citations: number | null; primary_citations: number | null; bib_citations: number | null }
/** What a snapshot had of a row: by the chapters of now, and in all those of then. */
export interface Before { counts: Record<string, number>; total: number }
export interface Against {
  id: number;
  /** The words each chapter had; null when it is new. */
  chapters: Record<string, number | null>;
  words: number;
  /** The chapters of then that are not here. */
  gone: { name: string; words: number }[];
  /** Those whose file cannot be read now, left out of both sides. */
  unread: string[];
  /** People who were in the text, and are not. */
  lost: { key: string; name: string; before: Before }[];
}
/** `apart` is empty in the text, which comes first: the places that `told_at`, `returns` and `again` speak of. */
export interface PersonPlace extends ChapterPlace { told: Told; apart: '' | 'note' | 'citation' }
export interface ChapterPlace { chapter: string; section: string; note: number; before: string; hit: string; after: string }
export interface ChapterWords {
  chapters: Chapter[];
  /** `sought`: how it was looked for in the snapshot, when that was in other ways. */
  rows: { id: number; name: string; variants: string[]; counts: Record<string, number>; before?: Before | null; sought?: string[] }[];
  against?: Against;
}
export type ScoreOf = 'person' | 'term' | 'place' | 'source' | 'work';
export interface ScoreSection { key: string; name: string; words: number }
/** `counts` are the sections where it is, in the order of reading, and `first` its place among all by where they first appear. */
export interface ScoreRow { key: string; name: string; author: string; year: number; detail: string; total: number; chapters: number; first: number; counts: { section: string; count: number }[] }
/** The sections of each chapter, and in which of them each one is: see services/score.py. `nameless` are the citations of sources that are in no row. */
export interface Score { chapters: { key: string; name: string; sections: ScoreSection[] }[]; rows: ScoreRow[]; nameless: number }
/** Somebody, a work or a source in the same paragraphs as a word: how many they share, in `counts` by chapter and in `shared`, and in how many they are, with it or not. */
export interface Bearer {
  key: string;
  kind: 'person' | 'work' | 'source';
  name: string;
  author: string;
  year: number;
  /** The kind of a source, when its name does not say it. */
  detail: string;
  counts: Record<string, number>;
  shared: number;
  all: Record<string, number>;
  total: number;
}
export interface Through {
  /** With the word, and by chapter. `of` are all those of the dissertation. */
  paragraphs: number;
  counts: Record<string, number>;
  of: number;
  /** Times the word is in a heading, which is no paragraph. */
  outside: number;
  /** Paragraphs with nobody, and those with a source that has no name. */
  alone: number;
  nameless: number;
  /** Paragraphs there must be for somebody to be the main one. */
  least: number;
  /** `without` are the chapters that have the word and not them with it; `neither`, those that have none of the two. */
  main: { key: string; tied: string[]; without: string[]; neither: string[] } | null;
  rows: Bearer[];
}
export interface MarkedText { text: string; mark: '' | 'word' | 'who' }
export interface SharedParagraph { chapter: string; section: string; pieces: MarkedText[]; notes: { note: number; pieces: MarkedText[] }[] }
export interface SupportWork {
  key: string;
  author: string;
  title: string;
  year: number;
  place: 'here' | 'zotero' | 'missing' | 'source';
  work_id: number | null;
  zotero_key: string;
  group: string;
  counts: Record<string, number>;
  citations: number;
  quotes: number;
  /** `page` is the one that is cited, as it is written, and `page_num` where it is in the file of the work; 0 when it is not known. */
  places: (ChapterPlace & { page: string; page_num: number })[];
}
export interface Support {
  chapters: Chapter[];
  works: SupportWork[];
  /** `top` is the key of the work the section cites most, `most` times. */
  sections: { chapter: string; name: string; words: number; citations: number; works: number; top: string; most: number }[];
  groups: { key: string; label: string }[];
  unused: { key: string; label: string; total: number; works: MapWork[] }[];
  divide: string;
  options: { key: string; name: string }[];
  zotero: boolean;
  lean: number;
}
/** Where something is in a chapter, with the page cited in the file of the work: 0 when it is not known. */
export interface BalancePlace extends ChapterPlace { work_id: number | null; page_num: number }
/** Of a chapter, or of a section of it. `cited` has the keys of `SupportWork`. */
export interface BalanceRow {
  name: string;
  /** Of the text, without headings and notes, as `quoted`. */
  words: number;
  citations: number;
  /** How many of the citations are of sources. */
  sources: number;
  cited: { key: string; citations: number; source: boolean }[];
  /** Each work once, in the year of the edition cited. */
  decades: { decade: number; works: { key: string; year: number }[] }[];
  /** 0 when no work has a year. */
  median: number;
  dated: number;
  undated: string[];
  quoted: number;
  passages: number;
  blocks: number;
}
export interface BalanceSection extends BalanceRow {
  /** More of it than the limit is direct quotation. */
  much: boolean;
  quotes: (BalancePlace & { words: number; is_block: boolean })[];
  runs: { author: string; places: BalancePlace[] }[];
}
export interface BalanceChapter extends BalanceRow { key: string; sections: BalanceSection[] }
/** With the limits: `lean` citations to have a percentage, `much` per cent, `row` citations of an author, and the words of a passage and of a block. */
export interface Balance { chapters: BalanceChapter[]; lean: number; much: number; row: number; short: number; short_block: number }
/** The citations of a source in a work of the library. */
export interface CitedBy { id: number; ids: number[] }
interface NamedSource { key: string; label: string; kind: string; level: string }
/** A name of the library that may be the same source: `inside` what it is, when not at the top, and whether it was cited as a book is. */
export interface AlikeSource extends NamedSource { inside: string; as_book: boolean; cited_by: CitedBy[] }
export interface OwnSource extends NamedSource { count: number; counts: Record<string, number>; places: ChapterPlace[]; alike: AlikeSource[] }
export interface SharedSource extends OwnSource {
  /** Its key in the tree of the library. */
  tree: string;
  cited_by: CitedBy[];
  /** The funds, series, boxes and years that the dissertation cites in it; `at` are the `places` of each. */
  inside: { label: string; level: string; depth: number; at: number[]; cited_by: CitedBy[] }[];
  /** The deepest level that some work has too. With no labels, they only have the name in common. */
  meets: { labels: string[]; level: string; works: number };
}
/** `may_be` are the names in the dissertation that are like this one. */
export interface OtherSource extends NamedSource { count: number; cited_by: CitedBy[]; may_be: string[] }
export interface SourceSides {
  chapters: Chapter[];
  /** Those that cite sources, of the `read` that have citations. */
  works: MapWork[];
  read: number;
  /** Of sources, in the dissertation, also the `nameless`, which are in no part. */
  citations: number;
  nameless: ChapterPlace[];
  own: OwnSource[];
  both: SharedSource[];
  others: OtherSource[];
  /** Of `others`, also those that did not come. */
  total: number;
  reviewed: Reviewed;
}
export interface UnusedCodes { total: number; used: number; works: (MapWork & { used: number[]; left: number[]; cited: number })[] }

export interface Excerpt {
  /** `h12` is a highlight and `c345` a passage with a citation. */
  id: string;
  work_id: number;
  text: string;
  comment: string;
  color: string;
  tags: string[];
  page_num: number;
  printed_page: string;
  cites: string;
  /** A highlight that is inside the PDF file, and cannot be changed. */
  embedded?: number;
  area?: Area | null;
}
export interface Excerpts {
  total: number;
  groups: { work: MapWork; items: Excerpt[] }[];
}

export interface ReviewPlace {
  section: string;
  /** The number of the note; 0 in the text. */
  note: number;
  before: string;
  hit: string;
  after: string;
  better: string;
}
export type FindingKind = 'no_reference' | 'other_year' | 'maybe_reference' | 'unclear_note' | 'not_cited' | 'no_page' | 'no_source' | 'citation_format' | 'reference_format' | 'apud';
export interface Finding {
  kind: FindingKind;
  key: string;
  title: string;
  detail: string;
  /** The reference by ABNT, in runs of text: `b` is bold and `i`, italic. */
  suggestion: [text: string, style: string][];
  places: ReviewPlace[];
  work_id: number | null;
  page_num: number;
  zotero_key: string;
}
export interface CheckedQuote {
  key: string;
  text: string;
  citation: string;
  section: string;
  note: number;
  cited_page: string;
  /** `slight` differs only by a letter or two; `absent` means there is no text to compare with. */
  status: 'same' | 'slight' | 'words' | 'page' | 'missing' | 'translated' | 'absent';
  wrong_page?: boolean;
  work_id: number | null;
  title: string;
  page_num: number;
  page: string;
  original: string;
  differences: { yours: string; original: string; slight: boolean }[];
  remark: string;
}
export interface Review {
  id: number;
  name: string;
  reviewed_at: string;
  dismissed: string[];
  counts: { words: number; citations: number; works: number; references: number; notes: number; quotations: number };
  zotero: boolean;
  findings: Finding[];
  quotes: CheckedQuote[];
}
