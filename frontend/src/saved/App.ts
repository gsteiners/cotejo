import type { useShared as Real } from '../App';
import type { CodeTree } from '../types';

/** What the screens share, in a map taken away as a page: only the codes. */
type Shared = ReturnType<typeof Real>;
const shared: Partial<Shared> = { codes: null, collections: [], authors: [], focus: null, ai: false, counts: {} as Shared['counts'] };
export const shareCodes = (codes: CodeTree | null) => { shared.codes = codes; };
export const useShared = () => shared as Shared;
