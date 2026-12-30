import type { Captioned, CodedPassages, CodeTree, MapPassage, MapWork } from '../types';

/**
 * A map taken away as a page. It is the same map, made by the same code (`OneMap`), with `api`, `route` and `App` changed by those of this
 * folder (`vite.saved.config.ts`): the page asks nothing of anybody, and what `api` would answer goes inside it, as it is kept here.
 *
 * `gather.ts` runs in the program and asks for all that the map may ask for; what is added to a map, and asks for something else, goes also there.
 */
export interface Kept {
  map: string;
  /** The choices of the address, with the collection that was in focus. */
  params: string;
  title: string;
  /** The work it is about and what it is limited to, as there are no filters to show it. */
  about: string[];
  /** When it was made, already written. */
  at: string;
  codes: CodeTree | null;
  /** The answers of `api`, by `nameOf`. */
  answers: Record<string, unknown>;
  /** The citations and the highlights behind the points of the map, in the order of the books, and the works that they are in. */
  works: MapWork[];
  passages: MapPassage[];
  marks: Item[];
  figures: Record<string, Captioned>;
  /** By `figureName` and `cropName`. */
  pictures: Record<string, string>;
}
export type Item = CodedPassages['groups'][number]['items'][number];

/** Of a citation that is in the middle, those around it go by their ids. */
export interface KeptFocus { centre: MapPassage; work: MapWork; note: number[]; paragraph: number[]; same: number[]; elsewhere: (MapWork & { ids: number[] })[] }

/** What was asked. An empty value is the same as none, and the order of the names says nothing. */
export const nameOf = (method: string, args: unknown[]) => `${method} ${JSON.stringify(args, (_, value) => (value && typeof value === 'object' && !Array.isArray(value)
  ? Object.fromEntries(Object.entries(value).filter(([, v]) => v != null && v !== '' && v !== false).sort(([a], [b]) => (a < b ? -1 : 1))) : value))}`;

export const figureName = (doc: number, f: { name: string; page?: number; box?: number[] }) => `f${doc}|${f.name}|${f.page ?? ''}|${f.box ?? ''}`;
export const cropName = (id: number) => `h${id}`;
