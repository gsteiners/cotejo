import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { LOCALE, tr } from '../lang';
import { useMap } from '../maps/shared';
import { go, href } from '../route';
import { PageQuality, pageLabel } from '../types';
import { Empty, ErrorNote, Loading, useData } from '../ui';
import { AskRescan, canAsk, useRescans } from './Rescan';
import { CheckingPages, percent, useTextQuality } from './TextQuality';

const WHY: Record<Exclude<PageQuality['why'], ''>, string> = {
  digital: tr`sem imagem`, few: tr`quase sem texto`, unsure: tr`não deu para comparar`, failed: tr`não consegui ler`,
};
const saidOf = (p: PageQuality) => (p.score != null ? percent(p.score) : p.why ? WHY[p.why] : p.seems_bad ? tr`parece ilegível` : tr`não verificada`);

/** The pages of a scanned PDF from the worst text to the best, each with its picture beside what the program reads in it. */
export function BadPages() {
  const { params, change } = useMap();
  const id = Number(params.get('obra'));
  const quality = useTextQuality();
  const rescans = useRescans();
  const [asking, setAsking] = useState(false);
  const done = quality.data?.by_page[id]?.check?.done;
  const { data, error } = useData(() => api.pagesByQuality(id), [id, done, !quality.data?.running]);
  const all = params.get('quais') === 'todas';
  const shown = data?.pages.filter((p) => all || p.seems_bad) ?? [];
  const page = data?.pages.find((p) => p.page_num === Number(params.get('p'))) ?? shown[0];
  const at = shown.findIndex((p) => p.page_num === page?.page_num);
  const chosen = useRef<HTMLButtonElement>(null);
  const num = page?.page_num;
  useEffect(() => { chosen.current?.scrollIntoView({ block: 'nearest' }); }, [num]);
  const bad = data?.pages.filter((p) => p.seems_bad).length ?? 0;
  return (
    <div className="p-4 mx-auto max-w-7xl">
      <a className="link text-xs" href={href('biblioteca', id || null)}>{tr`← Biblioteca`}</a>
      {!data ? <Loading error={error} /> : (
        <>
          <h1 className="title mt-1">{tr`Páginas com texto ruim`}</h1>
          <p className="text-muted">{data.title}</p>
          <ErrorNote>{error || quality.error}</ErrorNote>
          <div className="my-3 max-w-xl"><CheckingPages id={id} known={quality} /></div>
          <div className="flex flex-wrap items-center gap-2 mb-3">
            <select className="input" aria-label={tr`Páginas mostradas`} value={all ? 'todas' : ''} onChange={(e) => change({ quais: e.target.value || null, p: null })}>
              <option value="">{tr`Parecem ilegíveis (${bad.toLocaleString(LOCALE)})`}</option>
              <option value="todas">{tr`Todas, da pior para a melhor (${data.pages.length.toLocaleString(LOCALE)})`}</option>
            </select>
            {page && (
              <>
                <button className="btn" disabled={at <= 0} aria-label={tr`Página anterior da lista`} onClick={() => change({ p: shown[at - 1].page_num })}>←</button>
                <button className="btn" disabled={at >= shown.length - 1} aria-label={tr`Página seguinte da lista`} onClick={() => change({ p: shown[at + 1].page_num })}>→</button>
                <a className="link text-xs" href={href('leitor', id, { p: page.page_num })}>{tr`Abrir no Leitor`}</a>
                {rescans.data && canAsk(rescans.data, id) && <button className="btn ml-auto" onClick={() => setAsking(true)}>{tr`Refazer o texto…`}</button>}
              </>
            )}
          </div>
          {asking && <AskRescan id={id} page={page && !page.seems_bad ? page.page_num : undefined} known={rescans} onClose={(asked) => { setAsking(false); if (asked) go('biblioteca', id); }} />}
          {!page ? <Empty title={tr`Nenhuma página parece ilegível`}>{tr`Para comparar cada uma com a imagem, use “Verificar todas as páginas”.`}</Empty> : (
            <div className="grid gap-4 items-start lg:grid-cols-[170px_minmax(0,1fr)]">
              <ul className="card overflow-y-auto max-h-48 lg:max-h-[75vh] text-xs tabular-nums" aria-label={tr`Páginas, da pior para a melhor`}>
                {shown.map((p) => (
                  <li key={p.page_num}>
                    <button ref={p === page ? chosen : undefined} aria-current={p === page || undefined} className={`w-full flex justify-between gap-2 px-2 py-1 text-left ${p === page ? 'bg-main text-on-main' : 'hover:underline'}`} onClick={() => change({ p: p.page_num })}>
                      <span>{pageLabel(p)}</span><span className={p === page ? '' : p.seems_bad ? 'text-bad' : 'text-muted'}>{saidOf(p)}</span>
                    </button>
                  </li>
                ))}
              </ul>
              <Beside key={page.page_num} document={data.document_id} page={page} />
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Beside({ document, page }: { document: number; page: PageQuality }) {
  const { data, error } = useData(() => api.page(document, page.page_num), [document, page.page_num]);
  return (
    <div className="grid gap-4 md:grid-cols-2 items-start min-w-0">
      <figure>
        <figcaption className="text-xs text-muted mb-1">{tr`Como foi impressa`}</figcaption>
        <img className="block w-full min-h-40 bg-white rounded-sm" draggable={false} alt={tr`A página como foi impressa`} src={api.pageImage(document, page.page_num, 1200)} />
      </figure>
      <figure className="min-w-0">
        <figcaption className="text-xs text-muted mb-1">{tr`O texto que a busca, os destaques e as citações usam`}</figcaption>
        {!data ? <Loading error={error} /> : data.text.trim() ? <pre className="card p-3 text-xs whitespace-pre-wrap break-words font-sans">{data.text}</pre> : <p className="card p-3 text-xs text-muted">{tr`Esta página não tem texto.`}</p>}
      </figure>
    </div>
  );
}
