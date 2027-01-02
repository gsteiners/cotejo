import { FormEvent, useLayoutEffect, useRef, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { LANG, keepLanguage, tr } from '../lang';
import { keepTheme, PROGRAM_THEMES, ProgramTheme, useTheme } from '../theme';
import { LANGUAGES, Settings, Update } from '../types';
import { Originals } from '../views/Exchange';
import { Dialog, ErrorNote, Fold, Loading, useAction, useData } from '../ui';
import { AiModels, TRANSLATES, keysOf, nameOf, servicesOf } from './AiModels';
import { UpdateSettings } from './Update';

const HOME_PAGE = 'https://github.com/gsteiners/cotejo';

/** How it calls the languages. */
const TESSERACT: Record<string, string> = { por: 'PT', eng: 'EN', spa: 'ES', fra: 'FR', deu: 'DE', ita: 'IT' };

/** Changes at once, with nothing to save: it is of this browser, as the widths and the look of the pages, and not of the database. */
export function Themes() {
  const theme = useTheme();
  return (
    <div role="group" aria-label={tr`Tema`} className="mb-3 pt-1">
      <p className="label">{tr`Tema`}</p>
      <div className="flex flex-wrap gap-1.5">
        {(Object.keys(PROGRAM_THEMES) as ProgramTheme[]).map((k) => (
          <button key={k} type="button" data-theme={k} className={`flex-1 rounded border border-line bg-card text-ink px-2 py-1.5 text-xs ${k === theme ? 'outline-2 outline-accent' : ''}`} aria-pressed={k === theme} onClick={() => keepTheme(k)}>
            {PROGRAM_THEMES[k]}
            <span className="flex justify-center gap-1 mt-1" aria-hidden>{['bg-accent', 'bg-main', 'bg-warn', 'bg-bad'].map((c) => <span key={c} className={`w-2.5 h-2.5 rounded-full ${c}`} />)}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** A part that is opened from elsewhere, where what is missing is set. */
export type SettingsPart = 'translator' | 'text';

export function SettingsDialog({ at, update, onUpdate, onUpdating, onClose }: { at?: SettingsPart; update: Update | null; onUpdate: (u: Update) => void; onUpdating: () => void; onClose: () => void }) {
  const { program, refresh, system, watchReview } = useShared();
  const linux = system === 'linux';
  const { data, error: loadError } = useData(api.settings, []);
  const { data: models } = useData(api.aiModels, []);
  const { data: quality } = useData(api.textQuality, []);
  const [provider, setProvider] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const folder = useAction();
  const text = provider ?? data?.llm_provider ?? 'none';
  const [pictured, setPictured] = useState<string | null>(null);
  const pictures = pictured ?? data?.vision_provider ?? 'same';
  const paid = servicesOf(text, pictures);
  const local = text === 'ollama' || pictures === 'ollama';
  const [picked, setPicked] = useState<string | null>(null);
  const translator = picked ?? data?.translator ?? 'none';

  const theme = useTheme();
  const form = useRef<HTMLFormElement>(null);
  /** What is in the fields, for what each part says of itself: read again after each drawing, as one choice brings other fields. */
  const [written, setWritten] = useState('{}');
  const read = () => setWritten(JSON.stringify(Object.fromEntries(new FormData(form.current!))));
  useLayoutEffect(read);
  const fields = JSON.parse(written);
  const now = (field: keyof Settings): string => fields[field] ?? '';

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    if (text !== 'none') body.ai_review = body.ai_review ? '1' : '';
    if (local || translator === 'ollama') body.ollama_start = body.ollama_start ? '1' : '';
    keysOf(body);
    body.text_quality = body.text_quality ? '1' : '0';
    if (update?.installed) body.updates = body.updates ? '1' : '0';
    run(async () => {
      const saved = await api.saveSettings(body);
      if (saved.language && saved.language !== LANG) return keepLanguage(saved.language); // the page opens again
      await refresh();
      if (update?.installed) onUpdate({ ...update, on: saved.updates === '1' });
      watchReview();
      onClose();
    });
  };

  return (
    <Dialog title={tr`Configurações`} onClose={onClose} still>
      <form onSubmit={submit} ref={form} onChange={read} className="border-t border-line [&_:is(input,select,button,summary)]:scroll-mb-16">
        <Fold id="config.aparencia" usual title={tr`Aparência e idioma`} says={`${PROGRAM_THEMES[theme]} · ${LANGUAGES[(now('language') || LANG).toUpperCase()]}`}>
          <Themes />
          {data && (
            <div className="space-y-3">
              <label className="block">
                <span className="label">{LANG === 'pt' ? 'Idioma' : 'Language'} <span lang={LANG === 'pt' ? 'en' : 'pt-BR'}>· {LANG === 'pt' ? 'Language' : 'Idioma'}</span></span>
                <select className="field" name="language" defaultValue={data.language || LANG}>
                  <option value="pt" lang="pt-BR">Português (Brasil)</option>
                  <option value="en" lang="en">English</option>
                </select>
              </label>
              <p className="text-muted text-xs">{tr`Muda a interface e as mensagens. As obras, os códigos e as suas anotações ficam como estão, e as referências continuam na norma da ABNT.`}</p>
            </div>
          )}
        </Fold>
        {!data ? <Loading error={loadError} /> : (
          <>
            <AiModels data={data} models={models} text={text} pictures={pictures} onText={setProvider} onPictures={setPictured} now={now}>
              {text !== 'none' && (
                <label className="flex gap-2">
                  <input key={paid.join()} type="checkbox" name="ai_review" value="1" defaultChecked={data.ai_review === '1' && paid.every((s) => servicesOf(data.llm_provider, data.vision_provider).includes(s))} />
                  <span>{tr`Revisar as citações com a IA`}<span className="block text-muted text-xs">{text === 'ollama'
                    ? tr`Ela lê todas as notas em segundo plano, sem saber o que o programa leu, e o Leitor mostra as diferenças. Leva cerca de 1 hora a cada 1.000 notas. Nenhuma citação muda sem você aceitar.`
                    : tr`Todas as notas das obras são enviadas, em segundo plano, e o Leitor mostra as diferenças entre o que ela leu e o que o programa leu. Cada nota é um pedido pago: 1.000 notas gastam mais de 1 milhão de tokens. Nenhuma citação muda sem você aceitar.`}
                    {text === 'ollama' && paid.map((s) => <span key={s} className="block">{tr`As notas com o texto estragado também são enviadas, em imagem, ao ${nameOf(s)}, e cada uma é um pedido pago.`}</span>)}</span></span>
                </label>
              )}
            </AiModels>
            <Fold id="config.tradutor" shown={at === 'translator'} title={tr`Tradutor do Leitor (tecla T)`} says={translator === 'ollama' ? 'Ollama' : translator === 'deepl' ? 'DeepL' : tr`Desligado`}>
              <div className="space-y-3">
                <label className="block">
                  <span className="label">{tr`Serviço`}</span>
                  <select className="field" name="translator" value={translator} onChange={(e) => setPicked(e.target.value)}>
                    <option value="none">{tr`Desligado`}</option>
                    <option value="ollama">{tr`Ollama, neste computador`}</option>
                    <option value="deepl">{tr`DeepL, pela internet`}</option>
                  </select>
                </label>
                <p className="text-muted text-xs">
                  {translator === 'ollama' ? tr`O trecho não sai do computador. A primeira tradução demora mais, enquanto o modelo abre. Enquanto você traduz, a revisão das citações com a IA espera.`
                    : translator === 'deepl' ? tr`O trecho selecionado e o texto em volta dele são enviados ao DeepL, só quando você pede uma tradução. No plano gratuito, o DeepL pode guardar o que recebe.`
                    : tr`Com um trecho selecionado no Leitor, a tecla T mostra a tradução ao lado dele.`}
                </p>
                {translator !== 'none' && (
                  <label className="block"><span className="label">{tr`Traduzir para`}</span>
                    <select className="field" name="translator_target" defaultValue={data.translator_target || LANG.toUpperCase()}>
                      {Object.entries(LANGUAGES).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
                    </select>
                  </label>
                )}
                {translator === 'ollama' && (
                  <>
                    <label className="block"><span className="label">{tr`Modelo que traduz`}</span>
                      {models?.length ? (
                        <select className="field" name="translator_model" required defaultValue={data.translator_model}>
                          {!models.some((m) => m.name === data.translator_model) && <option value={data.translator_model}>{tr`${data.translator_model} (não instalado)`}</option>}
                          {[...models].sort((a, b) => Number(b.name.startsWith(TRANSLATES)) - Number(a.name.startsWith(TRANSLATES))).map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}
                        </select>
                      ) : <input className="field" name="translator_model" required defaultValue={data.translator_model} />}
                    </label>
                    {models && !models.some((m) => m.name.startsWith(TRANSLATES)) && <p className="text-muted text-xs">{tr`Para instalar o modelo, rode no terminal:`} <code>ollama pull {data.translator_model}</code></p>}
                  </>
                )}
                {translator === 'deepl' && (
                  <>
                    <label className="block"><span className="label">{tr`Chave da API do DeepL`}</span>
                      <input className="field" name="deepl_key" type="password" autoComplete="off" required={!data.deepl_key} placeholder={data.deepl_key ? tr`Há uma chave guardada. Escreva outra para trocá-la` : ''} />
                    </label>
                    <p className="text-muted text-xs">{tr`Ela fica em deepl.com, na sua conta, em “API Keys”. É guardada só no banco de dados deste computador.`}</p>
                    {data.deepl_key && <label className="flex gap-2"><input type="checkbox" name="forget_deepl_key" value="1" /><span>{tr`Apagar a chave guardada`}</span></label>}
                  </>
                )}
              </div>
            </Fold>
            {(local || translator === 'ollama') && (
              <Fold id="config.ollama" title="Ollama" says={now('ollama_start') === '1' ? tr`Abre com o Cotejo` : tr`Você o abre`}>
                <div className="space-y-3">
                  {local && <label className="block"><span className="label">{tr`Endereço do Ollama`}</span><input className="field" name="ollama_base_url" defaultValue={data.ollama_base_url} /></label>}
                  <label className="flex gap-2">
                    <input type="checkbox" name="ollama_start" value="1" defaultChecked={data.ollama_start === '1'} />
                    <span>{tr`Abrir o Ollama junto com o Cotejo`}<span className="block text-muted text-xs">{tr`Sem janela, e só se ele ainda não estiver aberto. O que o Cotejo abre se fecha com ele.`}</span></span>
                  </label>
                </div>
              </Fold>
            )}
            <Fold id="config.zotero" title="Zotero" says={now('zotero_dir') || now('zotero_attachments') ? tr`Pasta escolhida` : tr`Pastas automáticas`}>
              <div className="space-y-3">
                <label className="block">
                  <span className="label">{tr`Pasta de dados do Zotero, onde fica o zotero.sqlite`}</span>
                  <input className="field" name="zotero_dir" defaultValue={data.zotero_dir} placeholder={tr`Em branco, uso a que está nas preferências do Zotero`} />
                </label>
                <label className="block">
                  <span className="label">{tr`Pasta dos anexos vinculados do Zotero`}</span>
                  <input className="field" name="zotero_attachments" defaultValue={data.zotero_attachments} placeholder={tr`Em branco, uso a que está nas preferências do Zotero`} />
                </label>
              </div>
            </Fold>
            <Fold id="config.obsidian" title="Obsidian" says={now('obsidian_dir').replaceAll('"', '').split(/[\\/]/).filter(Boolean).pop() ?? tr`Sem pasta`}>
              <div className="space-y-3">
                <label className="block">
                  <span className="label">{tr`Pasta das notas no Obsidian (opcional)`}</span>
                  <input className="field" name="obsidian_dir" defaultValue={data.obsidian_dir} placeholder={linux ? tr`/home/.../Cofre/Leituras` : tr`C:\\Users\\...\\Cofre\\Leituras`} />
                </label>
                <p className="text-muted text-xs">{linux ? tr`Uma pasta de dentro do seu cofre. Abra-a no gerenciador de arquivos, aperte Ctrl+L, copie o endereço e cole aqui.` : tr`Uma pasta de dentro do seu cofre. No Explorador de Arquivos, clique nela com o botão direito, escolha “Copiar como caminho” e cole aqui.`} {tr`Com ela, a Biblioteca e o Leitor criam uma nota por obra, com os destaques que você escolher. O Leitor também mostra em quais esquemas e notas do cofre cada destaque está, e para isso lê os arquivos dele. Nada é escrito no cofre sem você pedir.`}</p>
              </div>
            </Fold>
            <Fold id="config.texto" shown={at === 'text'} title={tr`Texto dos PDFs`} says={now('text_quality') !== '1' ? tr`Sem medir a qualidade` : quality?.problem ? (quality.folder ? tr`Faltam os idiomas do Tesseract` : tr`Falta instalar o Tesseract`) : tr`Medindo a qualidade`}>
              <div className="space-y-3">
                <label className="flex gap-2">
                  <input type="checkbox" name="text_quality" value="1" defaultChecked={data.text_quality === '1'} />
                  <span>{tr`Medir a qualidade do texto dos PDFs digitalizados`}<span className="block text-muted text-xs">{tr`Depois da leitura, em segundo plano: relê cinco páginas da imagem de cada livro com o Tesseract e compara com o texto do PDF. A Biblioteca mostra os que têm um texto ruim. Nada muda nos arquivos.`}</span></span>
                </label>
                <label className="block">
                  <span className="label">{tr`Pasta dos idiomas do Tesseract (opcional)`}</span>
                  <input className="field" name="tessdata_dir" defaultValue={data.tessdata_dir} placeholder={tr`Em branco, uso a que veio com ele`} />
                </label>
                {quality && (quality.problem && linux ? (
                  <div className="text-muted text-xs space-y-1">
                    <p>{quality.problem} {quality.folder ? tr`Instale os idiomas que usa e depois clique em Salvar.` : tr`É um programa gratuito, que roda neste computador. Instale-o com os idiomas que usa e depois clique em Salvar.`}</p>
                    <p>Ubuntu, Mint, Debian: <code>sudo apt install tesseract-ocr tesseract-ocr-por tesseract-ocr-eng</code></p>
                    <p>Fedora: <code>sudo dnf install tesseract tesseract-langpack-por tesseract-langpack-eng</code></p>
                    <p>Arch: <code>sudo pacman -S tesseract tesseract-data-por tesseract-data-eng</code></p>
                  </div>
                ) : quality.problem && quality.folder ? (
                  <p className="text-muted text-xs">{quality.problem} {tr`Para instalar os idiomas pelo Scoop, rode no terminal e depois clique em Salvar:`} <code>scoop install tesseract-languages</code></p>
                ) : quality.problem ? (
                  <p className="text-muted text-xs">{quality.problem} {tr`É um programa gratuito, que roda neste computador. Para instalá-lo com os idiomas pelo Scoop, rode no terminal:`} <code>scoop install tesseract tesseract-languages</code>. {tr`Sem o Scoop, use este, que traz só o inglês, e indique acima uma pasta com os outros idiomas:`} <code>winget install UB-Mannheim.TesseractOCR</code>. {tr`Depois, clique em Salvar.`}</p>
                ) : <p className="text-muted text-xs">{tr`Tesseract encontrado. Idiomas: ${quality.languages.length > 12 ? tr`${quality.languages.length} idiomas` : quality.languages.map((l) => LANGUAGES[TESSERACT[l]] ?? l).join(', ')}.`}</p>)}
              </div>
            </Fold>
            <Fold id="config.openalex" title="OpenAlex" says={now('openalex_key').trim() || (data.openalex_key && !fields.forget_openalex_key) ? tr`Com chave` : tr`Sem chave`}>
              <div className="space-y-3">
                <label className="block"><span className="label">{tr`Chave da API do OpenAlex (opcional)`}</span>
                  <input className="field" name="openalex_key" type="password" autoComplete="off" placeholder={data.openalex_key ? tr`Há uma chave guardada. Escreva outra para trocá-la` : ''} />
                </label>
                <p className="text-muted text-xs">{tr`A importação funciona sem chave, com um limite diário pequeno, dividido com quem usa a mesma rede. Com uma chave gratuita, o limite é só seu e dez vezes maior. Para ter uma, crie uma conta em openalex.org, confirme o e-mail e copie a chave em “API key”, nas configurações de lá. Ela é guardada só no banco de dados deste computador.`}</p>
                {data.openalex_key && <label className="flex gap-2"><input type="checkbox" name="forget_openalex_key" value="1" /><span>{tr`Apagar a chave guardada`}</span></label>}
              </div>
            </Fold>
            <Originals onLeave={onClose} />
            {program && (
              <Fold id="config.dados" title={tr`Pasta dos dados`} says={program.folder.split(/[\\/]/).filter(Boolean).slice(-2).join(linux ? '/' : '\\')}>
                <div className="space-y-3">
                  <p className="text-xs break-all select-text">{program.folder}</p>
                  <p className="text-muted text-xs">{tr`Aqui ficam o acervo, com os destaques, os códigos e as correções, os PDFs importados sem o Zotero e as cópias de segurança. Para guardar uma cópia de tudo, encerre o Cotejo e copie a pasta inteira.`}</p>
                  <ErrorNote>{folder.error}</ErrorNote>
                  <button type="button" className="btn" disabled={folder.busy} onClick={() => folder.run(api.showDataFolder)}>{tr`Abrir a pasta dos dados`}</button>
                </div>
              </Fold>
            )}
            {program && (
              <Fold id="config.sobre" title={tr`Sobre o Cotejo`} says={update?.version ? tr`Versão ${program.version}, e há uma mais nova` : tr`Versão ${program.version}`}>
                <div className="space-y-3">
                  {update && <UpdateSettings version={program.version} update={update} onUpdate={onUpdate} onOpen={onUpdating} />}
                  <p><a className="link" href={`${HOME_PAGE}/releases`} target="_blank" rel="noreferrer">{tr`Versões`}</a> · <a className="link" href={HOME_PAGE} target="_blank" rel="noreferrer">{tr`Código-fonte`}</a> · <a className="link" href={`${HOME_PAGE}/issues`} target="_blank" rel="noreferrer">{tr`Relatar um problema`}</a></p>
                  <p className="text-muted text-xs">{tr`Programa livre, com a licença AGPL-3.0, sem nenhuma garantia. As licenças das bibliotecas que ele usa vão na pasta LICENSES de cada pacote.`}</p>
                </div>
              </Fold>
            )}
          </>
        )}
        {data && (
          <div className="sticky bottom-0 -mx-5 -mb-5 -mt-px px-5 py-3 bg-card border-t border-line">
            <ErrorNote>{error}</ErrorNote>
            <button className="btn btn-primary" disabled={busy}>{tr`Salvar`}</button>
          </div>
        )}
      </form>
    </Dialog>
  );
}
