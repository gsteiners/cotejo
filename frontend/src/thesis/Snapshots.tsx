import { FormEvent, useMemo, useState } from 'react';
import * as d3 from 'd3';
import { api } from '../api';
import { IconButton } from '../icons';
import { LOCALE, tr, trn } from '../lang';
import { cut, LINE, MUTED, SURFACE, times, useMap, useWidth } from '../maps/shared';
import { dayOf } from '../reader/Closing';
import { href, useRoute } from '../route';
import { Against, Before, Chapter, DaySums, Dissertation, Snapshot } from '../types';
import { ErrorNote, Fold, Loading, Tabs, useAction, useData } from '../ui';

// The snapshots of the dissertation: keeping and naming them, and what the tables show when one is compared with. What is in one: services/snapshots.py.

const many = (n: number) => n.toLocaleString(LOCALE);
const isMine = (s: Snapshot) => s.made_by === 'user';

/** `Qualificação · 15/03/2027`. The hour comes only when another would have the same name. */
export function snapshotName(s: Snapshot, all: Snapshot[]) {
  const name = (x: Snapshot) => `${x.label || (isMine(x) ? tr`Guardado por você` : tr`Automático`)} · ${dayOf(x.at)}`;
  return all.some((x) => x.id !== s.id && name(x) === name(s)) ? `${name(s)}, ${s.at.slice(11, 16)}` : name(s);
}

/** The tables, compared with a snapshot: that which is open, or the first one when it cannot be compared, as the score. */
function useCompareHref() {
  const { id, params } = useRoute();
  const now = id === 'inteira' ? Object.fromEntries(params) : {};
  return (s: Snapshot) => href('dissertacao', 'inteira', { ...now, ver: now.ver === 'partitura' ? null : now.ver ?? null, com: s.id, s: null });
}

// --------------------------------------------------------------------------- keeping them

type Changed = (all: Snapshot[]) => void;

export function KeepSnapshot({ onChange, onClose }: { onChange: Changed; onClose: () => void }) {
  const { busy, error, run } = useAction();
  const send = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const label = String(new FormData(e.currentTarget).get('label'));
    run(async () => onChange(await api.keepSnapshot(label)));
  };
  return (
    <form onSubmit={send} className="mt-3 pt-3 border-t border-line">
      <div className="flex flex-wrap gap-2">
        <input className="input w-72" name="label" autoFocus maxLength={100} placeholder={tr`Nome, se quiser: Qualificação`} aria-label={tr`Nome do retrato`} onKeyDown={(e) => e.key === 'Escape' && onClose()} />
        <button className="btn btn-primary" disabled={busy}>{busy ? tr`Guardando…` : tr`Guardar`}</button>
        <button type="button" className="btn" disabled={busy} onClick={onClose}>{tr`Cancelar`}</button>
      </div>
      <p className="text-muted mt-2">{tr`Guarda só números, para comparar depois: as palavras de cada capítulo e quantas vezes aparecem as pessoas, os termos, os lugares, as obras e as fontes. O texto não é copiado.`}</p>
      <ErrorNote>{error}</ErrorNote>
    </form>
  );
}

/** When another folder is chosen and the old one is gone: only the user knows whether it is the same dissertation. */
export function LeftSnapshots({ left, onChange }: { left: NonNullable<Dissertation['left']>; onChange: (d: Dissertation) => void }) {
  const { busy, error, run } = useAction();
  const all = [left.count && times(left.count, tr`retrato guardado`, tr`retratos guardados`), left.goals && times(left.goals, tr`meta`, tr`metas`), left.lines && times(left.lines, tr`fio condutor`, tr`fios condutores`)].filter(Boolean);
  const kept = [all.slice(0, -1).join(', '), ...all.slice(-1)].filter(Boolean).join(tr` e `);
  const answer = (on: boolean) => run(async () => onChange(await api.bringSnapshots(left.folder, on)));
  return (
    <div role="status" className="mt-3 pt-3 border-t border-line">
      <p>{trn`A pasta de antes, ${<span className="break-all">{left.folder}</span>}, não está mais no lugar e tem ${kept}. É a mesma dissertação, em outro endereço?`}</p>
      <div className="flex flex-wrap items-center gap-2 mt-2">
        <button className="btn btn-primary" disabled={busy} onClick={() => answer(true)}>{tr`Sim, trazer`}</button>
        <button className="btn" disabled={busy} onClick={() => answer(false)}>{tr`Não, é outra`}</button>
        <span className="text-muted">{tr`Se for outra, tudo continua guardado, e volta a aparecer se a pasta de antes voltar.`}</span>
      </div>
      <ErrorNote>{error}</ErrorNote>
    </div>
  );
}

function OneSnapshot({ snapshot: s, all, onChange }: { snapshot: Snapshot; all: Snapshot[]; onChange: Changed }) {
  const compare = useCompareHref();
  const [naming, setNaming] = useState(false);
  const { busy, error, run } = useAction();
  const name = snapshotName(s, all);
  const send = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const label = String(new FormData(e.currentTarget).get('label'));
    run(async () => { onChange(await api.renameSnapshot(s.id, label)); setNaming(false); });
  };
  return (
    <li className="py-0.5">
      <div className={`flex flex-wrap items-center gap-2 ${isMine(s) ? '' : 'text-muted'}`}>
        {naming ? (
          <form onSubmit={send} className="flex flex-1 flex-wrap gap-2">
            <input className="input w-64" name="label" autoFocus maxLength={100} defaultValue={s.label} placeholder={tr`Nome do retrato`} aria-label={tr`Nome do retrato`} onKeyDown={(e) => e.key === 'Escape' && setNaming(false)} />
            <button className="btn btn-primary" disabled={busy}>{tr`Guardar`}</button>
            <button type="button" className="btn" disabled={busy} onClick={() => setNaming(false)}>{tr`Cancelar`}</button>
          </form>
        ) : (
          <>
            <span className="flex-1 min-w-48 break-words">{name}<span className="text-muted"> · {tr`${many(s.words)} palavras`}</span></span>
            <a className="link" href={compare(s)}>{tr`Comparar`}</a>
            <IconButton picture="pencil" name={tr`Dar nome a ${name}`} disabled={busy} onClick={() => setNaming(true)} />
            <IconButton picture="trash" name={tr`Apagar ${name}`} disabled={busy} onClick={() => confirm(tr`Apagar o retrato “${name}”? Ele não pode ser refeito. Os capítulos não são tocados.`) && run(async () => onChange(await api.deleteSnapshot(s.id)))} />
          </>
        )}
      </div>
      <ErrorNote>{error}</ErrorNote>
    </li>
  );
}

/** Those of the user, always in sight, and under them those that the program keeps by itself, by month. */
export function SnapshotList({ all, onChange }: { all: Snapshot[]; onChange: Changed }) {
  const mine = all.filter(isMine);
  const own = all.filter((s) => !isMine(s));
  const months = [...new Set(own.map((s) => s.at.slice(0, 7)))];
  const row = (s: Snapshot) => <OneSnapshot key={s.id} snapshot={s} all={all} onChange={onChange} />;
  return (
    <div className="mt-3 pt-3 border-t border-line">
      {all.length > 0 && <Curve all={all} />}
      <h3 className="font-semibold mb-1">{tr`Guardados por você`}</h3>
      {mine.length ? <ul className="max-w-3xl">{mine.map(row)}</ul> : <p className="text-muted mb-2">{tr`Nenhum ainda. Guarde um antes de entregar uma versão, como a da qualificação.`}</p>}
      {own.length > 0 && (
        <Fold id="retratos-automaticos" title={tr`Automáticos (${own.length})`} says={tr`um por semana, se algo mudou`}>
          <p className="text-muted mb-2">{tr`O programa guarda um ao abrir esta tela, se passaram sete dias desde o último retrato e as contagens mudaram. Dê nome a um deles para passá-lo para os seus, com a mesma data.`}</p>
          {months.map((m) => (
            <div key={m} className="mb-2">
              <h4 className="text-muted font-medium">{new Date(`${m}-01T12:00`).toLocaleDateString(LOCALE, { month: 'long', year: 'numeric' })}</h4>
              <ul className="max-w-3xl">{own.filter((s) => s.at.startsWith(m)).map(row)}</ul>
            </div>
          ))}
        </Fold>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------- the curve of all of them

interface Point { at: Date; name: string; sums: DaySums; /** The text of now has none. */ snapshot?: Snapshot }
type Reading = 'palavras' | 'densidade' | 'lados';
const decimal = (n: number) => n.toLocaleString(LOCALE, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const READINGS: Record<Reading, string> = { palavras: tr`Palavras`, densidade: tr`Citações por mil palavras`, lados: tr`Fontes e bibliografia` };
const SERIES: Record<Reading, { name: string; color: string; of: (s: DaySums) => number | null }[]> = {
  palavras: [{ name: tr`Palavras`, color: 'var(--series-1)', of: (s) => s.words }],
  densidade: [{ name: tr`Citações por mil palavras`, color: 'var(--series-1)', of: (s) => (s.citations == null || !s.words ? null : (1000 * s.citations) / s.words) }],
  lados: [{ name: tr`Fontes primárias`, color: 'var(--series-2)', of: (s) => s.primary_citations }, { name: tr`Bibliografia`, color: 'var(--series-1)', of: (s) => s.bib_citations }],
};
/** What a point says, in words: the numbers it has, and of the two sides also the part that is of sources. */
function saysOf(sums: DaySums, reading: Reading) {
  if (reading === 'palavras') return [tr`${many(sums.words)} palavras`];
  if (sums.citations == null) return [tr`as citações não foram contadas`];
  if (reading === 'densidade') return [sums.words ? tr`${decimal((1000 * sums.citations) / sums.words)} citações por mil palavras` : tr`sem texto`, tr`${times(sums.citations)} em ${many(sums.words)} palavras`];
  const part = sums.citations ? Math.round((100 * sums.primary_citations!) / sums.citations) : 0;
  return [tr`${times(sums.primary_citations!)} de fontes primárias`, tr`${times(sums.bib_citations!)} da bibliografia`, ...(sums.citations ? [tr`${part}% são de fontes`] : [])];
}

const HEIGHT = 170, AT = { left: 52, right: 20, top: 14, bottom: 24 };
const DAY = 24 * 60 * 60 * 1000;

/** How the text grew: a point for each snapshot, by its day, and one for now. Each one of a snapshot leads to the comparison with it. */
function Curve({ all }: { all: Snapshot[] }) {
  const [reading, setReading] = useState<Reading>('palavras');
  const [ref, width] = useWidth<HTMLDivElement>();
  const [over, setOver] = useState<number | null>(null);
  const compare = useCompareHref();
  const now = useData(async () => ({ sums: await api.snapshotNow(), at: new Date() }), [all]);
  const points = useMemo((): Point[] => [
    ...[...all].reverse().map((s) => ({ at: new Date(s.at.replace(' ', 'T')), name: snapshotName(s, all), sums: s, snapshot: s })),
    ...(now.data?.sums ? [{ at: now.data.at, name: tr`Agora`, sums: now.data.sums }] : []),
  ], [all, now.data]);
  if (!now.data && !now.error) return <Loading />;

  const series = SERIES[reading];
  const values = series.flatMap((s) => points.map((p) => s.of(p.sums))).filter((n) => n != null);
  const [low, high] = [d3.min(values) ?? 0, d3.max(values) ?? 0];
  const room = Math.max(high - low, high * 0.1, 1) * 0.2; // so that three words more are not a mountain
  const y = d3.scaleLinear([Math.max(0, low - room), high + room], [HEIGHT - AT.bottom, AT.top]).nice(3);
  const ticks = y.ticks(3);
  const [from, to] = [points[0].at, points[points.length - 1].at];
  const x = d3.scaleTime([from, to], [AT.left + 10, Math.max(AT.left + 11, width - AT.right)]);
  const days = (to.getTime() - from.getTime()) / DAY;
  const day = (d: Date) => d.toLocaleDateString(LOCALE, days > 330 ? { month: 'short', year: 'numeric' } : { day: 'numeric', month: 'short' });
  const dates = days < 3 ? [from] : x.ticks(Math.max(2, Math.min(6, Math.floor(width / 130))));
  const path = d3.line<Point>().x((p) => x(p.at));
  const said = over == null ? undefined : points[over];

  const mark = (p: Point, color: string, cy: number) => {
    const cx = x(p.at);
    if (!p.snapshot) return <circle cx={cx} cy={cy} r={4.5} fill={SURFACE} stroke={color} strokeWidth={2} />;
    return isMine(p.snapshot) ? <path d={`M${cx},${cy - 7}l7,7l-7,7l-7,-7Z`} fill={color} stroke="var(--color-strong)" strokeWidth={1.5} /> : <circle cx={cx} cy={cy} r={3} fill={color} stroke={SURFACE} strokeWidth={1} />;
  };
  return (
    <section className="mb-4 max-w-3xl" aria-label={tr`A escrita ao longo do tempo`}>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <h3 className="font-semibold">{tr`A escrita ao longo do tempo`}</h3>
        <Tabs value={reading} options={READINGS} onChange={setReading} />
      </div>
      <div ref={ref} className="relative mt-1" style={{ height: HEIGHT }}>
        {width > 0 && (values.length ? (
          <svg width={width} height={HEIGHT} className="block" role="group" aria-label={tr`${READINGS[reading]}, em ${times(points.length, tr`ponto`, tr`pontos`)}`} fontSize="11" onMouseLeave={() => setOver(null)}>
            {ticks.map((t) => <g key={t}><line x1={AT.left} x2={width - AT.right + 8} y1={y(t)} y2={y(t)} stroke={LINE} /><text x={AT.left - 8} y={y(t) + 4} textAnchor="end" fill={MUTED}>{t.toLocaleString(LOCALE)}</text></g>)}
            {dates.map((d) => <text key={d.getTime()} x={x(d)} y={HEIGHT - 6} textAnchor={x(d) < AT.left + 30 ? 'start' : x(d) > width - 40 ? 'end' : 'middle'} fill={MUTED}>{day(d)}</text>)}
            {series.map((s) => {
              const line = path.defined((p) => s.of(p.sums) != null).y((p) => y(s.of(p.sums)!));
              const kept = points.filter((p) => p.snapshot);
              return <g key={s.name} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round"><path d={line(kept) ?? ''} />{kept.length < points.length && <path d={line(points.slice(-2)) ?? ''} strokeDasharray="4 4" />}</g>;
            })}
            {points.map((p, i) => {
              const label = `${p.name}: ${saysOf(p.sums, reading).join(', ')}`;
              const heights = series.flatMap((s) => { const n = s.of(p.sums); return n == null ? [] : [{ s, cy: y(n) }]; });
              const inside = <>{over === i && <line x1={x(p.at)} x2={x(p.at)} y1={AT.top - 6} y2={HEIGHT - AT.bottom} stroke="var(--color-edge)" />}{heights.map(({ s, cy }) => <g key={s.name}><circle cx={x(p.at)} cy={cy} r={11} fill="transparent" />{mark(p, s.color, cy)}</g>)}</>;
              const at = { onMouseEnter: () => setOver(i), onFocus: () => setOver(i), onBlur: () => setOver(null) };
              if (!heights.length) return null;
              return p.snapshot ? <a key={p.snapshot.id} href={compare(p.snapshot)} aria-label={tr`${label}. Comparar com ele`} {...at}>{inside}</a> : <g key="now" tabIndex={0} role="img" aria-label={label} {...at}>{inside}</g>;
            })}
          </svg>
        ) : <p className="text-muted py-6">{tr`Estes retratos não contaram as citações.`}</p>)}
        {said && values.length > 0 && (
          <div className="absolute top-0 z-10 card bg-raised px-2 py-1 pointer-events-none w-max max-w-64" style={x(said.at) > width / 2 ? { right: width - x(said.at) + 14 } : { left: x(said.at) + 14 }}>
            <strong className="font-medium break-words">{said.name}</strong>{saysOf(said.sums, reading).map((t) => <span key={t} className="block text-muted">{t}</span>)}
          </div>
        )}
      </div>
      <p className="text-muted flex flex-wrap gap-x-4 gap-y-1 mt-1">
        {series.length > 1 && series.map((s) => <span key={s.name}><svg className="inline-block mr-1.5" width="14" height="8" aria-hidden><line x1="0" x2="14" y1="4" y2="4" stroke={s.color} strokeWidth="2.5" /></svg>{s.name}</span>)}
        <span><svg className="inline-block mr-1" width="14" height="14" aria-hidden><path d="M7,1l6,6l-6,6l-6,-6Z" fill="currentColor" stroke="var(--color-strong)" strokeWidth="1.5" /></svg>{tr`guardado por você`}</span>
        <span><svg className="inline-block mr-1" width="8" height="8" aria-hidden><circle cx="4" cy="4" r="3" fill="currentColor" /></svg>{tr`automático`}</span>
        {now.data?.sums ? <span><svg className="inline-block mr-1" width="12" height="12" aria-hidden><circle cx="6" cy="6" r="4.5" fill="none" stroke="currentColor" strokeWidth="2" /></svg>{tr`agora`}</span> : <span>{tr`Falta o ponto de agora, porque um arquivo não pôde ser lido.`}</span>}
        {ticks[0] > 0 && <span>{tr`A escala não começa em zero.`}</span>}
      </p>
    </section>
  );
}

// --------------------------------------------------------------------------- comparing

/** What the address says of the comparison. One that was deleted, or is of another folder, is none. */
export function useAgainst(all: Snapshot[] | null) {
  const { params } = useMap();
  const asked = Number(params.get('com')) || 0;
  const against = !all || all.some((s) => s.id === asked) ? asked : 0;
  return { against, moved: !!against && !!params.get('mudou') };
}

export function CompareWith({ all }: { all: Snapshot[] | null }) {
  const { change } = useMap();
  const { against, moved } = useAgainst(all);
  if (!all?.length) return null;
  const group = (label: string, some: Snapshot[]) => some.length > 0 && <optgroup label={label}>{some.map((s) => <option key={s.id} value={s.id}>{snapshotName(s, all)}</option>)}</optgroup>;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
      <label className="flex items-center gap-2">{tr`Comparar com`}
        <select className="input max-w-72" value={against || ''} onChange={(e) => change({ com: e.target.value || null, mudou: e.target.value && moved ? 1 : null })}>
          <option value="">{tr`nenhum retrato`}</option>
          {group(tr`Guardados por você`, all.filter(isMine))}
          {group(tr`Automáticos`, all.filter((s) => !isMine(s)))}
        </select>
      </label>
      {against > 0 && <label className="flex items-center gap-1.5"><input type="checkbox" checked={moved} onChange={(e) => change({ mudou: e.target.checked ? 1 : null })} />{tr`Só o que mudou, a começar pelo que mais mudou`}</label>}
    </div>
  );
}

/** `3 → 13`, or only the number when it is the same. `then` is null for what nobody counted, and undefined where there is nothing to compare with. */
export const fromTo = (then: number | null | undefined, now: number, say: (n: number) => string = String) => {
  const after = say(now);
  return then === undefined || (then !== null && say(then) === after) ? after : `${then === null ? '–' : say(then)} → ${after}`;
};

/** What a row had in a chapter: nothing to compare with in one that is new. */
export const thenIn = (row: { before?: Before | null }, chapter: string, against?: Against) =>
  (!against || against.chapters[chapter] === null ? undefined : row.before ? row.before.counts[chapter] ?? 0 : null);

/** How much a row moved: first by the total, then by what went from a chapter to another. Zero is that nothing did, or that it cannot be said. */
export function movement(row: { before?: Before | null; counts: Record<string, number>; total: number }, against: Against, rate?: (n: number, words: number) => number, words = 0): [number, number] {
  const { before } = row;
  if (!before) return [0, 0];
  const inside = Object.keys(against.chapters).filter((c) => against.chapters[c] !== null).reduce((n, c) => n + Math.abs((row.counts[c] ?? 0) - (before.counts[c] ?? 0)), 0);
  if (!inside && before.total === row.total) return [0, 0];
  return [Math.abs(rate ? rate(row.total, words) - rate(before.total, against.words) : row.total - before.total), inside || 1];
}
export const byMovement = (a: [number, number], b: [number, number]) => b[0] - a[0] || b[1] - a[1];

/** Over the table: what it is compared with, and why some numbers are not what they seem. */
export function SinceNote({ against, all, chapters, uncounted }: { against: Against; all: Snapshot[] | null; chapters: Chapter[]; /** What a “–” is here, when there is one. */ uncounted?: string | false }) {
  const s = all?.find((x) => x.id === against.id);
  const fresh = chapters.filter((c) => against.chapters[c.key] === null);
  const now = chapters.reduce((n, c) => n + c.words, 0);
  return (
    <p className="text-xs text-muted mb-3">
      {trn`Comparado com ${<strong className="text-ink">{s && all ? snapshotName(s, all) : '…'}</strong>}: ${fromTo(against.words, now, many)} palavras.`}
      {fresh.length > 0 && ` ${tr`Novo desde então: ${fresh.map((c) => cut(c.name, 60)).join('; ')}.`}`}
      {against.gone.length > 0 && ` ${tr`Só no retrato: ${against.gone.map((c) => tr`${cut(c.name, 60)} (${many(c.words)} palavras)`).join('; ')}. O que havia ali conta no total de então.`}`}
      {against.unread.length > 0 && ` ${tr`Não pôde ser lido agora, e ficou fora dos dois lados: ${against.unread.map((c) => cut(c, 60)).join('; ')}.`}`}
      {uncounted && ` ${uncounted}`}
    </p>
  );
}

/** How much was written in each chapter since then. */
export function SinceChapters({ against, chapters }: { against: Against; chapters: Chapter[] }) {
  return (
    <table className="w-full text-xs mb-4">
      <thead className="text-muted text-left"><tr><th className="py-1 font-normal">{tr`Capítulo`}</th><th className="py-1 pl-2 font-normal text-right">{tr`Palavras, então → agora`}</th></tr></thead>
      <tbody>{chapters.map((c) => { const then = against.chapters[c.key]; return <tr key={c.key} className="border-t border-line"><td className="py-1">{cut(c.name, 44)}</td><td className="py-1 pl-2 text-right tabular-nums whitespace-nowrap">{then === null ? tr`novo, ${many(c.words)}` : fromTo(then, c.words, many)}</td></tr>; })}</tbody>
    </table>
  );
}
