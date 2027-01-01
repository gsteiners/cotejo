import { FormEvent, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { Row } from '../csv';
import { IconButton, IconLink } from '../icons';
import { tr, trn } from '../lang';
import { cut, ExportCsv, times, useMap } from '../maps/shared';
import { dayOf } from '../reader/Closing';
import { href } from '../route';
import { Dissertation, Goal, GoalPlace, GoalSaid, GoalState } from '../types';
import { Dialog, Empty, ErrorNote, fileName, Loading, saveFile, Tabs, useAction, useData, useSettled } from '../ui';
import { OfDissertation } from './Folder';

// What the user wants to do in the dissertation, and the places of the text it is tied to. How they are found again: services/goals.py.

const STATE: Record<GoalState, string> = { todo: tr`A fazer`, done: tr`Feita`, dropped: tr`Deixada de lado` };
/** The address says `feitas`; nothing is what is still to be done. */
const SHOWN: Record<string, GoalState | null> = { '': 'todo', feitas: 'done', deixadas: 'dropped', todas: null };
/** In the address, those of no chapter, and those of a chapter that is not seen any more. */
const WHOLE = '-', GONE = '?';
const placeOf = (g: Goal) => g.chapter || (g.chapter_name ? GONE : WHOLE);
/** What the user has to look at: of a goal that is closed, it does not matter that the text changed, as that may be how it was done. */
const asks = (g: Goal) => g.state === 'todo' && (g.place?.how === 'like' || g.place?.how === 'lost' || g.missing === 'lost');

export function Goals() {
  return <OfDissertation always>{(d) => <List d={d} />}</OfDissertation>;
}

function List({ d }: { d: Dissertation }) {
  const { params, change } = useMap();
  // It is another `d` each time the user comes back from Word, and then each place is looked for again.
  const { data, error, set } = useData(api.goals, [d]);
  const [making, setMaking] = useState(false);
  const word = useAction();
  if (!data) return <Loading error={error} />;

  const tab = (params.get('estado') ?? '') in SHOWN ? params.get('estado') ?? '' : '';
  const asked = params.get('cap') ?? '';
  const spots = new Set(data.map(placeOf));
  const where = asked === WHOLE || d.chapters.some((c) => c.key === asked) || (asked === GONE && spots.has(GONE)) ? asked : '';
  const only = !!params.get('conferir');
  const here = data.filter((g) => !where || placeOf(g) === where);
  const wrong = here.filter(asks);
  const shown = only ? wrong : here.filter((g) => !SHOWN[tab] || g.state === SHOWN[tab]);
  const count = (state: GoalState) => here.filter((g) => g.state === state).length;
  const tabs = { '': tr`A fazer (${count('todo')})`, feitas: tr`Feitas (${count('done')})`, deixadas: tr`Deixadas de lado (${count('dropped')})`, todas: tr`Todas (${here.length})` };
  const heads = [...new Set(shown.map((g) => `${placeOf(g)}\n${g.chapter_name}`))];
  const part = !!(where || tab !== 'todas' || only);
  const sheet = (): Row[] => [
    [tr`Meta`, tr`Situação`, tr`Nota`, tr`Capítulo`, tr`Seção`, tr`Começo do trecho`, tr`O trecho`, tr`Código`, tr`Hipótese`, tr`Criada em`, tr`Fechada em`],
    ...shown.map((g) => [g.title, STATE[g.state], g.note, g.chapter_name || tr`Dissertação inteira`, g.place?.section, g.place?.excerpt, g.place && HOW[g.place.how], g.code?.path, g.hypothesis?.title, g.created_at.slice(0, 10), g.closed_at.slice(0, 10)]),
  ];

  return (
    <>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <button className="btn btn-primary" onClick={() => setMaking(true)}>{tr`Nova meta`}</button>
        <select className="input max-w-md" aria-label={tr`Capítulo`} value={where} onChange={(e) => change({ cap: e.target.value || null, conferir: null })}>
          <option value="">{tr`Todos os capítulos`}</option>
          <option value={WHOLE}>{tr`Só as da dissertação inteira`}</option>
          {d.chapters.map((c) => <option key={c.key} value={c.key}>{cut(c.name, 70)}</option>)}
          {spots.has(GONE) && <option value={GONE}>{tr`Capítulos que não encontrei`}</option>}
        </select>
        <span className="ml-auto flex gap-2">
          <button className="btn" disabled={word.busy || !shown.length} title={tr`As metas desta lista, num documento do Word`} onClick={() => word.run(async () => saveFile(`${fileName(TITLE)}.docx`, await api.exportGoals(TITLE, shown.map((g) => g.id))))}>{word.busy ? tr`Montando…` : tr`Baixar .docx`}</button>
          <ExportCsv name={tr`metas-de-revisao`} part={part} rows={sheet} />
        </span>
      </div>
      <ErrorNote>{word.error}</ErrorNote>
      {(wrong.length > 0 || only) && (
        <p role="status" className="card px-4 py-2.5 mb-3 text-xs flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="flex-1 min-w-60">{wrong.length === 1 ? tr`1 meta a fazer está presa a um texto que mudou no Word. Confira o lugar.` : wrong.length ? tr`${wrong.length} metas a fazer estão presas a um texto que mudou no Word. Confira o lugar.` : tr`Nenhuma meta a fazer está presa a um texto que mudou.`}</span>
          <button className="btn" onClick={() => change({ conferir: only ? null : 1 })}>{only ? tr`Voltar à lista` : tr`Ver só o que mudou`}</button>
        </p>
      )}
      {!only && <Tabs value={tab} options={tabs} onChange={(v) => change({ estado: v || null })} />}
      {!data.length ? <Empty title={tr`Nenhuma meta ainda`}>{trn`Anote o que falta fazer no texto. Você também pode criar uma meta pela bandeira ${<IconSample />} que aparece ao lado do que as outras telas da Escrita apontam.`}</Empty>
        : !shown.length ? <p className="text-muted p-4">{tr`Nenhuma meta aqui.`}</p>
        : heads.map((head) => {
          const [key, name] = head.split('\n');
          return (
            <section key={head} className="mt-4">
              <h2 className="title mb-2">{name || tr`Dissertação inteira`}{key === GONE && <span className="text-xs font-normal text-warn ml-2">{tr`capítulo que não encontrei`}</span>}</h2>
              <ul className="space-y-2">{shown.filter((g) => `${placeOf(g)}\n${g.chapter_name}` === head).map((g) => <One key={g.id} goal={g} d={d} onChange={set} />)}</ul>
            </section>
          );
        })}
      {making && <GoalDialog d={d} start={{ chapter: where && where !== WHOLE && where !== GONE ? where : '' }} onSaved={set} onClose={() => setMaking(false)} />}
    </>
  );
}

const TITLE = tr`Metas de revisão`;
const IconSample = () => <svg className="inline w-3.5 h-3.5 align-text-bottom" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M5 21V4h13l-3 4.5 3 4.5H5" /></svg>;
/** What the list says of the place, and the sheet too. */
const HOW: Record<GoalPlace['how'], string> = {
  here: tr`no lugar`, like: tr`o trecho foi reescrito`, lost: tr`o trecho mudou`, unread: tr`não consegui ler os capítulos`, off: tr`o arquivo está fora dos capítulos`,
};

function One({ goal: g, d, onChange }: { goal: Goal; d: Dissertation; onChange: (all: Goal[]) => void }) {
  const [editing, setEditing] = useState<'' | 'all' | 'place'>('');
  const { busy, error, run } = useAction();
  const put = (said: GoalSaid) => run(async () => onChange(await api.changeGoal(g.id, said)));
  const tie = (p: { chapter: string; at: number; excerpt: string }) => put({ place: { chapter: p.chapter, at: p.at, text: p.excerpt } });
  const open = g.state === 'todo';
  const p = g.place;
  return (
    <li className="card p-3">
      <div className="flex items-start gap-2">
        <h3 className={`flex-1 min-w-0 font-semibold break-words ${open ? '' : 'text-muted'}`}>{g.title}{!open && <span className="text-xs font-normal"> · {STATE[g.state]} · {dayOf(g.closed_at)}</span>}</h3>
        {open ? <><button className="btn" disabled={busy} onClick={() => put({ state: 'done' })}>{tr`Feita`}</button><button className="btn" disabled={busy} onClick={() => put({ state: 'dropped' })}>{tr`Deixar de lado`}</button></>
          : <button className="btn" disabled={busy} onClick={() => put({ state: 'todo' })}>{tr`Voltar para a fazer`}</button>}
        <IconButton picture="pencil" name={tr`Editar a meta`} disabled={busy} onClick={() => setEditing('all')} />
        <IconButton picture="trash" name={tr`Apagar a meta`} disabled={busy} onClick={() => confirm(tr`Apagar a meta “${g.title}”? Para guardá-la sem fazer, use Deixar de lado.`) && run(async () => onChange(await api.deleteGoal(g.id)))} />
      </div>
      {g.note && <p className="mt-1 whitespace-pre-wrap break-words">{g.note}</p>}
      {p && (
        <div className="mt-2 border-l-2 border-line pl-3">
          {p.how === 'like' && open && <Before text={p.before} label={tr`Quando você prendeu a meta`} />}
          <p className={p.heading ? 'font-semibold' : 'quote'}>{cut(p.excerpt, 260)}</p>
          <p className="text-xs text-muted mt-1">{[!p.heading && p.section !== g.chapter_name && p.section, p.heading && tr`título de seção`].filter(Boolean).join(' · ')}</p>
          {p.how !== 'here' && <Notice goal={g} place={p} busy={busy} onTie={tie} onChoose={() => setEditing('place')} onLoose={() => put({ place: null })} />}
        </div>
      )}
      {g.missing && <p className="text-xs text-warn mt-1">{g.missing === 'lost' ? tr`Não encontrei mais este capítulo. A meta continua aqui: escolha outro em Editar a meta.` : g.missing === 'off' ? tr`O arquivo deste capítulo está desmarcado em Pasta e capítulos.` : tr`Não consegui ler todos os capítulos agora, e este é um dos que faltam.`}</p>}
      <p className="text-xs text-muted mt-2 flex flex-wrap gap-x-3 gap-y-1">
        {g.code && <span>{tr`Código:`} {g.code.gone ? <>{g.code.path} <span className="text-warn">{tr`(não existe mais)`}</span></> : <a className="link" href={href('codigos', null, { e: g.code.path })}>{g.code.path}</a>}</span>}
        {g.hypothesis && <span>{tr`Hipótese:`} {g.hypothesis.gone ? <>{g.hypothesis.title} <span className="text-warn">{tr`(foi excluída)`}</span></> : <a className="link" href={href('dissertacao', 'hipoteses')}>{g.hypothesis.title}</a>}</span>}
        <span>{tr`Criada em ${dayOf(g.created_at)}`}</span>
      </p>
      <ErrorNote>{error}</ErrorNote>
      {editing && <GoalDialog d={d} goal={g} choosing={editing === 'place'} onSaved={onChange} onClose={() => setEditing('')} />}
    </li>
  );
}

const Before = ({ text, label }: { text: string; label: string }) => <p className="text-xs text-muted mb-1.5"><strong className="font-medium">{label}:</strong> {cut(text, 260)}</p>;

/** Why the place is not for certain, and what the user may do. */
function Notice({ goal: g, place: p, busy, onTie, onChoose, onLoose }: { goal: Goal; place: GoalPlace; busy: boolean; onTie: (p: { chapter: string; at: number; excerpt: string }) => void; onChoose: () => void; onLoose: () => void }) {
  if (p.how === 'unread') return <p className="text-xs text-warn mt-1">{tr`Não consegui ler todos os capítulos agora. O trecho pode estar no que falta, e a meta espera por ele.`}</p>;
  if (p.how === 'off') return <p className="text-xs text-warn mt-1">{tr`O arquivo deste trecho está desmarcado em Pasta e capítulos.`}</p>;
  if (g.state !== 'todo') return <p className="text-xs text-muted mt-1">{p.how === 'like' ? tr`O trecho foi reescrito desde que você prendeu a meta.` : tr`O trecho mudou desde que você prendeu a meta.`}</p>;
  return (
    <div className="mt-2 text-xs">
      <p><strong className="text-warn">{p.how === 'like' ? tr`O trecho foi reescrito.` : tr`O trecho mudou.`}</strong> {p.how === 'like' ? tr`Este é o mais parecido com o de antes. É ele?` : tr`Não encontrei no texto nenhum que comece assim, nem um parecido. A meta continua aqui.`}</p>
      {p.maybe.length > 0 && (
        <ul className="my-2">
          {p.maybe.map((m) => (
            <li key={`${m.chapter}\n${m.at}`} className="border-t border-line py-1.5 flex items-start gap-3">
              <span className="flex-1 min-w-0"><span className="text-muted">{tr`Seria este?`}</span> {cut(m.excerpt, 200)}{m.section && <span className="text-muted"> ({m.section})</span>}</span>
              <button className="btn" disabled={busy} onClick={() => onTie(m)}>{tr`É este`}</button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2 mt-2">
        {p.how === 'like' && <button className="btn" disabled={busy} onClick={() => onTie(p)}>{tr`É este`}</button>}
        <button className="btn" disabled={busy} onClick={onChoose}>{tr`Escolher outro lugar`}</button>
        <button className="btn" disabled={busy} onClick={onLoose}>{tr`Soltar do trecho`}</button>
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- making and changing one

/** What another screen knows of a goal before it is made. `text` is a passage of the chapter, and `section`, the name of one. */
export interface GoalStart { title?: string; note?: string; chapter?: string; text?: string; section?: string; code?: string; hypothesis?: number }
type Tied = { chapter: string; at: number; excerpt: string; section: string; heading: boolean };

function GoalDialog({ d, goal: g, start = {}, choosing = false, onSaved, onClose }: {
  d: Dissertation; goal?: Goal; start?: GoalStart; /** To give it another place, and no more. */ choosing?: boolean; onSaved: (all: Goal[]) => void; onClose: () => void;
}) {
  const { codes } = useShared();
  const hypotheses = useData(api.hypotheses, []);
  const wanted = !g && start.chapter && (start.text || start.section);
  const found = useData(async () => ({ place: wanted ? await api.goalPlace({ chapter: start.chapter!, text: start.text, section: start.section }).catch(() => null) : null }), []);
  const gone = !!g?.chapter_name && !g.chapter;
  const before = gone ? GONE : g ? g.chapter : start.chapter ?? '';
  /** Undefined is what it has, or what the other screen said, until the user says another thing. */
  const [picked, setPicked] = useState<Tied | null | undefined>(undefined);
  const [chapter, setChapter] = useState(before);
  const [picking, setPicking] = useState(choosing);
  const { busy, error, run } = useAction();
  const had: Tied | null = g ? g.place : found.data?.place ?? null;
  const place = picked === undefined ? had : picked;
  const pick = (p: Tied) => { setPicked(p); setChapter(p.chapter); setPicking(false); };

  const save = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const said: GoalSaid = { title: String(f.get('title')).trim(), note: String(f.get('note')).trim() };
    const code = String(f.get('code')), hypothesis = Number(f.get('hypothesis')) || null;
    if (code !== (g?.code?.path ?? '')) said.code = code;
    if (hypothesis !== (g?.hypothesis?.id ?? null)) said.hypothesis_id = hypothesis;
    // What it is tied to goes only if it is another: of a passage that was not found, what was kept of it must not be lost by changing the title.
    if (place && place !== g?.place) said.place = { chapter: place.chapter, at: place.at, text: place.excerpt };
    if (!place && g?.place) said.place = null;
    if (!place && chapter !== GONE && (!g || g.place || chapter !== before)) said.chapter = chapter;
    run(async () => { onSaved(await (g ? api.changeGoal(g.id, said) : api.createGoal({ ...said, title: said.title! }))); onClose(); });
  };
  const all = codes?.codes ?? [];
  const code = g?.code?.path ?? start.code ?? '';
  const knows = all.some((c) => c.path === code);
  return (
    <Dialog title={g ? tr`Editar a meta` : tr`Nova meta`} onClose={onClose} wide still firm>
      <form onSubmit={save} className="space-y-3 text-sm text-ink text-left">
        <label className="block"><span className="label">{tr`O que fazer`}</span>
          <input className="field" name="title" required maxLength={500} data-first={choosing ? undefined : ''} defaultValue={g?.title ?? start.title} placeholder={tr`Ligar o regulamento de 1871 aos contratos`} /></label>
        <label className="block"><span className="label">{tr`Nota (opcional)`}</span><textarea className="field" name="note" rows={3} maxLength={20000} defaultValue={g?.note ?? start.note} /></label>
        <div>
          <span className="label">{tr`Onde`}</span>
          {place ? (
            <div className="border-l-2 border-line pl-3">
              <p className={place.heading ? 'font-semibold' : 'quote'}>{cut(place.excerpt, 260)}</p>
              <p className="text-xs text-muted mt-1">{[d.chapters.find((c) => c.key === place.chapter)?.name ?? g?.chapter_name, !place.heading && place.section].filter(Boolean).join(' · ')}</p>
              <div className="flex flex-wrap gap-2 mt-2">
                <button type="button" className="btn" aria-expanded={picking} onClick={() => setPicking(!picking)}>{picking ? tr`Fechar a lista` : tr`Escolher outro trecho`}</button>
                <button type="button" className="btn" onClick={() => setPicked(null)}>{tr`Soltar do trecho`}</button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap gap-2">
              <select className="input flex-1 min-w-48" aria-label={tr`Capítulo`} value={chapter} onChange={(e) => setChapter(e.target.value)}>
                {gone && <option value={GONE}>{tr`${cut(g!.chapter_name, 50)} (não encontrei)`}</option>}
                <option value="">{tr`Dissertação inteira`}</option>
                {d.chapters.map((c) => <option key={c.key} value={c.key}>{cut(c.name, 70)}</option>)}
              </select>
              <button type="button" className="btn" aria-expanded={picking} disabled={!d.chapters.length} onClick={() => setPicking(!picking)}>{picking ? tr`Fechar a lista` : tr`Prender a um trecho`}</button>
            </div>
          )}
          {wanted && found.data && !place && picked === undefined && <p className="text-xs text-muted mt-1">{tr`Não encontrei o trecho: o capítulo mudou no Word depois que a tela foi aberta. Escolha-o na lista.`}</p>}
          {picking && <Paragraphs d={d} chapter={chapter === GONE ? '' : chapter} onPick={pick} />}
        </div>
        <div className="grid sm:grid-cols-2 gap-3">
          <label className="block min-w-0"><span className="label">{tr`Código (opcional)`}</span>
            <select key={`${all.length}${code}`} className="field" name="code" defaultValue={code}>
              <option value="">{tr`Nenhum`}</option>
              {code && !knows && <option value={code}>{g?.code?.gone ? tr`${code} (não existe mais)` : code}</option>}
              {all.map((c) => <option key={c.key} value={c.path}>{c.path}</option>)}
            </select></label>
          <label className="block min-w-0"><span className="label">{tr`Hipótese (opcional)`}</span>
            <select key={hypotheses.data ? 1 : 0} className="field" name="hypothesis" defaultValue={g?.hypothesis?.id ?? start.hypothesis ?? ''}>
              <option value="">{tr`Nenhuma`}</option>
              {g?.hypothesis && !hypotheses.data?.some((h) => h.id === g.hypothesis!.id) && <option value={g.hypothesis.id}>{g.hypothesis.gone ? tr`${g.hypothesis.title} (foi excluída)` : g.hypothesis.title}</option>}
              {hypotheses.data?.map((h) => <option key={h.id} value={h.id}>{h.title}</option>)}
            </select></label>
        </div>
        <ErrorNote>{error || hypotheses.error}</ErrorNote>
        <div className="flex gap-2"><button className="btn btn-primary" disabled={busy || !found.data}>{g ? tr`Guardar` : tr`Criar meta`}</button><button type="button" className="btn" onClick={onClose}>{tr`Cancelar`}</button></div>
      </form>
    </Dialog>
  );
}

/** The paragraphs of a chapter, or of all, to choose one by its words. */
function Paragraphs({ d, chapter, onPick }: { d: Dissertation; chapter: string; onPick: (p: Tied) => void }) {
  const [q, setQ] = useState('');
  const asked = useSettled(q.trim(), 200);
  const { data, error } = useData(() => api.goalParagraphs(chapter, asked), [chapter, asked]);
  const names = new Map(d.chapters.map((c) => [c.key, c.name]));
  return (
    <div className="mt-2 border border-line rounded p-2">
      <input className="field" type="search" data-first value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && e.preventDefault()} placeholder={chapter ? tr`Palavras do trecho, neste capítulo` : tr`Palavras do trecho, em todos os capítulos`} aria-label={tr`Procurar o trecho`} />
      {!data ? <Loading error={error} /> : (
        <>
          <p className="text-xs text-muted my-1.5">{data.total > data.items.length ? tr`São ${data.total}; aparecem os ${data.items.length} primeiros. Escreva mais uma palavra.` : times(data.total, tr`trecho`, tr`trechos`)}</p>
          <ul className="max-h-64 overflow-y-auto">
            {data.items.map((p) => (
              <li key={`${p.chapter}\n${p.at}`} className="border-t border-line">
                <button type="button" className="row w-full text-left py-1.5 px-1 rounded-none text-xs" onClick={() => onPick(p)}>
                  <span className={p.heading ? 'font-semibold' : ''}>{cut(p.excerpt, 180)}</span>
                  {!chapter && <span className="block text-muted">{cut(names.get(p.chapter) ?? '', 70)}</span>}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

/** Makes a goal of what a screen points out, with what it knows already written. Afterwards it leads to the list. */
export function MakeGoal({ of, start }: { /** What it is about, as there are many of these in a screen. */ of: string; start: GoalStart }) {
  const [state, setState] = useState<'' | 'open' | 'made'>('');
  const data = useData(async () => (state === 'open' ? api.dissertation() : null), [state === 'open']);
  if (state === 'made') return <IconLink picture="done" name={tr`Meta criada: ver a lista`} href={href('dissertacao', 'metas', start.chapter ? { cap: start.chapter } : {})} />;
  return (
    <>
      <IconButton picture="goal" name={tr`Criar meta`} hint={of} onClick={() => setState('open')} />
      {state === 'open' && data.error && <ErrorNote>{data.error}</ErrorNote>}
      {state === 'open' && data.data && <GoalDialog d={data.data} start={start} onSaved={() => setState('made')} onClose={() => setState((s) => (s === 'made' ? s : ''))} />}
    </>
  );
}
