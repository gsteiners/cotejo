import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api } from './api';
import { Closed, QuitDialog, TabNotice, unsaved } from './components/Quit';
import { HelpDialog } from './components/HelpDialog';
import { ImportDialog } from './components/ImportDialog';
import { SettingsDialog, SettingsPart } from './components/SettingsDialog';
import { UpdateDialog, UpdateNotice, Updating, useUpdate } from './components/Update';
import { keepFocus, useFocusKey } from './focus';
import { IconButton, Tips, named } from './icons';
import { LOCALE, keepLanguage, tr } from './lang';
import { CollectionOptions } from './maps/shared';
import { Alone, keepSize, openInMain, openOutside, useWindowed } from './popout';
import { Area, go, goInPlace, href, useRoute } from './route';
import { announce, findReader, useChanges } from './sync';
import { figuresChanged } from './reader/Captioned';
import type { AiProgress, Bootstrap, CodeTree, Collection, Outbox, Program, Reading, Rescans } from './types';
import { Empty, Loading, useData } from './ui';
import { BadPages } from './views/BadPages';
import { CheckText } from './views/CheckText';
import { CitedWorks } from './views/CitedWorks';
import { Codes } from './views/Codes';
import { Library } from './views/Library';
import { Maps } from './views/Maps';
import { Maxqda } from './views/Maxqda';
import { TabletBooks } from './views/Tablet';
import { Reader } from './views/Reader';
import { Thesis } from './views/Thesis';
import { Zotero } from './views/Zotero';

const AREAS: Record<Area, string> = { biblioteca: tr`Biblioteca`, leitor: tr`Leitor`, codigos: tr`Códigos`, mapas: tr`Mapas`, dissertacao: tr`Dissertação` };

/** The areas whose screens take the collection from the address (`colecao`) before taking the focus. */
const FILTERED: Area[] = ['codigos', 'mapas', 'dissertacao'];

interface Shared extends Bootstrap {
  refresh: () => Promise<void>;
  /** Null while it is not known. */
  program: Program | null;
  /** The collection the library is limited to, or null for all of it. A screen that shows works must follow it, or say why not: see `useCollection`. */
  focus: Collection | null;
  setFocus: (key: string) => void;
  reading: Reading | null;
  /** Call after anything that may put files in the reading queue; it is followed until it empties. */
  watchReading: (state?: Reading) => void;
  /** The language model reading the notes; followed while it works. */
  review: AiProgress | null;
  /** To be called after a work is read at once: one that was already read does not change the count of `reading`. */
  watchReview: (state?: AiProgress) => void;
  /** The highlights that Zotero has not received; followed until there are none. Call `watchOutbox` after changing one: the other windows are told too. */
  outbox: Outbox | null;
  watchOutbox: (state?: Outbox) => void;
  /** The tree of codes. Call `watchCodes` after changing the codes of a highlight: the other windows are told too. */
  codes: CodeTree | null;
  watchCodes: (state?: CodeTree) => void;
  /** Call after asking for the PDF of a work to be exchanged in Zotero, or brought back: it is followed until it ends, whatever the screen is by then. */
  watchExchange: (state?: Rescans) => void;
  /** How many ended since the program opened: whoever shows a work or its pages reads them again when it changes. */
  exchanged: number;
  openSettings: (at?: SettingsPart) => void;
}
const SharedContext = createContext<Shared>(null!);
/** Totals, authors and reading sets, shared by every screen. Call `refresh` after changing any of them. */
export const useShared = () => useContext(SharedContext);

function outboxLabel({ waiting, codes, notes, stuck, state }: Outbox) {
  if (notes.stuck.length && !stuck.length) return notes.stuck.length === 1 ? tr`1 nota de leitura para você resolver` : tr`${notes.stuck.length} notas de leitura para você resolver`;
  if (stuck.length) return stuck.length === 1 ? tr`1 destaque para você resolver` : tr`${stuck.length} destaques para você resolver`;
  const n = !waiting && codes ? tr`Mudanças nos códigos` : !waiting ? (notes.waiting === 1 ? tr`1 nota de leitura` : tr`${notes.waiting} notas de leitura`) : waiting === 1 ? tr`1 destaque` : tr`${waiting} destaques`;
  if (state === 'ready') return tr`Enviando ${n.toLowerCase()} ao Zotero`;
  if (state === 'closed') return tr`${n} para enviar quando o Zotero abrir`;
  return tr`${n} sem enviar: o Zotero precisa de você`;
}

/** What is on its way to Zotero, where the user solves what stopped. A note goes a little after each pause in the writing, which is only told if it stops. */
const OutboxNote = ({ outbox, className = '' }: { outbox: Outbox | null; className?: string }) => (outbox && (outbox.waiting || outbox.codes || outbox.stuck.length || outbox.notes.stuck.length || (outbox.notes.waiting && outbox.state !== 'ready')) ? (
  <a className={`text-xs mr-3 ${className} ${outbox.stuck.length || outbox.notes.stuck.length || !['ready', 'closed'].includes(outbox.state) ? 'text-bad' : 'text-muted'}`} href={href('biblioteca', 'zotero')} title={[outboxLabel(outbox), outbox.message].filter(Boolean).join('. ')}>{outboxLabel(outbox)}</a>
) : null);

const HelpButton = ({ onClick, className = '' }: { onClick: () => void; className?: string }) => (
  <button className={`btn btn-icon ${className}`} {...named(tr`Ajuda (tecla ?)`, tr`O que é cada ícone, e os atalhos do teclado`)} onClick={onClick}>?</button>
);

/** One area alone, in a window beside the Reader. */
function AreaWindow({ area, outbox, onHelp }: { area: Alone; outbox: Outbox | null; onHelp: () => void }) {
  const { id, params } = useRoute();
  const { refresh } = useShared();
  useEffect(() => {
    const keep = () => keepSize(area);
    document.title = tr`${AREAS[area]} · Cotejo`;
    addEventListener('pagehide', keep);
    return () => { document.title = 'Cotejo'; removeEventListener('pagehide', keep); };
  }, [area]);
  useEffect(() => { findReader(); }, []); // the Readers that are already open say so, for the first click
  // What was corrected in the Reader is not in the numbers that are here. They are only read again when asked, as something may be being written.
  const [old, setOld] = useState(false);
  const [turn, setTurn] = useState(0);
  useChanges(({ what }) => { if (area !== 'codigos' && ['citations', 'marks', 'text', 'people'].includes(what)) setOld(true); });
  useEffect(() => setOld(false), [id]);
  const update = async () => { await refresh(); setOld(false); setTurn(turn + 1); };
  return (
    <div className="h-screen flex flex-col" onClick={openOutside}>
      <header className="flex items-center px-3 py-1.5 border-b border-line">
        <span className="font-semibold mr-auto">{AREAS[area]}</span>
        <OutboxNote outbox={outbox} className="ml-3 min-w-0 truncate" />
        {old && <button className="link text-xs shrink-0 mr-3" title={tr`Houve mudanças em outra janela depois que esta tela foi aberta`} onClick={update}>{tr`Atualizar`}</button>}
        <a className="link text-xs shrink-0" onClick={(e) => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); openInMain(e.currentTarget.getAttribute('href')!); }} href={href(area, id, { ...Object.fromEntries(params), janela: null, ...(area === 'codigos' && { ver: null }) })} title={tr`Esta tela na janela de onde esta foi aberta, com o resto do programa`}>{tr`Abrir no Cotejo ↗`}</a>
        <HelpButton onClick={onHelp} className="ml-3" />
      </header>
      <main key={turn} className="flex-1 min-h-0 overflow-y-auto">{area === 'codigos' ? <Codes windowed /> : area === 'mapas' ? <Maps /> : <Thesis />}</main>
    </div>
  );
}

const exchangingIn = (s: Rescans) => Object.entries(s.exchanges).filter(([, x]) => x.running).map(([work]) => work);

export default function App() {
  const { area, id, params } = useRoute();
  const windowed = useWindowed();
  const focusKey = useFocusKey();
  const { data, error, reload } = useData(() => api.bootstrap(focusKey), [focusKey]);
  useEffect(() => { if (data) keepLanguage(data.language ?? 'pt'); }, [data]);
  const { data: program } = useData(api.program, []);
  const [closed, setClosed] = useState<'' | 'yes' | 'unsaved' | 'update'>('');
  const [dialog, setDialog] = useState<'import' | 'settings' | 'help' | 'quit' | 'update' | null>(null);
  const [update, setUpdate] = useUpdate(() => setClosed('update'));
  const [settingsAt, setSettingsAt] = useState<SettingsPart>();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest?.('.excalidraw')) return; // the board of the Reader has its own
      if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault();
        if (windowed === 'codigos') return document.getElementById('procurar-codigo')?.focus();
        if (windowed) return void openInMain(href('biblioteca'));
        const field = () => document.getElementById('busca') as HTMLInputElement | null;
        if (!field()) go('biblioteca');
        setTimeout(() => { field()?.focus(); field()?.select(); }, 50);
      }
      // Whatever is held with it: in some keyboards the question mark takes Shift, in others AltGr.
      if (e.key === '?' && !document.querySelector('dialog[open]') && !(e.target as HTMLElement).closest('input:not([type=checkbox]), textarea, select, [contenteditable=true]')) {
        e.preventDefault();
        setDialog('help');
      }
    };
    addEventListener('keydown', onKey);
    return () => removeEventListener('keydown', onKey);
  }, [windowed]);

  const [reading, setReading] = useState<Reading | null>(null);
  const watchReading = useCallback((state?: Reading) => { (state ? Promise.resolve(state) : api.reading()).then(setReading, () => {}); }, []);
  useEffect(watchReading, [watchReading]);
  useEffect(() => {
    if (!reading?.waiting || (reading.paused && !reading.reading)) return;
    const timer = setTimeout(() => api.reading().then(setReading, () => setReading({ ...reading })), 1500);
    return () => clearTimeout(timer);
  }, [reading]);
  // Each file read changes the totals, the authors and the lists.
  useEffect(() => { if (reading) reload(); }, [reading?.read]);

  const [review, setReview] = useState<AiProgress | null>(null);
  const watchReview = useCallback((state?: AiProgress) => { (state ? Promise.resolve(state) : api.ai()).then(setReview, () => {}); }, []);
  useEffect(() => watchReview(), [watchReview, reading?.read]);
  useEffect(() => {
    if (!review?.waiting || review.problem) return; // the notes may be there a moment before the model starts
    const timer = setTimeout(() => api.ai().then(setReview, () => setReview({ ...review })), 4000);
    return () => clearTimeout(timer);
  }, [review]);

  const [outbox, setOutbox] = useState<Outbox | null>(null);
  const loadOutbox = useCallback((state?: Outbox) => { (state ? Promise.resolve(state) : api.outbox()).then(setOutbox, () => {}); }, []);
  const watchOutbox = useCallback((state?: Outbox) => { loadOutbox(state); announce({ what: 'outbox' }); }, [loadOutbox]);
  useEffect(() => loadOutbox(), [loadOutbox]);
  useEffect(() => {
    if (!outbox?.waiting && !outbox?.codes && !outbox?.notes.waiting) return;
    const timer = setTimeout(() => api.outbox().then(setOutbox, () => setOutbox({ ...outbox })), outbox.state === 'ready' ? 1500 : 8000);
    return () => clearTimeout(timer);
  }, [outbox]);

  const [codes, setCodes] = useState<CodeTree | null>(null);
  const loadCodes = useCallback((state?: CodeTree) => { (state ? Promise.resolve(state) : api.codes()).then(setCodes, () => {}); }, []);
  const watchCodes = useCallback((state?: CodeTree) => { loadCodes(state); announce({ what: 'codes' }); }, [loadCodes]);
  useEffect(() => loadCodes(), [loadCodes]);
  useChanges(({ what }) => { if (what === 'closed') setClosed(unsaved() ? 'unsaved' : 'yes'); else if (what === 'codes') loadCodes(); else if (what === 'outbox') loadOutbox(); else if (what === 'currents' || what === 'people' && !windowed) reload(); });

  const [exchanging, setExchanging] = useState<string[]>([]);
  const [exchanged, setExchanged] = useState(0);
  const watchExchange = useCallback((state?: Rescans) => { (state ? Promise.resolve(state) : api.rescans()).then((s) => setExchanging(exchangingIn(s)), () => {}); }, []);
  useEffect(() => watchExchange(), [watchExchange]); // one that stopped halfway goes on when the program opens
  useEffect(() => {
    if (!exchanging.length) return;
    const timer = setTimeout(() => api.rescans().then((s) => {
      const left = exchangingIn(s), ended = exchanging.filter((w) => !left.includes(w));
      setExchanging(left);
      if (!ended.length) return;
      // The work was read again over another text: its pages, citations, figures and highlights, here and in the other windows.
      for (const w of ended) { announce({ what: 'text', work: Number(w) }); announce({ what: 'marks', work: Number(w) }); }
      announce({ what: 'citations' });
      figuresChanged();
      setExchanged((n) => n + 1);
      reload();
      watchReading();
      watchReview();
      watchOutbox();
    }, () => setExchanging([...exchanging])), 1500);
    return () => clearTimeout(timer);
  }, [exchanging, reload, watchReading, watchReview, watchOutbox]);

  if (closed === 'yes') return <Closed />;
  if (closed === 'update') return <Updating />;
  const inZotero = area === 'biblioteca' && id === 'zotero';
  if (!data) return <Loading error={error} />;
  // A collection that is no longer here limits nothing.
  const focus = data.collections.find((c) => c.key === focusKey) ?? null;
  const setFocus = (key: string) => {
    keepFocus(key);
    // The screen in front must follow, even if it was showing another collection.
    if (FILTERED.includes(area) && params.has('colecao')) goInPlace(area, id, { ...Object.fromEntries(params), colecao: null, s: null });
  };
  const inFocus = focus && data.in_focus?.key === focus.key ? data.in_focus : null;
  const { works, citations } = inFocus ?? data.counts;
  return (
    <SharedContext.Provider value={{ ...data, program, focus, setFocus, refresh: reload, reading, watchReading, review, watchReview, outbox, watchOutbox, codes, watchCodes, watchExchange, exchanged, openSettings: (at) => { setSettingsAt(at); setDialog('settings'); } }}>
      {windowed ? <AreaWindow key={windowed} area={windowed} outbox={outbox} onHelp={() => setDialog('help')} /> : <div className="h-screen flex flex-col">
        <header className="flex items-center gap-1 px-4 py-2 border-b border-line">
          <span className="title mr-4 flex items-center gap-2 !text-xl !font-bold"><img src="/icon-192.png" alt="" className="w-6 h-6 shrink-0" />Cotejo</span>
          <nav className="flex gap-1">
            {(Object.keys(AREAS) as Area[]).map((a) => (
              <a key={a} href={href(a)} className="tab" aria-selected={a === area} aria-current={a === area ? 'page' : undefined}>{AREAS[a]}</a>
            ))}
          </nav>
          {data.collections.length > 0 && (
            <select className={`input ml-auto mr-2 w-44 min-w-24 truncate ${focus ? 'border-accent text-accent' : ''}`} aria-label={tr`Foco do acervo`} value={focus?.key ?? ''} onChange={(e) => setFocus(e.target.value)}
              title={tr`${focus ? tr`Foco em “${focus.name}”. ` : ''}A coleção do Zotero que aparece na Biblioteca, nos Códigos, nos Mapas e nas buscas da Dissertação. O Leitor abre qualquer obra.`}>
              <option value="">{tr`Todo o acervo`}</option>
              <CollectionOptions />
            </select>
          )}
          <span className={`text-xs text-muted mr-3 whitespace-nowrap ${data.collections.length ? '' : 'ml-auto'}`} title={tr`${works} obras e ${citations} citações${inFocus ? tr`. Em todo o acervo: ${data.counts.works} obras e ${data.counts.citations} citações` : ''}`}>
            {works}{inFocus && tr` de ${data.counts.works}`} {data.counts.works === 1 ? tr`obra` : tr`obras`}<span className="max-[1150px]:hidden"> {tr`· ${citations} citações`}</span>
          </span>
          {!!reading?.waiting && (
            <a className="text-xs text-accent mr-3" href={href('biblioteca', 'zotero')}>
              {tr`${reading.paused ? tr`Leitura em pausa` : tr`Lendo obras`}: faltam ${reading.waiting}`}
            </a>
          )}
          {!!review?.waiting && (review.problem ? (
            <span className="text-xs mr-3 text-bad">{tr`A revisão pela IA parou. ${review.problem}`} <button className="link" onClick={() => api.startAi().then(watchReview, () => {})}>{tr`Tentar de novo`}</button></span>
          ) : <span className="text-xs text-accent mr-3">{tr`IA revisando: faltam ${review.waiting.toLocaleString(LOCALE)} notas`}</span>)}
          <OutboxNote outbox={outbox} />
          <a className="btn btn-primary" href={href('biblioteca', 'zotero')}>Zotero</a>
          <IconButton picture="bring" name={tr`Importar`} hint={tr`Um PDF ou um arquivo BibTeX, sem passar pelo Zotero`} onClick={() => setDialog('import')} />
          <IconButton picture="settings" name={tr`Configurações`} onClick={() => setDialog('settings')} />
          {program?.closable && (
            <span className="relative flex">
              <IconButton picture="power" name={tr`Encerrar o Cotejo`} hint={tr`Fechar a aba não o encerra`} onClick={() => setDialog('quit')} />
              <TabNotice />
            </span>
          )}
          <HelpButton onClick={() => setDialog('help')} />
        </header>
        <UpdateNotice update={update} onOpen={() => setDialog('update')} />
        {closed && <p className="px-4 py-1.5 text-xs border-b border-line text-bad" role="status">{tr`O Cotejo foi encerrado em outra janela, e há mudanças aqui que não foram salvas. Abra-o pelo atalho e salve nesta janela, sem a fechar.`}</p>}
        {program?.lost_port && <p className="px-4 py-1.5 text-xs border-b border-line text-bad" role="status">{tr`Outro programa está usando o endereço do Cotejo neste computador (porta ${program.lost_port}), e hoje ele abriu em outro. Tudo funciona aqui, mas os links guardados nos seus quadros e notas só abrem quando aquele programa for fechado e o Cotejo, aberto de novo.`}</p>}
        {data.outdated !== false && <p className="px-4 py-1.5 text-xs border-b border-line text-bad" role="status">{program?.closable ? tr`O Cotejo foi atualizado, mas o que está aberto ainda é o de antes. Encerre-o e abra-o de novo.` : tr`O Cotejo foi atualizado, mas o que está aberto ainda é o de antes. Feche a janela em que ele roda, ou aperte Ctrl+C nela, e abra-o de novo.`}</p>}
        <main className="flex-1 min-h-0 overflow-y-auto">
          {inZotero ? <Zotero /> : !data.counts.works && area !== 'dissertacao' ? (
            <Empty title={tr`Seu acervo está vazio`}>
              <p className="mb-4">{tr`Traga obras do seu Zotero, com os dados e os PDFs de lá, ou importe um PDF ou um arquivo BibTeX.`}</p>
              <a className="btn btn-primary mr-2" href={href('biblioteca', 'zotero')}>{tr`Escolher no Zotero`}</a>
              <button className="btn" onClick={() => setDialog('import')}>{tr`Importar arquivo`}</button>
            </Empty>
          ) : area === 'leitor' ? <Reader /> : area === 'codigos' ? <Codes /> : area === 'mapas' ? <Maps /> : area === 'dissertacao' ? <Thesis /> : id === 'citadas' ? <CitedWorks /> : id === 'maxqda' ? <Maxqda /> : id === 'texto' ? <CheckText /> : id === 'paginas' ? <BadPages /> : id === 'tablet' ? <TabletBooks /> : <Library />}
        </main>
      </div>}
      {dialog === 'import' && <ImportDialog onClose={() => setDialog(null)} />}
      {dialog === 'settings' && <SettingsDialog at={settingsAt} update={update} onUpdate={setUpdate} onUpdating={() => setDialog('update')} onClose={() => { setDialog(null); setSettingsAt(undefined); }} />}
      {dialog === 'quit' && <QuitDialog onClose={() => setDialog(null)} onQuit={() => setClosed('yes')} />}
      {dialog === 'update' && update && <UpdateDialog update={update} linux={data.system === 'linux'} onUpdate={setUpdate} onClose={() => setDialog(null)} />}
      <Tips />
      {dialog === 'help' && <HelpDialog area={area} onClose={() => setDialog(null)} />}
    </SharedContext.Provider>
  );
}
