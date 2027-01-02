import { api } from '../api';
import { tr } from '../lang';
import { href } from '../route';
import { VocabularyKind } from '../types';
import { Empty, ErrorNote, useAction } from '../ui';

/** Where the vocabulary of Maps is. */
export const listHref = (kind: VocabularyKind) => href('mapas', 'vocabulario', { tipo: kind === 'place' ? 'lugar' : null });

/** In the place of a screen of terms or places, while the list has none. */
export function StartList({ kind, onStarted }: { kind: VocabularyKind; onStarted: () => Promise<unknown> }) {
  const { busy, error, run } = useAction();
  return (
    <Empty title={kind === 'place' ? tr`Nenhum lugar na lista` : tr`Nenhum termo na lista`}>
      <p>{tr`A lista é a mesma de Mapas, em`} <a className="link" href={listHref(kind)}>{tr`Vocabulário e lugares`}</a>.</p>
      <p className="mt-4"><button className="btn btn-primary" disabled={busy} onClick={() => run(async () => { await api.startVocabulary(kind); await onStarted(); })}>{tr`Começar com uma lista sugerida`}</button></p>
      <ErrorNote>{error}</ErrorNote>
    </Empty>
  );
}
