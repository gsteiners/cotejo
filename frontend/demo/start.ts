import { keepLanguage, language, theme } from './kept';
import { type ProgramHere, type Said, begin } from './program';

/** Opens the program in the browser, saying how much is left, and then the same interface that the installed one has. */
const root = document.documentElement;
const asked = new URLSearchParams(location.search).get('lang');
const isEnglish = (asked ?? language() ?? navigator.language).slice(0, 2).toLowerCase() !== 'pt';
// The interface is not here yet, and with it the English of its texts.
const say = (pt: string, en: string) => (isEnglish ? en : pt);

root.lang = isEnglish ? 'en' : 'pt-BR';
root.dataset.theme = theme() ?? 'azul';
keepLanguage(isEnglish ? 'en' : 'pt');
if (asked) history.replaceState(null, '', location.pathname + location.hash); // or the one that is chosen in the settings would not count
const other = document.getElementById('other') as HTMLAnchorElement;
Object.assign(other, { href: `?lang=${isEnglish ? 'pt' : 'en'}${location.hash}`, textContent: isEnglish ? 'Em português' : 'In English' });
if (!location.hash) history.replaceState(null, '', root.dataset[isEnglish ? 'en' : 'pt']);

const bar = document.getElementById('bar')!;
const progress = bar.querySelector('progress')!;
const status = bar.querySelector('p')!;

function show(said: Said) {
  if ('step' in said) {
    // Bringing it is nearly all of the first visit, and none of the next ones.
    progress.value = said.step === 'bring' ? 70 * said.done! : said.step === 'python' ? 72 : 88;
    status.textContent = said.step === 'bring' ? say(`Baixando o programa: ${Math.round(100 * said.done!)}%`, `Downloading the program: ${Math.round(100 * said.done!)}%`)
      : said.step === 'python' ? say('Abrindo o Python…', 'Opening Python…') : say('Abrindo o acervo…', 'Opening the library…');
  }
}

function fail(why: string) {
  progress.hidden = true;
  status.className = 'wrong';
  status.textContent = why === 'service worker'
    ? say('Este navegador não deixa a demonstração funcionar. Em uma janela anônima ou privada, tente em uma janela comum.', 'This browser does not let the demonstration run. If this is a private window, try an ordinary one.')
    : say(`A demonstração não abriu. Recarregue a página, ou tente com o Edge, o Chrome ou o Firefox. (${why})`, `The demonstration did not open. Reload the page, or try Edge, Chrome or Firefox. (${why})`);
}

async function open() {
  bar.hidden = false;
  document.getElementById('small')!.remove();
  let here!: ProgramHere;
  try {
    await new Promise<void>((go, stop) => {
      begin(isEnglish ? 'en' : 'pt', (said) => { show(said); if ('ready' in said) go(); else if ('problem' in said) stop(new Error(said.problem)); }).then((h) => { here = h; }, stop);
    });
  } catch (e) {
    return fail((e as Error).message);
  }
  await import('../src/main');
  const { showBand } = await import('./Band');
  document.getElementById('wait')!.remove();
  document.querySelector('link[href$="wait.css"]')!.remove();
  root.dataset.open = '';
  showBand(document.getElementById('band')!, here);
}

const small = document.getElementById('small')!;
if (getComputedStyle(small).display === 'none') open();
else small.querySelector('button')!.addEventListener('click', open);
