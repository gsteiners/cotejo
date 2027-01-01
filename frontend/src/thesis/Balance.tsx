import { Row, listed } from '../csv';
import { CloseButton } from '../icons';
import { LOCALE, tr } from '../lang';
import { cut, ExportCsv, inkOn, surname, times, useMap, useShade } from '../maps/shared';
import { href } from '../route';
import { Balance as Measures, BalanceChapter, BalancePlace, BalanceRow, BalanceSection, Support, SupportWork } from '../types';
import { ByChapter, many, named, percent } from './Folder';
import { GoalStart, MakeGoal } from './Goals';

const COLUMNS = 12; // decades with a column of their own: the older ones are one
/** `2010,5`, as the median of two years may be between them. */
const yearOf = (median: number) => median.toLocaleString(LOCALE, { useGrouping: false, maximumFractionDigits: 1 });
const part = (n: number, of: number) => (of ? `${((100 * n) / of).toLocaleString(LOCALE, { maximumFractionDigits: 1 })}%` : '–');
const inARow = (s: BalanceSection) => s.runs.map((r) => tr`${r.author}, ${r.places.length} vezes seguidas`);
const marksOf = (c: BalanceChapter) => c.sections.filter((s) => s.much || s.runs.length).length;
/** What comes before the first section has the heading of the chapter. */
const sectionName = (c: BalanceChapter, s: BalanceSection) => (c.sections.length > 1 && s.name === c.name ? tr`Abertura do capítulo` : s.name);
const worksOf = (r: BalanceRow) => r.citations - r.sources;
/** What is in orange in a section, as something to do. */
const goalOf = (c: BalanceChapter, s: BalanceSection, data: Measures): GoalStart => {
  const name = cut(sectionName(c, s), 120);
  return {
    chapter: c.key, section: s.name, title: s.much ? tr`Diminuir a citação direta na seção “${name}”` : tr`Variar os autores citados na seção “${name}”`,
    note: [s.much && tr`${part(s.quoted, s.words)} das palavras estão em citação direta; o limite da tela é ${data.much}%.`, s.runs.length > 0 && `${inARow(s).join('; ')}.`].filter(Boolean).join('\n'),
  };
};
const ORANGE = { color: 'var(--color-orange)' };

/** What the panel shows of a chapter (`at` -1) or of one of its sections, in `s`. */
type Part = 'f' | 'd' | 'q' | 'a';
const PARTS: Record<Part, string> = { f: tr`Fontes ou bibliografia?`, d: tr`De quando é a bibliografia?`, q: tr`Quanto é citação direta?`, a: tr`Mesmo autor em seguida` };
export const isPart = (kind: string): kind is Part => kind in PARTS;

/** The three questions, for each chapter and, when it is open, for each of its sections. */
export function Balance({ data, chapter }: { data: Measures; chapter: string }) {
  const { params, chosen, choose, change } = useMap();
  const chapters = data.chapters.filter((c) => !chapter || c.key === chapter);
  const opened = params.get('abertos')?.split('\n') ?? [];
  const open = (keys: string[]) => change({ abertos: keys.join('\n') || null });
  const parted = chapters.filter((c) => c.sections.length > 1);
  const every = parted.every((c) => opened.includes(c.key));

  const all = chapters.flatMap((c) => c.decades);
  const last = Math.max(...all.map((d) => d.decade));
  const from = Math.max(Math.min(...all.map((d) => d.decade)), last - 10 * (COLUMNS - 1));
  const decades = all.length ? Array.from({ length: (last - from) / 10 + 1 }, (_, i) => from + 10 * i) : [];
  const older = all.some((d) => d.decade < from);
  const color = useShade(Math.max(1, ...all.map((d) => d.works.length)));

  const sheet = (): Row[] => {
    const found = [...new Set(all.map((d) => d.decade))].sort((a, b) => a - b);
    const line = (c: BalanceChapter, name: string, r: BalanceRow, sections: BalanceSection[]): Row => [
      c.name, name, r.words, r.citations, r.sources, worksOf(r), r.citations >= data.lean ? Math.round((1000 * r.sources) / r.citations) / 10 : null,
      r.dated, r.undated.length, r.median || null, r.quoted, r.words ? Math.round((1000 * r.quoted) / r.words) / 10 : null, r.passages, r.blocks, listed(sections.flatMap(inARow)),
      ...found.map((d) => r.decades.find((x) => x.decade === d)?.works.length ?? 0),
    ];
    return [
      [tr`Capítulo`, tr`Seção`, tr`Palavras`, tr`Citações`, tr`Citações de fontes`, tr`Citações de obras`, tr`% de fontes`, tr`Obras com ano`, tr`Obras sem ano`, tr`Mediana dos anos`, tr`Palavras em citação direta`, tr`% em citação direta`, tr`Trechos citados`, tr`Blocos`, tr`Mesmo autor em seguida`,
        ...found.map((d) => tr`Obras de ${d} a ${d + 9}`)],
      ...chapters.flatMap((c) => [line(c, tr`(o capítulo todo)`, c, c.sections), ...c.sections.map((s) => line(c, sectionName(c, s), s, [s]))]),
    ];
  };

  const cells = (c: BalanceChapter, at: number) => {
    const r: BalanceRow = at < 0 ? c : c.sections[at];
    const of = at < 0 ? c.name : sectionName(c, c.sections[at]);
    const pick = (what: Part) => ({ 'aria-pressed': chosen === `${what}\n${at}|${c.key}`, 'aria-label': `${of}: ${PARTS[what]}`, onClick: () => choose(`${what}\n${at}|${c.key}`) });
    // A chapter with no sections is one: what is pointed out in it is said in its own row.
    const marked = at >= 0 ? c.sections[at] : c.sections.length === 1 ? c.sections[0] : undefined;
    const rows = at < 0 ? c.sections.reduce((n, s) => n + s.runs.length, 0) : 0;
    const count = (d: number) => r.decades.filter((x) => (d < from ? x.decade < from : x.decade === d)).reduce((n, x) => n + x.works.length, 0);
    return (
      <>
        <td className="p-1.5 align-top">
          {r.citations ? (
            <button className="text-left hover:text-accent" {...pick('f')}>
              <span className="block whitespace-nowrap">{tr`${r.sources} de fontes, ${worksOf(r)} de obras`}</span>
              {r.citations >= data.lean && <span className="flex items-center gap-2 mt-1"><span className="w-16 h-2 rounded-sm bg-raised overflow-hidden"><span className="block h-2" style={{ width: `${(100 * r.sources) / r.citations}%`, background: 'var(--color-ink)' }} /></span><span className="text-muted tabular-nums whitespace-nowrap">{tr`${percent(r.sources, r.citations)} de fontes`}</span></span>}
            </button>
          ) : <span className="text-muted">{tr`nenhuma citação`}</span>}
        </td>
        <td className="p-1.5 align-top">
          {r.dated || r.undated.length ? (
            <button className="text-left hover:text-accent" {...pick('d')}>
              <span className="flex gap-0.5">
                {[...(older ? [from - 10] : []), ...decades].map((d) => {
                  const n = count(d);
                  return <span key={d} className="w-[26px] h-4 rounded-sm text-center tabular-nums leading-4 text-[11px]" title={`${d < from ? tr`antes de ${from}` : tr`${d} a ${d + 9}`}: ${times(n, tr`obra`, tr`obras`)}`} style={n ? { background: color(n), color: inkOn(color(n)) } : { background: 'var(--color-raised)' }}>{n || ''}</span>;
                })}
              </span>
              <span className="block mt-1 whitespace-nowrap">{[r.dated > 0 && (r.dated > 1 ? tr`mediana ${yearOf(r.median)}, de ${r.dated} obras` : tr`uma obra, de ${yearOf(r.median)}`), r.undated.length > 0 && tr`${r.undated.length} sem ano`].filter(Boolean).join(' · ')}</span>
            </button>
          ) : <span className="text-muted">–</span>}
        </td>
        <td className="p-1.5 align-top">
          {r.passages ? (
            <button className="text-left hover:text-accent" {...pick('q')}>
              <span className="flex items-center gap-2">
                <span className="relative w-16 h-2 rounded-sm bg-raised"><span className="block h-2 rounded-sm" style={{ width: `${Math.min(100, (100 * r.quoted) / r.words)}%`, background: marked?.much ? 'var(--color-orange)' : 'var(--color-grey)' }} /><span className="absolute -top-0.5 h-3 w-px" style={{ left: `${data.much}%`, background: 'var(--color-ink)' }} /></span>
                <span className="tabular-nums" style={marked?.much ? ORANGE : undefined}>{part(r.quoted, r.words)}</span>
              </span>
              <span className="block mt-1 text-muted">{tr`${many(r.quoted)} de ${many(r.words)} palavras, ${times(r.passages, tr`trecho`, tr`trechos`)}${r.blocks > 0 && `, ${times(r.blocks, tr`bloco`, tr`blocos`)}`}`}</span>
              {marked?.much && <span className="block" style={ORANGE}>{tr`passa de ${data.much}%`}</span>}
            </button>
          ) : <span className="text-muted">{tr`nenhuma, em ${many(r.words)} palavras`}</span>}
        </td>
        <td className="p-1.5 align-top">
          {marked?.runs.length ? <button className="text-left hover:underline" style={ORANGE} {...pick('a')}>{inARow(marked).map((t, i) => <span key={i} className="block">{t}</span>)}</button>
            : rows ? <button className="text-left hover:text-accent" {...pick('a')}>{times(rows, tr`sequência`, tr`sequências`)}</button> : <span className="text-muted">–</span>}
        </td>
      </>
    );
  };

  return (
    <>
      <div className="flex items-start gap-3 px-1.5 mb-2">
        <div className="text-xs text-muted flex-1">
          <p>{tr`Em laranja, a seção com mais de ${data.much}% das palavras em citação direta e a que cita o mesmo autor ${data.row} vezes seguidas ou mais, sem outra citação no meio. Com menos de ${data.lean} citações, só os números, sem porcentagem de fontes.`}</p>
          <p className="mt-1">{tr`O ano é o da edição citada: um clássico de 1963 lido em uma edição de 1987 conta em 1987.`}</p>
        </div>
        {!chapter && parted.length > 0 && <button className="btn whitespace-nowrap" onClick={() => open(every ? [] : parted.map((c) => c.key))}>{every ? tr`Fechar as seções` : tr`Abrir as seções`}</button>}
        <ExportCsv name={tr`equilibrio-dos-capitulos`} part={!!chapter} rows={sheet} />
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="text-muted text-left align-bottom">
            <tr>
              <th className="p-1.5 font-normal">{tr`Capítulo`}</th><th className="p-1.5 font-normal">{PARTS.f}</th>
              <th className="p-1.5 font-normal">{PARTS.d}{decades.length > 0 && <span className="flex gap-0.5 mt-1 text-[10px] tabular-nums" aria-hidden>{older && <span className="w-[26px] text-center">{tr`antes`}</span>}{decades.map((d) => <span key={d} className="w-[26px] text-center">{d}</span>)}</span>}</th>
              <th className="p-1.5 font-normal">{PARTS.q}</th><th className="p-1.5 font-normal">{PARTS.a}</th>
            </tr>
          </thead>
          {chapters.map((c) => {
            const parts = c.sections.length > 1;
            const shown = parts && (!!chapter || opened.includes(c.key));
            return (
              <tbody key={c.key}>
                <tr className="border-t border-line font-medium">
                  <td className="p-1.5 align-top min-w-40">
                    {parts && !chapter ? <button className="text-left hover:text-accent flex gap-1" aria-expanded={shown} onClick={() => open(shown ? opened.filter((k) => k !== c.key) : [...opened, c.key])}><span className="fold-arrow self-start" style={shown ? { transform: 'rotate(90deg)' } : undefined} aria-hidden>▸</span><span>{cut(c.name, 90)}</span></button>
                      : <span className={chapter ? undefined : 'block pl-5'}>{cut(c.name, 90)}</span>}
                    {!parts && marksOf(c) > 0 && <span className={`block ${chapter ? '' : 'pl-5'}`}><MakeGoal of={c.name} start={goalOf(c, c.sections[0], data)} /></span>}
                    {parts && marksOf(c) > 0 && <span className={`block font-normal text-muted ${chapter ? '' : 'pl-5'}`}>{times(marksOf(c), tr`seção em laranja`, tr`seções em laranja`)}</span>}
                  </td>
                  {cells(c, -1)}
                </tr>
                {shown && c.sections.map((s, i) => <tr key={i} className="border-t border-line"><td className="p-1.5 pl-7 align-top"><span className="flex items-start gap-2"><span className="flex-1">{cut(sectionName(c, s), 90)}</span>{(s.much || s.runs.length > 0) && <MakeGoal of={sectionName(c, s)} start={goalOf(c, s, data)} />}</span></td>{cells(c, i)}</tr>)}
              </tbody>
            );
          })}
        </table>
      </div>
    </>
  );
}

// --------------------------------------------------------------------------- what was chosen

const reader = (p: BalancePlace) => (p.work_id && p.page_num ? href('leitor', p.work_id, { p: p.page_num }) : undefined);

/** What one number is made of, to be checked. */
export function BalanceOf({ what, id, data, rests }: { what: Part; id: string; data: Measures; rests: Support }) {
  const { choose } = useMap();
  const at = Number(id.slice(0, id.indexOf('|')));
  const c = data.chapters.find((x) => x.key === id.slice(id.indexOf('|') + 1));
  const r: BalanceRow | undefined = at < 0 ? c : c?.sections[at];
  if (!c || !r) return <AboutBalance data={data} />; // the chapter was saved in Word with other sections
  const sections = at < 0 ? c.sections : [c.sections[at]];
  const of = new Map(rests.works.map((w) => [w.key, w]));
  const work = (key: string, says: string | number) => {
    const w: SupportWork | undefined = of.get(key);
    return w && <li key={key} className="border-t border-line"><button className="row flex w-full gap-3 text-left py-1.5 px-1 rounded-none" onClick={() => choose(`o\n${key}`)}><span className="flex-1">{w.place !== 'source' && w.author && <span className="text-muted">{surname(w.author.split(';')[0])}, </span>}{cut(w.title || w.author, 100)}</span><span className="tabular-nums">{says}</span></button></li>;
  };
  const group = (title: string, items: ReturnType<typeof work>[], key = title) => items.length > 0 && <section key={key}><h3 className="font-semibold mt-4 mb-1 text-xs">{title}</h3><ul className="text-xs">{items}</ul></section>;
  return (
    <>
      <CloseButton className="float-right ml-2" onClick={() => choose(null)} />
      <h2 className="title">{PARTS[what]}</h2>
      <p className="text-muted text-xs mt-1">{at < 0 || c.sections.length === 1 ? c.name : `${cut(c.name, 60)} · ${sectionName(c, c.sections[at])}`}</p>
      {what === 'f' && [true, false].map((source) => group(source ? tr`Fontes: ${times(r.sources)}` : tr`Obras: ${times(worksOf(r))}`, r.cited.filter((w) => w.source === source).map((w) => work(w.key, w.citations))))}
      {what === 'd' && (
        <>
          <p className="text-xs text-muted mt-2">{tr`Cada obra conta uma vez, pelo ano da edição citada. Se o capítulo cita duas edições, vale a mais citada. As fontes ficam de fora.`}</p>
          {r.decades.map((d) => group(tr`${d.decade} a ${d.decade + 9}: ${times(d.works.length, tr`obra`, tr`obras`)}`, d.works.map((w) => work(w.key, w.year))))}
          {group(tr`Sem ano, fora da mediana`, r.undated.map((key) => work(key, '–')))}
        </>
      )}
      {what === 'q' && <><p className="text-xs text-muted mt-1">{tr`${many(r.quoted)} de ${many(r.words)} palavras`}</p><ByChapter places={sections.flatMap((s) => s.quotes)} chapters={[]} to={reader} note={(q) => ` (${times(q.words, tr`palavra`, tr`palavras`)}${q.is_block ? tr`, em bloco` : ''})`} /></>}
      {what === 'a' && sections.flatMap((s) => s.runs.map((run, i) => <section key={`${s.name}${i}`}><h3 className="font-semibold mt-4 mb-1">{tr`${run.author}: ${times(run.places.length)} em seguida`}</h3><ByChapter places={run.places} chapters={[]} to={reader} /></section>))}
    </>
  );
}

export function AboutBalance({ data }: { data: Measures }) {
  return (
    <>
      <h2 className="title mb-2">{tr`O equilíbrio de cada capítulo`}</h2>
      <p className="text-xs text-muted">{tr`Clique em um número para conferir do que ele é feito: as obras, os trechos entre aspas ou as citações seguidas.`}</p>
      <p className="text-xs text-muted mt-2"><strong>{PARTS.f}</strong> {tr`Conta citações, e não obras. São fontes os arquivos, os jornais e os documentos oficiais. De um apud, conta a obra que você leu.`}</p>
      <p className="text-xs text-muted mt-2"><strong>{PARTS.d}</strong> {tr`Cada obra conta uma vez, na década da edição citada. Metade delas é de antes da mediana e metade, de depois. Uma bibliografia antiga não é um defeito: quem julga é você.`}</p>
      <p className="text-xs text-muted mt-2"><strong>{PARTS.q}</strong> {tr`São as palavras entre aspas, em trechos de ${data.short} ou mais, e as dos blocos recuados, a partir de ${data.short_block}. O total é o das palavras do texto, sem títulos. As notas ficam de fora dos dois lados.`}</p>
      <p className="text-xs text-muted mt-2"><strong>{PARTS.a}</strong> {tr`As citações vão na ordem da leitura, e as de uma nota entram onde o texto a chama. Uma fonte ou outro autor no meio interrompe a sequência, e cada seção começa de novo.`}</p>
    </>
  );
}
