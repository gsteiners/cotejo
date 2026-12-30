import { above } from '../codes/shared';
import { tr } from '../lang';
import { MarkLink, deviceLink, markLink } from '../reader/links';
import { Area, zoteroLink } from '../types';

/**
 * Highlights, and citations, as cards for Excalidraw: to be put in a board of ours (`board/`) or, in the text it copies itself, to be pasted. A card is three boxes in a group: the passage, whose
 * link opens the highlight here; the reference with the codes, whose link opens it in Zotero and works without this program; and a small one,
 * whose link opens it in the reader for Android, where the other two lead nowhere. That of a crop has its picture over the first box, with the
 * same link, and the comment under it. That of a citation says under the passage what is cited in it. The reader makes the same cards (`src/cards.ts` of `cotejo-android`): a change to one goes to the other.
 */
export interface Card extends MarkLink {
  id: number;
  /** Of a crop. */
  area: Area | null;
  text: string;
  comment: string;
  color: string;
  codes: string[];
  /** The citation, as (Silva, 2010, p. 45). */
  said: string;
  /** It is inside the PDF file: Zotero gives it another key when it is imported. */
  embedded: boolean;
  /** Of a citation: what is cited, as `Silva, Título (2010)`. */
  cites?: string;
}
export interface CardWork { id: number; title: string; author: string; year: number; items: Card[] }
/** The picture of a crop, as Excalidraw keeps it: known by its content. */
export interface Picture { id: string; dataURL: string; width: number; height: number }
export interface CardGroup { title: string; cards: Card[] }

const WIDTH = 420, PAD = 5, LINE = 1.15;
const BETWEEN = 24, COLUMNS = 40, GROUPS = 120;
/** From there on a group goes on in another column. */
const TALLEST = 2000;
/** A picture is no taller than this, nor much larger than on the page. */
const PICTURE = 600, LARGER = 1.5;
/** What to ask the server for: twice as many points as it takes, so that it stays sharp when one comes closer. */
export const PIXELS = 2 * (WIDTH - 2 * PAD);
const LONGEST = 400, TITLE = 90;
/** The colour of the card of a citation, which has none of its own: that of its passage in the page. */
const CITATION = '#338ced';
/** Helvetica, among the letters of Excalidraw: it is measured here as it is there, as Windows has Arial for both. */
const FONT = 2;

const cut = (text: string, most: number) => (text.length <= most ? text : `${text.slice(0, most).replace(/\s+\S*$/, '').replace(/[\s.,;:]+$/, '')}…`);

const paper = document.createElement('canvas').getContext('2d')!;
/** The lines a text takes. Excalidraw breaks them again when they are pasted, and the boxes must already have the height. */
function wrap(text: string, size: number, width: number): string[] {
  paper.font = `${size}px Helvetica, Arial, sans-serif`;
  const fits = (s: string) => paper.measureText(s).width <= width;
  const lines: string[] = [];
  for (const paragraph of text.split('\n')) {
    let line = '';
    for (const word of paragraph.split(' ')) {
      if (fits(line ? `${line} ${word}` : word)) { line = line ? `${line} ${word}` : word; continue; }
      if (line) lines.push(line);
      line = '';
      for (const letter of word) { // an address is longer than a line
        if (line && !fits(line + letter)) { lines.push(line); line = ''; }
        line += letter;
      }
    }
    lines.push(line);
  }
  return lines;
}

const LETTERS = 'abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789';
const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), (n) => LETTERS[n % LETTERS.length]).join('');
const seed = () => crypto.getRandomValues(new Uint32Array(1))[0] >>> 1;

export type Element = Record<string, unknown> & { height: number };
/** What goes in a drawing, from its corner at 0, 0; the pictures by their ids. */
export interface Drawn { elements: Element[]; files: Record<string, { mimeType: 'image/jpeg'; id: string; dataURL: string; created: number }> }
const element = (type: string, more: Record<string, unknown> & { height: number }): Element => ({
  id: newId(), type, angle: 0, strokeColor: '#1e1e1e', backgroundColor: 'transparent', fillStyle: 'solid', strokeWidth: 1, strokeStyle: 'solid', roughness: 0, opacity: 100,
  groupIds: [], frameId: null, roundness: null, seed: seed(), version: 1, versionNonce: seed(), isDeleted: false, boundElements: null, updated: Date.now(), link: null, locked: false, ...more,
});

function written(text: string, size: number, x: number, y: number, more: Record<string, unknown> = {}) {
  const lines = wrap(text, size, WIDTH - 2 * PAD);
  return element('text', {
    x, y, width: Math.max(...lines.map((l) => paper.measureText(l).width)), height: lines.length * size * LINE, text: lines.join('\n'), originalText: text, fontSize: size, fontFamily: FONT,
    textAlign: 'left', verticalAlign: 'top', containerId: null, autoResize: true, lineHeight: LINE, ...more,
  });
}

/** A box with its text inside. */
function box(text: string, size: number, x: number, y: number, ink: string, look: Record<string, unknown>): Element[] {
  const id = newId();
  const inside = written(text, size, x + PAD, y + PAD, { containerId: id, groupIds: look.groupIds, strokeColor: ink });
  return [element('rectangle', { id, x, y, width: WIDTH, height: inside.height + 2 * PAD, boundElements: [{ id: inside.id, type: 'text' }], ...look }), inside];
}

/** The colour of a highlight as paper, where one reads. */
const pale = (color: string) => `#${[1, 3, 5].map((i) => Math.round(255 - (255 - parseInt(color.slice(i, i + 2), 16)) * 0.15).toString(16).padStart(2, '0')).join('')}`;

/** The box of a crop: the picture, in the middle, and the comment under it. */
function pictured(p: Picture, area: Area, comment: string, x: number, y: number, look: Record<string, unknown>): Element[] {
  const point = Math.sqrt(((area[2] - area[0]) * (area[3] - area[1])) / (p.width * p.height)); // the size of a dot on the page, which may be turned
  const width = Math.min(WIDTH - 2 * PAD, p.width * point * LARGER, (PICTURE * p.width) / p.height);
  const height = (width * p.height) / p.width;
  const id = newId();
  const said = comment ? written(comment, 18, x + PAD, y + height + 2 * PAD, { containerId: id, groupIds: look.groupIds, strokeColor: '#1e1e1e', verticalAlign: 'bottom' }) : null;
  return [
    element('rectangle', { id, x, y, width: WIDTH, height: height + 2 * PAD + (said ? said.height + PAD : 0), boundElements: said && [{ id: said.id, type: 'text' }], ...look }),
    ...(said ? [said] : []),
    element('image', { x: x + (WIDTH - width) / 2, y: y + PAD, width, height, fileId: p.id, status: 'saved', scale: [1, 1], crop: null, ...look, strokeColor: 'transparent', backgroundColor: 'transparent' }),
  ];
}

function card(c: Card, title: string, x: number, y: number, picture?: Picture): { elements: Element[]; height: number } {
  const color = /^#[0-9a-f]{6}$/i.test(c.color) ? c.color : c.citation ? CITATION : '#aaaaaa';
  const look = { groupIds: [newId()], strokeColor: color, customData: { cotejo: { ...(c.citation ? { citation: c.citation } : { highlight: c.highlight }), file: c.file, page: c.page } } };
  const comment = c.comment && `✎ ${cut(c.comment, LONGEST)}`;
  const cites = c.cites && tr`Cita: ${c.cites}`;
  const body = [c.text && `“${cut(c.text, LONGEST)}”`, cites, comment].filter(Boolean).join('\n\n') || tr`Recorte da página`;
  const about = [`${c.said} ${cut(title, TITLE)}`, c.codes.map((p) => p.split('/').join(' › ')).join(' · ')].filter(Boolean).join('\n');
  const upper = { ...look, backgroundColor: pale(color), link: markLink(c) };
  const passage = picture && c.area ? pictured(picture, c.area, comment, x, y, upper) : box(body, 18, x, y, '#1e1e1e', upper);
  const reference = box(about, 14, x, y + passage[0].height, '#495057', { ...look, backgroundColor: '#f1f3f5', link: zoteroLink({ zotero_key: c.file }, { page: c.page, annotation: c.highlight || undefined }) });
  const device = box(tr`Abrir no tablet ou celular`, 12, x, y + passage[0].height + reference[0].height, '#495057', { ...look, backgroundColor: '#ffffff', link: deviceLink(c) });
  return { elements: [...passage, ...reference, ...device], height: passage[0].height + reference[0].height + device[0].height };
}

/** The groups side by side, each under its title when there is more than one. */
export function draw(groups: CardGroup[], titleOf: (c: Card) => string, pictures = new Map<number, Picture>()): Drawn {
  const elements: Element[] = [];
  let x = 0;
  for (const g of groups) {
    const title = groups.length > 1 ? written(g.title, 24, x, 0) : null;
    if (title) elements.push(title);
    const top = title ? title.height + BETWEEN : 0;
    let y = top;
    for (const c of g.cards) {
      let drawn = card(c, titleOf(c), x, y, pictures.get(c.id));
      if (y > top && y + drawn.height > TALLEST) {
        x += WIDTH + COLUMNS;
        y = top;
        drawn = card(c, titleOf(c), x, y, pictures.get(c.id));
      }
      elements.push(...drawn.elements);
      y += drawn.height + BETWEEN;
    }
    x += WIDTH + GROUPS;
  }
  const files = Object.fromEntries([...pictures.values()].map(({ id, dataURL }) => [id, { mimeType: 'image/jpeg' as const, id, dataURL, created: Date.now() }]));
  return { elements, files };
}
/** The text Excalidraw copies, by which it knows what is pasted. */
export const asCopied = (drawn: Drawn) => JSON.stringify({ type: 'excalidraw/clipboard', ...drawn });

export const byWork = (works: CardWork[]): CardGroup[] => works.map((w) => ({ title: `${w.title}\n${[w.author, w.year || ''].filter(Boolean).join(', ')}`, cards: w.items }));

/**
 * By code, each highlight once: in the first of its codes, among those asked for and the ones under them if any were. The others are
 * written in the card. `order` has the codes as in the tree.
 */
export function byCode(works: CardWork[], asked: string[], order: string[], without: string): CardGroup[] {
  const groups = new Map<string, CardGroup>();
  const place = (path: string) => { const at = order.indexOf(path.toLowerCase()); return at < 0 ? order.length : at; };
  for (const c of works.flatMap((w) => w.items)) {
    const within = c.codes.filter((p) => [...above(p), p].some((k) => asked.includes(k.toLowerCase())));
    const path = [...(within.length ? within : c.codes)].sort((a, b) => place(a) - place(b))[0] ?? '';
    const key = path.toLowerCase();
    if (!groups.has(key)) groups.set(key, { title: path.split('/').join(' › ') || without, cards: [] });
    groups.get(key)!.cards.push(c);
  }
  return [...groups].sort(([a], [b]) => (a ? place(a) : Infinity) - (b ? place(b) : Infinity)).map(([, g]) => g);
}
