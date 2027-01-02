import { KeyboardEvent, MouseEvent, ReactNode, RefObject, SyntheticEvent, useMemo, useState } from 'react';
import * as d3 from 'd3';
import { tr } from '../lang';
import { cut, Hint, INK, LINE, MUTED, SURFACE, times, useMap, useWidth } from '../maps/shared';
import { Chapter, LineMark, LineRole, ThroughLine } from '../types';
import { shortChapter } from './Folder';

// The through lines over the chapters, from left to right: a row for each line, its passages where they are in the text, and an arc from each to the next.

export const ROLES: Record<LineRole, string> = { planted: tr`Plantado`, developed: tr`Desenvolvido`, resumed: tr`Retomado`, closed: tr`Fechado##fio` };
/** The shape says it too, as nothing may depend on the colour alone. */
const COLOUR: Record<LineRole, string> = { planted: 'var(--series-1)', developed: 'var(--series-5)', resumed: 'var(--series-3)', closed: 'var(--series-4)' };
const OUTLINE: Record<LineRole, string> = {
  planted: 'M0,-8L8,6H-8Z', developed: 'M-7,0a7,7 0 1,0 14,0a7,7 0 1,0 -14,0Z', resumed: 'M0,-8.5L8.5,0L0,8.5L-8.5,0Z', closed: 'M-6.5,-6.5H6.5V6.5H-6.5Z',
};
const LOOSE = 'var(--color-orange)';
const LEFT = 220, RIGHT = 12, TOP = 30, BOTTOM = 34;
const LANE = 96, ALONE = 170; // the height of a line, and of one that is shown by itself
const UNDER = 34; // from the passages of a line to the next line
const STEP = 23; // the least between two passages
const NARROW = 96; // the least width of a chapter
const INSIDE = 15; // from the side of a chapter to a passage
export const markKey = (m: LineMark) => `m${m.id}`;
export const lineKey = (l: ThroughLine) => `f${l.id}`;

/** What a passage is in its line: filled, or only an outline that is not closed while it is a suggestion. */
export const Shape = ({ role, suggested }: { role: LineRole; suggested?: boolean }) => (
  <path d={OUTLINE[role]} fill={suggested ? SURFACE : COLOUR[role]} stroke={suggested ? COLOUR[role] : SURFACE} strokeWidth={suggested ? 2 : 1} strokeDasharray={suggested ? '3 2' : undefined} strokeLinejoin="round" />
);
export const Sign = ({ role, suggested }: { role: LineRole; suggested?: boolean }) => <svg className="inline-block align-middle shrink-0" width="18" height="18" viewBox="-10 -10 20 20" aria-hidden><Shape role={role} suggested={suggested} /></svg>;
const Tail = () => <><path d="M0,9v5q0,6 6,6h7" fill="none" stroke={LOOSE} strokeWidth={2} strokeDasharray="3 2" /><circle cx={16} cy={20} r={3} fill={SURFACE} stroke={LOOSE} strokeWidth={2} /></>;

/** `12 trechos, 1 ponta solta`. */
export const sums = (l: ThroughLine) => [times(l.marks.length, tr`trecho`, tr`trechos`), l.loose && times(l.loose.marks.length, tr`ponta solta`, tr`pontas soltas`)].filter(Boolean).join(', ');

interface Column { key: string; name: string; short: string; x: number; width: number }
interface Put { mark: LineMark; x: number }

/** The chapters, each as wide as it is long over the least that its passages need. What is in a chapter that is not seen has a column at the end. */
function columnsOf(lines: ThroughLine[], chapters: Chapter[], width: number): { columns: Column[]; width: number } {
  const known = new Set(chapters.map((c) => c.key));
  const most = (key: string) => d3.max(lines, (l) => l.marks.filter((m) => (known.has(m.chapter) ? m.chapter : '') === key).length) ?? 0;
  const all = [...chapters.map((c) => ({ key: c.key, name: c.name, short: shortChapter(c), words: c.words })), ...(most('') ? [{ key: '', name: tr`Sem lugar`, short: tr`Sem lugar`, words: 0 }] : [])];
  const least = all.map((c) => Math.max(NARROW, 2 * INSIDE + (most(c.key) - 1) * STEP + 20));
  const words = d3.sum(all, (c) => c.words) || 1;
  const spare = Math.max(0, width - LEFT - RIGHT - d3.sum(least));
  let x = LEFT;
  const columns = all.map((c, i) => { const wide = least[i] + (spare * c.words) / words; x += wide; return { ...c, x: x - wide, width: wide }; });
  return { columns, width: Math.max(width, x + RIGHT) };
}

/** Where each passage of a line goes: where it is in its chapter, but never over another. One that was not found is at the end of its chapter. */
function placed(line: ThroughLine, columns: Column[]): Put[] {
  const known = new Map(columns.map((c) => [c.key, c]));
  return columns.flatMap((c) => {
    const [a, b] = [c.x + INSIDE, c.x + c.width - INSIDE - 6];
    const here = line.marks.filter((m) => (known.get(m.chapter) ?? columns[columns.length - 1]) === c).map((mark) => ({ mark, x: a + (mark.share ?? 1) * (b - a) }));
    here.forEach((p, i) => { if (i) p.x = Math.max(p.x, here[i - 1].x + STEP); });
    for (let i = here.length - 1, limit = b; i >= 0; i--, limit -= STEP) here[i].x = Math.min(here[i].x, limit);
    return here;
  });
}

export function LineArcs({ svg, lines, chapters, alone }: { svg: RefObject<SVGSVGElement | null>; lines: ThroughLine[]; chapters: Chapter[]; /** The only line that the user wants to see. */ alone: boolean }) {
  const { chosen, choose } = useMap();
  const [ref, room] = useWidth<HTMLDivElement>();
  const [over, setOver] = useState('');
  const { columns, width } = useMemo(() => columnsOf(lines, chapters, room), [lines, chapters, room]);
  const rows = useMemo(() => lines.map((line) => ({ line, puts: placed(line, columns) })), [lines, columns]);
  const lane = alone ? ALONE : LANE;
  const H = TOP + rows.length * lane + BOTTOM;

  const keyOf = (e: SyntheticEvent) => (e.target as Element).closest<SVGElement>('[data-key]')?.dataset.key ?? '';
  const press = (e: MouseEvent | KeyboardEvent) => {
    if ('key' in e && e.key !== 'Enter' && e.key !== ' ') return;
    const key = keyOf(e);
    if (!key) return;
    e.preventDefault();
    choose(key);
  };
  const acts = { onMouseOver: (e: SyntheticEvent) => setOver(keyOf(e)), onMouseLeave: () => setOver(''), onFocus: (e: SyntheticEvent) => setOver(keyOf(e)), onBlur: () => setOver(''), onClick: press, onKeyDown: press };
  const on = rows.find((r) => over === lineKey(r.line) || r.line.marks.some((m) => markKey(m) === over));
  const mark = on?.line.marks.find((m) => markKey(m) === over);
  const states = (l: ThroughLine, m: LineMark) => [!m.reviewed && tr`sugestão da IA, por conferir`, l.loose?.marks.includes(m.id) && tr`ponta solta`, m.place.how === 'like' && tr`o trecho foi reescrito`, m.share == null && tr`o trecho não foi encontrado`].filter(Boolean).join(', ');
  const told = (l: ThroughLine, m: LineMark) => { const state = states(l, m); return `${ROLES[m.role]}, ${m.chapter_name}${state ? ` (${state})` : ''}`; };

  const axis = columns.map((c) => { const fits = Math.floor((c.width - 8) / 6.2); return <text key={c.key} x={c.x + 6} y={19} fill={c.key ? INK : 'var(--color-warn)'}>{c.name.length <= fits ? c.name : cut(c.short, fits)}</text>; });
  return (
    <>
      <Hint>{on && mark ? <><b className="text-ink">{cut(on.line.name, 60)}</b> · {told(on.line, mark)}: {cut(mark.place.excerpt, 150)}</> : on ? <><b className="text-ink">{on.line.name}</b>: {sums(on.line)}</>
        : tr`Cada linha é um fio, e cada forma, um trecho dele. Clique em um trecho para ler, conferir ou mudar, ou no nome do fio para ver tudo o que há nele.`}</Hint>
      <div ref={ref} className="overflow-auto max-h-[calc(100vh-280px)]">
        {room > 0 && <svg width={width} height={TOP} className="sticky top-0 z-10 block" style={{ marginBottom: -TOP }} aria-hidden fontSize="11"><rect width={width} height={TOP} fill={SURFACE} />{axis}<line x2={width} y1={TOP - 0.5} y2={TOP - 0.5} stroke={LINE} /></svg>}
        {room > 0 && (
          <svg ref={svg} width={width} height={H} viewBox={`0 0 ${width} ${H}`} className="block" role="group" aria-label={tr`Fios condutores, ao longo dos capítulos`} fontFamily="var(--font-sans)" fontSize="11" {...acts}>
            <rect data-back width={width} height={H} fill={SURFACE} />
            <g aria-hidden>{axis}</g>
            {columns.map((c) => <line key={c.key} x1={c.x} x2={c.x} y1={4} y2={H - BOTTOM} stroke={LINE} />)}
            {rows.map(({ line: l, puts }, i) => {
              const top = TOP + i * lane, y = top + lane - UNDER;
              const lit = chosen === lineKey(l) || over === lineKey(l);
              const seen = puts.filter((p) => p.mark.share != null);
              return (
                <g key={l.id}>
                  <line x1={0} x2={width} y1={top + lane - 0.5} y2={top + lane - 0.5} stroke={LINE} />
                  <g data-key={lineKey(l)} className="cursor-pointer" tabIndex={0} role="button" aria-pressed={chosen === lineKey(l)} aria-label={`${l.name}: ${sums(l)}`}>
                    <rect data-back x={0} y={top} width={LEFT} height={lane - 1} fill={lit ? 'var(--color-raised)' : SURFACE} />
                    {wrapped(l.name).map((words, n, all) => <text key={n} x={12} y={y - 2 - (all.length - 1 - n) * 15} fill={INK} fontSize="12" fontWeight={600}>{words}</text>)}
                    <text x={12} y={y + 15} fill={MUTED}>{times(l.marks.length, tr`trecho`, tr`trechos`)}{l.loose && <tspan fill={LOOSE}>{` · ${times(l.loose.marks.length, tr`ponta solta`, tr`pontas soltas`)}`}</tspan>}</text>
                  </g>
                  <line x1={LEFT + 1} x2={width - RIGHT} y1={y} y2={y} stroke={LINE} />
                  {seen.slice(1).map((to, n) => <Arc key={to.mark.id} from={seen[n]} to={to} y={y} most={y - top - 20} steep={alone ? 0.55 : 0.3} />)}
                  {puts.map(({ mark: m, x }, n) => {
                    const loose = l.loose?.marks.includes(m.id);
                    return (
                      <g key={m.id} data-key={markKey(m)} className="cursor-pointer" transform={`translate(${x},${y})`} tabIndex={0} role="button" aria-pressed={chosen === markKey(m)} aria-label={`${l.name}. ${told(l, m)}`}>
                        <rect x={-STEP / 2} y={-14} width={STEP} height={38} fill="transparent" />
                        {loose && <Tail />}
                        {loose && alone && (puts[n + 1]?.x ?? width) - x > 90 && <text x={23} y={24} fill={LOOSE}>{tr`ponta solta`}</text>}
                        <Shape role={m.role} suggested={!m.reviewed} />
                        {(chosen === markKey(m) || over === markKey(m)) && <circle r={11.5} fill="none" stroke={chosen === markKey(m) ? 'var(--color-accent)' : MUTED} strokeWidth={2} />}
                        {m.place.how !== 'here' && <text x={5} y={-7} fontSize="13" fontWeight={700} fill={LOOSE} stroke={SURFACE} strokeWidth={3} paintOrder="stroke">{m.place.how === 'like' ? '?' : '!'}</text>}
                      </g>
                    );
                  })}
                </g>
              );
            })}
            <Legend y={H - BOTTOM / 2} />
          </svg>
        )}
      </div>
    </>
  );
}

/** A name in two lines at the most, between words. */
function wrapped(name: string): string[] {
  const FITS = 29;
  if (name.length <= FITS) return [name];
  const at = name.lastIndexOf(' ', FITS);
  return at > 0 ? [name.slice(0, at), cut(name.slice(at + 1), FITS)] : [cut(name, FITS)];
}

/** From one passage to the next: higher when they are further, and with a broken line while one of them is only a suggestion. */
function Arc({ from, to, y, most, steep }: { from: Put; to: Put; y: number; most: number; steep: number }) {
  const high = Math.min(most / 0.75, 16 + (to.x - from.x) * steep); // of the height of its handles, a curve reaches three quarters
  const sure = from.mark.reviewed && to.mark.reviewed;
  return <path d={`M${from.x},${y - 9}C${from.x},${y - 9 - high} ${to.x},${y - 9 - high} ${to.x},${y - 9}`} fill="none" stroke={MUTED} strokeOpacity={0.75} strokeWidth={1.75} strokeDasharray={sure ? undefined : '4 4'} />;
}

/** It goes with the drawing when it is taken away. */
function Legend({ y }: { y: number }) {
  const items: [ReactNode, string][] = [
    ...(Object.keys(ROLES) as LineRole[]).map((r): [ReactNode, string] => [<Shape role={r} />, ROLES[r]]),
    [<Shape role="developed" suggested />, tr`Sugestão da IA`], [<g transform="translate(-8,-12)"><Tail /></g>, tr`Ponta solta`],
  ];
  let x = 20;
  return (
    <g fill={MUTED}>
      {items.map(([sign, text]) => { const at = x; x += 30 + text.length * 6.4; return <g key={text} transform={`translate(${at},${y})`}>{sign}<text x={14} y={4}>{text}</text></g>; })}
    </g>
  );
}
