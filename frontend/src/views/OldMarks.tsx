import { useEffect, useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { dayOf } from '../reader/Closing';
import { announce } from '../sync';
import type { OldHighlights } from '../types';
import { Dialog, ErrorNote, useAction } from '../ui';

type Left = OldHighlights['works'][number];

/** What the list of works says of each. Those inside the PDF are only told when they are asked for. */
export const leftIn = (work: Left | undefined, inside: boolean) => [!!work?.todo && tr`${work.todo} a rever`, inside && !!work?.inside && tr`${work.inside} dentro do PDF`];

/** The part of the library about the highlights from before the new readings: when these began, and in how many works there is something to go over. */
export function OldMarks({ old, error, shown, onShow, onChange }: { old: OldHighlights | null; error: string; shown: '' | 'todo' | 'inside'; onShow: (what: '' | 'todo' | 'inside') => void; onChange: (old: OldHighlights) => void }) {
  const [asking, setAsking] = useState(false);
  const works = Object.values(old?.works ?? {});
  useEffect(() => {
    if (!old?.looking) return;
    const timer = setTimeout(() => api.oldHighlights().then(onChange, () => {}), 3000);
    return () => clearTimeout(timer);
  }, [old]);
  const line = (what: keyof Left, text: (marks: number, works: number) => string) => {
    const some = works.filter((w) => w[what]);
    return some.length > 0 && <button className="link text-left block" aria-pressed={shown === what} onClick={() => onShow(shown === what ? '' : what)}>{text(some.reduce((n, w) => n + w[what], 0), some.length)}</button>;
  };
  return (
    <>
      <h2 className="font-semibold mt-6 mb-1">{tr`Destaques antigos`}</h2>
      <ErrorNote>{error}</ErrorNote>
      {old && !old.since && <p className="text-xs text-muted">{tr`Para rever, obra por obra, o que foi destacado antes das leituras de agora.`}</p>}
      {old?.since && (
        <div className="space-y-1">
          {line('todo', (n, w) => (w === 1 ? tr`${n} a rever, em 1 obra` : tr`${n} a rever, em ${w} obras`))}
          {line('inside', (n, w) => (w === 1 ? tr`${n} dentro do PDF, em 1 obra` : tr`${n} dentro do PDF, em ${w} obras`))}
          {old.looking > 0 && <p className="text-xs text-muted" role="status">{old.looking === 1 ? tr`Procurando destaques dentro de 1 PDF…` : tr`Procurando destaques dentro de ${old.looking} PDFs…`}</p>}
          {!works.length && !old.looking && <p className="text-xs text-muted">{tr`Não falta rever nenhum.`}</p>}
        </div>
      )}
      {old && <button className="link text-xs mt-1" onClick={() => setAsking(true)}>{old.since ? tr`Antigos: os de antes de ${dayOf(old.since)}` : tr`Separar os antigos…`}</button>}
      {asking && old && <SinceDialog old={old} onClose={() => setAsking(false)} onChange={(now) => { onChange(now); if (!now.since) onShow(''); announce({ what: 'marks' }); setAsking(false); }} />}
    </>
  );
}

/** Today here, and not in UTC. */
const today = () => { const d = new Date(); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, '0')).join('-'); };

function SinceDialog({ old, onChange, onClose }: { old: OldHighlights; onChange: (old: OldHighlights) => void; onClose: () => void }) {
  const { busy, error, run } = useAction();
  const [day, setDay] = useState(old.since || today());
  const save = (since: string | null) => run(async () => onChange(await api.setOldHighlights(since)));
  return (
    <Dialog title={tr`Quando começaram as leituras novas?`} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); save(day); }}>
        <p>{tr`Os destaques feitos antes deste dia passam a ser antigos e ficam a rever, até ganharem um código, um comentário ou a marca de essencial, ou até você mandar mantê-los como estão.`}</p>
        <p className="text-xs text-muted mt-2">{tr`Vale o dia em que o destaque entrou no Zotero. Os que estão dentro de um PDF são sempre antigos, e continuam assim quando você os importa no Zotero, se a obra já estava aqui. Nada muda nos destaques, e a data pode ser trocada quando quiser.`}</p>
        <label className="label mt-4" htmlFor="leituras-novas">{tr`Primeiro dia das leituras novas`}</label>
        <input id="leituras-novas" data-first className="input" type="date" required max={today()} value={day} onChange={(e) => setDay(e.target.value)} />
        <ErrorNote>{error}</ErrorNote>
        <div className="flex gap-2 mt-4">
          <button className="btn btn-primary" disabled={busy || !day}>{busy ? tr`Separando…` : tr`Separar`}</button>
          {old.since && <button type="button" className="btn" disabled={busy} onClick={() => save(null)}>{tr`Não separar mais`}</button>}
        </div>
      </form>
    </Dialog>
  );
}
