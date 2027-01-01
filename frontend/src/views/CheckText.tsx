import { KeyboardEvent as Press, ReactNode, useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { LOCALE, tr } from '../lang';
import { times, useMap } from '../maps/shared';
import { Differing } from '../reader/Texts';
import { go, href } from '../route';
import { Box, CheckedPage, Doubt, DoubtGroup, pageLabel, TextAnswer, TextCheck, TextFix, TextMark, TextWord } from '../types';
import { Empty, ErrorNote, Loading, Tabs, useAction, useData } from '../ui';
import { ExchangeDialog } from './Exchange';
import { AskRescan, Compared, NotDone, canAsk, useRescans } from './Rescan';

type Tab = 'resumo' | 'destaques' | 'duvidas' | 'pagina';
type Say = (page: number, boxes: Box[], text: string, note?: number) => Promise<void>;
/** What every part of the screen gets. */
interface Shared { id: number; check: TextCheck; rescans: ReturnType<typeof useRescans>; say: Say; takeBack: (fix: number) => Promise<void>; toPage: (page: number) => string }

const MANY = 20;
const GROUPS: [group: DoubtGroup, address: string, name: string, hint: string][] = [
  ['mark', 'destaques', tr`Nos seus destaques`, tr`Palavras que um destaque seu cobre`],
  ['cited', 'citacoes', tr`Em citações`, tr`Palavras de uma nota ou frase que cita uma obra ou fonte, e números de notas que não foram achados no texto`],
  ['against', 'contra', tr`Outra leitura`, tr`Os outros leitores viram ali outra palavra`],
  ['other', 'outras', tr`As demais`, tr`Só o Tesseract viu a palavra, ou um dos outros concorda com ele`],
];

/** What the other readers propose for a doubt, in the order of the keys: the word and the note called after it. */
const choicesOf = (d: Doubt): [text: string, note?: number][] => [...(d.note ? [d.note] : []), ...d.options.map((o): [string] => [o])];
const around = (boxes: Box[]): Box => [Math.min(...boxes.map((b) => b[0])), Math.min(...boxes.map((b) => b[1])), Math.max(...boxes.map((b) => b[2])), Math.max(...boxes.map((b) => b[3]))];
const over = (inside: Box, [x0, y0, x1, y1]: Box) => ({
  left: `${((inside[0] - x0) / (x1 - x0)) * 100}%`, top: `${((inside[1] - y0) / (y1 - y0)) * 100}%`,
  width: `${((inside[2] - inside[0]) / (x1 - x0)) * 100}%`, height: `${((inside[3] - inside[1]) / (y1 - y0)) * 100}%`,
});
const isWriting = (e: KeyboardEvent) => e.ctrlKey || e.altKey || e.metaKey || !!document.querySelector('dialog[open]') || !!(e.target as Element).closest?.('input, textarea, select, [contenteditable=true]');

/** Checking a copy whose text was done again: what it gained, the highlights with their new text, the doubts, and any word of any page. */
export function CheckText() {
  const { params } = useMap();
  const id = Number(params.get('obra'));
  const { data, error, set, reload } = useData(() => api.textCheck(id), [id]);
  if (!data) return <div className="p-4 mx-auto max-w-5xl"><a className="link text-xs" href={href('biblioteca', id)}>{tr`← Biblioteca`}</a><Loading error={error} /></div>;
  return <Checking key={id} id={id} check={data} onChange={set} reload={reload} />;
}

function Checking({ id, check, onChange, reload }: { id: number; check: TextCheck; onChange: (c: TextCheck) => void; reload: () => Promise<void> }) {
  const { params, change } = useMap();
  const tab = (params.get('aba') as Tab | null) ?? 'resumo';
  const writing = useAction();
  const rescans = useRescans();
  const [exchanging, setExchanging] = useState(false);
  const now = useRef(check); // two answers may come before the screen is drawn again
  now.current = check;
  const keep = (a: TextAnswer) => {
    const c = now.current;
    onChange(now.current = {
      ...c, behind: a.behind, unsent: a.unsent, fixes: [...c.fixes.filter((f) => f.page_num !== a.page_num), ...a.fixes], doubts: c.doubts.map((d) => (d.id in a.doubts ? { ...d, fix: a.doubts[d.id] } : d)),
    });
  };
  const shared: Shared = {
    id, check, rescans,
    say: async (page, boxes, text, note) => keep(await api.sayOfText(id, page, boxes, text, note)),
    takeBack: async (fix) => keep(await api.takeBackOfText(id, fix)),
    toPage: (page) => href('biblioteca', 'texto', { obra: id, aba: 'pagina', p: page }),
  };
  const left = check.doubts.filter((d) => !d.fix).length;
  return (
    <div className="p-4 mx-auto max-w-5xl">
      <a className="link text-xs" href={href('biblioteca', id)}>{tr`← Biblioteca`}</a>
      <div className="flex flex-wrap items-center gap-3 mt-1">
        <h1 className="title flex-1 min-w-60">{tr`Conferir o texto refeito`}</h1>
        {check.behind > 0
          ? <button className="btn" disabled={writing.busy} title={tr`O que você corrige fica guardado na hora, mas o arquivo da cópia só é mudado quando alguém precisa dele`} onClick={() => writing.run(async () => { await api.writeText(id); onChange(now.current = { ...now.current, behind: 0 }); })}>
            {writing.busy ? tr`Escrevendo…` : tr`Escrever ${times(check.behind, tr`página corrigida`, tr`páginas corrigidas`)} na cópia`}
          </button>
          : <a className="btn" href={api.rescanned(id)} target="_blank" rel="noreferrer">{tr`Abrir a cópia`}</a>}
        {check.unsent > 0 && <span className="text-xs text-muted">{times(check.unsent, tr`página com texto novo ainda não está no Zotero`, tr`páginas com texto novo ainda não estão no Zotero`)}</span>}
        <button className="btn btn-primary" disabled={!rescans.data || check.in_place && !check.unsent} title={check.in_place && !check.unsent ? tr`O PDF do Zotero já tem todas as suas correções` : undefined} onClick={() => setExchanging(true)}>
          {check.in_place ? tr`Atualizar no Zotero…` : tr`Trocar no Zotero…`}
        </button>
      </div>
      <p className="text-muted mb-3">{check.title}</p>
      <ErrorNote>{writing.error}</ErrorNote>
      {exchanging && <ExchangeDialog id={id} back={false} again={check.in_place} known={rescans} onClose={(done) => { setExchanging(false); if (done) { if (check.in_place) reload(); else go('biblioteca', id); } }} />}
      <Tabs value={tab} onChange={(aba) => change({ aba })} options={{ resumo: tr`Resumo`, destaques: tr`Destaques`, duvidas: left ? tr`Dúvidas (${left.toLocaleString(LOCALE)})` : tr`Dúvidas`, pagina: tr`Página` }} />
      <div className="mt-4">
        {tab === 'destaques' ? <Marks {...shared} /> : tab === 'duvidas' ? <Doubts {...shared} /> : tab === 'pagina' ? <OnePage {...shared} /> : <Summary {...shared} />}
      </div>
    </div>
  );
}

const labelOf = (check: TextCheck, num: number) => pageLabel({ page_num: num, printed_page: check.pages.find((p) => p[0] === num)?.[1] });

// --------------------------------------------------------------------------- what it gained

function Summary({ check, toPage }: Shared) {
  const { result: r, fixes } = check;
  const cites = r.cites;
  const missing = (cites?.after.missing ?? []).filter((m) => !fixes.some((f) => f.note === m.number && f.page_num >= m.first && f.page_num <= m.last + 1));
  const [whole, setWhole] = useState(false);
  const rows = cites && ([['citations', tr`Citações encontradas`], ['sure', tr`Com confiança alta`], ['notes', tr`Notas`], ['called', tr`Notas com o número achado no texto`]] as const);
  const lost = fixes.filter((f) => f.lost);
  return (
    <div className="space-y-4">
      <section className="card p-4">
        <p>{check.in_place ? tr`O PDF do Zotero já é esta cópia. O que você corrige aqui fica guardado, e só chega ao Zotero, à busca e às citações em “Atualizar no Zotero…”, com tudo de uma vez.`
          : tr`Só o texto invisível da cópia é outro. A obra ainda usa o arquivo do Zotero, com o texto antigo, e nada do que você corrige aqui muda esse arquivo: isso só acontece em “Trocar no Zotero…”.`}</p>
        <p className="text-muted mt-1">{tr`Não é preciso conferir tudo: comece pelas dúvidas que estão nos seus destaques e nas citações.`}</p>
        <div className="flex flex-wrap gap-x-10 gap-y-4 mt-3">
          <Compared r={r} />
          {rows && (
            <table className="text-xs mt-1 tabular-nums self-start">
              <thead className="text-muted"><tr><th className="text-left font-normal pr-3">{tr`Citações desta obra`}</th><th className="font-normal pr-3">{tr`Antes`}</th><th className="font-normal">{tr`Depois`}</th></tr></thead>
              <tbody>{rows.map(([k, name]) => <tr key={k}><td className="pr-3">{name}</td><td className="text-right pr-3">{cites.before[k].toLocaleString(LOCALE)}</td><td className="text-right">{cites.after[k].toLocaleString(LOCALE)}</td></tr>)}</tbody>
            </table>
          )}
        </div>
        <NotDone r={r} />
        {rows && <p className="text-xs text-muted mt-2">{tr`Contadas ao refazer o texto, sem as suas correções. As da obra só mudam quando ela for lida com o texto novo.`}</p>}
      </section>
      {missing.length > 0 && (
        <section className="card p-4">
          <h2 className="font-semibold">{times(missing.length, tr`nota sem número achado no texto`, tr`notas sem número achado no texto`)}</h2>
          <p className="text-xs text-muted mt-1">{tr`Sem o número, não se sabe que trecho a nota apoia. Na página, clique na palavra que vem antes dele e escreva o número da nota.`}</p>
          <ul className="flex flex-wrap gap-2 mt-2 text-xs">
            {missing.slice(0, whole ? undefined : 40).map((m) => (
              <li key={`${m.page}-${m.number}`}><a className="btn inline-block" href={toPage(m.first || m.page)}>{tr`Nota ${m.number}`} · {labelOf(check, m.first || m.page)}{m.last > m.first && tr` ou depois`}</a></li>
            ))}
          </ul>
          {!whole && missing.length > 40 && <button className="link text-xs mt-2" onClick={() => setWhole(true)}>{tr`Mostrar mais (${missing.length - 40})`}</button>}
        </section>
      )}
      {lost.length > 0 && (
        <section className="card p-4">
          <h2 className="font-semibold">{times(lost.length, tr`correção sua ficou sem lugar`, tr`correções suas ficaram sem lugar`)}</h2>
          <p className="text-xs text-muted mt-1">{tr`O texto foi refeito depois delas, e as palavras não são mais as mesmas. Veja na página se ainda fazem falta.`}</p>
          <ul className="mt-2 text-xs space-y-1">{lost.map((f) => <li key={f.id}><a className="link" href={toPage(f.page_num)}>{labelOf(check, f.page_num)}</a>: {saidOf(f)}</li>)}</ul>
        </section>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------- a piece of a page

/** A piece of a page as it is printed, with some words marked in it. */
function Piece({ id, page, area, words = [], scale = 2 }: { id: number; page: number; area: Box; words?: Box[]; scale?: number }) {
  const wide = area[2] - area[0], high = area[3] - area[1];
  const [failed, setFailed] = useState(false);
  if (failed) return <p className="text-xs text-muted">{tr`Não consegui desenhar este pedaço da página.`}</p>;
  return (
    <div className="relative max-w-full bg-white rounded-sm overflow-hidden" style={{ width: wide * scale, aspectRatio: `${wide} / ${high}` }}>
      <img className="block w-full h-full" loading="lazy" draggable={false} alt={tr`Pedaço da página como foi impressa`} src={api.pagePiece(id, page, area, Math.ceil(wide * scale * Math.min(2, devicePixelRatio)))} onError={() => setFailed(true)} />
      {words.map((b, n) => <span key={n} className="absolute rounded-[2px] outline-2 outline-offset-1 outline-[#e76624]" style={over(b, area)} />)}
    </div>
  );
}

/** The lines where some words are, with a little of what is around. */
function near(boxes: Box[], [, , width, height]: TextCheck['pages'][number], [across, down] = [110, 14]): Box {
  const [x0, y0, x1, y1] = around(boxes);
  return [Math.max(0, x0 - across), Math.max(0, y0 - down), Math.min(width, x1 + across), Math.min(height, y1 + down)].map((v) => Math.round(v * 10) / 10) as Box;
}

const sheetOf = (check: TextCheck, num: number) => check.pages.find((p) => p[0] === num)!;
const saidOf = (f: TextFix) => {
  const text = `${f.text}${f.note ? ` [${f.note}]` : ''}`;
  return f.kept ? tr`“${f.was}” está certo` : !text ? tr`“${f.was}” não é texto` : tr`“${f.was}” é “${text}”`;
};

// --------------------------------------------------------------------------- the doubts

function Doubts(shared: Shared) {
  const { check } = shared;
  const { params, change } = useMap();
  const count = (g: DoubtGroup) => check.doubts.filter((d) => d.group === g && !d.fix).length;
  const asked = params.get('grupo');
  const group = GROUPS.find(([, address]) => address === asked)?.[0] ?? (asked === 'ditas' ? null : GROUPS.find(([g]) => count(g))?.[0] ?? 'mark');
  const chips: [string, string, string, number][] = GROUPS.map(([g, address, name, hint]) => [address, name, hint, count(g)]);
  const at = GROUPS.find(([g]) => g === group)?.[1] ?? 'ditas';
  // Without an address, the group would change under the user when its last doubt is dealt with.
  useEffect(() => { if (!asked) change({ grupo: at }); }, [asked, at]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!check.doubts.length && !check.fixes.length) return <Empty title={tr`Nenhuma dúvida`}>{tr`Os leitores concordaram em todas as palavras. Se vir um erro, corrija-o em Página.`}</Empty>;
  return (
    <>
      <div className="flex flex-wrap gap-1 mb-3" role="group" aria-label={tr`Quais dúvidas`}>
        {chips.map(([address, name, hint, n]) => <button key={address} className="btn" title={hint} aria-pressed={at === address} onClick={() => change({ grupo: address })}>{name} <span className="text-muted tabular-nums">{n.toLocaleString(LOCALE)}</span></button>)}
        <button className="btn ml-auto" aria-pressed={at === 'ditas'} onClick={() => change({ grupo: 'ditas' })}>{tr`O que você já disse`} <span className="text-muted tabular-nums">{check.fixes.length.toLocaleString(LOCALE)}</span></button>
      </div>
      {group ? <DoubtList key={group} {...shared} doubts={check.doubts.filter((d) => d.group === group)} /> : <Answered {...shared} />}
    </>
  );
}

function DoubtList({ doubts, ...shared }: Shared & { doubts: Doubt[] }) {
  /** Those dealt with now stay where they were, with what was said, until the user leaves the list. */
  const [before] = useState(() => new Set(doubts.filter((d) => d.fix).map((d) => d.id)));
  const [many, setMany] = useState(MANY);
  const [at, setAt] = useState('');
  const { busy, error, run } = useAction();
  const list = doubts.filter((d) => !before.has(d.id));
  const shown = list.slice(0, many);
  const current = shown.find((d) => d.id === at) ?? shown.find((d) => !d.fix);
  const go = (id: string) => { setAt(id); requestAnimationFrame(() => document.getElementById(`d${id}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })); };
  const say = (d: Doubt, text: string, note?: number) => run(async () => {
    await shared.say(d.page_num, d.boxes, text, note);
    const next = shown.slice(shown.indexOf(d) + 1).find((x) => !x.fix);
    if (next) go(next.id);
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isWriting(e) || !current) return;
      const key = e.key.toLowerCase(), i = shown.indexOf(current);
      if (key === 'j' || key === 'k') go((shown[i + (key === 'j' ? 1 : -1)] ?? current).id);
      else if (key === 'e') document.querySelector<HTMLInputElement>(`#d${CSS.escape(current.id)} input`)?.focus();
      else if (busy || current.fix) return;
      else if (key === '0') say(current, '');
      else if (key === '1') say(current, current.text);
      else if (choicesOf(current)[Number(key) - 2]) say(current, ...choicesOf(current)[Number(key) - 2]);
      else return;
      e.preventDefault();
    };
    addEventListener('keydown', onKey);
    return () => removeEventListener('keydown', onKey);
  });
  if (!list.length) return <p className="text-muted p-4">{tr`Nada por conferir aqui.`}</p>;
  return (
    <>
      <ErrorNote>{error}</ErrorNote>
      <ul className="space-y-2">
        {shown.map((d) => <DoubtCard key={d.id} {...shared} d={d} busy={busy} current={d === current} onFocus={() => setAt(d.id)} onSay={(text, note) => say(d, text, note)} onBack={(fix) => run(() => shared.takeBack(fix))} />)}
      </ul>
      {list.length > many && <button className="btn mt-3" onClick={() => setMany(many + MANY)}>{tr`Mostrar mais (${(list.length - many).toLocaleString(LOCALE)})`}</button>}
    </>
  );
}

function DoubtCard({ check, toPage, d, busy, current, onFocus, onSay, onBack }: Shared & { d: Doubt; busy: boolean; current: boolean; onFocus: () => void; onSay: (text: string, note?: number) => void; onBack: (fix: number) => void }) {
  const [text, setText] = useState(d.text);
  const fix = check.fixes.find((f) => f.id === d.fix);
  const onKeyDown = (e: Press<HTMLInputElement>) => {
    if (e.key === 'Enter' && !busy) { e.currentTarget.blur(); onSay(text); }
    if (e.key === 'Escape') e.currentTarget.blur();
  };
  const read = ([[tr`Modelo`, d.model], ['Windows', d.windows]] as const).filter(([, t]) => t).map(([who, t]) => `${who}: ${t}`).join(' · ');
  return (
    <li id={`d${d.id}`} className={`card p-3 scroll-mt-2 ${current ? 'border-accent' : ''}`} onFocus={onFocus}>
      <div className={fix ? 'opacity-60' : ''}><Piece id={check.document_id} page={d.page_num} area={near(d.boxes, sheetOf(check, d.page_num))} words={d.boxes} /></div>
      {fix ? (
        <p className="mt-2 text-xs">{saidOf(fix)} · <button className="link" disabled={busy} onClick={() => onBack(fix.id)}>{tr`Desfazer`}</button></p>
      ) : (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button className="btn" disabled={busy} title={tr`O que está na cópia está certo (tecla ${1})`} onClick={() => onSay(d.text)}>{tr`Está certo:`} <b>{d.text}</b></button>
          {choicesOf(d).map(([o, note], n) => <button key={`${o} ${note}`} className="btn" disabled={busy} title={note ? tr`Depois da palavra vem o número da nota ${note} (tecla ${n + 2})` : tr`Trocar por esta leitura (tecla ${n + 2})`} onClick={() => onSay(o, note)}><b>{o}</b>{note && <sup className="ml-0.5">{note}</sup>}</button>)}
          <button className="btn" disabled={busy} title={tr`Uma mancha, um risco ou parte de uma figura: sai do texto (tecla ${0})`} onClick={() => onSay('')}>{tr`Não é texto`}</button>
          <span className="flex gap-1 ml-auto">
            <input className="input w-44" aria-label={tr`O que está impresso`} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKeyDown} />
            <button className="btn" disabled={busy || text.trim() === d.text} onClick={() => onSay(text)}>{tr`Trocar`}</button>
          </span>
        </div>
      )}
      <p className="text-xs text-muted mt-1.5"><a className="link" href={toPage(d.page_num)}>{labelOf(check, d.page_num)}</a>{read ? ` · ${read}` : tr` · nenhum outro leitor viu`}</p>
    </li>
  );
}

function Answered({ check, takeBack, toPage }: Shared) {
  const { busy, error, run } = useAction();
  const [many, setMany] = useState(100);
  const all = [...check.fixes].sort((a, b) => b.id - a.id);
  if (!all.length) return <p className="text-muted p-4">{tr`Você ainda não disse nada sobre este texto.`}</p>;
  return (
    <>
      <ErrorNote>{error}</ErrorNote>
      <ul className="card divide-y divide-line">
        {all.slice(0, many).map((f) => (
          <li key={f.id} className="flex gap-3 px-3 py-1.5 text-xs">
            <a className="link w-24 shrink-0" href={toPage(f.page_num)}>{labelOf(check, f.page_num)}</a>
            <span className="flex-1 min-w-0 break-words">{saidOf(f)}{f.lost && <span className="text-bad"> · {tr`sem lugar no texto refeito depois`}</span>}</span>
            <button className="link shrink-0" disabled={busy} onClick={() => run(() => takeBack(f.id))}>{tr`Desfazer`}</button>
          </li>
        ))}
      </ul>
      {all.length > many && <button className="btn mt-3" onClick={() => setMany(many + 100)}>{tr`Mostrar mais (${all.length - many})`}</button>}
    </>
  );
}

// --------------------------------------------------------------------------- the highlights

function Marks(shared: Shared) {
  const { id, check } = shared;
  const { data, error } = useData(() => api.textMarks(id), [id]);
  const [many, setMany] = useState(MANY);
  if (!check.marks) return <p className="text-muted p-4">{tr`Esta obra não tem destaques sobre o texto.`}</p>;
  if (!data) return error ? <ErrorNote>{error}</ErrorNote> : <p className="text-muted p-4" role="status">{tr`Lendo na cópia o texto sob os destaques…`}</p>;
  return (
    <>
      <p className="text-muted mb-3">
        {tr`${times(data.changed.length, tr`destaque teria outro texto`, tr`destaques teriam outro texto`)}, e ${times(data.same, tr`ficaria igual`, tr`ficariam iguais`)}.`} {tr`O texto guardado no Zotero não muda agora. O lugar, a cor, os comentários e os códigos são os mesmos.`}
      </p>
      <ul className="space-y-2">{data.changed.slice(0, many).map((m) => <MarkCard key={m.id} {...shared} m={m} />)}</ul>
      {data.changed.length > many && <button className="btn mt-3" onClick={() => setMany(many + MANY)}>{tr`Mostrar mais (${data.changed.length - many})`}</button>}
    </>
  );
}

function MarkCard({ check, toPage, m }: Shared & { m: TextMark }) {
  const side = (name: string, parts: [string, boolean][]) => <div><h3 className="label">{name}</h3><p className="quote break-words"><Differing parts={parts} /></p></div>;
  return (
    <li className="card p-3 border-l-4" style={{ borderLeftColor: m.color }}>
      <div className="space-y-1">{m.places.map((p) => <Piece key={p.page_num} id={check.document_id} page={p.page_num} area={near([p.box], sheetOf(check, p.page_num), [12, 4])} scale={1.6} />)}</div>
      <div className="grid md:grid-cols-2 gap-4 mt-3">{side(tr`Texto guardado hoje`, m.was)}{side(tr`Texto na cópia`, m.now)}</div>
      <p className="text-xs text-muted mt-2"><a className="link" href={toPage(m.page_num)}>{tr`Corrigir na página`}</a> · {labelOf(check, m.page_num)}{m.embedded && tr` · destaque de dentro do PDF`}</p>
    </li>
  );
}

// --------------------------------------------------------------------------- any word of a page

function OnePage(shared: Shared) {
  const { id, check } = shared;
  const { params, change } = useMap();
  const nums = check.pages.map((p) => p[0]);
  const num = nums.includes(Number(params.get('p'))) ? Number(params.get('p')) : check.doubts[0]?.page_num ?? check.redone[0] ?? nums[0];
  const { data, error, reload } = useData(() => api.textPage(id, num), [id, num]);
  const [asText, setAsText] = useState(false);
  const [asked, setAsked] = useState('');
  const go = (p: number) => { if (nums.includes(p)) change({ p }); };
  const at = nums.indexOf(num);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <button className="btn" disabled={at <= 0} aria-label={tr`Página anterior`} onClick={() => go(nums[at - 1])}>←</button>
        <span className="tabular-nums">{labelOf(check, num)} <span className="text-muted">({tr`${num} de ${nums[nums.length - 1]}`})</span></span>
        <button className="btn" disabled={at >= nums.length - 1} aria-label={tr`Página seguinte`} onClick={() => go(nums[at + 1])}>→</button>
        <form onSubmit={(e) => { e.preventDefault(); const p = check.pages.find((x) => x[1] === asked.trim())?.[0] ?? Number(asked); setAsked(''); go(p); }}>
          <input className="input w-24" aria-label={tr`Ir para a página`} placeholder={tr`Ir para…`} value={asked} onChange={(e) => setAsked(e.target.value)} />
        </form>
        {check.redone.length < nums.length && (
          <select className="input" aria-label={tr`Páginas refeitas`} value={check.redone.includes(num) ? num : ''} onChange={(e) => go(Number(e.target.value))}>
            <option value="" disabled>{tr`Páginas refeitas (${check.redone.length.toLocaleString(LOCALE)})`}</option>
            {check.redone.map((n) => <option key={n} value={n}>{labelOf(check, n)}</option>)}
          </select>
        )}
        <label className="flex gap-1.5 text-xs ml-auto"><input type="checkbox" checked={asText} onChange={(e) => setAsText(e.target.checked)} />{tr`Ver o texto por cima da imagem`}</label>
      </div>
      {!data || data.page_num !== num ? <Loading error={error} /> : <Sheet key={num} {...shared} data={data} asText={asText} reload={reload} />}
    </>
  );
}

function Sheet({ data, asText, reload, ...shared }: Shared & { data: CheckedPage; asText: boolean; reload: () => Promise<void> }) {
  const { id, check, say, takeBack, rescans } = shared;
  const [asking, setAsking] = useState(false);
  const [, , width, height] = sheetOf(check, data.page_num);
  const page: Box = [0, 0, width, height];
  /** The first and the last of the words chosen, in the order in which they are read. */
  const [chosen, setChosen] = useState<[number, number] | null>(null);
  const { busy, error, run } = useAction();
  const some = chosen ? data.words.slice(chosen[0], chosen[1] + 1) : [];
  const act = (work: () => Promise<void>) => run(async () => { await work(); await reload(); setChosen(null); });
  const click = (n: number, more: boolean) => setChosen(more && chosen ? [Math.min(chosen[0], n), Math.max(chosen[1], n)] : [n, n]);
  const look = (w: TextWord, n: number) => (chosen && n >= chosen[0] && n <= chosen[1] ? 'outline-2 outline-accent bg-[#7ab3ff44]' : w.fix ? 'outline-1 outline-[#2f9e5b] bg-[#2f9e5b33]' : w.doubt ? 'outline-1 outline-[#e76624] bg-[#e7662426]' : 'hover:outline-1 hover:outline-[#1d5fb8]');
  const gone = data.fixes.filter((f) => !f.text && !f.note && !f.lost);
  return (
    <div className="grid lg:grid-cols-[minmax(0,1fr)_280px] gap-4 items-start">
      <div className="relative bg-white rounded-sm overflow-hidden select-none" style={{ aspectRatio: `${width} / ${height}` }} onClick={(e) => e.target === e.currentTarget && setChosen(null)}>
        <img className={`block w-full h-full pointer-events-none ${asText ? 'opacity-25' : ''}`} draggable={false} alt={tr`A página como foi impressa`} src={api.pageImage(check.document_id, data.page_num, 1600)} />
        {asText && <Written words={data.words} width={width} height={height} />}
        {data.redone && data.words.map((w, n) => (
          <button key={n} className={`absolute rounded-[2px] ${look(w, n)}`} style={over(w.box, page)} title={`${w.text}${w.note ? ` [${w.note}]` : ''}`} aria-label={w.text} onClick={(e) => click(n, e.shiftKey)} />
        ))}
        {gone.flatMap((f) => f.boxes.map((b, n) => <button key={`${f.id}-${n}`} className="absolute outline-1 outline-dashed outline-[#c0392b]" style={over(b, page)} title={tr`${saidOf(f)}. Clique para desfazer`} aria-label={saidOf(f)} disabled={busy} onClick={() => act(() => takeBack(f.id))} />))}
      </div>
      <aside className="card p-3 lg:sticky lg:top-4 space-y-3">
        <ErrorNote>{error}</ErrorNote>
        {asking && <AskRescan id={id} page={data.page_num} known={rescans} onClose={(asked) => { setAsking(false); if (asked) go('biblioteca', id); }} />}
        {!data.redone ? (
          <div className="text-xs space-y-2">
            <p>{check.result.worse?.some((p) => p.page_num === data.page_num) ? tr`O texto novo desta página saiu pior, e ela ficou com o de antes.` : tr`O texto desta página não foi refeito: é o de antes.`} {tr`As palavras dela só podem ser corrigidas depois de refeita.`}</p>
            {rescans.data && canAsk(rescans.data, id) && <button className="btn" onClick={() => setAsking(true)}>{tr`Refazer esta página…`}</button>}
          </div>
        ) : some.length ? <WordForm key={chosen!.join()} words={some} busy={busy} onSave={(text, note) => act(() => say(data.page_num, some.map((w) => w.box), text, note))} onBack={some.length === 1 && some[0].fix ? () => act(() => takeBack(some[0].fix!)) : undefined}>
          <Piece id={check.document_id} page={data.page_num} area={near(some.map((w) => w.box), sheetOf(check, data.page_num), [30, 8])} words={some.map((w) => w.box)} scale={2.4} />
        </WordForm> : (
          <div className="text-xs text-muted space-y-2">
            <p>{tr`Clique em uma palavra para ver e corrigir o texto dela. Com Shift, escolha várias seguidas, para juntá-las ou separá-las.`}</p>
            <p>{tr`Para pôr uma palavra que falta, escreva-a junto da vizinha.`}</p>
            <ul className="space-y-1">
              <li><span className="inline-block w-3 h-3 mr-1.5 align-[-2px] outline-1 outline-[#e76624] bg-[#e7662426]" />{tr`Dúvida dos leitores`}</li>
              <li><span className="inline-block w-3 h-3 mr-1.5 align-[-2px] outline-1 outline-[#2f9e5b] bg-[#2f9e5b33]" />{tr`O que você já disse`}</li>
              <li><span className="inline-block w-3 h-3 mr-1.5 align-[-2px] outline-1 outline-dashed outline-[#c0392b]" />{tr`O que você tirou do texto`}</li>
            </ul>
          </div>
        )}
      </aside>
    </div>
  );
}

/** The words where they are, as wide as they were printed. All of a line have one size, as the box of `os` is much lower than that of `lá`. */
function Written({ words, width, height }: { words: TextWord[]; width: number; height: number }) {
  const rows = new Map<number, number[]>();
  for (const w of words) rows.set(w.row, [...(rows.get(w.row) ?? []), w.box[3] - w.box[1]]);
  const sizes = new Map([...rows].map(([row, all]) => [row, all.sort((a, b) => a - b)[Math.floor((all.length - 1) * 0.8)]]));
  return (
    <svg className="absolute inset-0 w-full h-full pointer-events-none" viewBox={`0 0 ${width} ${height}`} fontFamily="Georgia, serif" fill="#000">
      {words.map((w, n) => {
        const size = sizes.get(w.row)!, foot = w.box[3] - (/[gjpqyç,;()Q]/.test(w.text) ? size * 0.22 : 0);
        const wide = (w.box[2] - w.box[0]) - (w.note ? size * 0.35 * `${w.note}`.length : 0);
        return <text key={n} x={w.box[0]} y={foot} fontSize={size} textLength={Math.max(1, wide)} lengthAdjust="spacingAndGlyphs">{w.text}{w.note > 0 && <tspan dy={-size * 0.35} fontSize={size * 0.6}>{w.note}</tspan>}</text>;
      })}
    </svg>
  );
}

/** What is written of some words, as the server joins them: one cut at the end of a line is whole. */
const textOf = (words: TextWord[]) => words.reduce((all, w, n) => (n && w.row !== words[n - 1].row && /[\p{L}\d_]-$/u.test(all) ? all.slice(0, -1) + w.text : `${all}${n ? ' ' : ''}${w.text}`), '');

function WordForm({ words, busy, onSave, onBack, children }: { words: TextWord[]; busy: boolean; onSave: (text: string, note: number) => void; onBack?: () => void; children: ReactNode }) {
  const was = textOf(words), called = words[words.length - 1].note;
  const [text, setText] = useState(was);
  const [note, setNote] = useState(called ? String(called) : '');
  const same = text.trim() === was && Number(note) === called;
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSave(text, Number(note)); }}>
      {children}
      <label className="block"><span className="label">{words.length > 1 ? tr`Estas palavras` : tr`Esta palavra`}</span><input className="field" autoFocus value={text} onChange={(e) => setText(e.target.value)} onFocus={(e) => e.target.select()} /></label>
      <label className="block"><span className="label">{tr`Número da nota chamada depois dela, se houver`}</span><input className="field w-20" inputMode="numeric" pattern="\d{0,4}" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-primary" disabled={busy}>{same ? tr`Está certo` : tr`Trocar`}</button>
        <button type="button" className="btn" disabled={busy} title={tr`Uma mancha, um risco ou parte de uma figura: sai do texto`} onClick={() => onSave('', 0)}>{tr`Não é texto`}</button>
        {onBack && <button type="button" className="btn" disabled={busy} onClick={onBack}>{tr`Desfazer`}</button>}
      </div>
    </form>
  );
}
