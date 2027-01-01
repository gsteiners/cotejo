import { FormEvent, useState } from 'react';
import { api } from '../api';
import { IconButton } from '../icons';
import { LOCALE, tr, trn } from '../lang';
import { cut, times, useMap } from '../maps/shared';
import { dayOf } from '../reader/Closing';
import { href, useRoute } from '../route';
import { Against, Before, Chapter, Dissertation, Snapshot } from '../types';
import { ErrorNote, Fold, useAction } from '../ui';

// The snapshots of the dissertation: keeping and naming them, and what the tables show when one is compared with. What is in one: services/snapshots.py.

const many = (n: number) => n.toLocaleString(LOCALE);
const isMine = (s: Snapshot) => s.made_by === 'user';

/** `Qualificação · 15/03/2027`. The hour comes only when another would have the same name. */
export function snapshotName(s: Snapshot, all: Snapshot[]) {
  const name = (x: Snapshot) => `${x.label || (isMine(x) ? tr`Guardado por você` : tr`Automático`)} · ${dayOf(x.at)}`;
  return all.some((x) => x.id !== s.id && name(x) === name(s)) ? `${name(s)}, ${s.at.slice(11, 16)}` : name(s);
}

// --------------------------------------------------------------------------- keeping them

type Changed = (all: Snapshot[]) => void;

export function KeepSnapshot({ onChange, onClose }: { onChange: Changed; onClose: () => void }) {
  const { busy, error, run } = useAction();
  const send = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const label = String(new FormData(e.currentTarget).get('label'));
    run(async () => onChange(await api.keepSnapshot(label)));
  };
  return (
    <form onSubmit={send} className="mt-3 pt-3 border-t border-line">
      <div className="flex flex-wrap gap-2">
        <input className="input w-72" name="label" autoFocus maxLength={100} placeholder={tr`Nome, se quiser: Qualificação`} aria-label={tr`Nome do retrato`} onKeyDown={(e) => e.key === 'Escape' && onClose()} />
        <button className="btn btn-primary" disabled={busy}>{busy ? tr`Guardando…` : tr`Guardar`}</button>
        <button type="button" className="btn" disabled={busy} onClick={onClose}>{tr`Cancelar`}</button>
      </div>
      <p className="text-muted mt-2">{tr`Guarda só números, para comparar depois: as palavras de cada capítulo e quantas vezes aparecem as pessoas, os termos, os lugares, as obras e as fontes. O texto não é copiado.`}</p>
      <ErrorNote>{error}</ErrorNote>
    </form>
  );
}

/** When another folder is chosen and the old one is gone: only the user knows whether it is the same dissertation. */
export function LeftSnapshots({ left, onChange }: { left: NonNullable<Dissertation['left']>; onChange: (d: Dissertation) => void }) {
  const { busy, error, run } = useAction();
  const kept = [left.count && times(left.count, tr`retrato guardado`, tr`retratos guardados`), left.goals && times(left.goals, tr`meta`, tr`metas`)].filter(Boolean).join(tr` e `);
  const answer = (on: boolean) => run(async () => onChange(await api.bringSnapshots(left.folder, on)));
  return (
    <div role="status" className="mt-3 pt-3 border-t border-line">
      <p>{trn`A pasta de antes, ${<span className="break-all">{left.folder}</span>}, não está mais no lugar e tem ${kept}. É a mesma dissertação, em outro endereço?`}</p>
      <div className="flex flex-wrap items-center gap-2 mt-2">
        <button className="btn btn-primary" disabled={busy} onClick={() => answer(true)}>{tr`Sim, trazer`}</button>
        <button className="btn" disabled={busy} onClick={() => answer(false)}>{tr`Não, é outra`}</button>
        <span className="text-muted">{tr`Se for outra, tudo continua guardado, e volta a aparecer se a pasta de antes voltar.`}</span>
      </div>
      <ErrorNote>{error}</ErrorNote>
    </div>
  );
}

function OneSnapshot({ snapshot: s, all, onChange }: { snapshot: Snapshot; all: Snapshot[]; onChange: Changed }) {
  const { id, params } = useRoute();
  const [naming, setNaming] = useState(false);
  const { busy, error, run } = useAction();
  const name = snapshotName(s, all);
  const send = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const label = String(new FormData(e.currentTarget).get('label'));
    run(async () => { onChange(await api.renameSnapshot(s.id, label)); setNaming(false); });
  };
  return (
    <li className="py-0.5">
      <div className={`flex flex-wrap items-center gap-2 ${isMine(s) ? '' : 'text-muted'}`}>
        {naming ? (
          <form onSubmit={send} className="flex flex-1 flex-wrap gap-2">
            <input className="input w-64" name="label" autoFocus maxLength={100} defaultValue={s.label} placeholder={tr`Nome do retrato`} aria-label={tr`Nome do retrato`} onKeyDown={(e) => e.key === 'Escape' && setNaming(false)} />
            <button className="btn btn-primary" disabled={busy}>{tr`Guardar`}</button>
            <button type="button" className="btn" disabled={busy} onClick={() => setNaming(false)}>{tr`Cancelar`}</button>
          </form>
        ) : (
          <>
            <span className="flex-1 min-w-48 break-words">{name}<span className="text-muted"> · {tr`${many(s.words)} palavras`}</span></span>
            <a className="link" href={href('dissertacao', 'inteira', { ...(id === 'inteira' && Object.fromEntries(params)), com: s.id, s: null })}>{tr`Comparar`}</a>
            <IconButton picture="pencil" name={tr`Dar nome a ${name}`} disabled={busy} onClick={() => setNaming(true)} />
            <IconButton picture="trash" name={tr`Apagar ${name}`} disabled={busy} onClick={() => confirm(tr`Apagar o retrato “${name}”? Ele não pode ser refeito. Os capítulos não são tocados.`) && run(async () => onChange(await api.deleteSnapshot(s.id)))} />
          </>
        )}
      </div>
      <ErrorNote>{error}</ErrorNote>
    </li>
  );
}

/** Those of the user, always in sight, and under them those that the program keeps by itself, by month. */
export function SnapshotList({ all, onChange }: { all: Snapshot[]; onChange: Changed }) {
  const mine = all.filter(isMine);
  const own = all.filter((s) => !isMine(s));
  const months = [...new Set(own.map((s) => s.at.slice(0, 7)))];
  const row = (s: Snapshot) => <OneSnapshot key={s.id} snapshot={s} all={all} onChange={onChange} />;
  return (
    <div className="mt-3 pt-3 border-t border-line">
      <h3 className="font-semibold mb-1">{tr`Guardados por você`}</h3>
      {mine.length ? <ul className="max-w-3xl">{mine.map(row)}</ul> : <p className="text-muted mb-2">{tr`Nenhum ainda. Guarde um antes de entregar uma versão, como a da qualificação.`}</p>}
      {own.length > 0 && (
        <Fold id="retratos-automaticos" title={tr`Automáticos (${own.length})`} says={tr`um por semana, se algo mudou`}>
          <p className="text-muted mb-2">{tr`O programa guarda um ao abrir esta tela, se passaram sete dias desde o último retrato e as contagens mudaram. Dê nome a um deles para passá-lo para os seus, com a mesma data.`}</p>
          {months.map((m) => (
            <div key={m} className="mb-2">
              <h4 className="text-muted font-medium">{new Date(`${m}-01T12:00`).toLocaleDateString(LOCALE, { month: 'long', year: 'numeric' })}</h4>
              <ul className="max-w-3xl">{own.filter((s) => s.at.startsWith(m)).map(row)}</ul>
            </div>
          ))}
        </Fold>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------- comparing

/** What the address says of the comparison. One that was deleted, or is of another folder, is none. */
export function useAgainst(all: Snapshot[] | null) {
  const { params } = useMap();
  const asked = Number(params.get('com')) || 0;
  const against = !all || all.some((s) => s.id === asked) ? asked : 0;
  return { against, moved: !!against && !!params.get('mudou') };
}

export function CompareWith({ all }: { all: Snapshot[] | null }) {
  const { change } = useMap();
  const { against, moved } = useAgainst(all);
  if (!all?.length) return null;
  const group = (label: string, some: Snapshot[]) => some.length > 0 && <optgroup label={label}>{some.map((s) => <option key={s.id} value={s.id}>{snapshotName(s, all)}</option>)}</optgroup>;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
      <label className="flex items-center gap-2">{tr`Comparar com`}
        <select className="input max-w-72" value={against || ''} onChange={(e) => change({ com: e.target.value || null, mudou: e.target.value && moved ? 1 : null })}>
          <option value="">{tr`nenhum retrato`}</option>
          {group(tr`Guardados por você`, all.filter(isMine))}
          {group(tr`Automáticos`, all.filter((s) => !isMine(s)))}
        </select>
      </label>
      {against > 0 && <label className="flex items-center gap-1.5"><input type="checkbox" checked={moved} onChange={(e) => change({ mudou: e.target.checked ? 1 : null })} />{tr`Só o que mudou, a começar pelo que mais mudou`}</label>}
    </div>
  );
}

/** `3 → 13`, or only the number when it is the same. `then` is null for what nobody counted, and undefined where there is nothing to compare with. */
export const fromTo = (then: number | null | undefined, now: number, say: (n: number) => string = String) => {
  const after = say(now);
  return then === undefined || (then !== null && say(then) === after) ? after : `${then === null ? '–' : say(then)} → ${after}`;
};

/** What a row had in a chapter: nothing to compare with in one that is new. */
export const thenIn = (row: { before?: Before | null }, chapter: string, against?: Against) =>
  (!against || against.chapters[chapter] === null ? undefined : row.before ? row.before.counts[chapter] ?? 0 : null);

/** How much a row moved: first by the total, then by what went from a chapter to another. Zero is that nothing did, or that it cannot be said. */
export function movement(row: { before?: Before | null; counts: Record<string, number>; total: number }, against: Against, rate?: (n: number, words: number) => number, words = 0): [number, number] {
  const { before } = row;
  if (!before) return [0, 0];
  const inside = Object.keys(against.chapters).filter((c) => against.chapters[c] !== null).reduce((n, c) => n + Math.abs((row.counts[c] ?? 0) - (before.counts[c] ?? 0)), 0);
  if (!inside && before.total === row.total) return [0, 0];
  return [Math.abs(rate ? rate(row.total, words) - rate(before.total, against.words) : row.total - before.total), inside || 1];
}
export const byMovement = (a: [number, number], b: [number, number]) => b[0] - a[0] || b[1] - a[1];

/** Over the table: what it is compared with, and why some numbers are not what they seem. */
export function SinceNote({ against, all, chapters, uncounted }: { against: Against; all: Snapshot[] | null; chapters: Chapter[]; /** What a “–” is here, when there is one. */ uncounted?: string | false }) {
  const s = all?.find((x) => x.id === against.id);
  const fresh = chapters.filter((c) => against.chapters[c.key] === null);
  const now = chapters.reduce((n, c) => n + c.words, 0);
  return (
    <p className="text-xs text-muted mb-3">
      {trn`Comparado com ${<strong className="text-ink">{s && all ? snapshotName(s, all) : '…'}</strong>}: ${fromTo(against.words, now, many)} palavras.`}
      {fresh.length > 0 && ` ${tr`Novo desde então: ${fresh.map((c) => cut(c.name, 60)).join('; ')}.`}`}
      {against.gone.length > 0 && ` ${tr`Só no retrato: ${against.gone.map((c) => tr`${cut(c.name, 60)} (${many(c.words)} palavras)`).join('; ')}. O que havia ali conta no total de então.`}`}
      {against.unread.length > 0 && ` ${tr`Não pôde ser lido agora, e ficou fora dos dois lados: ${against.unread.map((c) => cut(c, 60)).join('; ')}.`}`}
      {uncounted && ` ${uncounted}`}
    </p>
  );
}

/** How much was written in each chapter since then. */
export function SinceChapters({ against, chapters }: { against: Against; chapters: Chapter[] }) {
  return (
    <table className="w-full text-xs mb-4">
      <thead className="text-muted text-left"><tr><th className="py-1 font-normal">{tr`Capítulo`}</th><th className="py-1 pl-2 font-normal text-right">{tr`Palavras, então → agora`}</th></tr></thead>
      <tbody>{chapters.map((c) => { const then = against.chapters[c.key]; return <tr key={c.key} className="border-t border-line"><td className="py-1">{cut(c.name, 44)}</td><td className="py-1 pl-2 text-right tabular-nums whitespace-nowrap">{then === null ? tr`novo, ${many(c.words)}` : fromTo(then, c.words, many)}</td></tr>; })}</tbody>
    </table>
  );
}
