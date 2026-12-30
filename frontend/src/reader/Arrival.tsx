import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { goInPlace, href } from '../route';
import { findReader, order } from '../sync';
import { zoteroLink } from '../types';
import { Empty, Loading } from '../ui';
import type { MarkLink } from './links';

/**
 * A link to a highlight or to a citation, followed from outside. The browser always opens a tab for it, so this one gives the highlight to the
 * Reader that is already open and closes. A page can only close itself while it has no history, and can't choose the tab that is
 * seen next: if it is not the Reader, the Reader asks for a tab with the highlight (`Reader`, in `views`), which has `here`.
 */
export function Arrival({ link }: { link: MarkLink & { here: boolean } }) {
  const [problem, setProblem] = useState<{ text: string; page?: string } | null>(null);
  const begun = useRef('');
  const of = link.citation || link.highlight;
  useEffect(() => {
    if (begun.current === of) return; // the order is given once
    begun.current = of;
    const { here, ...mark } = link;
    (link.citation ? api.followCitation(link.citation, link.file).then((at) => ({ ...at, seen: at.citation && { c: at.citation } })) : api.followLink(link.highlight, link.file).then((at) => ({ ...at, seen: at.highlight && { h: at.highlight } }))).then(async (at) => {
      if (!at.seen) {
        const text = link.citation ? tr`Ela foi excluída, ou a obra foi lida de novo e a referência não está mais no mesmo lugar.` : tr`Ele foi excluído ou trocado por outro, aqui ou no Zotero.`;
        return setProblem({ text, page: href('leitor', at.work_id, { d: at.document_id, p: link.page || null }) });
      }
      const to = href('leitor', at.work_id, at.seen);
      const reader = here || history.length > 1 ? null : await findReader();
      if (reader && (await order(reader.id, { do: 'open', to, link: mark })) === '') {
        window.close();
        await new Promise((r) => setTimeout(r, 500));
      }
      goInPlace('leitor', at.work_id, at.seen);
    }).catch((e) => setProblem({ text: e.message }));
  }, [of]);

  if (!problem) return <Loading error="" />;
  return (
    <Empty title={link.citation ? tr`Esta citação não está mais aqui` : tr`Este destaque não está mais aqui`}>
      <p>{problem.text}</p>
      <p className="mt-4 flex flex-wrap justify-center gap-2">
        {problem.page && <a className="btn btn-primary" href={problem.page}>{link.page ? link.citation ? tr`Abrir a página em que ela estava` : tr`Abrir a página em que ele estava` : tr`Abrir a obra`}</a>}
        {link.file && <a className="btn" href={zoteroLink({ zotero_key: link.file }, { page: link.page, annotation: link.highlight || undefined })}>{tr`Abrir no Zotero`}</a>}
      </p>
    </Empty>
  );
}
