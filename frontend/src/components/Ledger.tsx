import { api } from '../api';
import { CloseButton } from '../icons';
import { tr } from '../lang';
import { href } from '../route';
import { isLimited, scopeKey, surname, times } from '../maps/shared';
import { OPENS, useOpening } from '../reader/opening';
import { CitesBack, Ledger as Told, pageLabel, Scope, yearLabel } from '../types';
import { Loading, Stance, useData } from '../ui';
import { EvidenceButton } from './Evidence';
import { MemoBox } from './MemoBox';

interface Props {
  sourceId: number;
  target: { thinker_id: number | null; name: string };
  /** Who is cited, by their record, when what is shown is whether they cite the author back. */
  back: number | null;
  onTurn: (back: number | null) => void;
  /** Which citations count. */
  limit: Scope;
  /** With another panel on the other side of the screen, which side this one is on: both leave the middle of the map to be seen. */
  side?: 'left' | 'right';
  onClose: () => void;
}

const inBibliography = (n: number) => tr`${n} só na bibliografia final`;

/** Whether who is cited cites the author back, as it is said beside their name. Years are those of the records, so it says what came before, and not what could be cited. */
export function saysBack({ events, listed, works, earlier, outside }: CitesBack, author: string) {
  if (events) return tr`cita de volta ${events}×`;
  if (listed) return tr`cita de volta só na bibliografia final`;
  if (outside) return tr`cita de volta, mas não com estes filtros`;
  if (earlier === works) return works === 1 ? tr`a obra lida é anterior às de ${surname(author)}` : tr`as ${works} obras lidas são anteriores às de ${surname(author)}`;
  return works === 1 ? tr`não cita de volta, em 1 obra lida` : tr`não cita de volta, em ${works} obras lidas`;
}

/** Side panel with every passage where one author cites another or, with `back`, where the other cites them. Who opens it closes it with Escape, as there may be two. */
export function Ledger({ sourceId, target, back, onTurn, limit, side, onClose }: Props) {
  const { data, error, reload } = useData(() => (back ? api.ledgerBack(back, sourceId, limit) : api.ledger(sourceId, target, limit)), [sourceId, target.thinker_id, target.name, back, scopeKey(limit)]);

  return (
    <aside className={`fixed top-0 bottom-0 z-20 bg-card border-line shadow-2xl overflow-y-auto p-5 ${side === 'left' ? 'left-0 border-r' : 'right-0 border-l'} ${side ? 'w-[min(520px,50vw,max(20rem,28vw))]' : 'w-[min(520px,100vw)]'}`}>
      <CloseButton className="float-right" onClick={onClose} />
      {!data ? <Loading error={error} /> : (
        <>
          {back && <button className="btn mb-3" onClick={() => onTurn(null)}>{tr`Voltar a “${data.target_name} cita ${target.name}”`}</button>}
          <h2 className="title">{back && !data.total_events && data.answer && !data.answer.outside ? tr`${data.source.name} não cita ${data.target_name}` : tr`${data.source.name} cita ${data.target_name}`}</h2>
          {(!back || data.total_events > 0) && <p className="text-muted text-xs mt-1">
            {[(data.total_events > data.listed || !data.listed) && times(data.total_events - data.listed), data.listed > 0 && inBibliography(data.listed)].filter(Boolean).join(' · ')}
          </p>}
          {!back && data.cited_back && <p className="text-xs mt-1"><button className="link text-left" onClick={() => onTurn(data.cited_back!.thinker_id)}>{data.target_name}: {saysBack(data.cited_back, data.source.name)}</button></p>}
          {back && !data.total_events && <NotBack data={data} />}
          {(back ?? target.thinker_id) && data.total_events > 0 && !isLimited(limit) && (
            <MemoBox memo={data.memo} request={{ kind: 'citation_memo', source_thinker_id: data.source.id, target_thinker_id: back ? sourceId : target.thinker_id }} onSaved={reload} />
          )}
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

/** Why there is nothing to read, and in which works it was looked for. */
function NotBack({ data: { answer, read, source, target_name } }: { data: Told }) {
  if (!answer) return <p className="mt-4">{tr`Nenhuma obra lida de ${source.name} passa pelos filtros deste mapa.`}</p>;
  const { works, earlier, outside } = answer;
  return (
    <div className="mt-4 space-y-3">
      <p>{outside ? tr`Há citações nas obras lidas, mas nenhuma passa pelos filtros deste mapa.`
        : earlier === works ? works === 1 ? tr`A obra lida é anterior a todas as de ${target_name} que estão no acervo.` : tr`As ${works} obras lidas são anteriores a todas as de ${target_name} que estão no acervo.`
          : works === 1 ? tr`O programa não encontrou nenhuma citação na obra lida.` : tr`O programa não encontrou nenhuma citação nas ${works} obras lidas.`}
        {!outside && earlier > 0 && earlier < works && <> {earlier === 1 ? tr`Uma delas é anterior a todas as de ${target_name} que estão no acervo.` : tr`${earlier} delas são anteriores a todas as de ${target_name} que estão no acervo.`}</>}</p>
      {!outside && earlier > 0 && <p className="text-muted text-xs">{tr`Conta o ano da ficha, que pode ser o de uma reedição.`}</p>}
      {read.length > 0 && <ul className="list-disc pl-5">{read.map((w) => <li key={w.id}>{w.title} <span className="text-muted">({yearLabel(w.year)})</span></li>)}</ul>}
    </div>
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
