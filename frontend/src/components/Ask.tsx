import { ReactNode, useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { tr } from '../lang';
import { FocusNote } from '../maps/shared';
import { OPENS, useOpening } from '../reader/opening';
import { href } from '../route';
import { Answer, AskKind, ClaimOf, pageLabel, yearLabel } from '../types';
import { ErrorNote, Markdown } from '../ui';
import { EvidenceButton } from './Evidence';

/** Looks only in the collection in focus, which `<AskWhere>` tells, or in what was chosen (`of`). */
export function useAsk() {
  const { focus } = useShared();
  const [state, setState] = useState<{ status: string; draft: string; answer: Answer | null; error: string }>({ status: '', draft: '', answer: null, error: '' });
  const abort = useRef<AbortController>(null);
  useEffect(() => () => abort.current?.abort(), []);

  const ask = async (kind: AskKind, text: string, of?: ClaimOf) => {
    abort.current?.abort();
    const mine = (abort.current = new AbortController());
    setState({ status: tr`Buscando…`, draft: '', answer: null, error: '' });
    try {
      await api.ask(kind, text, { collection: focus?.key ?? '', ...of }, (ev) => {
        if (mine.signal.aborted) return;
        setState((s) => {
          if (ev.type === 'step') return { ...s, status: `${ev.title}: ${ev.detail}`, error: ev.status === 'error' ? ev.detail! : s.error };
          if (ev.type === 'heartbeat') return { ...s, status: tr`O modelo está trabalhando há ${ev.seconds} s…` };
          if (ev.type === 'text_delta') return { ...s, draft: s.draft + ev.delta };
          if (ev.type === 'error') return { ...s, status: '', error: ev.detail! };
          return { ...s, status: '', answer: ev as Answer };
        });
      }, mine.signal);
    } catch (e) {
      if (!mine.signal.aborted) setState((s) => ({ ...s, status: '', error: (e as Error).message }));
    }
  };
  const stop = () => {
    abort.current?.abort();
    setState((s) => ({ ...s, status: '' }));
  };
  return { ...state, ask, stop };
}

export const AskWhere = () => <FocusNote className="mt-2">{tr`A busca fica só nas obras de`}</FocusNote>;

export function AskStatus({ status, draft, error, stop }: Pick<ReturnType<typeof useAsk>, 'status' | 'draft' | 'error' | 'stop'>) {
  return (
    <>
      {status && <p role="status" className="text-muted my-3">{status} <button className="btn ml-2" onClick={stop}>{tr`Parar`}</button></p>}
      <ErrorNote>{error}</ErrorNote>
      {status && draft && <Markdown>{draft}</Markdown>}
    </>
  );
}

export function AnswerView({ answer, actions, claim }: { answer: Answer; actions?: (event: number) => ReactNode; /** What was asked about, to be read beside the page that was named. */ claim?: string }) {
  const { text, model_used, passages, works, collection, only, remarks } = answer;
  const named = passages.filter((p) => p.indicated).length;
  // Works already represented by a passage would only repeat it.
  const others = (works ?? []).filter((w) => !passages.some((p) => p.work_id === w.work_id));
  return (
    <div>
      {collection && <p className="text-xs text-muted mb-3">{tr`Só nas obras da coleção ${collection}.`}</p>}
      {only && <p className="text-xs text-muted mb-3">{tr`Só em ${only}.`}</p>}
      {remarks?.map((r) => <p key={r} className="mb-3">{r}</p>)}
      {text && <div className="card p-4 mb-4"><Markdown>{text}</Markdown><p className="text-muted text-xs mt-3">{tr`${model_used}. Os números remetem aos trechos abaixo.`}</p></div>}
      {!passages.length && !others.length && <p className="text-muted">{tr`Nada ${only ? tr`nas obras escolhidas` : collection ? tr`nesta coleção` : tr`no acervo`} usa essas palavras. Tente outras, ou no idioma da obra.`}</p>}
      {named > 0 && (
        <div className={claim ? 'grid md:grid-cols-2 gap-x-6 items-start mb-4' : 'mb-4'}>
          {claim && <section className="md:sticky md:top-4 border-t border-line py-3"><h3 className="text-xs text-muted mb-1.5">{tr`Sua afirmação`}</h3><p className="quote whitespace-pre-line">{claim}</p></section>}
          <div>{passages.slice(0, named).map((p, i) => <Passage key={i} p={p} number={i + 1} />)}</div>
        </div>
      )}
      {named > 0 && passages.length > named && <h3 className="font-semibold mb-2">{tr`Outros trechos que tratam dela`}</h3>}
      {passages.slice(named).map((p, i) => <Passage key={i} p={p} number={named + i + 1} actions={actions} />)}
      {others.length > 0 && (
        <section className="mt-5">
          <h3 className="font-semibold mb-2">{tr`Outras obras que usam essas palavras`}</h3>
          {others.map((w) => (
            <p key={w.work_id} className="mb-2"><a className="link" href={href('biblioteca', w.work_id)}>{w.title} ({yearLabel(w.year)})</a><br /><span className="text-muted text-xs">{w.excerpt}</span></p>
          ))}
        </section>
      )}
    </div>
  );
}

function Passage({ p, number, actions }: { p: Answer['passages'][number]; number: number; actions?: (event: number) => ReactNode }) {
  const { link, passage } = useOpening();
  return (
    <article className="border-t border-line py-3">
      <div className="flex gap-2 text-xs mb-1.5">
        <span className="text-muted">[{number}]</span>
        <a ref={link} className="link" href={href('leitor', p.work_id, p.event_id ? { c: p.event_id } : { p: p.page_num })}>{p.title} ({yearLabel(p.year)}), {pageLabel(p)}</a>
      </div>
      <p className={`quote -mx-1.5 px-1.5 rounded ${OPENS}`} {...passage}>{p.quote}</p>
      <div className="flex flex-wrap items-center gap-3 mt-2">
        {p.cited.length > 0 && <span className="text-muted text-xs flex-1">{tr`Cita`} {[...new Set(p.cited.map((c) => c.author))].join('; ')}</span>}
        {p.event_id && (actions ? actions(p.event_id) : <EvidenceButton eventId={p.event_id} />)}
      </div>
    </article>
  );
}
