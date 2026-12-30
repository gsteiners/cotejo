import { FormEvent, useState } from 'react';
import { api } from '../api';
import { useShared } from '../App';
import { LANG, keepLanguage, tr } from '../lang';
import { keepTheme, PROGRAM_THEMES, ProgramTheme, useTheme } from '../theme';
import { LANGUAGES } from '../types';
import { Originals } from '../views/Exchange';
import { Dialog, ErrorNote, Loading, useAction, useData } from '../ui';

const TRANSLATES = 'translategemma';
/** How it calls the languages. */
const TESSERACT: Record<string, string> = { por: 'PT', eng: 'EN', spa: 'ES', fra: 'FR', deu: 'DE', ita: 'IT' };

/** Changes at once, with nothing to save: it is of this browser, as the widths and the look of the pages, and not of the database. */
function Themes() {
  const theme = useTheme();
  return (
    <div role="group" aria-label={tr`Tema`} className="mb-3">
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

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const { refresh, watchReview } = useShared();
  const { data, error: loadError } = useData(api.settings, []);
  const { data: models } = useData(api.aiModels, []);
  const { data: quality } = useData(api.textQuality, []);
  const [provider, setProvider] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const chosen = provider ?? data?.llm_provider;
  const [picked, setPicked] = useState<string | null>(null);
  const translator = picked ?? data?.translator ?? 'none';
  const thinkers = models?.filter((m) => !m.name.startsWith(TRANSLATES)); // those that only translate do not answer questions

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    if (chosen === 'ollama') body.ai_review = body.ai_review ? '1' : '';
    if (chosen === 'ollama' || translator === 'ollama') body.ollama_start = body.ollama_start ? '1' : '';
    if (body.forget_key) body.deepl_key = '';
    else if (!body.deepl_key?.trim()) delete body.deepl_key; // the one there is stays
    delete body.forget_key;
    body.text_quality = body.text_quality ? '1' : '0';
    run(async () => {
      const saved = await api.saveSettings(body);
      if (saved.language && saved.language !== LANG) return keepLanguage(saved.language); // the page opens again
      await refresh();
      watchReview();
      onClose();
    });
  };

  return (
    <Dialog title={tr`Configurações`} onClose={onClose}>
      <Themes />
      {!data ? <Loading error={loadError} /> : (
        <form onSubmit={submit} className="space-y-3">
          <label className="block">
            <span className="label">{LANG === 'pt' ? 'Idioma' : 'Language'} <span lang={LANG === 'pt' ? 'en' : 'pt-BR'}>· {LANG === 'pt' ? 'Language' : 'Idioma'}</span></span>
            <select className="field" name="language" defaultValue={data.language || LANG}>
              <option value="pt" lang="pt-BR">Português (Brasil)</option>
              <option value="en" lang="en">English</option>
            </select>
          </label>
          <p className="text-muted text-xs">{tr`Muda a interface e as mensagens. As obras, os códigos e as suas anotações ficam como estão, e as referências continuam na norma da ABNT.`}</p>
          <label className="block">
            <span className="label">{tr`Inteligência artificial`}</span>
            <select className="field" name="llm_provider" value={chosen} onChange={(e) => setProvider(e.target.value)}>
              <option value="none">{tr`Desligada`}</option>
              <option value="ollama">{tr`Ollama, neste computador`}</option>
            </select>
          </label>
          <p className="text-muted text-xs">
            {chosen === 'ollama'
              ? tr`O modelo roda aqui e nenhum texto do acervo sai do computador. O Ollama precisa estar instalado e aberto.`
              : tr`Tudo funciona sem IA: as buscas devolvem os trechos, só não vem um comentário sobre eles.`}
          </p>
          {chosen === 'ollama' && (
            <>
              <label className="block"><span className="label">{tr`Modelo`}</span>
                {thinkers?.length ? (
                  <select className="field" name="llm_model" required defaultValue={data.llm_model || (thinkers.find((m) => m.sees) ?? thinkers[0]).name}>
                    {data.llm_model && !thinkers.some((m) => m.name === data.llm_model) && <option value={data.llm_model}>{tr`${data.llm_model} (não instalado)`}</option>}
                    {thinkers.map((m) => <option key={m.name} value={m.name}>{m.name}{m.sees ? tr` (também lê imagens)` : ''}</option>)}
                  </select>
                ) : <input className="field" name="llm_model" required defaultValue={data.llm_model} placeholder={tr`Como aparece em “ollama list”`} />}
              </label>
              {models && !models.length && <p className="text-muted text-xs">{tr`O Ollama não respondeu. Abra o Ollama para eu listar os modelos.`}</p>}
              <label className="flex gap-2">
                <input type="checkbox" name="ai_review" value="1" defaultChecked={data.ai_review === '1'} />
                <span>{tr`Revisar as citações com a IA`}<span className="block text-muted text-xs">{tr`Ela lê todas as notas em segundo plano, sem saber o que o programa leu, e o Leitor mostra as diferenças. Leva cerca de 1 hora a cada 1.000 notas. Nenhuma citação muda sem você aceitar.`}</span></span>
              </label>
              <label className="block"><span className="label">{tr`Endereço`}</span><input className="field" name="ollama_base_url" defaultValue={data.ollama_base_url} /></label>
            </>
          )}
          <label className="block">
            <span className="label">{tr`Tradutor do Leitor (tecla T)`}</span>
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
              {data.deepl_key && <label className="flex gap-2"><input type="checkbox" name="forget_key" value="1" /><span>{tr`Apagar a chave guardada`}</span></label>}
            </>
          )}
          {(chosen === 'ollama' || translator === 'ollama') && (
            <label className="flex gap-2">
              <input type="checkbox" name="ollama_start" value="1" defaultChecked={data.ollama_start === '1'} />
              <span>{tr`Abrir o Ollama junto com o Cotejo`}<span className="block text-muted text-xs">{tr`Sem janela, e só se ele ainda não estiver aberto. O que o Cotejo abre se fecha com ele.`}</span></span>
            </label>
          )}
          <label className="block">
            <span className="label">{tr`E-mail enviado ao OpenAlex (opcional)`}</span>
            <input className="field" name="openalex_email" type="email" defaultValue={data.openalex_email} />
          </label>
          <label className="block">
            <span className="label">{tr`Pasta de dados do Zotero, onde fica o zotero.sqlite`}</span>
            <input className="field" name="zotero_dir" defaultValue={data.zotero_dir} placeholder={tr`Em branco, uso a que está nas preferências do Zotero`} />
          </label>
          <label className="block">
            <span className="label">{tr`Pasta dos anexos vinculados do Zotero`}</span>
            <input className="field" name="zotero_attachments" defaultValue={data.zotero_attachments} placeholder={tr`Em branco, uso a que está nas preferências do Zotero`} />
          </label>
          <label className="block">
            <span className="label">{tr`Pasta das notas no Obsidian (opcional)`}</span>
            <input className="field" name="obsidian_dir" defaultValue={data.obsidian_dir} placeholder={tr`C:\\Users\\...\\Cofre\\Leituras`} />
          </label>
          <p className="text-muted text-xs">{tr`Uma pasta de dentro do seu cofre. No Explorador de Arquivos, clique nela com o botão direito, escolha “Copiar como caminho” e cole aqui. Com ela, a Biblioteca e o Leitor criam uma nota por obra, com os destaques que você escolher. O Leitor também mostra em quais esquemas e notas do cofre cada destaque está, e para isso lê os arquivos dele. Nada é escrito no cofre sem você pedir.`}</p>
          <label className="flex gap-2">
            <input type="checkbox" name="text_quality" value="1" defaultChecked={data.text_quality === '1'} />
            <span>{tr`Medir a qualidade do texto dos PDFs digitalizados`}<span className="block text-muted text-xs">{tr`Depois da leitura, em segundo plano: relê cinco páginas da imagem de cada livro com o Tesseract e compara com o texto do PDF. A Biblioteca mostra os que têm um texto ruim. Nada muda nos arquivos.`}</span></span>
          </label>
          <label className="block">
            <span className="label">{tr`Pasta dos idiomas do Tesseract (opcional)`}</span>
            <input className="field" name="tessdata_dir" defaultValue={data.tessdata_dir} placeholder={tr`Em branco, uso a que veio com ele`} />
          </label>
          {quality && (quality.problem && quality.folder ? (
            <p className="text-muted text-xs">{quality.problem} {tr`Para instalar os idiomas pelo Scoop, rode no terminal e depois clique em Salvar:`} <code>scoop install tesseract-languages</code></p>
          ) : quality.problem ? (
            <p className="text-muted text-xs">{quality.problem} {tr`É um programa gratuito, que roda neste computador. Para instalá-lo com os idiomas pelo Scoop, rode no terminal:`} <code>scoop install tesseract tesseract-languages</code>. {tr`Sem o Scoop, use este, que traz só o inglês, e indique acima uma pasta com os outros idiomas:`} <code>winget install UB-Mannheim.TesseractOCR</code>. {tr`Depois, clique em Salvar.`}</p>
          ) : <p className="text-muted text-xs">{tr`Tesseract encontrado. Idiomas: ${quality.languages.length > 12 ? tr`${quality.languages.length} idiomas` : quality.languages.map((l) => LANGUAGES[TESSERACT[l]] ?? l).join(', ')}.`}</p>)}
          <ErrorNote>{error}</ErrorNote>
          <button className="btn btn-primary" disabled={busy}>{tr`Salvar`}</button>
        </form>
      )}
      {data && <Originals onLeave={onClose} />}
    </Dialog>
  );
}
