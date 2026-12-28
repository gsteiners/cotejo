import { useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { times } from '../maps/shared';
import type { SharedBoard, SharedBoards } from '../types';
import { ErrorNote, useAction, useData } from '../ui';

const STATES: Record<Exclude<SharedBoard['state'], '' | 'ask'>, string> = {
  came: tr`mudou em um aparelho`, goes: tr`mudou aqui`, both: tr`mudou aqui e em um aparelho`,
};

/** What became of the boards in the last synchronising, in words. */
export const boardsSaid = ({ made = 0, changed = 0, boards }: SharedBoards) => {
  const asks = boards.filter((b) => b.state === 'ask').length;
  return [
    made > 0 && `${times(made, tr`quadro novo posto no cofre`, tr`quadros novos postos no cofre`)}.`,
    changed > 0 && `${times(changed, tr`quadro do cofre mudou`, tr`quadros do cofre mudaram`)}.`,
    asks > 0 && tr`${times(asks, tr`quadro espera`, tr`quadros esperam`)} você decidir.`,
  ];
};
/** What did not work with them. */
export const boardsFailed = ({ error, failed = [] }: SharedBoards) => [error, ...failed.map((f) => (f.name ? `“${f.name}”: ${f.what}` : f.what))].filter(Boolean).join(' ');

/** The boards that go to the devices. They are only written in the vault by synchronising, or by answering what is asked here. */
export function TabletBoards({ turn }: { /** Changes when the devices may have been heard. */ turn: string }) {
  const { data, set } = useData(api.tabletBoards, [turn]);
  const { busy, error, run } = useAction();
  const [failed, setFailed] = useState('');
  if (!data?.ready || !data.boards.length) return null;
  const { boards } = data;
  const [asks, moved] = [boards.filter((b) => b.state === 'ask'), boards.filter((b) => b.state && b.state !== 'ask')];
  const choose = (key: string, keep: boolean) => run(async () => { const now = await api.chooseTabletBoard(key, keep); set(now); setFailed(boardsFailed(now)); });
  return (
    <section className="card p-4 mb-3">
      <h2 className="title">{tr`Quadros`} <span className="text-muted font-normal text-xs">{moved.length ? times(moved.length, tr`mudou`, tr`mudaram`) : tr`nenhum mudou`}</span></h2>
      <p className="text-xs text-muted mt-1">{tr`Os feitos no Cotejo ou no leitor. Sincronizar grava no cofre o que mudou nos aparelhos e leva a eles o que mudou aqui.`}</p>
      <ErrorNote>{error || failed}</ErrorNote>
      {asks.map((b) => (
        <div key={b.key} role="group" aria-label={b.name} className="border-t border-line py-2 mt-2">
          <p><b>{b.name}</b> {tr`não está mais no cofre, mas um aparelho o mudou sem saber disso.`}</p>
          <div className="flex flex-wrap gap-2 mt-2">
            <button className="btn btn-primary" disabled={busy} onClick={() => choose(b.key, true)} title={tr`Um arquivo novo na pasta das notas, com o que foi feito no aparelho`}>{tr`Pôr de volta no cofre`}</button>
            <button className="btn" disabled={busy} onClick={() => confirm(tr`Excluir “${b.name}” também dos aparelhos? O que foi feito neles se perde.`) && choose(b.key, false)}>{tr`Excluir dos aparelhos`}</button>
          </div>
        </div>
      ))}
      {boards.filter((b) => (b.state && b.state !== 'ask') || b.problem).map((b) => (
        <div key={b.key} className="border-t border-line py-2 mt-2">
          <span className="font-medium">{b.name}</span> <span className="text-xs text-muted">{b.gone ? tr`excluído aqui: vai sair dos aparelhos` : b.state && b.state !== 'ask' ? STATES[b.state] : ''}</span>
          <ErrorNote>{b.problem}</ErrorNote>
        </div>
      ))}
    </section>
  );
}
