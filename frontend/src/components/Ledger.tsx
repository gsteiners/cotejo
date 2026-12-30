import { useEffect } from 'react';
import { api } from '../api';
import { CloseButton } from '../icons';
import { tr } from '../lang';
import { href } from '../route';
import { isLimited, scopeKey } from '../maps/shared';
import { OPENS, useOpening } from '../reader/opening';
import { Ledger as Told, pageLabel, Scope, yearLabel } from '../types';
import { Loading, Stance, useData } from '../ui';
import { EvidenceButton } from './Evidence';
import { MemoBox } from './MemoBox';

interface Props {
  sourceId: number;
  target: { thinker_id: number | null; name: string };
  /** Which citations count. */
  limit: Scope;
  onClose: () => void;
}

/** Side panel with every passage where one author cites another. */
export function Ledger({ sourceId, target, limit, onClose }: Props) {
  const { data, error, reload } = useData(() => api.ledger(sourceId, target, limit), [sourceId, target.thinker_id, target.name, scopeKey(limit)]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && !document.querySelector('dialog[open]') && onClose();
    addEventListener('keydown', onKey);
    return () => removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <aside className="fixed top-0 right-0 bottom-0 z-20 w-[min(520px,100vw)] bg-card border-l border-line shadow-2xl overflow-y-auto p-5">
      <CloseButton className="float-right" onClick={onClose} />
      {!data ? <Loading error={error} /> : (
        <>
          <h2 className="title">{tr`${data.source.name} cita ${data.target_name}`}</h2>
          <p className="text-muted text-xs mt-1">
            {data.total_events} {data.total_events === 1 ? tr`citação` : tr`citações`}
            {data.cited_back.events > 0 && tr` · e é citado de volta ${data.cited_back.events}×`}
          </p>
          {target.thinker_id && !isLimited(limit) && <MemoBox memo={data.memo} request={{ kind: 'citation_memo', source_thinker_id: sourceId, target_thinker_id: target.thinker_id }} onSaved={reload} />}
          {data.texts.map((t) => (
            <section key={t.work_id} className="mt-5">
              <h3 className="font-semibold">{t.title} <span className="text-muted font-normal">({yearLabel(t.year)})</span></h3>
              {t.events.map((e) => <Passage key={e.id} work={t.work_id} event={e} />)}
            </section>
          ))}
        </>
      )}
    </aside>
  );
}

function Passage({ work, event: e }: { work: number; event: Told['texts'][number]['events'][number] }) {
  const { link, passage } = useOpening();
  return (
    <article className="border-t border-line py-3 mt-3">
      <div className="flex items-center gap-3 mb-1.5">
        <a ref={link} className="link" href={href('leitor', work, { c: e.id })}>{pageLabel(e)}</a>
        <Stance value={e.stance} />
      </div>
      <div className={`-mx-1.5 px-1.5 mb-2 rounded ${OPENS}`} {...passage}>
        <p className="quote">{e.quote_passage || <span className="text-muted">{tr`Sem trecho extraído.`}</span>}</p>
        <p className="text-muted text-xs mt-2">{e.cited_title}{e.cited_year ? `, ${e.cited_year}` : ''}<br />{e.explanation}</p>
      </div>
      <span className="saved:hidden"><EvidenceButton eventId={e.id} /></span>
    </article>
  );
}
