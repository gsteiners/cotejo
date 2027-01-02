import { FormEvent, useEffect, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { AreaNav, Groups } from '../components/AreaNav';
import { AnswerView, AskStatus, AskWhere, useAsk } from '../components/Ask';
import { SideButtons } from '../components/Evidence';
import { tr } from '../lang';
import { times } from '../maps/shared';
import { OPENS, useOpening } from '../reader/opening';
import { href, useRoute } from '../route';
import { Bridge } from '../thesis/Bridge';
import { Excerpts } from '../thesis/Excerpts';
import { Gaps } from '../thesis/Gaps';
import { Goals, MakeGoal } from '../thesis/Goals';
import { ThroughLines } from '../thesis/Lines';
import { Review } from '../thesis/Review';
import { Support } from '../thesis/Support';
import { WholeDissertation } from '../thesis/Whole';
import { ClaimChoices, ClaimOf, Evidence, HYPOTHESIS_STATUS, Hypothesis, Side, pageLabel, yearLabel } from '../types';
import { Empty, ErrorNote, Loading, useAction, useData } from '../ui';

const LIBRARY = { perguntas: tr`Perguntas`, ponte: tr`Ponte entre coleções`, lacunas: tr`Lacunas`, fichamento: tr`Fichamento` };
const WRITING = { hipoteses: tr`Hipóteses`, afirmacao: tr`Conferir afirmação`, revisor: tr`Revisor do capítulo`, inteira: tr`Dissertação inteira`, apoio: tr`Em que se apoia`, metas: tr`Metas de revisão`, fios: tr`Fios condutores` };
const WIDE = ['ponte', 'lacunas', 'inteira', 'apoio', 'fios'];
const GROUPS: Groups = [[tr`Acervo`, LIBRARY], [tr`Escrita`, WRITING]];

export function Thesis() {
  const { id } = useRoute();
  const part = id in LIBRARY || id in WRITING ? id : 'perguntas';
  return (
    <div className={`p-4 mx-auto ${WIDE.includes(part) ? 'max-w-[1500px]' : 'max-w-5xl'}`}>
      <AreaNav area="dissertacao" label={tr`Dissertação`} groups={GROUPS} current={part} />
      {part === 'perguntas' ? <Questions /> : part === 'ponte' ? <Bridge /> : part === 'lacunas' ? <Gaps /> : part === 'fichamento' ? <Excerpts />
        : part === 'hipoteses' ? <Hypotheses /> : part === 'afirmacao' ? <Claim /> : part === 'inteira' ? <WholeDissertation /> : part === 'apoio' ? <Support /> : part === 'metas' ? <Goals /> : part === 'fios' ? <ThroughLines /> : <Review />}
    </div>
  );
}

function Questions() {
  const { data: history, error, reload } = useData(api.askHistory, []);
  const run = useAsk();
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    await run.ask('question', String(new FormData(form).get('text')));
    form.reset();
    await reload();
  };
  // Oldest first in the database: pair each question with its answer, newest on top.
  const pairs = (history ?? []).flatMap((m, i, all) => (m.role === 'user' ? [{ question: m, answer: all[i + 1] }] : [])).reverse();

  return (
    <>
      <form onSubmit={submit} className="flex gap-2">
        <input className="field" name="text" required minLength={3} placeholder={tr`O que o acervo diz sobre o trabalho nas fábricas?`} aria-label={tr`Pergunta`} />
        <button className="btn btn-primary" disabled={!!run.status}>{tr`Perguntar`}</button>
      </form>
      <p className="text-muted text-xs mt-2">{tr`A busca compara palavras, então use também os termos do idioma da obra. A resposta traz só trechos do acervo, e cada um abre no Leitor.`}</p>
      <AskWhere />
      <AskStatus {...run} />
      <ErrorNote>{error}</ErrorNote>
      {pairs.map(({ question, answer }, i) => (
        <details key={question.id} open={i === 0} className="card p-4 mt-4">
          <summary className="font-semibold">{question.text}</summary>
          <div className="mt-3">{answer && <AnswerView answer={answer} />}</div>
        </details>
      ))}
      {pairs.length > 0 && <button className="btn btn-danger mt-4" onClick={() => confirm(tr`Apagar todas as perguntas e respostas?`) && api.clearAskHistory().then(reload)}>{tr`Apagar histórico`}</button>}
    </>
  );
}

const NOBODY: ClaimOf = { author: '', work_id: null, page: '' };

/** With an author or a work, only there is looked for, whatever is in focus. With a page too, it is shown beside what was pasted. */
function Claim() {
  const { focus } = useShared();
  const run = useAsk();
  const [of, setOf] = useState(NOBODY);
  const [claim, setClaim] = useState('');
  const [choices, setChoices] = useState<ClaimChoices | null>(null);
  const [failed, setFailed] = useState('');
  const [authors, setAuthors] = useState<string[]>([]);
  useEffect(() => {
    let mine = true;
    const timer = setTimeout(() => api.claimChoices(of.author).then((c) => {
      if (!mine) return;
      setFailed('');
      setChoices(c);
      if (!of.author) setAuthors(c.authors);
      // A work of somebody else would win over the author that was just written.
      setOf((o) => (o.work_id && !c.problem && !c.works.some((w) => w.id === o.work_id) ? { ...o, work_id: null } : o));
    }, (e: Error) => mine && setFailed(e.message)), of.author ? 250 : 0);
    return () => { mine = false; clearTimeout(timer); };
  }, [of.author]);
  const chosen = !!of.author.trim() || !!of.work_id;
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const text = String(new FormData(e.currentTarget).get('text'));
    setClaim(text);
    run.ask('claim', text, of);
  };
  return (
    <>
      <form onSubmit={submit}>
        <textarea className="field" name="text" rows={4} required minLength={3} maxLength={4000} aria-label={tr`Afirmação`} placeholder={tr`Cole uma frase da dissertação para ver que trechos do acervo tratam dela.`} />
        <div className="flex flex-wrap gap-2 mt-2">
          <label className="flex-1 min-w-48"><span className="label">{tr`Autor (opcional)`}</span>
            <input className="field" list="autores-da-afirmacao" maxLength={200} value={of.author} onChange={(e) => setOf({ ...of, author: e.target.value })} autoComplete="off" />
            <datalist id="autores-da-afirmacao">{authors.map((a) => <option key={a} value={a} />)}</datalist>
          </label>
          <label className="flex-[2] min-w-64"><span className="label">{tr`Obra (opcional)`}</span>
            <select className="field" value={of.work_id ?? ''} onChange={(e) => setOf({ ...of, work_id: Number(e.target.value) || null })}>
              <option value="">{of.author.trim() ? tr`Todas as deste autor` : tr`Qualquer uma`}</option>
              {choices?.works.map((w) => <option key={w.id} value={w.id}>{w.title} ({yearLabel(w.year)})</option>)}
            </select>
          </label>
          <label className="w-32"><span className="label">{tr`Página (opcional)`}</span>
            <input className="field" maxLength={20} value={of.page} onChange={(e) => setOf({ ...of, page: e.target.value })} placeholder="112" autoComplete="off" />
          </label>
        </div>
        {of.author.trim() && !of.work_id && choices?.problem && <p className="text-xs text-muted mt-1">{choices.problem}</p>}
        <ErrorNote>{failed}</ErrorNote>
        <button className="btn btn-primary mt-2" disabled={!!run.status}>{tr`Procurar ${chosen ? tr`nas obras escolhidas` : focus ? tr`na coleção` : tr`no acervo`}`}</button>
      </form>
      {!chosen && <AskWhere />}
      <AskStatus {...run} />
      {run.answer && <div className="mt-4"><AnswerView answer={run.answer} claim={claim} /></div>}
    </>
  );
}

function Hypotheses() {
  const { data, error, reload } = useData(api.hypotheses, []);
  const action = useAction();
  if (!data) return <Loading error={error} />;
  const create = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    action.run(async () => { await api.createHypothesis({ title: String(f.get('title')), claim: '' }); form.reset(); await reload(); });
  };
  return (
    <>
      <form onSubmit={create} className="flex gap-2">
        <input className="field" name="title" required placeholder={tr`Nova hipótese, em uma frase`} aria-label={tr`Nova hipótese`} />
        <button className="btn btn-primary" disabled={action.busy}>{tr`Criar`}</button>
      </form>
      <ErrorNote>{action.error}</ErrorNote>
      {!data.length && <Empty title={tr`Nenhuma hipótese ainda`}>{tr`Escreva uma e reúna, do Leitor, dos Mapas ou dos Códigos, os trechos a favor e contra.`}</Empty>}
      {data.map((h) => <Card key={h.id} hypothesis={h} reload={reload} />)}
    </>
  );
}

/** Many passages of one book are not many works that say the same. */
const worksOf = (items: Evidence[]) => new Set(items.map((e) => e.work_id)).size;
const inWorks = (items: Evidence[]) => items.length > 0 && tr`, em ${times(worksOf(items), tr`obra`, tr`obras`)}`;

function Card({ hypothesis: h, reload }: { hypothesis: Hypothesis; reload: () => Promise<void> }) {
  const { error, run } = useAction();
  const { focus } = useShared();
  const search = useAsk();
  const save = (patch: Partial<Hypothesis>) => run(async () => { await api.updateHypothesis(h.id, patch); await reload(); });
  const text = (key: 'claim' | 'falsification_criterion' | 'competing_explanations' | 'kill_reason', label: string) => (
    <label className="block">
      <span className="label">{label}</span>
      <textarea className="field" rows={2} defaultValue={h[key]} onBlur={(e) => e.target.value !== h[key] && save({ [key]: e.target.value })} />
    </label>
  );
  return (
    <details className="card p-4 mt-4">
      <summary className="font-semibold">
        {h.title} <span className="text-muted font-normal text-xs ml-2">{tr`${HYPOTHESIS_STATUS[h.status]} · ${h.supports.length} a favor${inWorks(h.supports)} · ${h.contradicts.length} contra${inWorks(h.contradicts)}`}</span>
      </summary>
      <div className="space-y-4 mt-4">
        <div className="flex gap-2">
          <input className="field" aria-label={tr`Título`} defaultValue={h.title} onBlur={(e) => e.target.value.trim() && e.target.value !== h.title && save({ title: e.target.value })} />
          <select className="input" aria-label={tr`Situação`} value={h.status} onChange={(e) => save({ status: e.target.value })}>
            {Object.entries(HYPOTHESIS_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
        {h.status === 'killed' && text('kill_reason', tr`Por que foi descartada`)}
        {text('claim', tr`Desenvolvimento`)}
        {text('falsification_criterion', tr`Que fonte ou dado a derrubaria`)}
        {text('competing_explanations', tr`Explicações concorrentes`)}
        <ErrorNote>{error}</ErrorNote>
        <div className="grid md:grid-cols-2 gap-4">
          {(['supports', 'contradicts'] as Side[]).map((side) => (
            <section key={side}>
              <h3 className="font-semibold mb-2">{side === 'supports' ? tr`A favor` : tr`Contra`}{h[side].length > 0 && <span className="text-muted font-normal text-xs ml-2">{tr`${times(h[side].length, tr`trecho`, tr`trechos`)} em ${times(worksOf(h[side]), tr`obra`, tr`obras`)}`}</span>}</h3>
              {!h[side].length && <p className="text-muted text-xs">{tr`Nenhum trecho.`}</p>}
              {h[side].filter((e) => !e.highlight).map((e) => <Item key={e.event_id} e={e} onRemove={() => run(async () => { await api.setEvidence(h.id, e.event_id!, null); await reload(); })} />)}
              {[...new Set(h[side].filter((e) => e.highlight).map((e) => e.origin ?? ''))].map((origin) => (
                <Together key={origin} origin={origin} items={h[side].filter((e) => e.highlight && (e.origin ?? '') === origin)} onRemove={(keys) => run(async () => { await api.removeHighlights(h.id, keys); await reload(); })} />
              ))}
            </section>
          ))}
        </div>
        <div className="flex gap-2">
          <button className="btn btn-primary" disabled={!!search.status} onClick={() => search.ask('hypothesis', `${h.title} ${h.claim}`.trim().slice(0, 4000))}>{tr`Procurar trechos ${focus ? tr`em ${focus.name}` : tr`no acervo`}`}</button>
          <span className="ml-auto"><MakeGoal of={h.title} start={{ title: '', hypothesis: h.id }} /></span>
          <button className="btn btn-danger" onClick={() => confirm(tr`Excluir a hipótese “${h.title}”?`) && run(async () => { await api.deleteHypothesis(h.id); await reload(); })}>{tr`Excluir`}</button>
        </div>
        <AskStatus {...search} />
        {search.answer && <AnswerView answer={search.answer} actions={(event) => <SideButtons hypothesis={h} eventId={event} onChange={reload} />} />}
      </div>
    </details>
  );
}

function Item({ e, onRemove }: { e: Evidence; onRemove: () => void }) {
  // The copy stays when the highlight is no longer in Zotero, and then only the page can be opened.
  const place = e.highlight_id ? { h: e.highlight_id } : { p: e.page_num };
  const { link, passage } = useOpening();
  return (
    <article className="border-t border-line py-2">
      {e.quote && <p className={`quote -mx-1.5 px-1.5 rounded ${OPENS}`} {...passage}>{e.quote}</p>}
      {e.comment && <p className="mt-1 whitespace-pre-wrap">{e.comment}</p>}
      <p className="text-xs mt-1 flex gap-2">
        <a ref={link} className="link flex-1" href={href('leitor', e.work_id, place)}>{e.title} ({yearLabel(e.year)}){e.page_num || e.printed_page ? `, ${pageLabel(e)}` : ''}</a>
        <button className="btn" onClick={onRemove}>{tr`Tirar`}</button>
      </p>
    </article>
  );
}

/** The highlights that came at once, by a code. */
function Together({ origin, items, onRemove }: { origin: string; items: Evidence[]; onRemove: (keys: string[]) => void }) {
  const [shown, setShown] = useState(20);
  const keys = items.map((e) => e.highlight!);
  return (
    <details className="border-t border-line py-2" open={items.length <= 5}>
      <summary>{origin || tr`Destaques`} <span className="text-xs text-muted">· {items.length} {items.length === 1 ? tr`trecho` : tr`trechos`}</span></summary>
      <button className="btn my-2" onClick={() => (items.length === 1 || confirm(tr`Tirar da hipótese os ${items.length} trechos de “${origin}”? Os destaques ficam.`)) && onRemove(keys)}>{tr`Tirar todos`}</button>
      {items.slice(0, shown).map((e) => <Item key={e.highlight} e={e} onRemove={() => onRemove([e.highlight!])} />)}
      {items.length > shown && <button className="btn w-full mt-2" onClick={() => setShown(shown + 100)}>{tr`Mostrar mais (${items.length - shown})`}</button>}
    </details>
  );
}
