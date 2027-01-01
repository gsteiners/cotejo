import { ReactNode, useState } from 'react';
import { api } from '../api';
import { listed, Row } from '../csv';
import { WHOLE } from '../focus';
import { CloseButton } from '../icons';
import { tr } from '../lang';
import { Checked, cut, ExportCsv, fullWork, LEVELS, PassagesOf, shortWork, times, useMap } from '../maps/shared';
import { href } from '../route';
import { AlikeSource, CitedBy, MapWork, OtherSource, OwnSource, SharedSource, SourceSides } from '../types';
import { Tabs } from '../ui';
import { ByChapter } from './Folder';

const works = (n: number) => times(n, tr`obra`, tr`obras`);
const idsOf = (by: CitedBy[]) => by.flatMap((w) => w.ids);
const citations = (by: CitedBy[]) => by.reduce((n, w) => n + w.ids.length, 0);
/** `Arquivo Nacional › Série Justiça`, as a series by itself does not say where it is. */
const wayOf = (a: AlikeSource) => [a.inside, a.label].filter(Boolean).join(' › ');
const offered = (a: AlikeSource) => `${wayOf(a)} (${works(a.cited_by.length)}${a.as_book ? tr`, citada como livro` : ''})`;
/** The year of a law comes with its number, which is what tells them apart. */
const levelOf = (level: string, label: string) => (level === 'ano' && !/^\d{4}$/.test(label) ? tr`número` : LEVELS[level] ?? level);
/** How deep the two go together: a series and its box, or only the archive. */
const metAt = (r: SharedSource) => r.meets.labels.join(' › ') || r.label;

/** What is chosen in `s`, a line each: a source, and the place of what was chosen in it, a level or one of the names offered. */
type Kind = 'fonte' | 'nivel' | 'nome' | 'semnome';
const pick = (kind: Kind, key = '', at?: number) => [kind, key, at].filter((x) => x != null).join('\n');
export const isSource = (kind: string) => ['fonte', 'nivel', 'nome', 'semnome'].includes(kind);

/** The sources of the dissertation against those of the works that were read, in three parts. */
export function Sources({ data, chapter }: { data: SourceSides; chapter: string }) {
  const { chosen, choose } = useMap();
  const [kind, setKind] = useState('');
  const [most, setMost] = useState(30);
  const byId = new Map(data.works.map((w) => [w.id, w]));
  const kinds = [...new Set(data.others.map((r) => r.kind))];
  const others = data.others.filter((r) => !kind || r.kind === kind);

  /** All the sources, also those of the library that a single work cites. */
  const sheet = async (): Promise<Row[]> => {
    const all = await api.dissertationSources(chapter, true);
    const known = new Map(all.works.map((w) => [w.id, w]));
    const names = (by: CitedBy[]) => listed(by.map((w) => fullWork(known.get(w.id)!)));
    const counts = (r?: OwnSource) => all.chapters.map((c) => r?.counts[c.key] ?? 0);
    const alike = (r: OwnSource) => listed(r.alike.map(offered));
    return [
      [tr`Onde está`, tr`Tipo`, tr`Fonte`, tr`Citações na dissertação`, tr`Obras que citam`, tr`Citações nas obras`, tr`Coincidem até`, tr`Nível`, tr`Obras nesse nível`, tr`Em cada nível`, tr`Quais obras`, tr`Nomes parecidos`, ...all.chapters.map((c) => c.name)],
      ...all.own.map((r): Row => [tr`Só na dissertação`, r.kind, r.label, r.count, 0, 0, null, null, null, null, null, alike(r), ...counts(r)]),
      ...all.both.map((r): Row => [
        tr`Nos dois`, r.kind, r.label, r.count, r.cited_by.length, citations(r.cited_by), metAt(r), levelOf(r.meets.level, r.meets.labels[r.meets.labels.length - 1] ?? r.label), r.meets.works,
        listed(r.inside.map((x) => `${x.label}: ${x.cited_by.length}`)), names(r.cited_by), alike(r), ...counts(r),
      ]),
      ...all.others.map((r): Row => [tr`Só no acervo`, r.kind, r.label, 0, r.cited_by.length, citations(r.cited_by), null, null, null, null, names(r.cited_by), listed(r.may_be), ...counts()]),
    ];
  };

  const on = (r: { key: string }) => chosen.split('\n')[1] === r.key;
  const row = (r: { key: string }) => `border-t border-line align-top hover:bg-raised ${on(r) ? 'bg-raised' : ''}`;
  const name = (r: { key: string; label: string; kind: string }) => (
    <button className="text-left hover:text-accent" aria-pressed={on(r)} onClick={() => choose(pick('fonte', r.key))}><span className="block">{cut(r.label, 110)}</span><span className="block text-muted">{r.kind}</span></button>
  );
  const shortNames = (by: CitedBy[]) => `${by.slice(0, 3).map((w) => shortWork(byId.get(w.id)!)).join(', ')}${by.length > 3 ? tr` e mais ${by.length - 3}` : ''}`;
  const head = 'p-1.5 font-normal';

  return (
    <>
      <div className="flex items-start gap-3 px-1.5 mb-3">
        <div className="text-xs text-muted flex-1 space-y-1">
          <p>{tr`A comparação se apoia nas ${works(data.read)} com citações lidas, de todo o acervo: ${data.works.length} delas citam fontes.`} <strong className="font-medium text-ink">{tr`Não aparecer no acervo não prova que uma fonte é inédita`}</strong>{tr`: depende do que já foi lido e de como cada um escreve o nome dela.`}</p>
          {chapter && <p>{tr`As duas primeiras partes têm só as fontes deste capítulo. A última compara com a dissertação inteira.`}</p>}
          {data.nameless.length > 0 && <p><button className="link" aria-pressed={chosen.startsWith('semnome')} onClick={() => choose(pick('semnome'))}>{data.nameless.length === 1 ? tr`Uma citação ficou de fora` : tr`${data.nameless.length} citações ficaram de fora`}</button>{tr`, porque o texto não diz de que arquivo, jornal ou órgão é a fonte.`}</p>}
        </div>
        <ExportCsv name={tr`fontes-da-dissertacao-e-do-acervo`} part={!!chapter} rows={sheet} />
      </div>

      <Part title={tr`Só na dissertação`} count={data.own.length} says={tr`Nenhuma das ${data.read} obras lidas cita estas fontes com este nome. Ao lado, os nomes parecidos que há no acervo, para você conferir se é outro modo de escrever a mesma.`} none={data.citations ? tr`Nenhuma: alguma obra do acervo cita cada uma das fontes.` : tr`Nenhuma fonte citada.`}>
        <table className="w-full text-xs">
          <thead className="text-muted text-left"><tr><th className={head}>{tr`Fonte`}</th><th className={`${head} text-right`}>{tr`Citações`}</th><th className={`${head} w-1/2`}>{tr`Seria este?`}</th></tr></thead>
          <tbody>
            {data.own.map((r) => (
              <tr key={r.key} className={row(r)}>
                <td className="p-1.5">{name(r)}</td>
                <td className="p-1.5 text-right tabular-nums">{r.count}</td>
                <td className="p-1.5">{r.alike.length ? <Alike of={r} /> : <span className="text-muted">{tr`nenhum nome parecido`}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Part>

      <Part title={tr`Nos dois`} count={data.both.length} says={tr`Ir ao mesmo arquivo diz pouco, e ler a mesma série diz mais. “Coincidem até” mostra o nível mais fundo que a dissertação e alguma obra têm em comum.`} none={tr`Nenhuma fonte em comum.`}>
        <table className="w-full text-xs">
          <thead className="text-muted text-left"><tr><th className={head}>{tr`Fonte`}</th><th className={`${head} text-right`}>{tr`Citações`}</th><th className={head}>{tr`Obras que citam`}</th><th className={head}>{tr`Coincidem até`}</th></tr></thead>
          <tbody>
            {data.both.map((r) => (
              <tr key={r.key} className={row(r)}>
                <td className="p-1.5">{name(r)}{r.alike.length > 0 && <div className="mt-1"><span className="text-muted">{tr`Seria também este?`}</span> <Alike of={r} most={2} /></div>}</td>
                <td className="p-1.5 text-right tabular-nums">{r.count}</td>
                <td className="p-1.5"><button className="text-left hover:text-accent" onClick={() => choose(pick('fonte', r.key))}><span className="block">{works(r.cited_by.length)}</span><span className="block text-muted">{shortNames(r.cited_by)}</span></button></td>
                <td className="p-1.5"><span className="block">{metAt(r)}</span><span className="block text-muted">{r.meets.labels.length ? tr`${levelOf(r.meets.level, r.meets.labels[r.meets.labels.length - 1])}, em ${works(r.meets.works)}` : r.inside.length ? tr`só no nome: nenhuma obra cita o mesmo que há dentro dela` : tr`só no nome: a dissertação não diz mais que isso`}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Part>

      <Part title={tr`Só no acervo`} count={data.total} says={tr`As fontes que mais obras lidas citam, e que a dissertação inteira não cita. Aparecem as ${data.others.length} que estão em duas obras ou mais; o CSV traz todas.`} none={tr`Nenhuma.`}
        action={kinds.length > 1 && <select className="input" aria-label={tr`Tipo de fonte`} value={kind} onChange={(e) => { setKind(e.target.value); setMost(30); }}><option value="">{tr`Todos os tipos`}</option>{kinds.map((k) => <option key={k} value={k}>{k}</option>)}</select>}>
        <table className="w-full text-xs">
          <thead className="text-muted text-left"><tr><th className={head}>{tr`Fonte`}</th><th className={head}>{tr`Obras que citam`}</th><th className={`${head} text-right`}>{tr`Citações`}</th></tr></thead>
          <tbody>
            {others.slice(0, most).map((r) => (
              <tr key={r.key} className={row(r)}>
                <td className="p-1.5">{name(r)}{r.may_be.length > 0 && <MayBe of={r} />}</td>
                <td className="p-1.5"><span className="block">{works(r.cited_by.length)}</span><span className="block text-muted">{shortNames(r.cited_by)}</span></td>
                <td className="p-1.5 text-right tabular-nums">{r.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {others.length > most && <button className="btn w-full mt-2" onClick={() => setMost(most + 50)}>{tr`Mostrar mais (${others.length - most})`}</button>}
      </Part>
      <Checked of={data.reviewed} className="mt-4 px-1.5" />
    </>
  );
}

function Part({ title, count, says, none, action, children }: { title: string; count: number; says: string; none: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="mb-6">
      <div className="flex items-end gap-3 px-1.5 mb-1">
        <div className="flex-1"><h3 className="font-semibold">{title} <span className="text-muted font-normal tabular-nums">{count}</span></h3>{count > 0 && <p className="text-xs text-muted">{says}</p>}</div>
        {count > 0 && action}
      </div>
      {count ? children : <p className="text-xs text-muted px-1.5">{none}</p>}
    </section>
  );
}

/** The names of the library that may be this source. It is the user who tells, by the passages: nothing is joined here. */
function Alike({ of, most = 5 }: { of: OwnSource; most?: number }) {
  const { chosen, choose } = useMap();
  return <span className="inline-flex flex-wrap gap-x-3">{of.alike.slice(0, most).map((a, i) => <button key={i} className="link text-left" aria-pressed={chosen === pick('nome', of.key, i)} title={a.kind} onClick={() => choose(pick('nome', of.key, i))}>{offered(a)}</button>)}</span>;
}

const MayBe = ({ of }: { of: OtherSource }) => <span className="block text-warn">{tr`Pode ser ${listed(of.may_be)}, que a dissertação cita`}</span>;

// --------------------------------------------------------------------------- what was chosen

export function SourceOf({ data, chapter }: { data: SourceSides; chapter: string }) {
  const { chosen, choose } = useMap();
  const [kind, key, at] = chosen.split('\n');
  const close = <CloseButton className="float-right ml-2" onClick={() => choose(null)} />;
  if (kind === 'semnome' && data.nameless.length) return <>{close}<h2 className="title">{tr`Fontes sem nome`}</h2><p className="text-xs text-muted mt-1">{tr`O texto não diz de que arquivo, jornal ou órgão elas são, e não há com que comparar.`}</p><ByChapter places={data.nameless} chapters={data.chapters} /></>;
  const both = data.both.find((r) => r.key === key);
  const own = both ?? data.own.find((r) => r.key === key);
  const other = data.others.find((r) => r.key === key);
  if (own && kind === 'nome' && own.alike[Number(at)]) return <OneName key={chosen} of={own} name={own.alike[Number(at)]} data={data} close={close} />;
  if (own) return <OneSource key={chosen} of={own} both={both} at={kind === 'nivel' ? Number(at) : -1} data={data} chapter={chapter} close={close} />;
  if (!other) return <AboutSources data={data} />; // the chapter was saved in Word without it
  return (
    <>
      {close}
      <h2 className="title">{other.label}</h2>
      <p className="text-xs text-muted mt-1">{other.kind} · {tr`${times(other.count)} em ${works(other.cited_by.length)}`} · <InTree of={other.key} /></p>
      {other.may_be.length > 0 && <p className="text-xs mt-1"><MayBe of={other} /></p>}
      <InWorks by={other.cited_by} data={data} />
    </>
  );
}

const InTree = ({ of }: { of: string }) => <a className="link" href={href('mapas', 'fontes', { s: of, colecao: WHOLE })}>{tr`Ver na árvore`}</a>;

/** The passages of the works, all or those of the one that is clicked. */
function InWorks({ by, data }: { by: CitedBy[]; data: SourceSides }) {
  const [only, setOnly] = useState(0);
  const byId = new Map<number, MapWork>(data.works.map((w) => [w.id, w]));
  return (
    <>
      {by.length > 1 && (
        <ul className="mt-3 text-xs">
          {by.map((w) => <li key={w.id} className="border-t border-line"><button className={`row flex w-full gap-3 text-left py-1.5 px-1 rounded-none ${only === w.id ? 'bg-raised' : ''}`} aria-pressed={only === w.id} title={tr`Só os trechos desta obra`} onClick={() => setOnly(only === w.id ? 0 : w.id)}><span className="flex-1">{cut(byId.has(w.id) ? fullWork(byId.get(w.id)!) : '', 110)}</span><span className="tabular-nums">{w.ids.length}</span></button></li>)}
        </ul>
      )}
      <PassagesOf ids={idsOf(only ? by.filter((w) => w.id === only) : by)} />
    </>
  );
}

function OneSource({ of, both, at, data, chapter, close }: { of: OwnSource; both?: SharedSource; at: number; data: SourceSides; chapter: string; close: ReactNode }) {
  const { choose } = useMap();
  const level = both?.inside[at];
  const by = level ? level.cited_by : both?.cited_by ?? [];
  const places = level ? level.at.map((i) => of.places[i]) : of.places;
  const [side, setSide] = useState<'text' | 'works'>(by.length ? 'works' : 'text');
  return (
    <>
      {close}
      <h2 className="title">{of.label}</h2>
      <p className="text-xs text-muted mt-1">{of.kind} · {chapter ? tr`${times(of.count)} neste capítulo` : tr`${times(of.count)} na dissertação`}{both && <> · {works(both.cited_by.length)} · <InTree of={both.tree} /></>}</p>
      {!both && <p className="text-xs mt-2">{tr`Nenhuma das ${data.read} obras lidas cita esta fonte com este nome. Isso não prova que ela é inédita.`}</p>}
      {of.alike.length > 0 && <p className="text-xs mt-2"><span className="text-muted">{both ? tr`Seria também este?` : tr`Seria este?`}</span> <Alike of={of} /></p>}
      {both && both.inside.length > 0 && (
        <ul className="mt-3 text-xs">
          {both.inside.map((x, i) => (
            <li key={i} className="border-t border-line"><button className={`row flex w-full gap-3 text-left py-1.5 px-1 rounded-none ${i === at ? 'bg-raised' : ''}`} aria-pressed={i === at} onClick={() => choose(i === at ? pick('fonte', of.key) : pick('nivel', of.key, i))}>
              <span className="flex-1" style={{ paddingLeft: (x.depth - 1) * 14 }}>{x.label} <span className="text-muted">{levelOf(x.level, x.label)}</span></span><span className={x.cited_by.length ? 'tabular-nums' : 'text-muted'}>{x.cited_by.length ? works(x.cited_by.length) : tr`nenhuma obra`}</span>
            </button></li>
          ))}
        </ul>
      )}
      {both && <div className="mt-4"><Tabs value={side} options={{ works: tr`Nas obras (${citations(by)})`, text: tr`Na dissertação (${places.length})` }} onChange={setSide} /></div>}
      {both && side === 'works' ? by.length ? <InWorks by={by} data={data} /> : <p className="text-xs text-muted mt-3">{tr`Nenhuma obra lida cita este nível. A dissertação, sim.`}</p> : <ByChapter places={places} chapters={data.chapters} />}
    </>
  );
}

function OneName({ of, name, data, close }: { of: OwnSource; name: AlikeSource; data: SourceSides; close: ReactNode }) {
  const { choose } = useMap();
  const [side, setSide] = useState<'text' | 'works'>('works');
  return (
    <>
      {close}
      <h2 className="title">{tr`Seria este?`}</h2>
      <p className="mt-2">{wayOf(name)} <span className="text-xs text-muted">{name.kind} · {works(name.cited_by.length)}{name.as_book && tr`, citada como livro`}</span></p>
      <p className="text-xs text-muted mt-1">{tr`A dissertação escreve`} <button className="link" onClick={() => choose(pick('fonte', of.key))}>{of.label}</button>{tr`. Compare os trechos: os dois continuam separados, e quem diz se são a mesma fonte é você.`}</p>
      <div className="mt-4"><Tabs value={side} options={{ works: tr`Nas obras (${citations(name.cited_by)})`, text: tr`Na dissertação (${of.places.length})` }} onChange={setSide} /></div>
      {side === 'works' ? <InWorks by={name.cited_by} data={data} /> : <ByChapter places={of.places} chapters={data.chapters} />}
    </>
  );
}

export function AboutSources({ data }: { data: SourceSides }) {
  return (
    <>
      <h2 className="title mb-2">{tr`As suas fontes e as do acervo`}</h2>
      <p className="text-xs text-muted">{tr`Clique em uma fonte para ler onde a dissertação e as obras a citam, e em um nome parecido para conferir se é a mesma.`}</p>
      <p className="text-xs text-muted mt-2">{tr`Uma fonte é a mesma quando tem o mesmo nome e é do mesmo tipo, como em Mapas, Fontes primárias. Os nomes parecidos nunca são juntados sozinhos: pode haver dois jornais quase iguais.`}</p>
      <p className="text-xs text-muted mt-2">{tr`Os relatórios, as leis e os debates vão por órgão. Nas obras, um documento oficial pode estar citado como livro: nesse caso ele só aparece entre os nomes parecidos.`}</p>
      <p className="text-xs text-muted mt-2">{tr`Uma obra que não está no Cotejo, ou cujas notas não foram lidas, não entra na conta. Por isso “nenhuma” quer dizer nenhuma das ${data.read} lidas.`}</p>
      <p className="text-xs text-muted mt-2">{tr`Contam as citações no texto e nas notas. De um apud, conta a obra que você leu, e não a fonte citada nela.`}</p>
    </>
  );
}
