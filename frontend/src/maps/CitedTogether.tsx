import { FormEvent, useEffect, useMemo, useRef, useState } from 'react';
import * as d3 from 'd3';
import { api } from '../api';
import { useShared } from '../App';
import { listOf } from '../codes/shared';
import { SaveSvg } from '../components/SaveAs';
import { listed, Row } from '../csv';
import { CloseButton } from '../icons';
import { LOCALE, tr } from '../lang';
import { href, LINKS } from '../route';
import { announce } from '../sync';
import { CitedTogether as Together } from '../types';
import { Empty, ErrorNote, Loading, saveSvg, Tabs, useAction, useData } from '../ui';
import { Checked, currentOptions, cut, ExportCsv, fullWork, Hint, INK, isLimited, Passages, pressable, scopeKey, SURFACE, surname, times, useEscape, useMap, useScope, useWidth, WithPanel } from './shared';

type By = 'author' | 'work';
type Cited = Together['cited'][number];
type Pair = Together['pairs'][number];
type Data = Together & { by: By };

const BY: Record<By, string> = { author: tr`Por autor`, work: tr`Por obra` };
const inWorks = (n: number) => times(n, tr`obra`, tr`obras`);
const inPlaces = (n: number) => times(n, tr`lugar`, tr`lugares`);
const nameOf = (c: Cited) => (c.title ? `${c.author ? `${c.author}, ` : ''}${cut(c.title, 90)}${c.year && !c.title.includes(String(c.year)) ? ` (${c.year})` : ''}` : c.author);
const both = (data: Data, p: Pair) => tr`${nameOf(data.cited[p.a])} e ${nameOf(data.cited[p.b])}`;
/** What is chosen, in the address: by the keys, as the places change with the filters. */
const pairKey = (data: Data, p: Pair) => `p\n${data.cited[p.a].key}\n${data.cited[p.b].key}`;
const oneKey = (c: Cited) => `u\n${c.key}`;

/** The authors marked for a current: in the address, a name in each line, so that they are there after reading a passage in the Reader. */
function useMarked(by: By) {
  const { params, change } = useMap();
  const text = LINKS && by === 'author' ? params.get('marcados') : null;
  const marked = useMemo(() => new Set(listOf(text)), [text]);
  const keep = (names: Iterable<string>) => change({ marcados: [...new Set(names)].join('\n') || null });
  const mark = (names: string[], on: boolean) => keep(on ? [...marked, ...names] : [...marked].filter((n) => !names.includes(n)));
  return { marked, mark, clear: () => keep([]) };
}
type Marking = ReturnType<typeof useMarked>;

/** Which authors, or works, are cited in the same notes: a list of pairs and, beside it, a drawing of those that two works have. */
export function CitedTogether() {
  const scope = useScope();
  const { params, change } = useMap();
  const by: By = params.get('por') === 'obra' ? 'work' : 'author';
  const marking = useMarked(by);
  const { data, error } = useData(() => api.citedTogether(scope, by).then((d) => ({ ...d, by })), [scopeKey(scope), by]);
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 mb-3">
        <Tabs value={by} options={BY} onChange={(b) => change({ por: b === 'work' ? 'obra' : null, s: null })} />
      </div>
      {!data ? <Loading error={error} /> : !data.total ? (
        <Empty title={tr`Nada citado junto`}>{isLimited(scope) || scope.current || scope.year_from || scope.year_to ? tr`Nenhuma nota passa pelos filtros escolhidos acima com duas citações de autores diferentes.` : tr`Nenhuma das ${inWorks(data.read)} com citações lidas cita dois autores na mesma nota.`}</Empty>
      ) : (
        <>
          <div className="text-xs text-muted mb-3 max-w-5xl space-y-1">
            <p>{tr`Das ${inWorks(data.read)} com citações lidas, ${data.joining} ${data.joining === 1 ? tr`cita` : tr`citam`} ${data.by === 'author' ? tr`dois autores` : tr`duas obras`} na mesma nota.`} <strong className="font-medium text-ink">{data.shared ? tr`${times(data.shared, tr`par está`, tr`pares estão`)} em duas obras ou mais` : tr`Nenhum par está em duas obras`}</strong>{tr`, e ${(data.total - data.shared).toLocaleString(LOCALE)} em uma só.`}</p>
          </div>
          {LINKS && data.by === 'author' && <ToCurrent marking={marking} />}
          <Pairs data={data} marking={marking} />
        </>
      )}
    </>
  );
}

function Pairs({ data, marking }: { data: Data; marking: Marking }) {
  const scope = useScope();
  const { chosen, choose } = useMap();
  useEscape(() => chosen && choose(null));
  const pair = chosen.startsWith('p') ? data.pairs.find((p) => pairKey(data, p) === chosen) : undefined;
  const one = chosen.startsWith('u') ? data.cited.findIndex((c) => oneKey(c) === chosen) : -1;
  const works = useMemo(() => new Map(data.works.map((w) => [w.id, w])), [data]);

  /** Every pair, also those of one work that did not fit. */
  const sheet = async (): Promise<Row[]> => {
    const whole = data.pairs.length < data.total ? await api.citedTogether(scope, data.by, true) : data;
    const names = new Map(whole.works.map((w) => [w.id, fullWork(w)]));
    const cited = (c: Cited) => (data.by === 'author' ? [c.author, c.works] : [c.author, c.title, c.year || null, c.works]);
    return [
      [...(data.by === 'author' ? [tr`Primeiro autor`, tr`Obras que citam o primeiro`, tr`Segundo autor`, tr`Obras que citam o segundo`]
        : [tr`Primeiro autor`, tr`Primeira obra`, tr`Ano da primeira`, tr`Obras que citam a primeira`, tr`Segundo autor`, tr`Segunda obra`, tr`Ano da segunda`, tr`Obras que citam a segunda`]),
      tr`Obras que citam os dois juntos`, tr`Notas ou páginas`, tr`Citações`, tr`Quem cita`],
      ...whole.pairs.map((p) => [...cited(whole.cited[p.a]), ...cited(whole.cited[p.b]), p.citing.length, p.places, p.ids.length, listed(p.citing.map((w) => names.get(w)!))]),
    ];
  };
  /** Two works of one person, that may repeat a note, are not two opinions. */
  const by = (p: Pair) => {
    const authors = new Set(p.citing.map((w) => works.get(w)!.person ?? (works.get(w)!.author || w))).size;
    return authors < p.citing.length ? tr`${inWorks(p.citing.length)}, de ${times(authors, tr`autor`, tr`autores`)}` : inWorks(p.citing.length);
  };
  return (
    <WithPanel panel={pair ? <Passages title={both(data, pair)} note={tr`juntos em ${by(pair)}, e em ${inPlaces(pair.places)}`} ids={pair.ids} onBack={() => choose(null)} back={tr`Voltar`} />
      : one >= 0 ? <One data={data} at={one} marking={marking} /> : <List data={data} marking={marking} />}>
      <div className="min-w-0">
        <Drawing data={data} pair={pair} one={one} marked={marking.marked} sheet={sheet} />
        <p className="text-xs text-muted mt-2 max-w-4xl">{tr`Juntos é na mesma nota ou, se a citação está no corpo do texto, na mesma página (no EPUB, no mesmo parágrafo). Quem cita a si mesmo não conta.`} {data.by === 'author' ? tr`Uma citação que só traz o sobrenome fica de fora, porque pode ser de outra pessoa. Ser citado junto não quer dizer concordar: leia os trechos antes de falar em corrente.` : tr`Uma obra que aparece com dois títulos conta como duas.`}</p>
      </div>
    </WithPanel>
  );
}

// --------------------------------------------------------------------------- the list

/** Marks both, and is half marked when only one of them is. */
function MarkBoth({ names, marking }: { names: string[]; marking: Marking }) {
  const box = useRef<HTMLInputElement>(null);
  const on = names.filter((n) => marking.marked.has(n)).length;
  useEffect(() => { box.current!.indeterminate = on > 0 && on < names.length; });
  return <input ref={box} type="checkbox" className="saved:hidden mt-2" aria-label={tr`Marcar ${names.join(tr` e `)}`} title={tr`Marcar os dois para uma corrente`} checked={on === names.length} onChange={() => marking.mark(names, on < names.length)} />;
}

function PairRow({ data, p, marking, other }: { data: Data; p: Pair; marking: Marking; /** In the list of one of them, only the other is named. */ other?: number }) {
  const { choose } = useMap();
  const shown = other == null ? [data.cited[p.a], data.cited[p.b]] : [data.cited[other]];
  return (
    <div className="flex items-start gap-1.5 border-t border-line">
      {data.by === 'author' && <MarkBoth names={[data.cited[p.a].author, data.cited[p.b].author]} marking={marking} />}
      <button className="row flex-1 min-w-0 flex gap-2 text-left text-xs px-1.5 py-1.5" onClick={() => choose(pairKey(data, p))}>
        <span className="flex-1 min-w-0">{shown.map((c) => <span key={c.key} className={data.by === 'author' ? 'block' : 'block truncate'}>{nameOf(c)}</span>)}</span>
        <span className="text-right whitespace-nowrap tabular-nums">{inWorks(p.citing.length)}<span className="block text-muted">{inPlaces(p.places)}</span></span>
      </button>
    </div>
  );
}

function List({ data, marking }: { data: Data; marking: Marking }) {
  const [many, single] = [data.pairs.filter((p) => p.citing.length > 1), data.pairs.filter((p) => p.citing.length === 1)];
  const part = (title: string, some: Pair[], all: number, note: string) => some.length > 0 && (
    <section className="mb-4">
      <h2 className="font-semibold mb-1">{title} <span className="text-muted font-normal tabular-nums">{all.toLocaleString(LOCALE)}</span></h2>
      {some.length < all && <p className="text-xs text-muted mb-1">{note}{LINKS && tr` O CSV traz todos.`}</p>}
      {some.map((p) => <PairRow key={`${p.a}-${p.b}`} data={data} p={p} marking={marking} />)}
    </section>
  );
  return (
    <>
      <p className="text-xs text-muted mb-3">{tr`Clique em um par para ler os trechos, obra por obra.`}</p>
      {part(tr`Em duas obras ou mais`, many, data.shared, tr`Aqui estão os ${many.length} que mais obras citam.`)}
      {part(tr`Em uma obra só`, single, data.total - data.shared, tr`Aqui estão os ${single.length} que ela mais repete.`)}
    </>
  );
}

/** With whom one of them is cited. */
function One({ data, at, marking }: { data: Data; at: number; marking: Marking }) {
  const { choose } = useMap();
  const c = data.cited[at];
  const marked = marking.marked.has(c.author);
  return (
    <>
      <CloseButton className="float-right ml-2" onClick={() => choose(null)} />
      <h2 className="title">{nameOf(c)}</h2>
      <p className="text-xs text-muted mt-1">{tr`${data.by === 'author' ? tr`Citado` : tr`Citada`} em ${inWorks(c.works)} de outros autores.`}</p>
      {data.by === 'author' && <button className="btn mt-3 saved:hidden" aria-pressed={marked} onClick={() => marking.mark([c.author], !marked)}>{marked ? tr`Desmarcar` : tr`Marcar para uma corrente`}</button>}
      <h3 className="font-semibold mt-4 mb-1">{tr`Junto com`}</h3>
      {data.pairs.filter((p) => p.a === at || p.b === at).map((p) => <PairRow key={`${p.a}-${p.b}`} data={data} p={p} marking={marking} other={p.a === at ? p.b : p.a} />)}
      {data.pairs.length < data.total && <p className="text-xs text-muted mt-3">{tr`Só os pares que estão na lista.`}{LINKS && tr` O CSV traz todos.`}</p>}
    </>
  );
}

// --------------------------------------------------------------------------- a current

/** Puts the authors that were marked in a current, new or not. It is the user who says that they are one. */
function ToCurrent({ marking: { marked, mark, clear } }: { marking: Marking }) {
  const { authors, refresh } = useShared();
  // Another window may have made one: it is told by `refresh`, and so is this one.
  const { data: currents } = useData(api.currents, [authors]);
  const [to, setTo] = useState(0);
  const [name, setName] = useState('');
  const [done, setDone] = useState<{ id: number; name: string; authors: number } | null>(null);
  const { busy, error, run } = useAction();
  const names = [...marked];
  useEffect(() => { if (names.length) setDone(null); }, [names.length]);

  const save = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const c = to ? await api.addToCurrent(to, names) : await api.createCurrent({ name: name.trim(), parent_id: null, names });
      setDone({ id: c.id, name: c.name, authors: new Set(c.members.map((m) => m.name)).size });
      setName('');
      clear();
      announce({ what: 'currents' });
      await refresh();
    });
  };
  return (
    <div className="card px-3 py-2 mb-3 text-xs saved:hidden">
      {!names.length ? (
        <p className="text-muted" role="status">{done ? <>{tr`A corrente “${done.name}” tem agora ${times(done.authors, tr`autor`, tr`autores`)}.`} <a className="link" href={href('mapas', 'correntes', { corrente: done.id })}>{tr`Abrir`}</a></> : tr`Marque autores na lista ou no desenho para criar com eles uma corrente, ou para pô-los em uma que já existe.`}</p>
      ) : (
        <form onSubmit={save} data-writing className="flex flex-wrap items-center gap-2">
          <span className="text-muted">{times(names.length, tr`autor marcado`, tr`autores marcados`)}</span>
          {names.map((n) => <button key={n} type="button" className="btn" aria-label={tr`Desmarcar ${n}`} onClick={() => mark([n], false)}>{n} <span className="text-muted">×</span></button>)}
          <button type="button" className="link" onClick={clear}>{tr`Desmarcar todos`}</button>
          <span className="flex flex-wrap items-center gap-2 ml-auto">
            {!!currents?.length && (
              <select className="input max-w-64" aria-label={tr`Corrente`} value={to} onChange={(e) => setTo(Number(e.target.value))}>
                <option value={0}>{tr`Em uma corrente nova`}</option>
                {currentOptions(currents)}
              </select>
            )}
            {!to && <input className="input w-56" required pattern=".*\S.*" value={name} onChange={(e) => setName(e.target.value)} placeholder={tr`Nome da nova corrente`} aria-label={tr`Nome da nova corrente`} />}
            <button className="btn btn-primary" disabled={busy || names.length > 50}>{to ? tr`Pôr na corrente` : tr`Criar corrente`}</button>
          </span>
          {names.length > 50 && <span className="basis-full text-muted">{tr`Até 50 autores de cada vez.`}</span>}
        </form>
      )}
      <ErrorNote>{error}</ErrorNote>
    </div>
  );
}

// --------------------------------------------------------------------------- the drawing

interface Spot { at: number; x: number; y: number; r: number; text: string; label: { x: number; y: number; anchor: 'start' | 'end' | 'middle' } | null }
interface Line { p: Pair; source: number; target: number }
const GAP = 22;

/** By the surname, or the whole name when others have the same; a work, also by its year. */
function shortNames(cited: Cited[], by: By): string[] {
  const brief = cited.map((c) => (by === 'author' ? surname(c.author) : c.author ? `${surname(c.author)}${c.year ? ` ${c.year}` : ''}` : cut(c.title, 22)));
  const same = d3.rollup(brief, (v) => v.length, (b) => b);
  return cited.map((c, i) => (same.get(brief[i])! < 2 ? brief[i] : by === 'author' ? cut(c.author, 30) : `${surname(c.author)}, ${cut(c.title, 22)}`));
}

/** Those tied to each other, directly or through others, the most numerous first. */
function groupsOf(lines: Line[]): Line[][] {
  const near = d3.group(lines.flatMap((l) => [[l.source, l], [l.target, l]] as const), ([n]) => n);
  const seen = new Set<number>();
  const groups: Line[][] = [];
  for (const start of near.keys()) {
    if (seen.has(start)) continue;
    const inside = new Set<Line>();
    const queue = [start];
    seen.add(start);
    for (let n = queue.pop(); n != null; n = queue.pop()) {
      for (const [, l] of near.get(n)!) {
        inside.add(l);
        for (const other of [l.source, l.target]) if (!seen.has(other)) { seen.add(other); queue.push(other); }
      }
    }
    groups.push([...inside]);
  }
  return groups.sort((a, b) => b.length - a.length);
}

/** One group, around nothing in particular: where each is, its name, and the room it all takes. */
function arrange(lines: Line[], cited: Cited[], names: string[], most: number, wide: number) {
  const spots: Spot[] = [...new Set(lines.flatMap((l) => [l.source, l.target]))].map((at, i) => ({ at, r: 4 + 7 * Math.sqrt(cited[at].works / most), text: names[at], label: null, x: 60 * Math.cos(i * 2.4) * Math.sqrt(i), y: 40 * Math.sin(i * 2.4) * Math.sqrt(i) }));
  if (spots.length === 2) {
    // By far the most common, and best read one over the other.
    spots.forEach((s, i) => { s.x = 0; s.y = i * 34; });
  } else {
    d3.forceSimulation(spots as d3.SimulationNodeDatum[])
      .force('link', d3.forceLink(lines.map((l) => ({ source: l.source, target: l.target }))).id((s) => (s as Spot).at).distance(58).strength(0.5))
      .force('apart', d3.forceManyBody().strength(-260).distanceMax(320))
      .force('x', d3.forceX(0).strength(0.03)).force('y', d3.forceY(0).strength(0.07))
      .force('collide', d3.forceCollide((s) => (s as Spot).r + 15).iterations(3))
      .stop().tick(320);
    // Wider than the page, it is drawn nearer: the names that no longer fit show when pointed at.
    const [x0, x1] = d3.extent(spots, (s) => s.x) as [number, number];
    if (x1 - x0 > wide - 180) for (const s of spots) s.x *= (wide - 180) / (x1 - x0);
  }
  const taken = spots.map((s) => ({ at: s.at, x0: s.x - s.r, x1: s.x + s.r, y0: s.y - s.r, y1: s.y + s.r }));
  for (const s of [...spots].sort((a, b) => b.r - a.r || a.at - b.at)) {
    const w = s.text.length * 6 + 4;
    for (const [dx, dy, anchor] of [[s.r + 5, 4, 'start'], [-s.r - 5, 4, 'end'], [0, -s.r - 5, 'middle'], [0, s.r + 13, 'middle'], [s.r, -s.r - 1, 'start'], [-s.r, -s.r - 1, 'end'], [s.r, s.r + 10, 'start'], [-s.r, s.r + 10, 'end']] as const) {
      const x0 = s.x + dx - (anchor === 'start' ? 0 : anchor === 'end' ? w : w / 2);
      const box = { at: -1, x0, x1: x0 + w, y0: s.y + dy - 10, y1: s.y + dy + 3 };
      if (taken.some((t) => t.at !== s.at && t.x0 < box.x1 && t.x1 > box.x0 && t.y0 < box.y1 && t.y1 > box.y0)) continue;
      taken.push(box);
      s.label = { x: dx, y: dy, anchor };
      break;
    }
  }
  const [x0, y0] = [d3.min(taken, (t) => t.x0)!, d3.min(taken, (t) => t.y0)!];
  for (const s of spots) { s.x -= x0; s.y -= y0; }
  return { spots, w: d3.max(taken, (t) => t.x1)! - x0, h: d3.max(taken, (t) => t.y1)! - y0 };
}

/** Each group by itself, the largest first, as high as there is room for it: most are a pair that is tied to no other. */
function layout(data: Data, lines: Line[], width: number) {
  const names = shortNames(data.cited, data.by);
  const most = d3.max(lines, (l) => Math.max(data.cited[l.source].works, data.cited[l.target].works)) ?? 1;
  const spots = new Map<number, Spot>();
  const taken: { x0: number; x1: number; y0: number; y1: number }[] = [];
  for (const g of groupsOf(lines).map((ls) => arrange(ls, data.cited, names, most, width - 2 * GAP)).sort((a, b) => b.h - a.h || b.w - a.w)) {
    let best = { x: GAP, y: Infinity };
    for (let x = GAP; x === GAP || x + g.w <= width - GAP; x += 12) {
      const below = taken.filter((t) => t.x0 < x + g.w + GAP && t.x1 + GAP > x);
      // Under any of those that are there, or at the top.
      const y = [GAP, ...below.map((t) => t.y1 + GAP)].filter((at) => below.every((t) => t.y0 >= at + g.h + GAP || t.y1 + GAP <= at)).reduce((a, b) => Math.min(a, b), Infinity);
      if (y < best.y) best = { x, y };
    }
    taken.push({ x0: best.x, x1: best.x + g.w, y0: best.y, y1: best.y + g.h });
    for (const s of g.spots) spots.set(s.at, { ...s, x: s.x + best.x, y: s.y + best.y });
  }
  return { spots, W: Math.ceil(Math.max(width, ...taken.map((t) => t.x1 + GAP))), H: Math.ceil(Math.max(0, ...taken.map((t) => t.y1)) + GAP) };
}

function Drawing({ data, pair, one, marked, sheet }: { data: Data; pair?: Pair; one: number; marked: Set<string>; sheet: () => Promise<Row[]> }) {
  const { choose } = useMap();
  const [ref, width] = useWidth<HTMLDivElement>();
  const svg = useRef<SVGSVGElement>(null);
  const [over, setOver] = useState<{ line?: Line; at?: number }>({});
  useEffect(() => setOver({}), [data]);
  const lines = useMemo(() => data.pairs.filter((p) => p.citing.length > 1).map((p): Line => ({ p, source: p.a, target: p.b })), [data]);
  const { spots, W, H } = useMemo(() => layout(data, lines, Math.max(560, width)), [data, lines, width]);
  const file = data.by === 'author' ? tr`citados-juntos-autores` : tr`citados-juntos-obras`;

  // What was chosen in the list may be in a part of the drawing that is out of sight. With the panel below, and not beside, it is the panel that has to stay on the screen.
  const chosen = pair ? pairKey(data, pair) : one >= 0 ? oneKey(data.cited[one]) : '';
  useEffect(() => {
    const there = chosen && matchMedia('(min-width: 80rem)').matches && svg.current?.querySelector('[data-chosen]');
    if (!there) return;
    const { top, bottom } = there.getBoundingClientRect();
    if (top < 0 || bottom > innerHeight) there.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [chosen]);

  // What the mouse is on and, without it, what was chosen.
  const pointed = !!over.line || over.at != null;
  const line = pointed ? over.line : lines.find((l) => l.p === pair);
  const at = pointed ? over.at : one >= 0 ? one : undefined;
  const lit = line ? [line] : at != null ? lines.filter((l) => l.source === at || l.target === at) : [];
  const near = lit.length ? new Set(lit.flatMap((l) => [l.source, l.target])) : null;
  const says = (l: Line) => tr`${both(data, l.p)}: juntos em ${inWorks(l.p.citing.length)}, e em ${inPlaces(l.p.places)}`;
  const saysOne = (n: number) => { const with_ = lines.filter((l) => l.source === n || l.target === n).length; return tr`${nameOf(data.cited[n])}: ligado a ${with_}, e citado em ${inWorks(data.cited[n].works)}`; };
  const thick = (l: Line) => 1.2 + 1.8 * (l.p.citing.length - 2);

  return (
    <div className="card overflow-clip">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 px-3 py-2 border-b border-line text-xs text-muted">
        <span className="flex-1 min-w-64">{data.by === 'author' ? tr`Só os pares que duas obras ou mais citam juntos. Quanto maior o círculo, mais obras citam o autor; quanto mais grossa a linha, mais obras juntam os dois.` : tr`Só os pares que duas obras ou mais citam juntos. Quanto maior o círculo, mais obras citam a obra; quanto mais grossa a linha, mais obras juntam as duas.`}{marked.size > 0 && <span className="saved:hidden"> {tr`Em laranja, os que você marcou.`}</span>}</span>
        <span className="ml-auto flex flex-wrap gap-2">
          <ExportCsv name={file} rows={sheet} />
          {lines.length > 0 && <SaveSvg save={() => saveSvg(svg.current!, file)} />}
        </span>
      </div>
      {!lines.length ? <p className="p-6 text-muted">{tr`Nenhuma das ${inWorks(data.read)} lidas repete um par de outra. A lista tem os que estão em uma obra só.`}</p> : (
        <>
          {/* The drawing may be taller than the window. */}
          <div className="sticky top-0 z-10 bg-card"><Hint>{line ? `${says(line)}.` : at != null ? `${saysOne(at)}.` : tr`Clique em uma linha para ler os trechos, ou em um círculo para ver com quem ele é citado.`}</Hint></div>
          <div ref={ref} className="overflow-x-auto">
            {width > 0 && (
              <svg ref={svg} width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block" fontFamily="var(--font-sans)" fontSize="11" onClick={(e) => { if (e.target === e.currentTarget) choose(null); }}>
                <rect data-back width={W} height={H} fill={SURFACE} pointerEvents="none" />
                {lines.map((l) => {
                  const [a, b] = [spots.get(l.source)!, spots.get(l.target)!];
                  const ends = { x1: a.x, y1: a.y, x2: b.x, y2: b.y };
                  const on = lit.includes(l);
                  return (
                    <g key={`${l.source}-${l.target}`} data-pair data-chosen={l.p === pair || undefined} {...pressable(says(l), () => choose(pairKey(data, l.p)))} onMouseEnter={() => setOver({ line: l })} onMouseLeave={() => setOver({})} onFocus={() => setOver({ line: l })} onBlur={() => setOver({})}>
                      <line {...ends} stroke={on ? 'var(--color-accent)' : 'var(--color-edge)'} strokeOpacity={near && !on ? 0.25 : 1} strokeWidth={thick(l) + (on ? 0.8 : 0)} />
                      <line {...ends} stroke="transparent" strokeWidth={12} />
                    </g>
                  );
                })}
                {[...spots.values()].map((s) => (
                  <g key={s.at} data-chosen={s.at === one || undefined} {...pressable(saysOne(s.at), () => choose(oneKey(data.cited[s.at])))} opacity={!near || near.has(s.at) ? 1 : 0.3}
                    onMouseEnter={() => setOver({ at: s.at })} onMouseLeave={() => setOver({})} onFocus={() => setOver({ at: s.at })} onBlur={() => setOver({})}>
                    <circle cx={s.x} cy={s.y} r={Math.max(11, s.r)} fill="transparent" />
                    <circle cx={s.x} cy={s.y} r={s.r} fill={marked.has(data.cited[s.at].author) ? 'var(--color-orange)' : 'var(--color-grey)'} stroke={s.at === one ? 'var(--color-strong)' : SURFACE} strokeWidth={2} />
                  </g>
                ))}
                <g pointerEvents="none" paintOrder="stroke" stroke={SURFACE} strokeWidth={3} strokeLinejoin="round">
                  {[...spots.values()].filter((s) => s.label || near?.has(s.at)).map((s) => {
                    const l = s.label ?? { x: 0, y: -s.r - 5, anchor: 'middle' as const };
                    return <text key={s.at} x={s.x + l.x} y={s.y + l.y} textAnchor={l.anchor} fill={INK} opacity={!near || near.has(s.at) ? 1 : 0.3}>{s.text}</text>;
                  })}
                </g>
              </svg>
            )}
          </div>
        </>
      )}
      <Checked of={data.reviewed} className="px-3 py-2 border-t border-line" />
    </div>
  );
}
