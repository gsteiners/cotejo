import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { SaveSvg } from '../components/SaveAs';
import { EvidenceButton } from '../components/Evidence';
import { tr } from '../lang';
import { CaptionedFigures } from '../reader/Captioned';
import { OPENS, useOpening } from '../reader/opening';
import { href, LINKS } from '../route';
import { FocusMap, MapPassage, pageLabel, STANCES } from '../types';
import { Empty, Loading, saveSvg, Stance, useData } from '../ui';
import { cut, Hint, INK, LINE, MUTED, Passages, pressable, shortWork, SURFACE, surname, times, useEscape, useMap, useWidth, WithPanel, WorkPicker } from './shared';

const H = 640;
const RINGS = [
  { key: 'note', label: tr`na mesma nota`, r: 95 },
  { key: 'paragraph', label: tr`no mesmo parágrafo`, r: 160 },
  { key: 'same', label: tr`a mesma obra, no resto do livro`, r: 222 },
  { key: 'elsewhere', label: tr`a mesma obra, em outros livros`, r: 282 },
] as const;
const color = (p: MapPassage) => (STANCES[p.stance] ?? STANCES.cites).color;
/** An archive or a province has no surname. */
const who = (p: MapPassage) => (p.cited_kind === 'work' && surname(p.cited_author_name)) || p.cited_author_name || p.cited_title;
const about = (p: MapPassage) => [p.cited_author_name, p.cited_title].filter(Boolean).join(', ') + (p.cited_year ? ` (${p.cited_year})` : '');

/** One citation in the middle and, around it, those tied to it: the closer the ring, the closer the tie. */
export function Focus() {
  const { params, change } = useMap();
  const event = Number(params.get('c'));
  const work = Number(params.get('obra'));
  const [problem, setProblem] = useState('');
  // Without a citation, it begins with the first one of the work the book cites most.
  useEffect(() => {
    if (event || !work) return;
    let mine = true;
    setProblem('');
    api.focusStart(work).then(({ event_id }) => mine && (event_id ? change({ c: event_id }) : setProblem(tr`Esta obra ainda não tem citações lidas.`)), (e) => mine && setProblem(e.message));
    return () => { mine = false; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [event, work]);
  const { data, error } = useData(() => (event ? api.focus(event) : Promise.resolve(null)), [event]);
  const shown = data ?? undefined;
  return (
    <>
      <div className="flex flex-wrap items-center gap-4 mb-4 text-xs text-muted saved:hidden">
        <WorkPicker value={shown?.work.id ?? work} onPick={(obra) => change({ obra, c: null, s: null }, true)} />
        {shown && <span>{tr`Para partir de outra citação, use “Pôr em foco” no Leitor ou em qualquer mapa.`}</span>}
      </div>
      {!event && !work ? <Empty title={tr`Escolha uma obra ou uma citação`}>{tr`O mapa põe uma citação no centro e, em volta, as que estão na mesma nota, no mesmo parágrafo e as da mesma obra citada.`}</Empty>
        : problem ? <Empty title={problem} /> : !shown || shown.centre.id !== event ? <Loading error={error} /> : <Drawing key={event} data={shown} />}
    </>
  );
}

function Drawing({ data }: { data: FocusMap }) {
  const { chosen, choose, change } = useMap();
  const [ref, width] = useWidth<HTMLDivElement>();
  const svg = useRef<SVGSVGElement>(null);
  const [over, setOver] = useState<number | string>('');
  useEscape(() => chosen && choose(null));
  const { centre } = data;
  const W = Math.max(660, width);
  const [cx, cy] = [W / 2, H / 2];

  const rings = useMemo(() => RINGS.map((ring) => {
    if (ring.key === 'elsewhere') return { ...ring, points: data.elsewhere.map((w, i) => ({ key: `w${w.id}` as const, angle: angle(i, data.elsewhere.length, ring.r), size: 6 + Math.min(10, 2 * Math.sqrt(w.ids.length)), work: w, passage: null })) };
    const list = data[ring.key];
    return { ...ring, points: list.map((p, i) => ({ key: p.id, angle: angle(i, list.length, ring.r), size: list.length > 90 ? 4 : list.length > 40 ? 5.5 : 7, work: null, passage: p })) };
  }), [data]);
  const points = rings.flatMap((ring) => ring.points.map((p) => ({ ...p, ring, x: cx + Math.cos(p.angle) * ring.r, y: cy + Math.sin(p.angle) * ring.r })));
  const pointed = points.find((p) => p.key === over);
  const refocus = (id: number) => change({ c: id, s: null }, true);
  const elsewhere = data.elsewhere.find((w) => `w${w.id}` === chosen);

  return (
    <WithPanel panel={elsewhere ? <Passages title={tr`${shortWork(elsewhere)} também cita`} note={about(centre)} ids={elsewhere.ids} onBack={() => choose(null)} back={tr`Voltar`} /> : <Reading data={data} over={over} onOver={setOver} onFocus={refocus} />}>
      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 px-3 py-2 border-b border-line text-xs text-muted">
          {['builds_on', 'criticizes', 'evidence', 'cites'].map((s) => <Stance key={s} value={s} />)}
          <span>{tr`No anel da mesma obra, a ordem é a do livro, no sentido do relógio.`}</span>
          <SaveSvg className="ml-auto" save={() => saveSvg(svg.current!, tr`citacao-em-foco-${centre.id}`)} />
        </div>
        <Hint>{pointed ? pointed.passage ? <><b className="text-ink">{cut(about(pointed.passage), 130)}</b>, {pageLabel(pointed.passage)}. {cut(pointed.passage.quote_passage, 180)}</> : <><b className="text-ink">{pointed.work!.author}, {cut(pointed.work!.title, 100)}</b>{tr`: ${times(pointed.work!.ids.length)} da mesma obra.`}</> : tr`Aponte para um ponto para ler o começo. Clique para pôr essa citação no centro.`}</Hint>
        <div ref={ref} className="overflow-x-auto">
          {width > 0 && (
            <svg ref={svg} width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block" fontFamily="var(--font-sans)" fontSize="11">
              <rect data-back width={W} height={H} fill={SURFACE} />
              {rings.map((ring) => <circle key={ring.key} cx={cx} cy={cy} r={ring.r} fill="none" stroke={LINE} strokeDasharray={ring.points.length ? undefined : '2 5'} />)}
              {points.map((p) => <line key={p.key} x1={cx} y1={cy} x2={p.x} y2={p.y} stroke={p.key === over ? 'var(--color-muted)' : 'var(--color-edge)'} strokeOpacity={p.key === over ? 1 : p.ring.points.length > 40 ? 0.15 : 0.35} />)}
              <circle cx={cx} cy={cy} r={56} fill="var(--color-raised)" stroke={color(centre)} strokeWidth={3} />
              <g textAnchor="middle" fill={INK} pointerEvents="none">
                <text x={cx} y={cy - 14} fontWeight="600" fontSize="12">{cut(who(centre), 15)}</text>
                <text x={cx} y={cy + 2} fill={MUTED}>{cut(centre.cited_title, 17)}</text>
                <text x={cx} y={cy + 18} fill={MUTED}>{centre.cited_year || ''}</text>
                <text x={cx} y={cy + 33} fill={MUTED} fontSize="10">{cut(pageLabel(centre), 16)}</text>
              </g>
              {points.map((p) => (
                <g key={p.key} {...pressable(p.passage ? `${p.ring.label}: ${about(p.passage)}, ${pageLabel(p.passage)}` : `${p.ring.label}: ${shortWork(p.work!)}`, () => (p.passage ? refocus(p.passage.id) : choose(String(p.key))))}
                  onMouseEnter={() => setOver(p.key)} onMouseLeave={() => setOver('')} onFocus={() => setOver(p.key)} onBlur={() => setOver('')}>
                  <circle cx={p.x} cy={p.y} r={Math.max(9, p.size)} fill="transparent" />
                  <circle cx={p.x} cy={p.y} r={p.size} fill={p.passage ? color(p.passage) : 'var(--color-raised)'} stroke={p.key === over || p.key === chosen ? 'var(--color-strong)' : p.passage ? SURFACE : 'var(--color-muted)'} strokeWidth={2} />
                </g>
              ))}
              <g pointerEvents="none" paintOrder="stroke" stroke={SURFACE} strokeWidth={3} strokeLinejoin="round">
                {rings.map((ring) => <text key={ring.key} x={cx} y={cy - ring.r - 8} textAnchor="middle" fill={MUTED} fontSize="10.5">{ring.label}{ring.points.length > 1 ? ` (${ring.points.length})` : ring.points.length ? '' : tr`: nenhuma`}</text>)}
                {points.filter((p) => p.key === over || (p.ring.key === 'same' ? p.ring.points.length <= 14 : p.ring.points.length <= 12)).map((p) => {
                  const right = Math.cos(p.angle) >= 0;
                  const text = p.work ? `${shortWork(p.work)} (${p.work.ids.length})` : p.ring.key === 'same' ? pageLabel(p.passage!) : cut(who(p.passage!), 18);
                  return <text key={p.key} x={p.x + (right ? 1 : -1) * (p.size + 5)} y={p.y + 4} textAnchor={right ? 'start' : 'end'} fill={INK}>{text}</text>;
                })}
              </g>
            </svg>
          )}
        </div>
      </div>
    </WithPanel>
  );
}

/** Clockwise from just past the top, where the name of the ring is. */
const angle = (i: number, count: number, r: number) => {
  const gap = Math.min(0.7, 95 / r);
  return -Math.PI / 2 + gap + ((2 * Math.PI - 2 * gap) * (count === 1 ? 0.25 : count <= 3 ? (i + 0.5) / count : i / (count - 1)));
};

function Reading({ data, over, onOver, onFocus }: { data: FocusMap; over: number | string; onOver: (k: number | string) => void; onFocus: (id: number) => void }) {
  const { choose } = useMap();
  const { link, passage } = useOpening();
  const p = data.centre;
  const list = (title: string, passages: MapPassage[], sameWork = false) => passages.length > 0 && (
    <section className="mt-4">
      <h3 className="font-semibold text-xs mb-1">{title} <span className="text-muted font-normal">{passages.length}</span></h3>
      <div className="max-h-64 overflow-y-auto">
        {passages.map((x) => (
          <div key={x.id} className={`row flex items-baseline gap-2 text-xs px-1.5 py-1 ${over === x.id ? 'bg-raised' : ''}`} onMouseEnter={() => onOver(x.id)} onMouseLeave={() => onOver('')}>
            <button className="flex-1 min-w-0 text-left" onClick={() => onFocus(x.id)}>{sameWork ? cut(x.quote_passage || x.note_text, 110) : cut(about(x), 120)}</button>
            <a className="link shrink-0" href={href('leitor', x.work_id, { c: x.id })} title={LINKS ? tr`Abrir no Leitor` : undefined}>{pageLabel(x)}</a>
          </div>
        ))}
      </div>
    </section>
  );
  return (
    <>
      <p className="text-xs text-muted">{data.work.author}, {data.work.title}</p>
      <h2 className="title mt-1">{about(p)}</h2>
      <div className="flex items-center gap-3 my-2">{LINKS ? <a ref={link} className="link" href={href('leitor', p.work_id, { c: p.id })}>{tr`Abrir no Leitor, ${pageLabel(p)}`}</a> : pageLabel(p)}<Stance value={p.stance} /></div>
      <CaptionedFigures id={`c${p.id}`} about={p.quote_passage} on={!!p.quote_passage} />
      <p className={`quote -mx-1.5 px-1.5 rounded ${OPENS}`} {...passage}><span className="text-muted">{p.context_before && `${p.context_before} `}</span>{p.quote_passage || <span className="text-muted">{tr`Sem trecho extraído.`}</span>}<span className="text-muted">{p.context_after && ` ${p.context_after}`}</span></p>
      {p.note_text && <p className="text-xs text-muted border-l-2 border-line pl-2.5 mt-3">{cut(p.note_text, 700)}</p>}
      <div className="flex items-center gap-3 mt-3 saved:hidden">
        <EvidenceButton eventId={p.id} />
        <a className="link text-xs" href={href('mapas', 'livro', { obra: p.work_id, por: p.cited_kind === 'work' ? null : 'primary' })}>{tr`Mapa do livro`}</a>
      </div>
      {list(tr`Na mesma nota`, data.note)}
      {list(tr`No mesmo parágrafo`, data.paragraph)}
      {list(tr`A mesma obra, no resto do livro`, data.same, true)}
      {data.elsewhere.length > 0 && (
        <section className="mt-4">
          <h3 className="font-semibold text-xs mb-1">{tr`A mesma obra, em outros livros`}</h3>
          {data.elsewhere.map((w) => <button key={w.id} className={`row w-full text-left text-xs px-1.5 py-1 ${over === `w${w.id}` ? 'bg-raised' : ''}`} onMouseEnter={() => onOver(`w${w.id}`)} onMouseLeave={() => onOver('')} onClick={() => choose(`w${w.id}`)}>{shortWork(w)}, {cut(w.title, 60)} <span className="text-muted">{w.ids.length}×</span></button>)}
        </section>
      )}
    </>
  );
}
