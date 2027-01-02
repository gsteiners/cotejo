import { KeyboardEvent, memo, MouseEvent, ReactNode, SyntheticEvent, useDeferredValue, useMemo, useRef, useState } from 'react';
import * as d3 from 'd3';
import { api } from '../api';
import { useShared } from '../App';
import { SaveSvg } from '../components/SaveAs';
import { Row } from '../csv';
import { CloseButton } from '../icons';
import { tr } from '../lang';
import { useChosen } from '../maps/Heat';
import { cut, ExportCsv, Hint, INK, LINE, MUTED, SURFACE, surname, times, useEscape, useMap, useWidth, WithPanel } from '../maps/shared';
import { Score as Drawn, ScoreOf, ScoreRow, ScoreSection } from '../types';
import { Empty, fileName, Loading, saveSvg, Tabs, useData } from '../ui';
import { ByChapter, many, shortChapter } from './Folder';
import { MakeGoal } from './Goals';
import { StartList } from './StartList';
import { nameOf } from './Through';

// The dissertation from left to right, and a line for each one from its first section to its last. What a section is, and what counts: services/score.py.

const LINES = { '': tr`Pessoas`, termos: tr`Termos`, lugares: tr`Lugares`, fontes: tr`Fontes primárias`, obras: tr`Obras citadas` };
const OF: Record<keyof typeof LINES, ScoreOf> = { '': 'person', termos: 'term', lugares: 'place', fontes: 'source', obras: 'work' };
const ONE: Record<ScoreOf, string> = { person: tr`Pessoa`, term: tr`Termo`, place: tr`Lugar`, source: tr`Fonte`, work: tr`Obra` };
const NOTHING: Record<ScoreOf, string> = {
  person: tr`O texto não nomeia ninguém.`, term: tr`Nenhum termo da lista está nos capítulos.`, place: tr`Nenhum lugar da lista está nos capítulos.`, source: tr`Nenhum capítulo cita uma fonte que diga de onde é.`, work: tr`Nenhum capítulo cita uma obra.`,
};
const ORDERS = { '': tr`Mais frequentes`, primeira: tr`Primeira aparição`, alcance: tr`Em mais capítulos` };
const MOST = { 10: '10', '': '25', 50: '50', 100: '100', todos: tr`todos` };
const ROW = 24, LEFT = 220, RIGHT = 84, TOP = 46, BOTTOM = 8;
const NARROW = 9; // the least width of a section, whatever its words
const GAP = 7; // between chapters
const LARGEST = 8.5, LEAST = 2.5; // radius of a mark
const FITS = 34; // letters of a name, in `LEFT`
const plain = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

interface Column extends ScoreSection { chapter: Drawn['chapters'][number]; /** What it is called: that of the chapter, when there are others, is its opening. */ label: string; x: number; width: number; middle: number }

export function Score({ version }: { version: string }) {
  const { params, change } = useMap();
  const asked = params.get('linhas') ?? '';
  const line = (asked in LINES ? asked : '') as keyof typeof LINES;
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 mb-3"><span className="text-xs text-muted">{tr`Linhas:`}</span><Tabs value={line} options={LINES} onChange={(v) => change({ linhas: v || null, s: null })} /></div>
      <Lines key={line} of={OF[line]} title={LINES[line]} version={version} />
    </>
  );
}

function Lines({ of, title, version }: { of: ScoreOf; title: string; version: string }) {
  const { params, change } = useMap();
  const at = useChosen();
  const cites = of === 'source' || of === 'work';
  const notes = !cites && !!params.get('notas');
  const { data, error, reload } = useData(() => api.dissertationScore(of, notes), [version, of, notes, useShared().people]);
  const [q, setQ] = useState('');
  const wanted = useDeferredValue(plain(q).trim());
  const order = (params.get('ordem') ?? '') in ORDERS ? params.get('ordem') ?? '' : '';
  const most = (params.get('quantos') ?? '') in MOST ? params.get('quantos') ?? '' : '';
  const svg = useRef<SVGSVGElement>(null);
  useEscape(() => (at.cell || at.row || at.column) && at.choose(null));

  /** All that answer the search, and of these the most frequent, each list in the order that was asked for. */
  const { found, shown } = useMemo(() => {
    const put = (rows: ScoreRow[]) => (order === 'primeira' ? d3.sort(rows, (r) => r.first) : order === 'alcance' ? d3.sort(rows, (r) => -r.chapters) : rows);
    const all = (data?.rows ?? []).filter((r) => plain(`${r.author} ${r.name}`).includes(wanted));
    const seen = all.filter((r) => r.total);
    return { found: put(all), shown: put(most === 'todos' ? seen : seen.slice(0, Number(most) || 25)) };
  }, [data, wanted, order, most]);
  if (!data) return <Loading error={error} />;
  if (!data.rows.length && (of === 'term' || of === 'place')) return <StartList kind={of} onStarted={reload} />;
  const there = data.rows.filter((r) => r.total).length;
  if (!there) return <Empty title={NOTHING[of]}>{data.nameless > 0 ? nameless(data.nameless) : tr`Quando houver, cada um terá aqui a sua linha.`}</Empty>;

  const sections = data.chapters.flatMap((c) => c.sections.map((s) => ({ ...s, chapter: c, label: c.sections.length > 1 && s.name === c.name ? tr`Abertura do capítulo` : s.name })));
  const where = new Map(sections.map((s) => [s.key, s]));
  const count = (n: number) => (cites ? times(n) : times(n, tr`vez`, tr`vezes`));
  const name = (r: ScoreRow, long = 1000) => (of === 'work' ? nameOf({ ...r, kind: 'work' }, long) : cut(r.name, long));
  const row = data.rows.find((r) => r.key === (at.cell?.row ?? at.row) && r.total);
  const section = where.get(at.cell?.column ?? at.column ?? '');
  const sheet = (): Row[] => [
    [ONE[of], ...(of === 'work' ? [tr`Autor`, tr`Ano`] : []), 'Total', tr`Capítulos`, tr`Primeira seção`, ...sections.map((s) => `${s.chapter.name} › ${s.label} [${s.words}]`)],
    ...found.map((r): Row => {
      const counts = new Map(r.counts.map((c) => [c.section, c.count]));
      const first = r.total ? where.get(r.counts[0].section) : undefined;
      return [r.name, ...(of === 'work' ? [r.author, r.year || null] : []), r.total, r.chapters, first && `${first.chapter.name} › ${first.label}`, ...sections.map((s) => counts.get(s.key) ?? 0)];
    }),
  ];
  const file = tr`partitura-${title}`;

  return (
    <WithPanel panel={row ? <Places key={`${row.key}|${section?.key ?? ''}`} row={row} of={of} notes={notes} section={at.cell ? section : undefined} data={data} where={where} version={version} name={name} count={count} />
      : section ? <InSection section={section} rows={data.rows} name={name} /> : <About data={data} of={of} notes={notes} sections={sections} />}>
      <div className="card overflow-hidden min-w-0">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2 border-b border-line text-xs text-muted">
          <input className="input w-40" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr`Procurar na lista`} aria-label={tr`Procurar na lista`} />
          <label>{tr`Ordenar por`} <select className="input ml-1" value={order} onChange={(e) => change({ ordem: e.target.value || null })}>{Object.entries(ORDERS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          <label>{tr`Mostrar`} <select className="input ml-1" value={most} onChange={(e) => change({ quantos: e.target.value || null })}>{['10', '', '50', '100', 'todos'].map((k) => <option key={k} value={k}>{MOST[k as keyof typeof MOST]}</option>)}</select></label>
          {!cites && <label className="flex items-center gap-1.5"><input type="checkbox" checked={notes} onChange={(e) => change({ notas: e.target.checked ? 1 : null, s: null })} />{of === 'person' ? tr`Contar também em notas e citações` : tr`Contar também nas notas`}</label>}
          <span className="ml-auto flex gap-2">{shown.length > 0 && <SaveSvg save={() => saveSvg(svg.current!, file)} />}<ExportCsv name={fileName(file)} part={!!wanted} rows={sheet} /></span>
        </div>
        {!shown.length ? <p className="text-muted p-4">{tr`Nada com este nome.`}</p>
          : <Drawing svg={svg} rows={shown} all={data} sections={sections} name={name} count={count} title={title} note={shown.length < there ? tr`Aparecem ${shown.length} de ${there}.` : ''} />}
      </div>
    </WithPanel>
  );
}

// --------------------------------------------------------------------------- the drawing

type Names = (r: ScoreRow, long?: number) => string;
type Count = (n: number) => string;
/** What the mouse or the keyboard is on, or was clicked: a mark has the two. */
interface Spot { row?: string; section?: string }
const spotOf = (e: SyntheticEvent): Spot => { const { row, section } = (e.target as Element).closest<SVGElement>('[data-row], [data-section]')?.dataset ?? {}; return { row, section }; };

function Drawing({ svg, rows, all, sections, name, count, title, note }: {
  svg: React.RefObject<SVGSVGElement | null>; rows: ScoreRow[]; all: Drawn; sections: Omit<Column, 'x' | 'width' | 'middle'>[]; name: Names; count: Count; title: string; note: string;
}) {
  const at = useChosen();
  const [ref, width] = useWidth<HTMLDivElement>();
  const [over, setOver] = useState<Spot>({});
  const gaps = GAP * (all.chapters.length - 1);
  const W = Math.max(width, LEFT + RIGHT + gaps + sections.length * NARROW, 620);
  const H = TOP + rows.length * ROW + BOTTOM;

  /** Each section is as wide as it is long, over the least that can be clicked. */
  const columns = useMemo(() => {
    const words = d3.sum(sections, (s) => s.words) || 1;
    const spare = W - LEFT - RIGHT - gaps - sections.length * NARROW;
    let x = LEFT;
    return new Map(sections.map((s, i): [string, Column] => {
      if (i && sections[i - 1].chapter !== s.chapter) x += GAP;
      const wide = NARROW + (spare * s.words) / words;
      const column = { ...s, x, width: wide, middle: x + wide / 2 };
      x += wide;
      return [s.key, column];
    }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [all, W]);
  const most = d3.max(all.rows, (r) => d3.max(r.counts, (c) => c.count)) ?? 1;
  const chapters = all.chapters.map((c) => { const [a, b] = [columns.get(c.sections[0].key)!, columns.get(c.sections[c.sections.length - 1].key)!]; return { ...c, x: a.x, width: b.x + b.width - a.x }; });

  const move = (e: SyntheticEvent) => { const next = spotOf(e); setOver((was) => (was.row === next.row && was.section === next.section ? was : next)); };
  const press = (e: MouseEvent | KeyboardEvent) => {
    if ('key' in e && e.key !== 'Enter' && e.key !== ' ') return;
    const { row, section } = spotOf(e);
    if (row == null && section == null) return;
    e.preventDefault();
    at.choose(row == null ? `o\n${section}` : section == null ? `l\n\n${row}` : `c\n${section}\n${row}`);
  };
  const acts = { onMouseOver: move, onMouseLeave: () => setOver({}), onFocus: move, onBlur: () => setOver({}), onClick: press, onKeyDown: press };

  const overRow = rows.find((r) => r.key === over.row);
  const overColumn = columns.get(over.section ?? '');
  const here = overRow?.counts.find((c) => c.section === over.section)?.count;
  const placeOf = (s: Column) => (s.chapter.sections.length > 1 ? `${s.label} (${cut(s.chapter.name, 60)})` : cut(s.chapter.name, 90));
  const lit = over.section ?? at.cell?.column ?? at.column;

  /** In the one that stays on top the sections can be clicked; the other is for who takes the drawing away. */
  const axis = (live: boolean) => (
    <g aria-hidden={live ? undefined : true}>
      <g fill={MUTED}>
        <text x={W - 42} y={38} textAnchor="end">Total</text><text x={W - 8} y={38} textAnchor="end">{tr`Cap.`}</text>
        {chapters.map((c) => { const fits = Math.floor(c.width / 6); return fits > 3 && <text key={c.key} x={c.x} y={16} fill={INK}>{c.name.length <= fits ? c.name : cut(shortChapter(c), fits)}</text>; })}
      </g>
      {[...columns.values()].map((s) => {
        const number = /^\d+(?:\.\d+)*/.exec(s.name)?.[0] ?? '';
        const on = lit === s.key;
        return (
          <g key={s.key} {...(live && { 'data-section': s.key, tabIndex: 0, role: 'button', className: 'cursor-pointer', 'aria-pressed': at.column === s.key, 'aria-label': tr`${placeOf(s)}: ver tudo o que há na seção` })}>
            <rect x={s.x + 0.5} y={25} width={s.width - 1} height={17} rx={2} fill={on ? 'var(--color-edge)' : 'var(--color-raised)'} />
            {number && number.length * 6 + 4 < s.width && <text x={s.middle} y={37} textAnchor="middle" fontSize="10" fill={on ? 'var(--color-strong)' : MUTED}>{number}</text>}
          </g>
        );
      })}
    </g>
  );

  return (
    <>
      <Hint>{overRow && overColumn && here ? <><b className="text-ink">{name(overRow, 90)}</b> {tr`em ${placeOf(overColumn)}: ${count(here)}, de ${overRow.total} ao todo.`}{overRow.counts[0].section === overColumn.key && ` ${tr`É a primeira aparição.`}`}</>
        : overRow ? <><b className="text-ink">{name(overRow, 90)}</b>: {reach(overRow, columns, count)}</>
        : overColumn ? <><b className="text-ink">{placeOf(overColumn)}</b>: {tr`${many(overColumn.words)} palavras.`}</>
        : <>{note} {tr`Clique em uma marca para ler os trechos da seção, no nome para ler todos, ou em uma seção, no alto, para ver o que há nela.`}</>}</Hint>
      <div ref={ref} className="overflow-auto max-h-[calc(100vh-280px)]">
        {width > 0 && <svg width={W} height={TOP} className="sticky top-0 z-10 block" style={{ marginBottom: -TOP }} role="group" aria-label={tr`Seções`} fontSize="11" {...acts}><rect width={W} height={TOP} fill={SURFACE} />{axis(true)}</svg>}
        {width > 0 && (
          <svg ref={svg} width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block" role="group" aria-label={tr`Partitura: ${title}`} fontFamily="var(--font-sans)" fontSize="11" {...acts}>
            <rect data-back width={W} height={H} fill={SURFACE} />
            {axis(false)}
            {chapters.slice(1).map((c) => <line key={c.key} x1={c.x - GAP / 2} x2={c.x - GAP / 2} y1={4} y2={H} stroke={LINE} />)}
            {rows.map((r, i) => (
              <Line key={r.key} row={r} y={TOP + i * ROW} width={W} columns={columns} most={most} alone={r.chapters === 1 && chapters.length > 1} name={name} count={count}
                over={over.row === r.key} chosen={at.row === r.key ? 'row' : at.cell?.row === r.key ? at.cell.column : ''} />
            ))}
          </svg>
        )}
      </div>
    </>
  );
}

/** `12 vezes, em 3 capítulos, de “A plateia” a “Os ensaios”.` */
function reach(r: ScoreRow, where: Map<string, { name: string }>, count: Count) {
  const title = (key: string) => cut(where.get(key)!.name, 70);
  const [first, last] = [r.counts[0].section, r.counts[r.counts.length - 1].section];
  const chapters = times(r.chapters, tr`capítulo`, tr`capítulos`);
  return first === last ? tr`${count(r.total)}, só em “${title(first)}”.` : tr`${count(r.total)}, em ${chapters}, de “${title(first)}” a “${title(last)}”.`;
}

// The mouse goes over hundreds of marks: only the line it enters and the one it leaves are drawn again.
const Line = memo(function Line({ row: r, y, width, columns, most, alone, name, count, over, chosen }: {
  row: ScoreRow; y: number; width: number; columns: Map<string, Column>; most: number; /** In one chapter, when there are others. */ alone: boolean; name: Names; count: Count; over: boolean; /** `row`, the section, or nothing. */ chosen: string;
}) {
  const middle = y + ROW / 2;
  const marks = r.counts.flatMap((c) => { const s = columns.get(c.section); return s ? [{ ...c, s }] : []; });
  const color = alone ? 'var(--color-grey)' : 'var(--series-1)';
  return (
    <g data-row={r.key} className="cursor-pointer">
      <rect x={0} y={y} width={width} height={ROW} fill={over || chosen ? 'var(--color-raised)' : 'transparent'} />
      <text x={LEFT - 14} y={middle + 4} textAnchor="end" fill={INK} tabIndex={0} role="button" aria-pressed={chosen === 'row'} aria-label={tr`${name(r)}: ${reach(r, columns, count)} Ler todos os trechos`}>{cut(name(r, r.author ? Math.max(6, FITS - 9 - surname(r.author.split(';')[0]).length) : FITS), FITS)}</text>
      {marks.length > 1 && <line x1={marks[0].s.middle} x2={marks[marks.length - 1].s.middle} y1={middle} y2={middle} stroke={color} strokeWidth={3} strokeOpacity={0.4} strokeLinecap="round" />}
      {marks.map((m, i) => (
        <g key={m.section} data-row={r.key} data-section={m.section} tabIndex={0} role="button" aria-pressed={chosen === m.section} aria-label={`${name(r, 60)}, ${m.s.label}: ${count(m.count)}${i ? '' : tr`, primeira aparição`}`}>
          <rect x={m.s.middle - LARGEST} y={y + 1} width={2 * LARGEST} height={ROW - 2} fill="transparent" />
          <circle cx={m.s.middle} cy={middle} r={Math.max(LEAST, LARGEST * Math.sqrt(m.count / most))} fill={color} stroke={SURFACE} strokeWidth={1} />
          {(!i || chosen === m.section) && <circle cx={m.s.middle} cy={middle} r={Math.max(LEAST, LARGEST * Math.sqrt(m.count / most)) + 1.5} fill="none" stroke={chosen === m.section ? 'var(--color-accent)' : 'var(--color-strong)'} strokeWidth={chosen === m.section ? 2.5 : 1.5} />}
        </g>
      ))}
      <text x={width - 42} y={middle + 4} textAnchor="end" fill={INK}>{r.total}</text>
      <text x={width - 8} y={middle + 4} textAnchor="end" fill={MUTED}>{r.chapters}</text>
    </g>
  );
}, (a, b) => a.row === b.row && a.y === b.y && a.columns === b.columns && a.most === b.most && a.over === b.over && a.chosen === b.chosen);

// --------------------------------------------------------------------------- the panel

const nameless = (n: number) => (n === 1 ? tr`Uma citação é de fonte que não diz de onde é, e não tem linha.` : tr`${n} citações são de fontes que não dizem de onde são, e não têm linha.`);

/** The passages of a line, or of one of its marks. The flag of the top is for the section or for the whole line, and that of each passage is tied to it. */
function Places({ row: r, of, notes, section, data, where, version, name, count }: {
  row: ScoreRow; of: ScoreOf; notes: boolean; section?: Omit<Column, 'x' | 'width' | 'middle'>; data: Drawn; where: Map<string, Omit<Column, 'x' | 'width' | 'middle'>>; version: string; name: Names; count: Count;
}) {
  const at = useChosen();
  const places = useData(() => api.dissertationScorePlaces(of, r.key, section?.key ?? '', notes), [of, r, section?.key, notes, version]);
  const here = section && r.counts.find((c) => c.section === section.key)?.count;
  const summary = reach(r, where, count);
  const first = !section || r.counts[0].section === section.key;
  const short = name(r, 80);
  const goal = section ? { title: tr`Rever ${short} em “${cut(section.label, 120)}”`, note: summary, chapter: section.chapter.key, section: section.name } : { title: tr`Rever ${short} ao longo da dissertação`, note: summary };
  return (
    <>
      <CloseButton className="float-right ml-2" onClick={() => at.choose(null)} />
      <h2 className="title break-words">{name(r)}</h2>
      {section && <p className="text-xs mt-1">{tr`${count(here ?? 0)} em “${section.label}”.`}{section.label !== section.chapter.name && <span className="text-muted"> {section.chapter.name}</span>}</p>}
      <p className="text-muted text-xs mt-1">{section && `${tr`Ao todo:`} `}{summary}</p>
      <div className="flex flex-wrap items-center gap-2 mt-3">
        <MakeGoal of={goal.title} start={goal} />
        {section && here !== r.total && <button className="btn" onClick={() => at.choose(`l\n\n${r.key}`)}>{tr`Ler todos os trechos (${r.total})`}</button>}
      </div>
      {!places.data ? <Loading error={places.error} /> : (
        <ByChapter places={places.data} chapters={data.chapters} note={(p, i) => first && !i && <strong className="text-accent font-medium">{(p.section || p.note > 0) && ' · '}{tr`primeira vez`}</strong>}
          action={(p, i) => <MakeGoal key={i} of={tr`${short}, neste trecho`} start={{ title: tr`Rever ${short} neste trecho`, chapter: p.chapter, text: p.before + p.hit + p.after, section: p.section }} />} />
      )}
    </>
  );
}

function InSection({ section: s, rows, name }: { section: Omit<Column, 'x' | 'width' | 'middle'>; rows: ScoreRow[]; name: Names }) {
  const at = useChosen();
  const here = d3.sort(rows.flatMap((r) => { const c = r.counts.find((x) => x.section === s.key); return c ? [{ r, n: c.count, begins: r.counts[0] === c }] : []; }), (x) => -x.n);
  const begins = here.filter((x) => x.begins).length;
  return (
    <>
      <CloseButton className="float-right ml-2" onClick={() => at.choose(null)} />
      <h2 className="title">{s.label}</h2>
      <p className="text-muted text-xs mt-1">{s.label !== s.chapter.name && `${s.chapter.name} · `}{tr`${many(s.words)} palavras`}</p>
      <div className="mt-3 mb-3"><MakeGoal key={s.key} of={s.label} start={{ chapter: s.chapter.key, section: s.name }} /></div>
      {!here.length ? <p className="text-muted">{tr`Nada da lista está nesta seção.`}</p> : <p className="text-xs mb-1">{tr`Nesta seção: ${here.length}. Pela primeira vez: ${begins}.`}</p>}
      {here.map(({ r, n, begins: first }) => (
        <button key={r.key} className="row flex w-full gap-3 text-left py-1.5 px-2 border-t border-line rounded-none" onClick={() => at.choose(`c\n${s.key}\n${r.key}`)}>
          <span className="flex-1 min-w-0 break-words">{name(r, 90)}{first && <span className="text-xs text-accent"> · {tr`primeira vez`}</span>}</span><span className="tabular-nums">{n}</span>
        </button>
      ))}
    </>
  );
}

const Sample = ({ children }: { children: ReactNode }) => <svg className="inline-block align-middle mr-1.5" width="44" height="18" viewBox="0 0 44 18" aria-hidden>{children}</svg>;

function About({ data, of, notes, sections }: { data: Drawn; of: ScoreOf; notes: boolean; sections: Omit<Column, 'x' | 'width' | 'middle'>[] }) {
  const at = useChosen();
  const absent = data.rows.filter((r) => !r.total);
  const thread = (color: string) => <><line x1={8} x2={36} y1={9} y2={9} stroke={color} strokeWidth={3} strokeOpacity={0.4} strokeLinecap="round" /><circle cx={8} cy={9} r={4} fill={color} /><circle cx={36} cy={9} r={6} fill={color} /></>;
  return (
    <>
      <h2 className="title mb-2">{tr`Como ler a partitura`}</h2>
      <p className="text-xs text-muted">{tr`A dissertação vai da esquerda para a direita, e cada seção ocupa o espaço das palavras que tem. Cada linha liga a primeira aparição à última: uma linha comprida com poucas marcas é algo que some e volta.`}</p>
      <ul className="text-xs text-muted mt-3 space-y-1.5">
        <li><Sample>{thread('var(--series-1)')}</Sample>{tr`Está em mais de um capítulo.`}</li>
        <li><Sample>{thread('var(--color-grey)')}</Sample>{tr`Está em um capítulo só.`}</li>
        <li><Sample><circle cx={22} cy={9} r={5} fill="var(--series-1)" /><circle cx={22} cy={9} r={6.5} fill="none" stroke="var(--color-strong)" strokeWidth={1.5} /></Sample>{tr`O contorno é a primeira aparição, e o tamanho, quantas vezes aparece na seção.`}</li>
      </ul>
      <p className="text-xs text-muted mt-3">{of === 'person' ? (notes ? tr`Contam o texto, as notas e as citações. Os nomes que você juntou são uma pessoa, e quem você tirou da lista não aparece.` : tr`Conta só o texto, sem as notas e as citações. Os nomes que você juntou são uma pessoa, e quem você tirou da lista não aparece.`)
        : of === 'term' || of === 'place' ? tr`As listas são as de Vocabulário e lugares, em Mapas. O que está em um título conta na seção dele.`
        : tr`Contam as citações do texto e das notas, estas na seção que as chama. De um apud, conta a obra que você leu.`}</p>
      {data.nameless > 0 && <p className="text-xs text-muted mt-2">{nameless(data.nameless)}</p>}
      {absent.length > 0 && <p className="text-xs text-muted mt-2">{tr`Não aparecem em nenhum capítulo:`} {absent.map((r) => r.name).join(', ')}.</p>}
      <h2 className="title mt-5">{tr`Seções`}</h2>
      <p className="text-xs text-muted">{tr`Uma seção vai de um título ao seguinte, de qualquer nível.`}</p>
      {data.chapters.map((c) => (
        <section key={c.key} className="text-xs">
          <h3 className="font-semibold mt-3 mb-1">{c.name}</h3>
          {sections.filter((s) => s.chapter === c).map((s) => <button key={s.key} className="row flex w-full gap-3 text-left py-1 px-1 border-t border-line rounded-none" onClick={() => at.choose(`o\n${s.key}`)}><span className="flex-1 min-w-0 break-words">{s.label}</span><span className="tabular-nums text-muted">{many(s.words)}</span></button>)}
        </section>
      ))}
    </>
  );
}
