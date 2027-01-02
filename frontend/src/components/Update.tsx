import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { LOCALE, tr } from '../lang';
import { announce } from '../sync';
import type { Update } from '../types';
import { Dialog, Empty, ErrorNote, useAction } from '../ui';
import { unsaved } from './Quit';

const LATER = 'cotejo.versao-depois';
const DAYS = 7;
const HOUR = 3600 * 1000;

const mega = (bytes: number) => Math.max(1, Math.round(bytes / 1e6)).toLocaleString(LOCALE);

/**
 * What is known of a new version, asked again while the page is open: the program asks GitHub once a day at most, and only when it was installed from a package.
 * While it is brought or installed it is followed here, and not in the dialog, which may be closed: `onGone` is for when the package closes the program.
 */
export function useUpdate(onGone: () => void) {
  const [update, setUpdate] = useState<Update | null>(null);
  useEffect(() => {
    const ask = () => { api.update().then(setUpdate, () => {}); };
    ask();
    const timer = setInterval(ask, 6 * HOUR);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    if (update?.state !== 'downloading' && update?.state !== 'installing') return;
    const installing = update.state === 'installing';
    const gone = () => { announce({ what: 'closed' }); onGone(); };
    const timer = setTimeout(() => api.update().then(
      (now) => (installing && !now.state ? gone() : setUpdate(now)), // that is already the other program: one that could not be installed says `ready` again
      () => (installing ? gone() : setUpdate({ ...update })),
    ), 700);
    return () => clearTimeout(timer);
  }, [update]);
  return [update, setUpdate] as const;
}

/** One line under the header. “Agora não” hides that version for some days, in this browser; the settings go on showing it. */
export function UpdateNotice({ update, onOpen }: { update: Update | null; onOpen: () => void }) {
  const [later, setLater] = useState(() => localStorage.getItem(LATER) ?? '');
  if (!update?.version || !update.on) return null;
  const [version, until] = later.split(' ');
  if (version === update.version && Date.now() < Number(until)) return null;
  const wait = () => { const said = `${update.version} ${Date.now() + DAYS * 24 * HOUR}`; localStorage.setItem(LATER, said); setLater(said); };
  return (
    <p className="px-4 py-1.5 text-xs border-b border-line text-accent" role="status">
      {tr`Há uma versão nova do Cotejo, a ${update.version}.`}
      {update.problem && <span className="text-bad"> {update.problem}</span>}
      <button className="link ml-3" onClick={onOpen}>{tr`Ver e atualizar`}</button>
      <button className="link ml-3" onClick={wait} title={tr`O aviso volta em uma semana. Até lá, a versão nova fica em Configurações, Sobre o Cotejo.`}>{tr`Agora não`}</button>
    </p>
  );
}

/** Shows what is new and, on the click, brings it and installs it. While this is open nothing can be written in this window, so what was not saved is looked for when it opens. */
export function UpdateDialog({ update, linux, onUpdate, onClose }: { update: Update; linux: boolean; onUpdate: (u: Update) => void; onClose: () => void }) {
  const { busy, error, run } = useAction();
  const [doing, setDoing] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const wanted = useRef(false); // the click was given: it is installed as soon as it is here, if nothing would be lost
  useEffect(() => setOpen(unsaved()), []);
  const { state, version } = update;

  const install = (force: boolean) => run(async () => {
    wanted.current = false;
    const said = await api.installUpdate(force);
    setDoing(said.doing);
    onUpdate(said);
  });
  const begin = () => {
    wanted.current = true;
    return run(async () => onUpdate(await api.downloadUpdate()));
  };

  useEffect(() => { if (state === 'ready' && wanted.current) install(false); }, [state]);

  return (
    <Dialog title={tr`Atualizar o Cotejo`} onClose={onClose} firm>
      {!version ? <p>{tr`Este já é o Cotejo mais novo.`}</p> : (
        <>
          <p className="mb-3">{tr`Há uma versão nova, a ${version}. O seu acervo fica como está, com os destaques, os códigos e as correções.`}</p>
          {update.notes && (
            <div className="mb-3">
              <p className="label">{tr`O que mudou`}</p>
              <p className="whitespace-pre-line max-h-52 overflow-y-auto border border-line rounded p-2 text-sm select-text">{update.notes}</p>
            </div>
          )}
          <p className="mb-3 text-muted text-xs">
            {!update.able ? tr`Neste sistema, baixe-a e instale-a pela página das versões.`
              : linux ? tr`São ${mega(update.size)} MB. O Cotejo baixa a versão nova, confere se ela chegou inteira e pede ao sistema que a instale. O sistema pede a senha de administrador. Depois, o Cotejo fecha e abre de novo sozinho.`
              : tr`São ${mega(update.size)} MB. O Cotejo baixa a versão nova, confere se ela chegou inteira, fecha, instala-a e abre de novo sozinho.`}
            {' '}<a className="link" href={update.page} target="_blank" rel="noreferrer">{tr`Página desta versão`}</a>
          </p>
          {open && state !== 'installing' && <p className="mb-3 text-bad">{tr`Há um quadro ou um comentário aberto nesta janela com mudanças que ainda não foram salvas. Salve antes de atualizar.`}</p>}
          {doing.map((d) => <p key={d} className="mb-3 text-bad" role="status">{d}</p>)}
          {state === 'downloading' && (
            <div className="mb-3" role="status">
              <progress className="w-full my-1" value={update.total ? update.done : undefined} max={update.total || undefined} aria-label={tr`O que já foi baixado`} />
              <p className="text-xs text-muted">{tr`Baixando: ${mega(update.done)} de ${mega(update.total)} MB`}</p>
            </div>
          )}
          {state === 'installing' && (
            <div className="mb-3" role="status">
              <progress className="w-full my-1" aria-label={tr`Instalando`} />
              <p className="text-xs text-muted">{linux ? tr`Instalando. Escreva a senha de administrador na janela que o sistema abriu.` : tr`Instalando. O Cotejo vai fechar e abrir de novo.`}</p>
            </div>
          )}
          {state === 'shown' && <p className="mb-3" role="status">{tr`O pacote foi aberto no programa do seu sistema que os instala. Clique lá em instalar. O Cotejo será fechado, e depois é só abri-lo de novo.`}</p>}
          <ErrorNote>{error || update.problem}</ErrorNote>
          {update.able && state !== 'installing' && (
            <button className="btn btn-primary mr-2" disabled={busy || state === 'downloading'} onClick={() => (state === 'ready' ? install(doing.length > 0) : begin())}>
              {state === 'downloading' ? tr`Baixando…` : doing.length || open ? tr`Atualizar mesmo assim` : tr`Atualizar`}
            </button>
          )}
        </>
      )}
      {state !== 'installing' && <button className="btn" onClick={onClose}>{tr`Fechar`}</button>}
    </Dialog>
  );
}

/** What is left on the screen while the other version is put in. */
export const Updating = () => (
  <Empty title={tr`O Cotejo está sendo atualizado`}>
    <p>{tr`Em cerca de um minuto ele abre de novo, em outra aba, e você pode fechar esta. Se não abrir, abra-o pelo atalho.`}</p>
  </Empty>
);

/** In the settings: what there is, asking now, and whether it is asked each day. */
export function UpdateSettings({ version, update, onUpdate, onOpen }: { version: string; update: Update; onUpdate: (u: Update) => void; onOpen: () => void }) {
  const { busy, error, run } = useAction();
  if (!update.installed) return <p>{tr`Este Cotejo foi aberto do código-fonte, e é por lá que se atualiza.`}</p>;
  return (
    <div className="space-y-3">
      <p role="status">{update.version ? tr`Há uma versão nova, a ${update.version}.` : update.looked_at ? tr`A ${version} é a mais nova. Última procura: ${new Date(update.looked_at).toLocaleString(LOCALE, { dateStyle: 'short', timeStyle: 'short' })}.` : tr`O Cotejo ainda não procurou versões novas.`}</p>
      <ErrorNote>{error}</ErrorNote>
      {update.version && <button type="button" className="btn btn-primary mr-2" onClick={onOpen}>{tr`Ver e atualizar`}</button>}
      <button type="button" className="btn" disabled={busy} onClick={() => run(async () => onUpdate(await api.lookForUpdate()))}>{busy ? tr`Procurando…` : tr`Procurar agora`}</button>
      <label className="flex gap-2">
        <input type="checkbox" name="updates" value="1" defaultChecked={update.on} />
        <span>{tr`Procurar versões novas uma vez por dia`}<span className="block text-muted text-xs">{tr`O Cotejo pergunta ao GitHub qual é a última versão, e nada do seu acervo vai nessa pergunta. Se houver uma nova, ele avisa no alto da tela. Nada é baixado nem instalado sem o seu clique.`}</span></span>
      </label>
    </div>
  );
}
