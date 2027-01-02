import { ReactNode, useState } from 'react';
import { api } from '../api';
import { Row } from '../csv';
import { tr } from '../lang';
import { cut, ExportCsv, surname, times } from '../maps/shared';
import { Bearer, Chapter, MarkedText, Through as Whom, VocabularyKind, yearLabel } from '../types';
import { Loading, useData } from '../ui';
import { percent, shortChapter } from './Folder';

const KINDS: Record<Bearer['kind'], string> = { person: tr`Pessoas`, work: tr`Obras`, source: tr`Fontes` };
const ONE: Record<Bearer['kind'], string> = { person: tr`Pessoa`, work: tr`Obra`, source: tr`Fonte` };
const WITHOUT: Record<Bearer['kind'], string> = { person: tr`sem essa pessoa`, work: tr`sem essa obra`, source: tr`sem essa fonte` };
const FIRST = 8;
const paragraphs = (n: number) => times(n, tr`parágrafo`, tr`parágrafos`);
const inChapters = (n: number) => times(n, tr`capítulo`, tr`capítulos`);
/** `Prado, Maestros do palco (1998)`: a title by itself may be of anybody. */
export const nameOf = (r: Pick<Bearer, 'kind' | 'name' | 'author' | 'year'>, most = 1000) => (r.kind === 'work' ? `${[surname(r.author.split(';')[0]), cut(r.name, most)].filter(Boolean).join(', ')} (${yearLabel(r.year)})` : r.name);

interface Asked { id: number; name: string; kind: VocabularyKind; chapter: string; notes: boolean; version: string; chapters: Chapter[] }

/** Through whom a word comes in: who is in the same paragraphs, and in how many they are in all, as who is everywhere goes with any word. */
export function Through({ data, of }: { data: Whom; of: Asked }) {
  const [chosen, setChosen] = useState('');
  const open = data.rows.find((r) => r.key === chosen);
  if (open) return <Shared key={open.key} who={open} data={data} of={of} onBack={() => setChosen('')} />;
  const word = of.kind === 'place' ? tr`este lugar` : tr`este termo`;
  const names = (keys: string[]) => keys.map((k) => of.chapters.find((c) => c.key === k)!).map(shortChapter).join(', ');
  const sheet = (): Row[] => [
    [tr`Tipo`, tr`Nome`, tr`Autor`, tr`Ano`, tr`Parágrafos com ${of.name}`, tr`Parágrafos ao todo`, ...of.chapters.map((c) => `${c.name} [${data.counts[c.key] ?? 0}]`), ...of.chapters.map((c) => tr`${c.name}, ao todo`)],
    ...data.rows.map((r): Row => [ONE[r.kind], r.name, r.author, r.year || null, r.shared, r.total, ...of.chapters.map((c) => r.counts[c.key] ?? 0), ...of.chapters.map((c) => r.all[c.key] ?? 0)]),
  ];
  const main = data.rows.find((r) => r.key === data.main?.key);
  const tied = data.rows.filter((r) => data.main?.tied.includes(r.key));
  const link = (r: Bearer) => <button key={r.key} className="link text-left" onClick={() => setChosen(r.key)}>{nameOf(r, 60)}</button>;
  return (
    <>
      <p className="text-xs mt-3">
        {of.chapter ? tr`${paragraphs(data.paragraphs)} com ${word} neste capítulo.` : tr`${paragraphs(data.paragraphs)} com ${word}, em ${inChapters(Object.keys(data.counts).length)}.`}
        {data.alone > 0 && ` ${data.alone === 1 ? tr`Em 1, ninguém é nomeado nem citado.` : tr`Em ${data.alone}, ninguém é nomeado nem citado.`}`}
        {data.nameless > 0 && ` ${tr`Em ${data.nameless}, há fonte que o texto não diz de onde é, e por isso não está na lista.`}`}
        {data.outside > 0 && <span className="text-muted"> {data.outside === 1 ? tr`Uma das vezes é em título, ou na nota de um, e não conta como parágrafo.` : tr`${data.outside} das vezes são em títulos, ou nas notas deles, e não contam como parágrafo.`}</span>}
      </p>
      {main && data.main && (
        <section className="card p-3 mt-3">
          <p>{of.chapter ? tr`${nameOf(main)} está em ${main.shared} dos ${data.paragraphs} parágrafos com ${word} neste capítulo.` : tr`${nameOf(main)} está em ${main.shared} dos ${data.paragraphs} parágrafos com ${word}, em ${inChapters(Object.keys(main.counts).length)}.`}</p>
          <p className="text-xs text-muted mt-1">{tr`São ${percent(main.shared, data.paragraphs)} destes parágrafos. Ao todo, está em ${main.total} dos ${data.of} da dissertação (${percent(main.total, data.of)}).`}</p>
          {tied.length > 0 && <p className="text-xs mt-2"><span className="text-muted">{tr`No mesmo número de parágrafos:`}</span> {tied.slice(0, 3).map((r, i) => <span key={r.key}>{i > 0 && '; '}{link(r)}</span>)}{tied.length > 3 && tr` e mais ${tied.length - 3}`}</p>}
          {data.main.without.length > 0 && <p className="text-xs mt-2"><span className="text-muted">{tr`Com ${word} e ${WITHOUT[main.kind]} no mesmo parágrafo:`}</span> {names(data.main.without)}</p>}
          {data.main.neither.length > 0 && <p className="text-xs mt-2"><span className="text-muted">{tr`Sem nenhum dos dois:`}</span> {names(data.main.neither)}</p>}
          <button className="btn mt-3" onClick={() => setChosen(main.key)}>{tr`Ler os ${main.shared} parágrafos`}</button>
        </section>
      )}
      {!main && data.rows.length > 0 && <p className="text-xs text-muted mt-2">{data.paragraphs < data.least ? tr`Com menos de ${data.least} parágrafos, é cedo para dizer que há alguém principal.` : tr`Ninguém está em mais de um destes parágrafos.`}</p>}
      {(Object.keys(KINDS) as Bearer['kind'][]).map((k) => <Group key={k} title={KINDS[k]} rows={data.rows.filter((r) => r.kind === k)} chapters={of.chapters} onOpen={setChosen} />)}
      {data.rows.length > 0 && (
        <>
          <p className="text-xs text-muted mt-4">{tr`Quem está só numa nota conta com o parágrafo que a chama. “Ao todo” são os parágrafos de toda a dissertação em que cada um aparece, com ${word} ou sem ele: quem está em toda parte acompanha qualquer um.`}</p>
          <div className="mt-3"><ExportCsv name={tr`atraves-de-quem-${of.name}`} part={!!of.chapter} rows={sheet} /></div>
        </>
      )}
    </>
  );
}

function Group({ title, rows, chapters, onOpen }: { title: string; rows: Bearer[]; chapters: Chapter[]; onOpen: (key: string) => void }) {
  const [most, setMost] = useState(FIRST);
  if (!rows.length) return null;
  return (
    <section className="mt-4">
      <table className="w-full text-xs">
        <thead className="text-muted text-left align-bottom"><tr><th className="py-1 font-semibold text-sm text-ink">{title} <span className="text-muted font-normal tabular-nums">{rows.length}</span></th><th className="py-1 pl-2 font-normal text-right">{tr`Juntos`}</th><th className="py-1 pl-2 font-normal text-right whitespace-nowrap">{tr`Ao todo`}</th></tr></thead>
        <tbody>
          {rows.slice(0, most).map((r) => (
            <tr key={r.key} className="border-t border-line align-top hover:bg-raised">
              <td className="py-1.5">
                <button className="text-left hover:text-accent" title={tr`Ler os parágrafos`} onClick={() => onOpen(r.key)}>{nameOf(r, 90)}</button>
                <span className="block text-muted">{[r.detail, ...chapters.filter((c) => r.counts[c.key]).map((c) => `${shortChapter(c)}: ${r.counts[c.key]}`)].filter(Boolean).join(' · ')}</span>
              </td>
              <td className="py-1.5 pl-2 text-right tabular-nums">{r.shared}</td>
              <td className="py-1.5 pl-2 text-right tabular-nums text-muted">{r.total}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > most && <button className="btn w-full mt-1" onClick={() => setMost(most + 50)}>{tr`Mostrar mais (${rows.length - most})`}</button>}
    </section>
  );
}

/** The paragraphs that somebody shares with the word, whole. */
function Shared({ who, data, of, onBack }: { who: Bearer; data: Whom; of: Asked; onBack: () => void }) {
  const [most, setMost] = useState(20);
  const found = useData(() => api.dissertationSharedParagraphs(of.id, who.key, of.chapter, of.notes), [of.id, who, of.chapter, of.notes, of.version]);
  let last = '';
  return (
    <>
      <p className="text-xs mt-3"><button className="link" onClick={onBack}>{tr`‹ Todos os que aparecem junto`}</button></p>
      <h3 className="font-semibold mt-2">{nameOf(who)}</h3>
      <p className="text-xs text-muted mt-1">{data.paragraphs === 1 ? tr`No único parágrafo com ${of.name}, e em ${paragraphs(who.total)} ao todo.` : tr`Em ${who.shared} dos ${data.paragraphs} parágrafos com ${of.name}, e em ${paragraphs(who.total)} ao todo.`} <Marked pieces={[{ text: of.name, mark: 'word' }, { text: ' · ', mark: '' }, { text: { person: tr`a pessoa`, work: tr`a obra`, source: tr`a fonte` }[who.kind], mark: 'who' }]} /></p>
      {!found.data ? <Loading error={found.error} /> : found.data.slice(0, most).map((p, i) => {
        const head = p.chapter !== last && of.chapters.find((c) => c.key === p.chapter)?.name;
        last = p.chapter;
        return (
          <div key={i}>
            {head && <h4 className="font-semibold mt-4 mb-1">{head}</h4>}
            <article className="border-t border-line py-2.5">
              <p className="quote break-words"><Marked pieces={p.pieces} /></p>
              {p.notes.map((n, j) => <p key={j} className="text-xs mt-1.5 break-words"><span className="text-muted">{tr`Nota ${n.note}`}:</span> <Marked pieces={n.pieces} /></p>)}
              {p.section && <p className="text-xs text-muted mt-1">{p.section}</p>}
            </article>
          </div>
        );
      })}
      {found.data && found.data.length > most && <button className="btn w-full" onClick={() => setMost(most + 50)}>{tr`Mostrar mais (${found.data.length - most})`}</button>}
    </>
  );
}

const Marked = ({ pieces }: { pieces: MarkedText[] }): ReactNode => pieces.map((p, i) => (p.mark === 'word' ? <mark key={i} className="bg-[#ffd400] text-black rounded-sm">{p.text}</mark> : p.mark === 'who' ? <mark key={i} className="bg-raised text-ink font-semibold rounded-sm px-0.5">{p.text}</mark> : <span key={i}>{p.text}</span>));
