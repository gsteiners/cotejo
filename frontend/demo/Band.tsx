import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { tr } from '../src/lang';
import { Dialog } from '../src/ui';
import type { ProgramHere } from './program';
import './demo.css';

const INSTALL = 'https://github.com/gsteiners/cotejo/releases/latest';

/** What is always said over the program: that the works are invented, and that nothing is kept. */
function Band({ here }: { here: ProgramHere }) {
  const [asking, setAsking] = useState(false);
  return (
    <div role="note" className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-1 text-xs bg-raised border-b border-line">
      <span className="mr-auto"><b>{tr`Demonstração, com obras inventadas.`}</b> {here.shared ? tr`O que você mudar some ao fechar ou recarregar a página.` : tr`O que você mudar some ao fechar ou recarregar a página. Neste navegador, cada aba é separada das outras.`}</span>
      <button className="link" onClick={() => setAsking(true)}>{tr`Recomeçar`}</button>
      <a className="link" href={INSTALL} target="_blank" rel="noreferrer">{tr`Instalar o Cotejo`}</a>
      {asking && (
        <Dialog title={tr`Recomeçar a demonstração`} onClose={() => setAsking(false)}>
          <p className="mb-3">{tr`Tudo volta a ser como era no começo, em todas as abas: as correções, os destaques e o que mais você fez aqui somem.`}</p>
          <button className="btn btn-primary mr-2" onClick={() => { location.hash = ''; here.startAgain(); if (!here.shared) location.reload(); }}>{tr`Recomeçar`}</button>
          <button className="btn" onClick={() => setAsking(false)}>{tr`Cancelar`}</button>
        </Dialog>
      )}
    </div>
  );
}

export const showBand = (at: HTMLElement, here: ProgramHere) => createRoot(at).render(<Band here={here} />);
