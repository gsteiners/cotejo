import { useEffect, useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { announce } from '../sync';
import { Dialog, Empty, ErrorNote, useAction } from '../ui';

/** Whether this window has something that would be lost with the program closed, as a board or a comment: they say it to the browser when the page is to be left. */
export const unsaved = () => !dispatchEvent(new Event('beforeunload', { cancelable: true }));

/** Closes the program itself, which goes on when its page is closed. Only when it was not opened in a terminal. */
export function QuitDialog({ onClose, onQuit }: { onClose: () => void; onQuit: () => void }) {
  const { busy, error, run } = useAction();
  const [doing, setDoing] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(unsaved()), []);
  const quit = () => run(async () => {
    const said = await api.stopProgram(doing.length > 0);
    if (!said.stopping) return setDoing(said.doing);
    announce({ what: 'closed' });
    onQuit();
  });
  return (
    <Dialog title={tr`Encerrar o Cotejo`} onClose={onClose}>
      <p className="mb-3">{tr`Fechar esta aba não encerra o Cotejo: a leitura das obras, o OCR e o envio ao Zotero continuam. Para parar tudo, encerre-o aqui. O que faltar continua quando você o abrir de novo.`}</p>
      {open && <p className="mb-3 text-bad">{tr`Há um quadro ou um comentário aberto nesta janela com mudanças que ainda não foram salvas. Salve antes de encerrar.`}</p>}
      {doing.map((d) => <p key={d} className="mb-3 text-bad" role="status">{d}</p>)}
      <ErrorNote>{error}</ErrorNote>
      <button className="btn btn-primary mr-2" disabled={busy} onClick={quit}>{busy ? tr`Encerrando…` : doing.length || open ? tr`Encerrar mesmo assim` : tr`Encerrar`}</button>
      <button className="btn" disabled={busy} onClick={onClose}>{tr`Cancelar`}</button>
    </Dialog>
  );
}

const KNOWN = 'cotejo.fechar-aba';

/** Says, under the power button, that the program goes on without its page, until the user says that they know. Not when the tab is closed, as the browser shows only words of its own there, and would ask each time. */
export function TabNotice() {
  const [known, setKnown] = useState(() => localStorage.getItem(KNOWN) === '1');
  if (known) return null;
  return (
    <div role="status" className="card absolute z-30 top-full right-0 mt-2 w-72 p-3 shadow-lg border-accent text-sm">
      <p className="font-semibold mb-1">{tr`Fechar a aba não encerra o Cotejo`}</p>
      <p className="mb-2">{tr`Ele continua aberto, sem nenhuma janela. Quando terminar de usar, encerre-o no botão de desligar, logo acima.`}</p>
      <button className="btn btn-primary" onClick={() => { localStorage.setItem(KNOWN, '1'); setKnown(true); }}>{tr`Entendi`}</button>
    </div>
  );
}

/** What is left on the screen. */
export const Closed = () => (
  <Empty title={tr`O Cotejo foi encerrado`}>
    <p>{tr`Você pode fechar esta aba. Para voltar, abra o Cotejo pelo atalho.`}</p>
  </Empty>
);
