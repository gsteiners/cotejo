import { Code, CodedPassages } from '../types';

/**
 * Whether the passages of a code are of many works or mostly of one. It says how they are, and is no judgement: a code for one case
 * may be of one work by its nature. With fewer than `ENOUGH` passages, a percentage would say more than there is.
 */
export const ENOUGH = 5;
export const LEANS = 60; // % of the passages in one work

export const leans = (c: Code) => c.total >= ENOUGH && c.most * 100 >= c.total * LEANS;
/** Never 100% while there is something outside. */
export const part = (n: number, of: number) => `${n < of ? Math.min(99, Math.round((100 * n) / of)) : 100}%`;

/** The work with most of these passages: how many it has and, when no other has as many, which it is. Null when there is nothing to say. */
export function heaviest(groups: CodedPassages['groups']) {
  const most = Math.max(0, ...groups.map((g) => g.total));
  if (groups.length < 2 || most < 2) return null;
  const those = groups.filter((g) => g.total === most);
  return { most, work: those.length === 1 ? those[0].work : null };
}
