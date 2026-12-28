import { tr } from '../lang';
import { times } from '../maps/shared';
import type { Checking } from '../types';

/** What was said of things that are not in the text any more, as after a file was changed for another. The citations without a place are not here, as the list has them. */
export function LostThings({ lost: { figures, comments }, busy, onPage, onForget }: {
  lost: Checking['lost'];
  busy: boolean;
  onPage: (page: number) => void;
  onForget: (figures: number[], comments: string[]) => void;
}) {
  const count = figures.length + comments.length;
  if (!count) return null;
  const forget = (asked: string, ids: number[], keys: string[]) => window.confirm(asked) && onForget(ids, keys);
  return (
    <details className="border-b border-line text-xs shrink-0">
      <summary className="px-3 py-2">{times(count, tr`ajuste seu ficou sem lugar no texto`, tr`ajustes seus ficaram sem lugar no texto`)}</summary>
      <div className="px-3 pb-3 max-h-64 overflow-y-auto space-y-2">
        <p className="text-muted">{tr`O texto desta obra mudou, e não encontrei nele o que está aqui. Nada foi apagado: faça de novo o que ainda servir, e depois mande esquecer.`}</p>
        <ul className="divide-y divide-line">
          {figures.map((f) => (
            <li key={`f${f.ids[0]}`} className="flex items-start gap-2 py-2">
              <span className="flex-1 min-w-0">
                <span className="block">{f.drawn ? tr`Figura que você ajustou, na página ${f.page} do arquivo` : tr`Figura que você tirou, na página ${f.page} do arquivo`}</span>
                <span className="block text-muted break-words">{f.text}</span>
              </span>
              <button className="btn" onClick={() => onPage(f.page)}>{tr`Ver a página`}</button>
              <button className="btn" disabled={busy} onClick={() => forget(tr`Esquecer o que você disse desta figura?`, f.ids, [])}>{tr`Esquecer`}</button>
            </li>
          ))}
          {comments.map((c) => (
            <li key={c.key} className="flex items-start gap-2 py-2">
              <span className="flex-1">{tr`Nota ${c.number === '?' ? tr`sem número legível` : c.number}, que você disse que é só comentário`}</span>
              <button className="btn" disabled={busy} onClick={() => forget(tr`Esquecer o que você disse desta nota?`, [], [c.key])}>{tr`Esquecer`}</button>
            </li>
          ))}
        </ul>
        {count > 1 && <button className="btn" disabled={busy} onClick={() => forget(tr`Esquecer os ${count} ajustes que ficaram sem lugar?`, figures.flatMap((f) => f.ids), comments.map((c) => c.key))}>{tr`Esquecer todos`}</button>}
      </div>
    </details>
  );
}
