import '@fontsource-variable/bricolage-grotesque/opsz.css';
import '@fontsource-variable/geist';
import '@fontsource-variable/geist/wght-italic.css';
import '@fontsource-variable/source-serif-4/opsz.css';
import '@fontsource-variable/source-serif-4/opsz-italic.css';
import '../index.css';
import './saved.css';
import { createRoot } from 'react-dom/client';
import { Tips } from '../icons';
import { tr } from '../lang';
import { OneMap } from '../views/Maps';
import { answerFrom } from './api';
import { shareCodes } from './App';
import type { Kept } from './kept';
import { beginAt, useBack } from './route';
import { FRAMED, outside, stage } from './stage';

/** A map taken away as a page: see `kept.ts`. */
function Saved({ kept, framed }: { kept: Kept; framed: boolean }) {
  const back = useBack();
  return (
    <div className="p-4 max-w-[1800px] mx-auto">
      {(!framed || back || kept.about.length > 0) && (
        <header className="flex flex-wrap items-baseline gap-x-4 gap-y-1 mb-4">
          {!framed && <h1 className="title">{kept.title}</h1>}
          <p className="flex-1 text-xs text-muted">{kept.about.join(' · ')}</p>
          {back && <button className="btn" onClick={back}>{tr`Voltar`}</button>}
        </header>
      )}
      <OneMap map={kept.map} />
      {!framed && <footer className="mt-6 text-xs text-muted">{tr`Feito com o Cotejo em ${kept.at}.`}</footer>}
      <Tips />
    </div>
  );
}

/** After a click here the keys, and the remote of who is speaking, come to this page: they go on turning the slides, which revealjs lets one ask for. */
const TURNS: Record<string, string> = { PageDown: 'next', ArrowRight: 'next', PageUp: 'prev', ArrowLeft: 'prev' };
function turn(e: KeyboardEvent) {
  const method = TURNS[e.key];
  if (!method || e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || (e.target as Element).closest('input, select, textarea, dialog')) return;
  outside().postMessage(JSON.stringify({ method }), '*');
}

async function open() {
  if (FRAMED) document.documentElement.dataset.framed = '';
  if (stage()) return;
  const packed = Uint8Array.from(atob(document.getElementById('kept')!.textContent!.trim()), (c) => c.charCodeAt(0));
  const kept: Kept = await new Response(new Blob([packed]).stream().pipeThrough(new DecompressionStream('gzip'))).json();
  if (FRAMED) addEventListener('keydown', turn);
  answerFrom(kept);
  shareCodes(kept.codes);
  beginAt(kept.map, kept.params);
  createRoot(document.getElementById('root')!).render(<Saved kept={kept} framed={FRAMED} />);
}
open();
