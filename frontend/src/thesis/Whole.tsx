import { FormEvent, useDeferredValue, useMemo, useState } from 'react';
import { api } from '../api';
import { listed, Row } from '../csv';
import { CloseButton } from '../icons';
import { LOCALE, tr } from '../lang';
import { Cell, Heat, useChosen } from '../maps/Heat';
import { BLUE, cut, ExportCsv, inkOn, ORANGE, times, useEscape, useMap, useShade, WithPanel } from '../maps/shared';
import { href } from '../route';
import { useShared } from '../App';
import { Dissertation, NamedPerson, People as Named, PersonPlace, Snapshot, Told, VocabularyKind } from '../types';
import { Empty, ErrorNote, Loading, Tabs, useAction, useData } from '../ui';
import { ByChapter, many, OfDissertation, shortChapter } from './Folder';
import { byMovement, CompareWith, fromTo, movement, SinceChapters, SinceNote, thenIn, useAgainst } from './Snapshots';
import { GoalStart, MakeGoal } from './Goals';
import { Through } from './Through';

const VIEWS = { '': tr`Pessoas`, termos: tr`Termos`, lugares: tr`Lugares` };

/** All the chapters at once: who is named in each, and the user's words and places. */
export function WholeDissertation() {
  const { params, change } = useMap();
  const view = (params.get('ver') ?? '') in VIEWS ? ((params.get('ver') ?? '') as keyof typeof VIEWS) : '';
  return (
    <OfDissertation>
      {(d, snapshots) => (
        <>
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 mb-3"><Tabs value={view} options={VIEWS} onChange={(v) => change({ ver: v || null, s: null })} /><CompareWith all={snapshots} /></div>
          {view ? <Words key={view} version={d.version} kind={view === 'lugares' ? 'place' : 'term'} snapshots={snapshots} /> : <People version={d.version} snapshots={snapshots} />}
        </>
      )}
    </OfDissertation>
  );
}

// --------------------------------------------------------------------------- people

const WHO = { '': tr`Todas as pessoas`, outros: tr`Quem não é autor citado`, autores: tr`Só autores citados`, notas: tr`Só nas notas e citações` };
const STATE = { '': tr`Qualquer apresentação`, sem: tr`Sem apresentação`, tarde: tr`Apresentadas só depois`, volta: tr`Voltam sem lembrete`, dupla: tr`Apresentadas duas vezes` };
const HOW: Record<Told, string> = { role: tr`pelo cargo ou ofício`, after: tr`logo depois do nome`, dates: tr`pelas datas`, '': '' };
type State = 'known' | 'told' | 'late' | 'never' | 'apart';
const stateOf = (p: NamedPerson): State => (!p.total ? 'apart' : p.known ? 'known' : p.told_at === 0 ? 'told' : p.told_at > 0 ? 'late' : 'never');
const plain = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const people = (n: number) => times(n, tr`pessoa`, tr`pessoas`);
const sum = (counts: Record<string, number>) => Object.values(counts).reduce((a, b) => a + b, 0);
/** The warning that the text says twice who somebody is, unless the user took it off. */
const isTwice = (p: NamedPerson) => p.again.length > 0 && !p.twice;

/** A row of the table. Without `person` it is of who was in the snapshot and is not in the text any more: there is nothing to open. */
type Line = Pick<NamedPerson, 'key' | 'name' | 'counts' | 'total' | 'before'> & { person?: NamedPerson };

function People({ version, snapshots }: { version: string; snapshots: Snapshot[] | null }) {
  const { params, chosen, choose, change } = useMap();
  const { against, moved } = useAgainst(snapshots);
  const { data, error, reload } = useData(() => api.dissertationPeople(against), [version, against, useShared().people]);
  const [q, setQ] = useState('');
  const wanted = useDeferredValue(plain(q).trim());
  const who = params.get('quem') ?? '';
  const state = params.get('falta') ?? '';
  const gone = !!params.get('tirados');
  useEscape(() => chosen && choose(null));
  const real = data?.people.filter((p) => !p.hidden) ?? [];
  const cited = data?.cited.filter((p) => !p.hidden) ?? [];
  const color = useShade(Math.max(2, ...real.flatMap((p) => Object.values(p.counts))));
  if (!data) return <Loading error={error} />;

  const all = [...data.people, ...data.cited];
  const removed = all.filter((p) => p.hidden);
  const shown = (gone ? removed : [...real, ...cited]).filter((p) => (!who || (who === 'notas' ? !p.total : p.is_author === (who === 'autores'))) && plain(p.name).includes(wanted)
    && (!state || (state === 'sem' ? stateOf(p) === 'never' : state === 'tarde' ? stateOf(p) === 'late' : state === 'dupla' ? isTwice(p) : p.returns.length > 0)));
  const since = data.against;
  const lost: Line[] = (!gone && !who && !state && since?.lost || []).filter((p) => plain(p.name).includes(wanted)).map((p) => ({ ...p, counts: {}, total: 0 }));
  let lines: Line[] = [...shown.map((p) => ({ ...p, person: p })), ...lost];
  if (since && moved) lines = lines.map((l) => ({ l, by: movement(l, since) })).filter(({ by }) => by[1]).sort((a, b) => byMovement(a.by, b.by)).map(({ l }) => l);
  const here = lines.filter((l) => l.person).length;
  const open = all.find((p) => p.key === chosen);
  const says = (p: NamedPerson) => ({ known: tr`dispensa`, told: tr`na primeira vez`, late: tr`só depois`, never: tr`não achei`, apart: tr`só em nota ou citação` })[stateOf(p)];
  const sheet = (): Row[] => [
    [tr`Pessoa`, tr`Formas`, tr`Autor citado`, tr`Primeira vez em`, tr`Apresentação`, tr`Voltas sem lembrete`, tr`Outras apresentações`, 'Total', ...data.chapters.map((c) => c.name), tr`Em notas e citações`, ...data.chapters.map((c) => tr`${c.name}, em notas e citações`), ...(since ? [tr`Total no retrato`, ...data.chapters.map((c) => tr`${c.name}, no retrato`)] : [])],
    ...lines.map((l) => [l.name, ...(l.person ? [listed(l.person.forms.map((f) => f.form)), l.person.is_author ? tr`sim` : tr`não`, data.chapters.find((c) => c.key === l.person!.first)?.name, says(l.person), l.person.returns.length, isTwice(l.person) ? l.person.again.length : 0] : [null, null, null, null, null, null]),
      l.total, ...data.chapters.map((c) => l.counts[c.key] ?? 0), l.person && sum(l.person.apart), ...data.chapters.map((c) => l.person && (l.person.apart[c.key] ?? 0)), ...(since ? [l.before?.total, ...data.chapters.map((c) => thenIn(l, c.key, since))] : [])]),
  ];

  return (
    <WithPanel panel={open ? <One key={open.key} person={open} data={data} onChange={reload} /> : <About data={data} real={real} onChange={reload} />}>
      <section className="card p-3 min-w-0">
        {since && <div className="px-1.5"><SinceNote against={since} all={snapshots} chapters={data.chapters} uncounted={lines.some((l) => l.before === null) && tr`“–” é de quem o retrato não contou: ou você incluiu o nome depois, ou o nome de então pode ser de mais de uma pessoa.`} /></div>}
        <div className="flex flex-wrap items-center gap-2 px-1.5 mb-2">
          <input className="input w-44" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr`Procurar nome`} aria-label={tr`Procurar nome`} />
          <select className="input" aria-label={tr`Quem aparece`} value={who} onChange={(e) => change({ quem: e.target.value, s: null })}>{Object.entries(WHO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          <select className="input" aria-label={tr`Apresentação`} value={state} onChange={(e) => change({ falta: e.target.value, s: null })}>{Object.entries(STATE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          {(gone || removed.length > 0) && <label className="flex items-center gap-1.5 text-xs text-muted"><input type="checkbox" checked={gone} onChange={(e) => change({ tirados: e.target.checked ? 1 : null, s: null })} />{tr`Ver os ${removed.length} que você tirou`}</label>}
          <span className="ml-auto"><ExportCsv name={tr`pessoas-por-capitulo`} part={!!(who || state || wanted || gone || moved)} rows={sheet} /></span>
        </div>
        <p className="text-xs text-muted px-1.5 mb-2">
          <strong className="text-ink font-medium">{cited.length > 0 ? tr`${people(real.length)} no texto, e ${times(cited.length, tr`autor`, tr`autores`)} só em notas e citações.` : tr`${people(real.length)} no texto.`}</strong>
          {(gone || here < real.length + cited.length) && ` ${tr`Nesta lista, ${here}.`}`} {tr`O contorno marca o capítulo em que o nome aparece pela primeira vez, e ○, aquele em que só está em nota ou citação.`}
        </p>
        {!lines.length ? <p className="text-muted p-2">{moved ? tr`Nada mudou aqui desde o retrato.` : tr`Ninguém assim.`}</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-muted text-left align-bottom">
                <tr><th className="p-1.5 font-normal">{tr`Pessoa`}</th>{data.chapters.map((c) => <th key={c.key} className="p-1.5 font-normal text-center max-w-24" title={c.name}>{shortChapter(c)}{since?.chapters[c.key] === null && <span className="block text-accent">{tr`novo`}</span>}</th>)}<th className="p-1.5 font-normal text-right">Total</th><th className="p-1.5 font-normal">{tr`Apresentação`}</th></tr>
              </thead>
              <tbody>
                {lines.map((l) => {
                  const p = l.person;
                  const s = p && stateOf(p);
                  return (
                    <tr key={l.key} className={`border-t border-line hover:bg-raised ${p && p === open ? 'bg-raised' : ''}`}>
                      <td className="p-1.5">{p ? <button className="text-left hover:text-accent" aria-pressed={p === open} onClick={() => choose(p.key)}>{p.name}</button> : <span className="text-muted">{l.name}</span>}{p?.is_author && <span className="text-muted"> {tr`· autor citado`}</span>}</td>
                      {data.chapters.map((c) => {
                        const n = l.counts[c.key] ?? 0;
                        const then = thenIn(l, c.key, since);
                        const aside = p?.apart[c.key] ?? 0;
                        const only = tr`${times(aside, tr`vez`, tr`vezes`)} em nota ou citação, e nenhuma no texto`;
                        return <td key={c.key} className="p-1 text-center whitespace-nowrap">{n ? <span className="inline-block min-w-8 px-1 py-0.5 rounded-sm tabular-nums" style={{ background: color(n), color: inkOn(color(n)), outline: p?.first === c.key ? '2px solid var(--color-strong)' : undefined }}>{fromTo(then, n)}</span> : <span className="text-muted tabular-nums">{!!then && fromTo(then, 0)}{aside ? <span className="text-ink" role="img" aria-label={only} title={only}>{then ? ' ○' : '○'}</span> : !then && '·'}</span>}</td>;
                      })}
                      <td className="p-1.5 text-right tabular-nums whitespace-nowrap">{fromTo(since ? l.before?.total ?? null : undefined, l.total)}</td>
                      {!p ? <td className="p-1.5 whitespace-nowrap text-muted">{tr`não aparece mais`}</td> : <td className="p-1.5 whitespace-nowrap"><span className="inline-flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: s === 'never' ? ORANGE : s === 'late' ? 'var(--series-3)' : s === 'told' ? BLUE : 'var(--color-grey)' }} />{says(p)}</span>{p.returns.length > 0 && <span className="text-muted"> {tr`· volta sem lembrete`}</span>}{isTwice(p) && <span className="text-muted"> {tr`· apresentada duas vezes`}</span>}</td>}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </WithPanel>
  );
}

function One({ person: p, data, onChange }: { person: NamedPerson; data: Named; onChange: () => Promise<unknown> }) {
  const { choose } = useMap();
  const { busy, error, run } = useAction();
  const places = useData(() => api.personPlaces(p.key), [p]);
  const say = (what: 'hidden' | 'known' | 'twice') => run(async () => { await api.sayOfPerson(p[what] || p.key, what, !p[what]); await onChange(); if (what === 'hidden') choose(null); });
  const s = stateOf(p);
  const back = new Map(p.returns.map((r) => [r.at, r.words]));
  const again = new Set(p.again.map((a) => a.at));
  const aside = sum(p.apart);
  const text = places.data?.filter((x) => !x.apart) ?? [];
  const apart = places.data?.filter((x) => x.apart) ?? [];
  /** What the text still has to do with this person, and where: the first of the warnings of this panel. */
  const due: [string, string, number] | null = p.hidden ? null : s === 'never' ? [tr`Apresentar ${p.name}`, tr`O texto não diz quem é.`, 0]
    : s === 'late' ? [tr`Apresentar ${p.name} na primeira vez`, tr`O texto só diz quem é na ${p.told_at + 1}ª vez.`, 0]
    : isTwice(p) ? [tr`Apresentar ${p.name} uma vez só`, tr`O texto diz de novo quem é, ${many(p.again[0].words)} palavras depois.`, p.again[0].at]
    : p.returns.length ? [tr`Lembrar quem é ${p.name}`, tr`Volta depois de ${many(p.returns[0].words)} palavras, só pelo sobrenome.`, p.returns[0].at] : null;
  const spot = due && text[due[2]];
  const goal: GoalStart | null = due && spot ? { title: due[0], note: due[1], chapter: spot.chapter, text: spot.before + spot.hit + spot.after } : null;
  return (
    <>
      <CloseButton className="float-right ml-2" onClick={() => choose(null)} />
      <h2 className="title">{p.name}</h2>
      <p className="text-muted text-xs mt-1">{p.total > 0 && tr`${times(p.total, tr`vez`, tr`vezes`)} em ${times(Object.keys(p.counts).length, tr`capítulo`, tr`capítulos`)}`}{aside > 0 && <>{p.total > 0 && ' · '}{tr`${times(aside, tr`vez`, tr`vezes`)} em notas e citações`}</>}{p.forms.length > 1 && <> {tr`· escrito`} {p.forms.map((f) => `${f.form} (${f.count})`).join(', ')}</>}{p.before && <> {tr`· no retrato, ${times(p.before.total, tr`vez`, tr`vezes`)}`}</>}</p>
      <p className="mt-3">{s === 'apart' ? tr`O texto não diz este nome: só está em notas e citações.` : s === 'known' ? tr`Você disse que não precisa de apresentação.` : s === 'told' ? tr`Apresentado na primeira vez, ${HOW[p.told]}.` : s === 'late' ? tr`Aparece antes de ser apresentado: o texto só diz quem é na ${p.told_at + 1}ª vez.` : tr`Não achei no texto quem é esta pessoa.`}</p>
      <div className="flex flex-wrap gap-2 mt-3">
        {!p.hidden && s !== 'told' && s !== 'apart' && <button className="btn" disabled={busy} onClick={() => say('known')}>{p.known ? tr`Voltar a avisar` : tr`Dispensa apresentação`}</button>}
        <button className="btn" disabled={busy} onClick={() => say('hidden')}>{p.hidden ? tr`É uma pessoa` : tr`Não é uma pessoa`}</button>
        {goal && <MakeGoal key={p.key} of={goal.title!} start={goal} />}
      </div>
      <ErrorNote>{error}</ErrorNote>
      {p.again.length > 0 && !p.hidden && <Twice person={p} places={text} data={data} busy={busy} onSay={() => say('twice')} />}
      {!places.data ? <Loading error={places.error} /> : (
        <ByChapter places={text} chapters={data.chapters} note={(place, i) => {
          const marks = [!i && tr`primeira vez`, place.told && i === p.told_at && tr`aqui é apresentado`, again.has(i) && tr`aqui é apresentado de novo`, back.has(i) && tr`volta depois de ${many(back.get(i)!)} palavras`].filter(Boolean);
          return marks.length > 0 && <strong className="text-accent font-medium">{place.section && ' · '}{marks.join(', ')}</strong>;
        }} />
      )}
      {apart.length > 0 && <><h3 className="title mt-5">{tr`Em notas e citações`}</h3><ByChapter places={apart} chapters={data.chapters} /></>}
    </>
  );
}

/** The two places where the text says who somebody is, side by side, for the user to judge: the program may be wrong. */
function Twice({ person: p, places, data, busy, onSay }: { person: NamedPerson; places: PersonPlace[]; data: Named; busy: boolean; onSay: () => void }) {
  const chapter = (place: PersonPlace) => data.chapters.find((c) => c.key === place.chapter);
  const one = (place: PersonPlace, title: string) => (
    <div className="min-w-0">
      <h4 className="text-muted">{title}</h4>
      <p className="quote mt-1 break-words">{place.before}<mark className="bg-[#ffd400] text-black rounded-sm">{place.hit}</mark>{place.after}</p>
      <p className="text-muted mt-1">{[chapter(place) && cut(chapter(place)!.name, 44), place.section].filter(Boolean).join(' · ')}</p>
    </div>
  );
  return (
    <section className="card p-3 mt-3 text-xs">
      <h3 className="font-semibold text-sm">{tr`Apresentada duas vezes`}</h3>
      {p.twice ? <p className="mt-1">{tr`Você dispensou este aviso.`}</p> : p.again.map((a) => places[a.first] && places[a.at] && (
        <div key={a.at} className="mt-2 pt-2 border-t border-line">
          <div className="grid grid-cols-2 gap-3">{one(places[a.first], tr`Antes`)}{one(places[a.at], tr`De novo, ${many(a.words)} palavras depois`)}</div>
        </div>
      ))}
      <button className="btn mt-3" disabled={busy} onClick={onSay}>{p.twice ? tr`Avisar de novo` : tr`Dispensar o aviso`}</button>
    </section>
  );
}

function About({ data, real, onChange }: { data: Named; real: NamedPerson[]; onChange: () => Promise<unknown> }) {
  const { busy, error, run } = useAction();
  const add = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    run(async () => { await api.sayOfPerson(String(new FormData(form).get('name')), 'added', true); form.reset(); await onChange(); });
  };
  return (
    <>
      {data.against && <><h2 className="title mb-2">{tr`Desde o retrato`}</h2><SinceChapters against={data.against} chapters={data.chapters} /></>}
      <h2 className="title mb-2">{tr`Quem o leitor encontra`}</h2>
      <table className="w-full text-xs mb-3">
        <thead className="text-muted text-left align-bottom"><tr><th className="py-1 font-normal">{tr`Capítulo`}</th><th className="py-1 pl-2 font-normal text-right">{tr`Nomes novos`}</th><th className="py-1 pl-2 font-normal text-right">{tr`Por mil palavras`}</th></tr></thead>
        <tbody>{data.chapters.map((c) => { const n = real.filter((p) => p.first === c.key).length; return <tr key={c.key} className="border-t border-line"><td className="py-1">{cut(c.name, 44)}</td><td className="py-1 text-right tabular-nums">{n}</td><td className="py-1 text-right tabular-nums">{(c.words ? (n * 1000) / c.words : 0).toLocaleString(LOCALE, { maximumFractionDigits: 1, minimumFractionDigits: 1 })}</td></tr>; })}</tbody>
      </table>
      <p className="text-xs text-muted">{tr`Clique em um nome para ler onde aparece.`}</p>
      <p className="text-xs text-muted mt-2"><strong>{tr`Apresentação`}</strong> {tr`é o texto dizer quem é: “o historiador Robert Darnton”, “Rui Barbosa, ministro da Fazenda”, “(1849-1910)”. O programa segue sinais como estes e pode errar: confira pelo trecho.`}</p>
      <p className="text-xs text-muted mt-2"><strong>{tr`Volta sem lembrete`}</strong> {tr`é reaparecer só pelo sobrenome depois de ${many(data.far)} palavras, ou de um capítulo inteiro, sem ser citado.`}</p>
      <p className="text-xs text-muted mt-2"><strong>{tr`Apresentada duas vezes`}</strong> {tr`é o texto dizer de novo quem é, no mesmo capítulo ou menos de ${many(data.far)} palavras depois: pelas datas, pelo ofício antes do nome inteiro ou pelo cargo depois do nome. Um posto sozinho, como em “o general Osório”, não conta.`}</p>
      <p className="text-xs text-muted mt-2"><strong>○</strong> {tr`é quem, no capítulo, só está em nota ou em citação entre parênteses. Os números e as apresentações são só do texto. Em nota contam os autores citados e quem o texto já nomeia; um autor que não está nas referências, só com o nome inteiro.`}</p>
      <p className="text-xs text-muted mt-2">{tr`Um sobrenome sozinho vale para a última pessoa citada com ele.`}</p>
      <form onSubmit={add} className="mt-4 pt-3 border-t border-line">
        <label className="label" htmlFor="falta-nome">{tr`Faltou alguém?`}</label>
        <div className="flex gap-2"><input id="falta-nome" className="field" name="name" required minLength={3} maxLength={200} placeholder={tr`O nome, como está no texto`} /><button className="btn" disabled={busy}>{tr`Incluir`}</button></div>
        <ErrorNote>{error}</ErrorNote>
      </form>
      {data.added.length > 0 && <p className="text-xs mt-2 flex flex-wrap gap-1.5">{data.added.map((name) => <button key={name} className="px-1.5 rounded bg-raised hover:text-strong" title={tr`Tirar da lista`} disabled={busy} onClick={() => run(async () => { await api.sayOfPerson(name, 'added', false); await onChange(); })}>{name} ×</button>)}</p>}
    </>
  );
}

// --------------------------------------------------------------------------- words and places

const MEASURES = { '': tr`Contagem`, taxa: tr`Por 10 mil palavras` };
const rateOf = (n: number, words: number) => (words ? (n * 10000) / words : 0);
const decimal = (n: number) => n.toLocaleString(LOCALE, { maximumFractionDigits: 1 });

function Words({ version, kind, snapshots }: { version: Dissertation['version']; kind: VocabularyKind; snapshots: Snapshot[] | null }) {
  const { params, change } = useMap();
  const at = useChosen();
  const notes = !!params.get('notas');
  const relative = params.get('medida') === 'taxa';
  const { against, moved } = useAgainst(snapshots);
  const { data, error, reload } = useData(() => api.dissertationWords(kind, notes, against), [version, kind, notes, against]);
  const start = useAction();
  useEscape(() => (at.cell || at.row || at.column != null) && at.choose(null));

  const table = useMemo(() => {
    if (!data) return null;
    const total = (r: (typeof data.rows)[number]) => Object.values(r.counts).reduce((a, b) => a + b, 0);
    const words = data.chapters.reduce((n, c) => n + c.words, 0);
    const since = data.against;
    let rows = [...data.rows].sort((a, b) => total(b) - total(a));
    if (since && moved) {
      const by = new Map(rows.map((r) => [r.id, movement({ ...r, total: total(r) }, since, relative ? rateOf : undefined, words)]));
      rows = rows.filter((r) => by.get(r.id)![1]).sort((a, b) => byMovement(by.get(a.id)!, by.get(b.id)!));
    }
    /** What is written for a count, by the measure chosen, and for what there was. */
    const said = (then: number | null | undefined, n: number, before: number, now: number) => (relative ? fromTo(then && rateOf(then, before), rateOf(n, now), decimal) : fromTo(then, n));
    return {
      rows, total, words, since,
      heads: rows.map((r) => ({
        key: String(r.id), name: r.name, title: tr`Procurado como: ${r.variants.join(', ')}` + (r.sought?.length ? `. ${tr`No retrato, procurado como: ${r.sought.join(', ')}`}` : ''), detail: r.sought?.length ? tr`escrito de outras formas no retrato` : undefined,
        total: said(since ? r.before?.total ?? null : undefined, total(r), since?.words ?? 0, words),
      })),
      tops: data.chapters.map((c) => ({ key: c.key, name: shortChapter(c), title: tr`${c.name}: ${many(c.words)} palavras`, total: since?.chapters[c.key] === null ? tr`novo` : '' })),
      cells: new Map(rows.map((r) => [String(r.id), new Map(data.chapters.flatMap((c): [string, Cell][] => {
        const n = r.counts[c.key] ?? 0;
        const then = thenIn(r, c.key, since);
        const rate = rateOf(n, c.words);
        return n || then ? [[c.key, {
          value: !n ? null : relative ? rate * 100 : n, text: said(then, n, since?.chapters[c.key] ?? 0, c.words),
          says: tr`${r.name} em ${c.name}: ${times(n, tr`vez`, tr`vezes`)}, ${decimal(rate)} a cada 10 mil palavras.` + (then == null ? '' : ` ${tr`No retrato, ${times(then, tr`vez`, tr`vezes`)}, ${decimal(rateOf(then, since!.chapters[c.key]!))} a cada 10 mil.`}`),
        }]] : [];
      }))])),
    };
  }, [data, relative, moved]);
  if (!data || !table) return <Loading error={error} />;
  const list = href('mapas', 'vocabulario', { tipo: kind === 'place' ? 'lugar' : null });
  if (!data.rows.length) {
    return <Empty title={kind === 'place' ? tr`Nenhum lugar na lista` : tr`Nenhum termo na lista`}>
      <p>{tr`A lista é a mesma de Mapas, em`} <a className="link" href={list}>{tr`Vocabulário e lugares`}</a>.</p>
      <p className="mt-4"><button className="btn btn-primary" disabled={start.busy} onClick={() => start.run(async () => { await api.startVocabulary(kind); await reload(); })}>{tr`Começar com uma lista sugerida`}</button></p>
      <ErrorNote>{start.error}</ErrorNote>
    </Empty>;
  }
  const { since } = table;
  const row = data.rows.find((r) => String(r.id) === (at.cell?.row ?? at.row));
  const column = data.chapters.find((c) => c.key === (at.cell?.column ?? at.column));
  const sheet = (): Row[] => [
    [kind === 'place' ? tr`Lugar` : tr`Termo`, tr`Procurado como`, 'Total', ...data.chapters.map((c) => `${c.name} [${c.words}]`), ...(since ? [tr`Total no retrato`, ...data.chapters.map((c) => `${tr`${c.name}, no retrato`} [${since.chapters[c.key] ?? '–'}]`)] : [])],
    ...table.rows.map((r) => [r.name, listed(r.variants), table.total(r), ...data.chapters.map((c) => r.counts[c.key] ?? 0), ...(since ? [r.before?.total, ...data.chapters.map((c) => thenIn(r, c.key, since))] : [])]),
  ];
  const heads = table.heads.filter((h) => table.cells.get(h.key)!.size || data.rows.find((r) => String(r.id) === h.key)!.before?.total);
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 mb-3">
        <Tabs value={relative ? 'taxa' : ''} options={MEASURES} onChange={(medida) => change({ medida: medida || null })} />
        <label className="flex items-center gap-1.5 text-xs text-muted"><input type="checkbox" checked={notes} onChange={(e) => change({ notas: e.target.checked ? 1 : null, s: null })} />{tr`Contar também nas notas`}</label>
        <a className="link text-xs" href={list}>{tr`Mudar a lista`}</a>
      </div>
      {since && <SinceNote against={since} all={snapshots} chapters={data.chapters} uncounted={data.rows.some((r) => r.before === null) && tr`“–” é do que entrou na lista depois do retrato, e não foi contado nele.`} />}
      <WithPanel panel={row ? <WordPlaces key={`${row.id}|${column?.key ?? ''}`} id={row.id} name={row.name} kind={kind} chapter={column?.key ?? ''} then={column ? thenIn(row, column.key, since) : row.before?.total} notes={notes} data={data} version={version} /> : column ? (
        <>
          <CloseButton className="float-right ml-2" onClick={() => at.choose(null)} />
          <h2 className="title">{column.name}</h2>
          <p className="text-muted text-xs mt-1 mb-3">{tr`${many(column.words)} palavras`}</p>
          {table.rows.filter((r) => r.counts[column.key] || thenIn(r, column.key, since)).sort((a, b) => (b.counts[column.key] ?? 0) - (a.counts[column.key] ?? 0)).map((r) => (
            <button key={r.id} className="row flex w-full gap-3 text-left py-1.5 px-2 border-t border-line rounded-none" onClick={() => at.choose(`c\n${column.key}\n${r.id}`)}><span className="flex-1">{r.name}</span><span className="tabular-nums">{fromTo(thenIn(r, column.key, since), r.counts[column.key] ?? 0)}</span></button>
          ))}
        </>
      ) : (
        <>
          {since && <><h2 className="title mb-2">{tr`Desde o retrato`}</h2><SinceChapters against={since} chapters={data.chapters} /></>}
          <h2 className="title mb-2">{kind === 'place' ? tr`Onde se passa cada capítulo` : tr`Do que fala cada capítulo`}</h2>
          <p className="text-xs text-muted">{tr`Uma linha vazia em um capítulo mostra onde a comparação some: um capítulo sem nenhum lugar de um dos países, por exemplo.`}</p>
          <p className="text-xs text-muted mt-2">{tr`As listas são as de Vocabulário e lugares, em Mapas, e o que você mudar lá vale aqui. Capítulos de tamanhos diferentes se comparam melhor por 10 mil palavras.`}</p>
          {table.rows.some((r) => !table.total(r)) && <p className="text-xs text-muted mt-2">{tr`Não aparecem em nenhum capítulo:`} {table.rows.filter((r) => !table.total(r)).map((r) => r.name).join(', ')}.</p>}
        </>
      )}>
        {moved && !heads.length ? <p className="card p-4 text-muted">{tr`Nada mudou aqui desde o retrato.`}</p> : (
          <Heat rows={heads} columns={table.tops} cells={table.cells} total={relative ? tr`Em todos` : 'Total'} wide={!!since} action={<ExportCsv name={tr`${kind === 'place' ? tr`lugares` : tr`termos`}-por-capitulo`} part={moved} rows={sheet} />}
            hint={tr`Clique em um número para ler os trechos, ou em um capítulo para ver tudo o que há nele.`} />
        )}
      </WithPanel>
    </>
  );
}

const PLACES = { '': tr`Onde aparece`, quem: tr`Através de quem` };

function WordPlaces({ id, name, kind, chapter, then, notes, data, version }: { id: number; name: string; kind: VocabularyKind; chapter: string; then?: number | null; notes: boolean; data: { chapters: Dissertation['chapters'] }; version: string }) {
  const { params, choose, change } = useMap();
  const whom = params.get('painel') === 'quem';
  const places = useData(() => api.dissertationWordPlaces(id, chapter, notes), [id, chapter, notes, version]);
  const through = useData(() => api.dissertationThrough(id, chapter, notes), [id, chapter, notes, version, useShared().people]);
  const found = places.data?.flatMap((g) => g.places.map((p) => ({ ...p, chapter: g.chapter })));
  return (
    <>
      <CloseButton className="float-right ml-2" onClick={() => choose(null)} />
      <h2 className="title">{name}</h2>
      {!found ? <Loading error={places.error} /> : <><p className="text-muted text-xs mt-1">{times(found.length, tr`vez`, tr`vezes`)}{then != null && <> {tr`· no retrato, ${times(then, tr`vez`, tr`vezes`)}`}{!found.length && `. ${tr`O retrato guarda os números, e não os trechos.`}`}</>}</p>
        {found.length > 0 && <div className="mt-3"><Tabs value={whom ? 'quem' : ''} options={PLACES} onChange={(v) => change({ painel: v || null })} /></div>}
        {!whom || !found.length ? <ByChapter places={found} chapters={data.chapters} /> : !through.data ? <Loading error={through.error} /> : <Through data={through.data} of={{ id, name, kind, chapter, notes, version, chapters: data.chapters }} />}
      </>}
    </>
  );
}
