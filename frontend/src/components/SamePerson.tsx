import { useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { IconButton } from '../icons';
import { tr } from '../lang';
import { times } from '../maps/shared';
import { announce } from '../sync';
import { Signed, yearLabel } from '../types';
import { Dialog, ErrorNote, Loading, useAction, useData, useSettled } from '../ui';

/** Of a surname alone nobody can say whose it is: the server refuses it too. */
export const isWhole = (name: string) => name.trim().includes(' ');

/** What follows from joining or separating two names, here and in the other windows. */
function useJoined() {
  const { refresh } = useShared();
  return async () => { announce({ what: 'people' }); await refresh(); };
}

/** The other names of somebody, each with what takes it off. */
export function Also({ names }: { names: string[] }) {
  const { busy, error, run } = useAction();
  const joined = useJoined();
  return (
    <>
      <ul aria-label={tr`Nomes juntados`}>
        {names.map((n) => (
          <li key={n} className="flex gap-2 items-baseline">
            <span className="text-muted">{tr`também como`}</span><span>{n}</span>
            <button className="link text-xs" disabled={busy} aria-label={tr`Separar ${n}`} onClick={() => run(async () => { await api.separatePeople(n); await joined(); })}>{tr`Separar##nomes`}</button>
          </li>
        ))}
      </ul>
      <ErrorNote>{error}</ErrorNote>
    </>
  );
}

/**
 * Says that two names are of one person (`services/same_people.py`). It is always the user who does, two names at a time, and after seeing the
 * works of each, as two people may have almost the same name.
 */
export function SamePerson({ name, onClose }: { name: string; onClose: () => void }) {
  const { people } = useShared();
  const { data, error } = useData(() => api.samePeople(name), [name, people]);
  const [other, setOther] = useState('');
  const [typed, setTyped] = useState('');
  const q = useSettled(typed.trim(), 250);
  const { data: found, error: failed } = useData(() => (q.length > 1 ? api.findPeople(q) : Promise.resolve([])), [q]);

  const pick = (people: { name: string; works: number }[], label: string) => (
    <ul className="card mt-1 max-h-72 overflow-y-auto" aria-label={label}>
      {people.map((p) => (
        <li key={p.name}><button className="row w-full text-left px-2 py-1.5 flex gap-3 items-baseline" onClick={() => setOther(p.name)}>
          <span className="flex-1">{p.name}</span><span className="text-xs text-muted">{p.works ? tr`citado em ${times(p.works, tr`obra`, tr`obras`)}` : tr`não é citado`}</span>
        </button></li>
      ))}
    </ul>
  );
  if (!data) return <Dialog title={tr`É a mesma pessoa`} onClose={onClose}><Loading error={error} /></Dialog>;
  return (
    <Dialog title={tr`É a mesma pessoa`} onClose={onClose} wide still>
      {other ? <Compared a={data.name} b={other} onBack={() => setOther('')} onDone={onClose} /> : (
        <div className="space-y-4">
          <div>
            <p className="font-semibold">{data.name}</p>
            {data.also.length > 0 && <Also names={data.also} />}
          </div>
          <p>{tr`Qual é o outro nome desta pessoa? Antes de juntar, você vê as obras de cada um.`}</p>
          {data.near.length > 0 && (
            <section>
              <h3 className="font-semibold">{tr`Nomes parecidos`}</h3>
              <p className="text-xs text-muted">{tr`Parecido não quer dizer que seja a mesma pessoa.`}</p>
              {pick(data.near, tr`Nomes parecidos`)}
            </section>
          )}
          <section>
            <input className="field" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={tr`Procure outro nome entre todos os autores`} aria-label={tr`Procurar outro nome`} />
            <ErrorNote>{failed}</ErrorNote>
            {found && q.length > 1 && typed.trim() === q && (() => {
              const others = found.filter((p) => p.name !== data.name && isWhole(p.name));
              return others.length ? pick(others, tr`Autores encontrados`) : <p className="text-muted p-2">{tr`Nenhum outro nome como esse.`}</p>;
            })()}
          </section>
        </div>
      )}
    </Dialog>
  );
}

function Compared({ a, b, onBack, onDone }: { a: string; b: string; onBack: () => void; onDone: () => void }) {
  const { data, error: failed } = useData(() => api.comparePeople(a, b), [a, b]);
  const [chosen, setChosen] = useState('');
  const { busy, error, run } = useAction();
  const joined = useJoined();
  if (!data) return <Loading error={failed} />;
  const names = [...data.a.names, ...data.b.names];
  const shown = chosen || a;
  return (
    <div className="space-y-4">
      <p>{tr`Veja se as obras podem ser da mesma pessoa. Dois autores diferentes podem ter quase o mesmo nome. Uma citação que só traz iniciais pode aparecer dos dois lados.`}</p>
      <div className="grid sm:grid-cols-2 gap-5">{[data.a, data.b].map((s) => <Side key={s.name} of={s} />)}</div>
      <fieldset>
        <legend className="font-semibold mb-1">{tr`Nome a mostrar`}</legend>
        {names.map((n) => <label key={n} className="flex gap-2 py-0.5"><input type="radio" name="shown" checked={shown === n} onChange={() => setChosen(n)} />{n}</label>)}
      </fieldset>
      <p className="text-xs text-muted">{tr`Vale para o nome inteiro, em todo o acervo, e também para as abreviações dele. Se só uma citação está no nome errado, por erro de leitura ou porque é de outra pessoa com o mesmo nome, corrija a citação no Leitor. Nada muda nas fichas nem no Zotero, e dá para separar depois.`}</p>
      <ErrorNote>{error}</ErrorNote>
      <div className="flex gap-2 justify-end">
        <button className="btn" onClick={onBack}>{tr`Voltar`}</button>
        <button className="btn btn-primary" disabled={busy} onClick={() => run(async () => { await api.joinPeople({ a, b, shown }); await joined(); onDone(); })}>{tr`É a mesma pessoa: juntar`}</button>
      </div>
    </div>
  );
}

function Side({ of }: { of: Signed }) {
  const more = of.all_cited - of.cited.length;
  return (
    <section className="min-w-0 break-words" aria-label={of.name}>
      <h3 className="font-semibold">{of.name}</h3>
      {of.names.length > 1 && <p className="text-xs text-muted">{tr`também como ${of.names.filter((n) => n !== of.name).join(', ')}`}</p>}
      <h4 className="text-xs text-muted mt-2">{tr`Obras no acervo`}</h4>
      {of.here.map((w) => <p key={w.id}>{w.title} ({yearLabel(w.year)})</p>)}
      {!of.here.length && <p>{tr`Nenhuma.`}</p>}
      <h4 className="text-xs text-muted mt-2">{of.citations ? tr`Obras citadas, com ${times(of.citations)} em ${times(of.works, tr`obra`, tr`obras`)}` : tr`Obras citadas`}</h4>
      <ul className="max-h-56 overflow-y-auto">{of.cited.map((w, i) => <li key={i}>{w.title || tr`Sem título`} {!!w.year && `(${w.year})`} <span className="text-muted">{w.citations}×</span></li>)}</ul>
      {more > 0 && <p className="text-xs text-muted">{more === 1 ? tr`e mais 1 obra` : tr`e mais ${more} obras`}</p>}
      {!of.cited.length && <p>{tr`Nenhuma.`}</p>}
    </section>
  );
}

/** Opens it, from a list of authors. */
export function SamePersonButton({ name, className }: { name: string; className?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <IconButton picture="join" name={tr`É a mesma pessoa…`} hint={tr`Junta “${name}” a outro nome do mesmo autor, ou separa`} className={className} onClick={() => setOpen(true)} />
      {open && <SamePerson name={name} onClose={() => setOpen(false)} />}
    </>
  );
}
