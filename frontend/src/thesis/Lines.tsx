import { FormEvent, ReactNode, useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { SaveSvg } from '../components/SaveAs';
import { Row } from '../csv';
import { CloseButton, IconButton } from '../icons';
import { tr } from '../lang';
import { cut, ExportCsv, times, useEscape, useMap, WithPanel } from '../maps/shared';
import { Dissertation, LineKind, LineMark, LinePassage, LinePassages, LineRole, LineSaid, ThroughLine } from '../types';
import { Dialog, Empty, ErrorNote, fileName, Loading, saveSvg, useAction, useData } from '../ui';
import { Before, HOW, Notice, Paragraphs, Tied } from './Anchor';
import { OfDissertation } from './Folder';
import { MakeGoal } from './Goals';
import { LineArcs, lineKey, markKey, ROLES, Sign, sums } from './LineArcs';

// The ideas that go through the dissertation, and where each is planted, developed, resumed and closed. What is loose, and what the AI may do: services/through_lines.py.

const TITLE = tr`Fios condutores`;
const KINDS: Record<LineKind, string> = { term: tr`Termo`, place: tr`Lugar`, person: tr`Pessoa`, code: tr`Código`, hypothesis: tr`Hipótese` };
const MEANS: Record<LineRole, string> = {
  planted: tr`A ideia aparece e fica prometida ao leitor.`, developed: tr`O texto a desenvolve, com argumento ou fonte.`, resumed: tr`O texto volta a ela, mais adiante.`, closed: tr`O texto a conclui ou responde.`,
};
const ROLE_KEYS = Object.keys(ROLES) as LineRole[];
type Changed = (all: ThroughLine[]) => void;
const placeSaid = (p: Tied) => ({ chapter: p.chapter, at: p.at, text: p.excerpt });
const whereOf = (chapter: string, section: string) => [chapter, section !== chapter && section].filter(Boolean).join(' › ');
/** What the user has to look at, when the text changed. */
const moved = (m: LineMark) => m.place.how === 'like' || m.place.how === 'lost';

export const ThroughLines = () => <OfDissertation always>{(d) => <Screen d={d} />}</OfDissertation>;

function Screen({ d }: { d: Dissertation }) {
  const { params, chosen, change, choose } = useMap();
  // It is another `d` each time the user comes back from Word, and then each place is looked for again.
  const { data, error, set } = useData(api.throughLines, [d]);
  const [making, setMaking] = useState(false);
  const svg = useRef<SVGSVGElement>(null);
  useEscape(() => chosen && choose(null));
  if (!data) return <Loading error={error} />;

  const only = data.find((l) => String(l.id) === params.get('fio'));
  const shown = only ? [only] : data;
  const mark = data.flatMap((l) => l.marks).find((m) => markKey(m) === chosen);
  const line = data.find((l) => lineKey(l) === chosen || (mark && l.marks.includes(mark)));
  const wrong = shown.flatMap((l) => l.marks.filter(moved));
  const file = only ? tr`fio-${only.name}` : tr`fios-condutores`;
  const sheet = (): Row[] => [
    [tr`Fio`, tr`Papel`, tr`Capítulo`, tr`Seção`, tr`Começo do trecho`, tr`O trecho`, tr`Nota`, tr`Quem marcou`, tr`Justificativa da IA`, tr`Ponta solta`],
    ...shown.flatMap((l): Row[] => (l.marks.length ? l.marks.map((m) => [l.name, ROLES[m.role], m.chapter_name, m.place.section, m.place.excerpt, HOW[m.place.how], m.note, whoMarked(m), m.ai_reason, l.loose?.marks.includes(m.id) ? tr`sim` : '']) : [[l.name]])),
  ];
  const made = (all: ThroughLine[]) => { set(all); change({ s: lineKey(all[all.length - 1]), fio: null }); };

  return (
    <>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <button className="btn btn-primary" onClick={() => setMaking(true)}>{tr`Novo fio`}</button>
        {data.length > 1 && (
          <select className="input max-w-md" aria-label={tr`Fios que aparecem`} value={only?.id ?? ''} onChange={(e) => change({ fio: e.target.value || null, s: e.target.value ? `f${e.target.value}` : null })}>
            <option value="">{tr`Todos os fios`}</option>
            {data.map((l) => <option key={l.id} value={l.id}>{cut(l.name, 70)}</option>)}
          </select>
        )}
        {data.length > 0 && <span className="ml-auto flex gap-2"><SaveSvg save={() => saveSvg(svg.current!, fileName(file))} /><ExportCsv name={fileName(file)} part={!!only} rows={sheet} /></span>}
      </div>
      {!data.length ? <Empty title={tr`Nenhum fio ainda`}>{tr`Um fio condutor é uma ideia que atravessa a dissertação: um termo, uma pessoa ou uma hipótese, por exemplo. Crie um e marque onde o texto o planta, desenvolve, retoma e fecha.`}</Empty> : (
        <WithPanel panel={mark && line ? <OneMark key={mark.id} mark={mark} line={line} d={d} onChange={set} /> : line ? <OneLine key={line.id} line={line} d={d} only={only === line} onChange={set} /> : <About lines={shown} />}>
          <div className="min-w-0">
            {wrong.length > 0 && (
              <p role="status" className="card px-4 py-2.5 mb-3 text-xs flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="flex-1 min-w-60">{wrong.length === 1 ? tr`1 trecho mudou no Word. Confira o lugar dele.` : tr`${wrong.length} trechos mudaram no Word. Confira o lugar de cada um.`}</span>
                <button className="btn" onClick={() => choose(markKey(wrong[(wrong.findIndex((m) => markKey(m) === chosen) + 1) % wrong.length]))}>{wrong.some((m) => markKey(m) === chosen) && wrong.length > 1 ? tr`Ver o seguinte` : tr`Ver`}</button>
              </p>
            )}
            <div className="card overflow-hidden min-w-0"><LineArcs svg={svg} lines={shown} chapters={d.chapters} alone={!!only} /></div>
            <LooseEnds lines={shown} />
          </div>
        </WithPanel>
      )}
      {making && <LineDialog onSaved={made} onClose={() => setMaking(false)} />}
    </>
  );
}

const whoMarked = (m: LineMark) => (m.source === 'user' ? tr`você` : m.reviewed ? tr`a IA, e você conferiu` : tr`a IA, por conferir`);

/** What nothing takes up. A list, as the drawing says where each is but not what it says. */
function LooseEnds({ lines }: { lines: ThroughLine[] }) {
  const { choose } = useMap();
  const loose = lines.filter((l) => l.loose);
  const marked = lines.some((l) => l.marks.some((m) => m.reviewed));
  return (
    <section className="card p-4 mt-4" aria-label={tr`Pontas soltas`}>
      <h2 className="title">{tr`Pontas soltas`}</h2>
      <p className="text-xs text-muted mt-1">{loose.length ? tr`O texto planta ou desenvolve, e nenhum capítulo seguinte retoma nem fecha.` : marked ? tr`Nenhuma: tudo o que você marcou como plantado ou desenvolvido é retomado ou fechado depois.` : tr`Aparecem aqui os trechos plantados ou desenvolvidos que nada retoma nem fecha. Só contam os que você marcou ou confirmou.`}</p>
      {loose.map((l) => (
        <div key={l.id} className="mt-3">
          {lines.length > 1 && <h3 className="font-semibold">{l.name}</h3>}
          {l.loose!.missing && <p className="text-xs text-warn mt-1">{tr`Há neste fio um trecho que retoma ou fecha e que não encontrei no texto. Diga onde ele está, e o aviso pode sumir.`}</p>}
          {l.loose!.suggested && <p className="text-xs text-warn mt-1">{tr`Uma sugestão da IA retomaria ou fecharia este fio. Ela só conta depois que você confirmar.`}</p>}
          <ul>
            {l.marks.filter((m) => l.loose!.marks.includes(m.id)).map((m) => (
              <li key={m.id} className="border-t border-line flex items-center gap-2">
                <MarkRow mark={m} onClick={() => choose(markKey(m))} />
                <MakeGoal of={tr`${cut(l.name, 60)}: ponta solta`} start={goalOf(l, m)} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

const goalOf = (l: ThroughLine, m: LineMark) => ({ title: tr`Retomar ou fechar “${cut(l.name, 120)}”`, note: tr`${ROLES[m.role]} neste trecho, e nenhum capítulo seguinte retoma nem fecha.`, chapter: m.chapter, text: m.place.excerpt, section: m.place.section });

const MarkRow = ({ mark: m, onClick }: { mark: LineMark; onClick: () => void }) => (
  <button className="row flex flex-1 min-w-0 items-start gap-2 text-left py-1.5 px-1 rounded-none text-xs" onClick={onClick}>
    <Sign role={m.role} suggested={!m.reviewed} />
    <span className="flex-1 min-w-0"><strong className="font-medium">{ROLES[m.role]}</strong> · <span className="text-muted">{whereOf(m.chapter_name, m.place.section)}</span>{!m.reviewed && <span className="text-accent"> · {tr`sugestão da IA`}</span>}{moved(m) && <span className="text-warn"> · {HOW[m.place.how]}</span>}<span className="block break-words">{cut(m.place.excerpt, 130)}</span></span>
  </button>
);

/** The four roles, for one click. */
function Roles({ value, busy, label, onPick }: { value?: LineRole; busy: boolean; label: string; onPick: (r: LineRole) => void }) {
  return (
    <div className="flex flex-wrap gap-1.5" role="group" aria-label={label}>
      {ROLE_KEYS.map((r) => <button key={r} className="btn flex items-center gap-1 text-xs px-1.5" disabled={busy} aria-pressed={value && value === r} title={MEANS[r]} onClick={() => onPick(r)}><Sign role={r} />{ROLES[r]}</button>)}
    </div>
  );
}

// --------------------------------------------------------------------------- the panel

function About({ lines }: { lines: ThroughLine[] }) {
  const { choose } = useMap();
  return (
    <>
      <h2 className="title mb-2">{tr`Como ler os fios`}</h2>
      <p className="text-xs text-muted">{tr`Cada coluna é um capítulo, na ordem da leitura, e cada trecho está na altura do capítulo em que aparece. Os arcos ligam um trecho ao seguinte do mesmo fio.`}</p>
      <ul className="text-xs mt-3 space-y-1.5">
        {ROLE_KEYS.map((r) => <li key={r} className="flex gap-2"><Sign role={r} /><span><strong className="font-medium">{ROLES[r]}.</strong> <span className="text-muted">{MEANS[r]}</span></span></li>)}
        <li className="flex gap-2"><Sign role="developed" suggested /><span className="text-muted">{tr`Tracejado e vazio: a IA sugeriu, e você ainda não conferiu.`}</span></li>
      </ul>
      <p className="text-xs text-muted mt-3">{tr`“?” é um trecho que foi reescrito, e “!”, um que não encontrei mais. Nenhum some: confira o lugar ou escolha outro.`}</p>
      <p className="text-xs text-muted mt-2">{tr`É ponta solta o que foi plantado ou desenvolvido e que nenhum capítulo seguinte retoma nem fecha. Fechar mais adiante no mesmo capítulo também conta.`}</p>
      <h2 className="title mt-5 mb-1">{tr`Fios`}</h2>
      {lines.map((l) => <button key={l.id} className="row block w-full text-left py-1.5 px-1 border-t border-line rounded-none" onClick={() => choose(lineKey(l))}>{l.name}<span className="block text-xs text-muted">{sums(l)}</span></button>)}
    </>
  );
}

function OneLine({ line: l, d, only, onChange }: { line: ThroughLine; d: Dissertation; only: boolean; onChange: Changed }) {
  const { change, choose } = useMap();
  const [open, setOpen] = useState<'' | 'edit' | 'suggest'>('');
  const [picking, setPicking] = useState(false);
  const [picked, setPicked] = useState<Tied | null>(null);
  const passages = useData(() => api.linePassages(l.id), [l, d]);
  const { busy, error, run } = useAction();
  const put = (place: Tied, role: LineRole) => run(async () => { onChange(await api.markLine(l.id, { role, place: placeSaid(place) })); setPicked(null); });
  const waiting = l.marks.filter((m) => !m.reviewed).length;
  return (
    <>
      <CloseButton className="float-right ml-2" onClick={() => choose(null)} />
      <h2 className="title break-words">{l.name}</h2>
      {l.anchor && <p className="text-xs text-muted mt-1">{KINDS[l.anchor.kind]}: {l.anchor.name}{l.anchor.gone && <span className="text-warn"> {tr`(não existe mais)`}</span>}</p>}
      {l.note && <p className="mt-2 whitespace-pre-wrap break-words">{l.note}</p>}
      <div className="flex flex-wrap items-center gap-2 mt-3">
        <button className="btn" onClick={() => change({ fio: only ? null : l.id })}>{only ? tr`Ver todos os fios` : tr`Ver só este fio`}</button>
        <button className="btn" onClick={() => setOpen('suggest')}>{tr`Sugerir papéis com IA…`}</button>
        <span className="ml-auto flex gap-2">
          <IconButton picture="pencil" name={tr`Editar o fio`} onClick={() => setOpen('edit')} />
          <IconButton picture="trash" name={tr`Apagar o fio`} disabled={busy} onClick={() => confirm(tr`Apagar o fio “${l.name}” e os ${l.marks.length} trechos marcados nele? O texto da dissertação não muda.`) && run(async () => { const all = await api.deleteLine(l.id); change({ s: null, fio: null }); onChange(all); })} />
        </span>
      </div>
      <ErrorNote>{error}</ErrorNote>
      {waiting > 0 && <p role="status" className="text-xs mt-3 flex items-center gap-2"><span className="flex-1">{waiting === 1 ? tr`1 sugestão da IA por conferir.` : tr`${waiting} sugestões da IA por conferir.`}</span><button className="btn" disabled={busy} onClick={() => run(async () => onChange(await api.discardSuggestions(l.id)))}>{tr`Descartar todas##sugestões`}</button></p>}

      <h3 className="font-semibold mt-5 mb-1">{tr`Trechos do fio (${l.marks.length})`}</h3>
      {!l.marks.length && <p className="text-xs text-muted">{l.anchor ? tr`Nenhum ainda. Dê um papel aos trechos abaixo.` : tr`Nenhum ainda. Escolha um trecho dos capítulos.`}</p>}
      <ul>
        {l.marks.map((m) => (
          <li key={m.id} className="border-t border-line flex items-start gap-1">
            <MarkRow mark={m} onClick={() => choose(markKey(m))} />
            {!m.reviewed && <span className="flex gap-1 py-1.5"><IconButton picture="done" name={tr`Confirmar`} hint={ROLES[m.role]} disabled={busy} onClick={() => run(async () => onChange(await api.changeLineMark(m.id, { role: m.role })))} /><IconButton picture="close" name={tr`Descartar`} disabled={busy} onClick={() => run(async () => onChange(await api.deleteLineMark(m.id)))} /></span>}
          </li>
        ))}
      </ul>

      <button className="btn mt-3" aria-expanded={picking} disabled={!d.chapters.length} onClick={() => { setPicking(!picking); setPicked(null); }}>{picking ? tr`Fechar a lista` : tr`Marcar outro trecho`}</button>
      {picked ? (
        <div className="mt-2 border-l-2 border-line pl-3">
          <p className={picked.heading ? 'font-semibold' : 'quote'}>{cut(picked.excerpt, 260)}</p>
          <p className="text-xs text-muted my-1">{whereOf(d.chapters.find((c) => c.key === picked.chapter)?.name ?? '', picked.section)}</p>
          <Roles busy={busy} label={tr`Papel do trecho`} onPick={(r) => put(picked, r)} />
          <button className="btn mt-2" onClick={() => setPicked(null)}>{tr`Escolher outro trecho`}</button>
        </div>
      ) : picking && <Paragraphs d={d} chapter="" onPick={setPicked} />}

      {l.anchor && !l.anchor.gone && <Where line={l} d={d} found={passages.data} error={passages.error} busy={busy} onPick={put} />}
      {open === 'edit' && <LineDialog line={l} onSaved={onChange} onClose={() => setOpen('')} />}
      {open === 'suggest' && <SuggestDialog line={l} d={d} onChange={onChange} onClose={() => setOpen('')} />}
    </>
  );
}

/** Where what the line is about is in the chapters, to be marked with a click. */
function Where({ line: l, d, found, error, busy, onPick }: { line: ThroughLine; d: Dissertation; found: LinePassages | null | undefined; error?: string; busy: boolean; onPick: (p: LinePassage, r: LineRole) => void }) {
  const [shown, setShown] = useState(20);
  const names = new Map(d.chapters.map((c) => [c.key, c.name]));
  if (!found) return <Loading error={error} />;
  const free = found.items.filter((p) => p.mark == null);
  let last = '';
  return (
    <section className="mt-5">
      <h3 className="font-semibold mb-1">{tr`Onde “${cut(l.anchor!.name, 60)}” aparece`}</h3>
      <p className="text-xs text-muted">{!found.items.length ? tr`Em nenhum trecho dos capítulos.` : !free.length ? tr`Todos os ${found.items.length} trechos já estão no fio.` : tr`${times(free.length, tr`trecho`, tr`trechos`)} fora do fio. Um clique dá o papel.`}</p>
      {free.slice(0, shown).map((p) => {
        const head = p.chapter !== last && names.get(p.chapter);
        last = p.chapter;
        return (
          <div key={`${p.chapter}\n${p.at}`}>
            {head && <h4 className="font-semibold text-xs mt-3 mb-1">{head}</h4>}
            <article className="border-t border-line py-2">
              <p className="quote">{p.before}<mark className="bg-[#ffd400] text-black rounded-sm">{p.hit}</mark>{p.after}</p>
              <p className="text-xs text-muted my-1">{[p.section !== names.get(p.chapter) && p.section, p.note > 0 && tr`Nota ${p.note}`, p.by === 'used' && (l.anchor!.kind === 'code' ? tr`cita um destaque com o código` : tr`cita um trecho da hipótese`), p.count > 1 && tr`${p.count} vezes no parágrafo`].filter(Boolean).join(' · ')}</p>
              <Roles busy={busy} label={tr`Papel do trecho`} onPick={(r) => onPick(p, r)} />
            </article>
          </div>
        );
      })}
      {free.length > shown && <button className="btn w-full" onClick={() => setShown(shown + 40)}>{tr`Mostrar mais (${free.length - shown})`}</button>}
    </section>
  );
}

const SAYS = {
  unread: tr`Não consegui ler todos os capítulos agora. O trecho pode estar no que falta, e o fio espera por ele.`,
  lost: tr`Não encontrei no texto nenhum que comece assim, nem um parecido. Ele continua no fio.`,
};

function OneMark({ mark: m, line: l, d, onChange }: { mark: LineMark; line: ThroughLine; d: Dissertation; onChange: Changed }) {
  const { choose } = useMap();
  const [picking, setPicking] = useState(false);
  const { busy, error, run } = useAction();
  const put = (said: Parameters<typeof api.changeLineMark>[1]) => run(async () => { onChange(await api.changeLineMark(m.id, said)); setPicking(false); });
  const drop = () => run(async () => { const all = await api.deleteLineMark(m.id); choose(lineKey(l)); onChange(all); });
  const at = l.marks.indexOf(m);
  const step = (by: number, name: string, sign: string) => <button className="btn px-2" aria-label={name} title={name} disabled={!l.marks[at + by]} onClick={() => choose(markKey(l.marks[at + by]))}>{sign}</button>;
  const p = m.place;
  return (
    <>
      <CloseButton className="float-right ml-2" onClick={() => choose(null)} />
      <button className="link text-left" onClick={() => choose(lineKey(l))}>{l.name}</button>
      <h2 className="title flex items-center gap-2 mt-1"><Sign role={m.role} suggested={!m.reviewed} />{ROLES[m.role]}</h2>
      <p className="text-xs text-muted mt-1">{whereOf(m.chapter_name, p.section)}</p>
      <div className="flex items-center gap-2 mt-2 text-xs">{step(-1, tr`Trecho anterior do fio`, '←')}<span className="text-muted">{tr`${at + 1} de ${l.marks.length}`}</span>{step(1, tr`Trecho seguinte do fio`, '→')}</div>

      <div className="mt-3 border-l-2 border-line pl-3">
        {p.how === 'like' && <Before text={p.before} label={tr`Quando o trecho foi marcado`} />}
        <p className={p.heading ? 'font-semibold' : 'quote'}>{p.excerpt}</p>
        {p.how !== 'here' && <Notice place={p} says={SAYS} busy={busy} onTie={(t) => put({ place: placeSaid(t) })} onChoose={() => setPicking(true)} />}
      </div>

      {m.source === 'ai' && (!m.reviewed || m.ai_reason) && (
        <section className={`mt-4 p-3 rounded border border-line ${m.reviewed ? '' : 'border-dashed'}`}>
          <h3 className="font-semibold text-xs">{m.reviewed ? tr`O que a IA disse` : tr`Sugestão da IA, por conferir`}</h3>
          {m.ai_reason && <p className="mt-1">{m.ai_reason}</p>}
          {!m.reviewed && <div className="flex gap-2 mt-2"><button className="btn btn-primary" disabled={busy} onClick={() => put({ role: m.role })}>{tr`Confirmar`}</button><button className="btn" disabled={busy} onClick={drop}>{tr`Descartar`}</button></div>}
        </section>
      )}
      {l.loose?.marks.includes(m.id) && <p className="mt-4 text-xs flex items-center gap-2"><span className="flex-1"><strong className="text-warn">{tr`Ponta solta.`}</strong> {tr`Nenhum capítulo seguinte retoma nem fecha.`}</span><MakeGoal of={tr`Ponta solta`} start={goalOf(l, m)} /></p>}

      <h3 className="label mt-4">{tr`Trocar papel`}</h3>
      <Roles value={m.reviewed ? m.role : undefined} busy={busy} label={tr`Trocar papel`} onPick={(r) => put({ role: r })} />
      <label className="block mt-4"><span className="label">{tr`Nota (opcional)`}</span>
        <textarea className="field" rows={3} maxLength={20000} defaultValue={m.note} onBlur={(e) => e.target.value.trim() !== m.note && put({ note: e.target.value })} /></label>
      <ErrorNote>{error}</ErrorNote>
      <div className="flex flex-wrap gap-2 mt-3">
        <button className="btn" aria-expanded={picking} disabled={!d.chapters.length} onClick={() => setPicking(!picking)}>{picking ? tr`Fechar a lista` : tr`Prender a outro trecho`}</button>
        {m.reviewed && <button className="btn" disabled={busy} onClick={() => (!m.note || confirm(tr`Tirar este trecho do fio, com a nota que você escreveu nele?`)) && drop()}>{tr`Tirar do fio`}</button>}
      </div>
      {picking && <Paragraphs d={d} chapter={m.chapter} onPick={(t) => put({ place: placeSaid(t) })} />}
    </>
  );
}

// --------------------------------------------------------------------------- making a line

function LineDialog({ line: l, onSaved, onClose }: { line?: ThroughLine; onSaved: Changed; onClose: () => void }) {
  const [kind, setKind] = useState<LineKind | ''>(l?.anchor?.kind ?? '');
  const { busy, error, run } = useAction();
  const save = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const said: LineSaid = { name: String(f.get('name')).trim(), note: String(f.get('note')).trim() };
    const key = String(f.get('key') ?? '');
    // What it is about goes only if it is another: what was deleted is still told by its name, and must not be lost by changing the title.
    if (kind !== (l?.anchor?.kind ?? '') || key !== (l?.anchor?.key ?? '')) said.anchor = kind && key ? { kind, key } : null;
    run(async () => { onSaved(await (l ? api.changeLine(l.id, said) : api.createLine({ ...said, name: said.name! }))); onClose(); });
  };
  return (
    <Dialog title={l ? tr`Editar o fio` : tr`Novo fio`} onClose={onClose} firm>
      <form onSubmit={save} className="space-y-3 text-sm text-ink text-left">
        <label className="block"><span className="label">{tr`Nome do fio`}</span><input className="field" name="name" required maxLength={500} data-first defaultValue={l?.name} placeholder={tr`O contrato do ponto`} /></label>
        <label className="block"><span className="label">{tr`Nota (opcional)`}</span><textarea className="field" name="note" rows={3} maxLength={20000} defaultValue={l?.note} placeholder={tr`O que este fio deve mostrar ao leitor`} /></label>
        <label className="block"><span className="label">{tr`Procurar os trechos por (opcional)`}</span>
          <select className="field" value={kind} onChange={(e) => setKind(e.target.value as LineKind | '')}>
            <option value="">{tr`Nada: eu escolho cada trecho`}</option>
            {Object.entries(KINDS).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
          </select></label>
        {kind && <Subject key={kind} kind={kind} had={l?.anchor?.kind === kind ? l.anchor : null} />}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex gap-2"><button className="btn btn-primary" disabled={busy}>{l ? tr`Guardar` : tr`Criar fio`}</button><button type="button" className="btn" onClick={onClose}>{tr`Cancelar`}</button></div>
      </form>
    </Dialog>
  );
}

/** What there is of a kind, to choose one. */
function Subject({ kind, had }: { kind: LineKind; had: ThroughLine['anchor'] }) {
  const { codes } = useShared();
  const { data, error } = useData(async (): Promise<{ key: string; name: string }[]> => {
    if (kind === 'hypothesis') return (await api.hypotheses()).map((h) => ({ key: String(h.id), name: h.title }));
    if (kind === 'code') return (codes?.codes ?? []).map((c) => ({ key: c.key, name: c.path }));
    return (await api.dissertationScore(kind, true)).rows.map((r) => ({ key: r.key, name: `${r.name} (${r.total})` }));
  }, [codes]);
  if (!data) return <Loading error={error} />;
  const all = had && !data.some((x) => x.key === had.key) ? [{ key: had.key, name: had.gone ? tr`${had.name} (não existe mais)` : had.name }, ...data] : data;
  return (
    <>
      <label className="block"><span className="label">{KINDS[kind]}</span>
        <select className="field" name="key" required defaultValue={had?.key ?? ''}>
          <option value="" disabled>{all.length ? tr`Escolha…` : tr`Não há nenhum`}</option>
          {all.map((x) => <option key={x.key} value={x.key}>{cut(x.name, 110)}</option>)}
        </select></label>
      {(kind === 'term' || kind === 'place') && <p className="text-xs text-muted">{tr`São os de Vocabulário e lugares, em Mapas, com quantas vezes aparecem nos capítulos e nas notas.`}</p>}
    </>
  );
}

// --------------------------------------------------------------------------- what the AI suggests

/** What may go to the model: where the line is found, and what is already in it. The role that the user gave goes too, for the model to follow the line, and is not changed. */
interface Sendable { place: Tied; known?: LineMark }

/** Nothing goes before the user sees which passages, how many and to whom, and clicks. */
function SuggestDialog({ line: l, d, onChange, onClose }: { line: ThroughLine; d: Dissertation; onChange: Changed; onClose: () => void }) {
  const { openSettings } = useShared();
  const { data, error } = useData(() => api.linePassages(l.id), []);
  const [off, setOff] = useState<Set<string> | null>(null);
  const [done, setDone] = useState<{ suggested: number; left_out: number } | null>(null);
  const { busy, error: failed, run } = useAction();
  const open = useRef(true);
  useEffect(() => { open.current = true; return () => { open.current = false; }; }, []);
  const names = new Map(d.chapters.map((c, i) => [c.key, { name: c.name, i }]));
  const keyOf = (p: Tied) => `${p.chapter}\n${p.at}`;
  const marks = new Map(l.marks.filter((m) => m.share != null).map((m) => [keyOf(m.place), m]));
  const all = [...new Map<string, Sendable>([...(data?.items ?? []).map((p): [string, Sendable] => [keyOf(p), { place: p }]), ...[...marks].map(([k, m]): [string, Sendable] => [k, { place: m.place }])]).entries()]
    .map(([key, s]) => ({ key, ...s, known: marks.get(key)?.reviewed ? marks.get(key) : undefined }))
    .sort((a, b) => names.get(a.place.chapter)!.i - names.get(b.place.chapter)!.i || a.place.at - b.place.at);
  const most = data?.most ?? 0;
  const free = all.filter((x) => !x.known);
  // At first, all those that fit, and before the others the ones that have no role.
  const first = new Set([...free, ...all.filter((x) => x.known)].slice(0, most).map((x) => x.key));
  const on = (key: string) => (off ? !off.has(key) : first.has(key));
  const going = all.filter((x) => on(x.key));
  const asks = going.filter((x) => !x.known).length;
  const turn = (keys: string[], to: boolean) => setOff(new Set(all.map((x) => x.key).filter((k) => (keys.includes(k) ? !to : !on(k)))));
  const ai = data?.ai;
  const count = times(going.length, tr`trecho`, tr`trechos`);
  const send = () => run(async () => {
    const r = await api.suggestRoles(l.id, ai!.model, going.map((x) => placeSaid(x.place)));
    onChange(r.lines);
    if (open.current) setDone(r);
  });

  let body: ReactNode;
  if (!data) body = <Loading error={error} />;
  else if (!ai) body = (
    <>
      <p>{tr`A IA está desligada. Para pedir sugestões, escolha nas configurações um modelo para os textos: um do seu computador, pelo Ollama, ou um do Claude, do Gemini ou do ChatGPT.`}</p>
      <p className="text-muted mt-2">{tr`Os fios funcionam sem ela: você dá o papel de cada trecho com um clique.`}</p>
      <div className="flex gap-2 mt-4"><button className="btn btn-primary" onClick={() => { onClose(); openSettings(); }}>{tr`Abrir as configurações`}</button><button className="btn" onClick={onClose}>{tr`Fechar`}</button></div>
    </>
  );
  else if (done) body = (
    <>
      <p role="status">{done.suggested === 1 ? tr`1 sugestão entrou no fio, tracejada, para você conferir.` : done.suggested ? tr`${done.suggested} sugestões entraram no fio, tracejadas, para você conferir.` : tr`O modelo não deu papel a nenhum destes trechos.`}{done.suggested > 0 && done.left_out > 0 && ` ${done.left_out === 1 ? tr`1 trecho ficou sem papel.` : tr`${done.left_out} trechos ficaram sem papel.`}`}</p>
      <button className="btn btn-primary mt-4" onClick={onClose}>{tr`Conferir`}</button>
    </>
  );
  else if (!free.length) body = <p>{all.length ? tr`Você já deu um papel a todos os trechos deste fio. A IA não muda o que você marcou.` : l.anchor ? tr`Não há trechos para sugerir: “${l.anchor.name}” não aparece nos capítulos.` : tr`Este fio não diz o que procurar. Em Editar o fio, escolha um termo, uma pessoa, um código ou uma hipótese, e a IA poderá sugerir o papel dos trechos em que aparece.`}</p>;
  else body = (
    <>
      <div className="flex flex-wrap items-center gap-2 text-xs mb-1">
        <span className="flex-1">{tr`Trechos escolhidos: ${going.length} de ${all.length}.`}{all.length > most && ` ${tr`Cabem ${most} em cada pedido.`}`}</span>
        <button className="btn" disabled={busy} onClick={() => setOff(null)}>{tr`Escolher os primeiros`}</button><button className="btn" disabled={busy} onClick={() => turn(all.map((x) => x.key), false)}>{tr`Nenhum`}</button>
      </div>
      <ul className="max-h-64 overflow-y-auto border border-line rounded px-2 text-xs">
        {all.map((x, i) => (
          <li key={x.key} className={i ? 'border-t border-line' : ''}>
            <label className="flex items-start gap-2 py-1.5">
              <input type="checkbox" className="mt-0.5" checked={on(x.key)} disabled={busy || (!on(x.key) && going.length >= most)} onChange={(e) => turn([x.key], e.target.checked)} />
              <span className="min-w-0"><span className="text-muted">{whereOf(names.get(x.place.chapter)!.name, x.place.section)}</span>{x.known && <span className="text-accent"> · {tr`${ROLES[x.known.role]}, por você: vai só para dar o contexto`}</span>}<span className="block break-words">{cut(x.place.excerpt, 150)}</span></span>
            </label>
          </li>
        ))}
      </ul>
      <div className="mt-4 p-3 rounded border border-line">
        {ai.service ? (
          <>
            <p><strong>{tr`Enviar ${count} deste fio para o ${ai.service} (${ai.name}), para sugerir os papéis?`}</strong></p>
            <p className="text-xs text-muted mt-1">{tr`Só estes trechos saem do computador: o parágrafo de cada um, com o nome e a nota do fio e os títulos do capítulo e da seção. O serviço cobra pelo pedido.`}</p>
          </>
        ) : (
          <>
            <p><strong>{tr`Pedir ao modelo ${ai.name} que sugira os papéis de ${times(asks, tr`trecho`, tr`trechos`)}?`}</strong></p>
            <p className="text-xs text-muted mt-1">{tr`Ele roda neste computador, pelo Ollama: nenhum trecho sai daqui. Pode levar alguns minutos.`}</p>
          </>
        )}
      </div>
      <p className="text-xs text-muted mt-2">{tr`O que vier entra como sugestão, para você confirmar, trocar ou descartar. O que você já marcou não muda.`}</p>
      <ErrorNote>{failed}</ErrorNote>
      <div className="flex gap-2 mt-4">
        <button className="btn btn-primary" disabled={busy || !asks || going.length > most} onClick={send}>{busy ? tr`Esperando a resposta…` : ai.service ? tr`Enviar ${count}` : tr`Pedir sugestões`}</button>
        <button className="btn" onClick={onClose}>{busy ? tr`Fechar` : tr`Cancelar`}</button>
      </div>
      {busy && <p className="text-xs text-muted mt-2">{tr`Você pode fechar esta janela: as sugestões aparecem no fio quando chegarem.`}</p>}
    </>
  );
  return <Dialog title={tr`Sugerir papéis: ${cut(l.name, 60)}`} onClose={onClose} wide still>{body}</Dialog>;
}
