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

const KEPT = 'cotejo.tamanho';
/** The sizes of the window of the map, as `stage.ts` reads them. Without one, the map is arranged in the place that there is. */
const SIZES = { '': tr`Livre: o mapa se arruma no espaço que houver`, '1600x900': tr`Slide 16:9 (1600 × 900)`, '1280x720': tr`Slide 16:9, com tudo maior (1280 × 720)`, '1200x900': tr`Slide 4:3 (1200 × 900)` };
const [LEAST, MOST] = [320, 4000];

/** Takes away the map that is open as a page that works alone: in the browser, or inside a slide. */
export function SaveHtml({ map, title }: { map: string; title: string }) {
  const [open, setOpen] = useState(false);
  const [texts, setTexts] = useState(true);
  const [size, setSize] = useState(() => localStorage.getItem(KEPT) ?? '');
  const [other, setOther] = useState(() => !Object.hasOwn(SIZES, size));
  const resize = (to: string) => { localStorage.setItem(KEPT, to); setSize(to); };
  const sides = size.split('x');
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
            if (size && (sides.length !== 2 || sides.some((n) => !/^\d+$/.test(n) || Number(n) < LEAST || Number(n) > MOST))) throw new Error(tr`A largura e a altura vão de ${LEAST} a ${MOST}.`);
            const kept = await gather(map, title, params, scope, { texts, codes, collections }, setAt);
            const page = await write(kept, theme, size);
            const name = `${fileName([title, kept.about[0] ?? ''].join(' ')).slice(0, 80).replace(/-$/, '')}.html`;
            saveFile(name, page);
            setDone({ name, size: page.size });
          })}>
          <p className="mb-4">{tr`Um arquivo só, que abre sem o Cotejo e sem internet, com o mapa como está aqui: aponte e clique para ver os detalhes. Os filtros ficam como estão agora. Dentro de um slide, o fundo é o do slide.`}</p>
          <fieldset className="mb-4" disabled={busy}>
            <label className="label" htmlFor="tamanho">{tr`Tamanho da janela do mapa`}</label>
            <div className="flex flex-wrap items-center gap-2">
              <select id="tamanho" className="input" value={other ? 'outro' : size} onChange={(e) => { const to = e.target.value; setOther(to === 'outro'); resize(to !== 'outro' ? to : size || '1600x900'); }}>
                {Object.entries(SIZES).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
                <option value="outro">{tr`Outro tamanho…`}</option>
              </select>
              {other && [tr`Largura`, tr`Altura`].map((name, i) => (
                <label key={name} className="flex items-center gap-1.5">{name}<input className="input w-20" type="number" min={LEAST} max={MOST} value={sides[i] ?? ''} onChange={(e) => resize(i ? `${sides[0]}x${e.target.value}` : `${e.target.value}x${sides[1] ?? ''}`)} /></label>
              ))}
            </div>
            <p className="mt-1.5 text-xs text-muted">{size ? tr`O mapa é montado nesse tamanho, e aumenta ou diminui inteiro com o quadro em que estiver, como uma imagem. O que não couber aparece ao rolar.` : tr`Em um quadro que não deixa a página rolar, parte do mapa pode ficar de fora: escolha então o tamanho do slide.`}</p>
          </fieldset>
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
