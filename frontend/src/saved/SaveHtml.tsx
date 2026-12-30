import { useState } from 'react';
import { useShared } from '../App';
import { SaveDialog } from '../components/SaveAs';
import { LOCALE, tr } from '../lang';
import { useScope } from '../maps/shared';
import { useRoute } from '../route';
import { ErrorNote, fileName, saveFile, useAction } from '../ui';
import { gather, Progress } from './gather';
import { write } from './write';

const code = 'block mt-1.5 px-2 py-1.5 bg-raised rounded select-all break-all';

/** Takes away the map that is open as a page that works alone: in the browser, or inside a slide. */
export function SaveHtml({ map, title }: { map: string; title: string }) {
  const [open, setOpen] = useState(false);
  const [texts, setTexts] = useState(true);
  const [at, setAt] = useState<Progress | null>(null);
  const [done, setDone] = useState<{ name: string; size: number } | null>(null);
  const { codes, collections } = useShared();
  const { params } = useRoute();
  const scope = useScope();
  const { busy, error, run, clear } = useAction();
  const start = () => { setDone(null); setAt(null); clear(); setOpen(true); };
  const file = done?.name ?? 'mapa.html';
  // `data-external`, or `embed-resources` puts the page in an address too long for the browser, and nothing appears.
  const examples = [`<iframe class="r-stretch" data-external="1" src="${file}"></iframe>`, `## {background-iframe="${file}" background-interactive="true"}`];
  return (
    <>
      <button className="btn" title={tr`Este mapa em um arquivo que abre no navegador, ou em um slide, sem o Cotejo`} onClick={start}>{tr`Exportar HTML`}</button>
      {open && (
        <SaveDialog title={tr`Exportar HTML`} label={busy ? tr`Juntando…` : tr`Exportar`} busy={busy} onClose={() => setOpen(false)}
          onSave={(theme) => run(async () => {
            setDone(null);
            const kept = await gather(map, title, params, scope, { texts, codes, collections }, setAt);
            const page = await write(kept, theme);
            const name = `${fileName([title, kept.about[0] ?? ''].join(' ')).slice(0, 80).replace(/-$/, '')}.html`;
            saveFile(name, page);
            setDone({ name, size: page.size });
          })}>
          <p className="mb-4">{tr`Um arquivo só, que abre sem o Cotejo e sem internet, com o mapa como está aqui: aponte e clique para ver os detalhes. Os filtros ficam como estão agora. Dentro de um slide, o fundo é o do slide.`}</p>
          <label className="flex gap-2"><input type="checkbox" className="self-start mt-1" disabled={busy} checked={texts} onChange={(e) => setTexts(e.target.checked)} /><span>{tr`Com os trechos das obras e os seus comentários`}<span className="block text-xs text-muted">{tr`Se for publicar a apresentação, lembre que eles vão junto e que qualquer pessoa poderá lê-los. Sem eles ficam os números, as páginas e o que é citado.`}</span></span></label>
          <div className="my-4 text-xs text-muted border-t border-line pt-3">
            <p>{tr`Em uma apresentação do Quarto (revealjs), deixe o arquivo na pasta dela e escreva no slide:`}</p>
            <code className={code}>{examples[0]}</code>
            <p className="mt-3">{tr`Ou, para o mapa ocupar o slide inteiro:`}</p>
            <code className={code}>{examples[1]}</code>
            <p className="mt-3">{tr`Mesmo com embed-resources, o arquivo do mapa vai junto com o da apresentação.`}</p>
          </div>
          <p role="status" className="text-xs mb-3">{busy ? (at ? tr`Juntando o que aparece ao clicar: ${at.done} de ${at.all}` : tr`Juntando…`) : done && tr`Salvo: ${done.name}, com ${(done.size / 1e6).toLocaleString(LOCALE, { maximumFractionDigits: 1 })} MB.`}</p>
          <ErrorNote>{error}</ErrorNote>
        </SaveDialog>
      )}
    </>
  );
}
