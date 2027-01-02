import { ReactNode, useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import { AiModel, Settings } from '../types';
import { ErrorNote, Fold, useData } from '../ui';

export const TRANSLATES = 'translategemma';
type Service = 'claude' | 'gemini' | 'openai';
/** Those that are paid: how each is called, and where its keys are. */
const SERVICES: Record<Service, [name: string, keys: string]> = {
  claude: ['Claude', 'platform.claude.com'], gemini: ['Gemini', 'aistudio.google.com'], openai: ['ChatGPT', 'platform.openai.com'],
};
const isPaid = (provider: string): provider is Service => provider in SERVICES;
const keyOf = (service: Service) => `${service}_key` as const;

/** The paid services that the review of the citations would ask, as `services_used` of the program. */
export const servicesOf = (text: string, pictures: string) => (text === 'none' ? [] : [text, pictures].filter(isPaid));
export const nameOf = (service: Service) => SERVICES[service][0];

/** Makes of the form what the settings take: a key goes only when it was typed, and empty when it is to be deleted. */
export function keysOf(body: Record<string, string>) {
  for (const key of [...(Object.keys(SERVICES) as Service[]).map(keyOf), 'deepl_key', 'openalex_key']) {
    if (body[`forget_${key}`]) body[key] = '';
    else if (!body[key]?.trim()) delete body[key];
    delete body[`forget_${key}`];
  }
}

/** The model for the texts and that for the pictures, which may be the same, with the key of each service that one of them uses. `children` is what else the one of the texts does. */
export function AiModels({ data, models, text, pictures, onText, onPictures, now, children }: {
  data: Settings; models: AiModel[] | null; text: string; pictures: string; onText: (provider: string) => void; onPictures: (provider: string) => void; now: (field: keyof Settings) => string; children: ReactNode;
}) {
  const [typed, setTyped] = useState<Partial<Record<Service, string>>>({});
  // Those of a part are children of the same element: with the name of the service alone, two would have one `key`, and React would leave the old one there.
  const key = (provider: string) => isPaid(provider) && <Key key={`key-${provider}`} service={provider} saved={!!data[keyOf(provider)]} typed={typed[provider]} onTyped={(k) => setTyped((t) => ({ ...t, [provider]: k }))} />;
  const model = (provider: string, forPictures: boolean) => {
    const part = forPictures ? 'vision' : 'llm';
    const saved = data[`${part}_provider`] === provider ? data[`${part}_model`] : '';
    if (provider === 'ollama') return <OfOllama key={`${part}-${provider}`} name={`${part}_model`} saved={saved} models={models} pictures={forPictures} />;
    return isPaid(provider) && <OfService key={`${part}-${provider}`} name={`${part}_model`} saved={saved} service={provider} typed={typed[provider] ?? ''} known={!!data[keyOf(provider)]} pictures={forPictures} />;
  };
  const said = (provider: string, forPictures: boolean) => [isPaid(provider) ? SERVICES[provider][0] : 'Ollama', now(forPictures ? 'vision_model' : 'llm_model')].filter(Boolean).join(' · ');
  const unused = (Object.keys(SERVICES) as Service[]).filter((s) => data[keyOf(s)] && s !== text && s !== pictures);
  return (
    <>
      <Fold id="config.ia-textos" title={tr`IA para os textos`} says={text === 'none' ? tr`Desligada` : said(text, false)}>
        <div className="space-y-3">
          <label className="block">
            <span className="label">{tr`Serviço`}</span>
            <select className="field" name="llm_provider" value={text} onChange={(e) => onText(e.target.value)}>
              <option value="none">{tr`Desligada`}</option>
              <Providers />
            </select>
          </label>
          <p className="text-muted text-xs">
            {text === 'none' ? tr`Tudo funciona sem IA: as buscas devolvem os trechos, só não vem um comentário sobre eles.`
              : tr`Comenta os trechos nas perguntas, afirmações e hipóteses da Dissertação, escreve os resumos dos Mapas, sugere papéis nos Fios condutores e, se você quiser, revisa as citações.`}{' '}
            {text === 'ollama' && tr`O modelo roda aqui e nenhum texto do acervo ou da dissertação sai do computador. O Ollama precisa estar instalado e aberto.`}
            {isPaid(text) && tr`O que você pergunta, os trechos do acervo que respondem e os trechos da dissertação que você escolhe em um fio condutor são enviados ao ${SERVICES[text][0]}, só quando você pede.`}
          </p>
          {key(text)}
          {model(text, false)}
          {text === 'gemini' && <FreeGemini />}
          {children}
        </div>
      </Fold>
      <Fold id="config.ia-imagens" title={tr`IA para as imagens`} says={pictures === 'same' ? tr`O mesmo dos textos` : pictures === 'none' ? tr`Nenhum` : said(pictures, true)}>
        <div className="space-y-3">
          <label className="block">
            <span className="label">{tr`Serviço`}</span>
            <select className="field" name="vision_provider" value={pictures} onChange={(e) => onPictures(e.target.value)}>
              <option value="same">{tr`O mesmo dos textos`}</option>
              <option value="none">{tr`Nenhum`}</option>
              <Providers />
            </select>
          </label>
          <p className="text-muted text-xs">
            {tr`Lê as páginas digitalizadas, quando você refaz o texto de um PDF e pede a ajuda do modelo, e as notas com o texto estragado, na revisão das citações.`}{' '}
            {pictures === 'same' && isPaid(text) && tr`As imagens também são enviadas ao ${SERVICES[text][0]}.`}
            {pictures === 'same' && text === 'ollama' && tr`Só serve se o modelo dos textos também lê imagens.`}
            {pictures === 'ollama' && tr`As imagens não saem do computador.`}
            {isPaid(pictures) && tr`As imagens das páginas são enviadas ao ${SERVICES[pictures][0]}.`}
          </p>
          {pictures !== text && key(pictures)}
          {model(pictures, true)}
          {pictures === 'gemini' && text !== 'gemini' && <FreeGemini />}
        </div>
      </Fold>
      {unused.length > 0 && (
        <Fold id="config.chaves" title={tr`Chaves sem uso`} says={unused.map(nameOf).join(', ')}>
          {unused.map((s) => <label key={s} className="flex gap-2"><input type="checkbox" name={`forget_${keyOf(s)}`} value="1" /><span>{tr`Apagar a chave guardada do ${SERVICES[s][0]}`}</span></label>)}
        </Fold>
      )}
    </>
  );
}

const FreeGemini = () => <p className="text-muted text-xs">{tr`No plano gratuito do Gemini, o Google pode usar o que recebe para melhorar os seus produtos, e pessoas podem ler. No plano pago, não.`}</p>;

const Providers = () => (
  <>
    <option value="ollama">{tr`Ollama, neste computador`}</option>
    {Object.entries(SERVICES).map(([k, [name]]) => <option key={k} value={k}>{tr`${name}, pela internet (pago)`}</option>)}
  </>
);

/** The models are asked for when the field is left, and not at each letter. `typed` is for when the field goes from one part to the other. */
function Key({ service, saved, typed, onTyped }: { service: Service; saved: boolean; typed?: string; onTyped: (key: string) => void }) {
  const [name, where] = SERVICES[service];
  return (
    <div className="space-y-1">
      <label className="block"><span className="label">{tr`Chave da API do ${name}`}</span>
        <input className="field" name={keyOf(service)} type="password" autoComplete="off" defaultValue={typed} required={!saved} placeholder={saved ? tr`Há uma chave guardada. Escreva outra para trocá-la` : ''} onBlur={(e) => onTyped(e.target.value.trim())} />
      </label>
      <p className="text-muted text-xs">{tr`Você a cria em ${where}. A API tem uma conta própria, separada da assinatura do aplicativo, e cobra pelo uso. A chave é guardada só no banco de dados deste computador.`}</p>
    </div>
  );
}

function OfService({ service, typed, known, name, saved, pictures }: { service: Service; typed: string; known: boolean; name: string; saved: string; pictures: boolean }) {
  const { data, error } = useData(() => (typed || known ? api.modelsOf(service, typed) : Promise.resolve([])), [service, typed, known]);
  const listed = data?.filter((m) => m.sees || !pictures);
  return (
    <div className="space-y-1">
      <label className="block"><span className="label">{tr`Modelo`}</span>
        {listed?.length ? (
          <select className="field" name={name} required defaultValue={saved}>
            <option value="" disabled>{tr`Escolha o modelo`}</option>
            {saved && !listed.some((m) => m.name === saved) && <option value={saved}>{tr`${saved} (não está na lista)`}</option>}
            {listed.map((m) => <option key={m.name} value={m.name}>{m.label === m.name ? m.name : `${m.label} · ${m.name}`}</option>)}
          </select>
        ) : <input className="field" name={name} required defaultValue={saved} placeholder={typed || known ? '' : tr`Cole a chave para ver os modelos`} />}
      </label>
      <ErrorNote>{error}</ErrorNote>
      <p className="text-muted text-xs">{tr`Os modelos têm preços muito diferentes: veja a tabela em ${SERVICES[service][1]}.`}</p>
    </div>
  );
}

function OfOllama({ models, name, saved, pictures }: { models: AiModel[] | null; name: string; saved: string; pictures: boolean }) {
  const listed = models?.filter((m) => !m.name.startsWith(TRANSLATES) && (m.sees || !pictures)); // those that only translate do not answer questions
  return (
    <>
      <label className="block"><span className="label">{tr`Modelo`}</span>
        {listed?.length ? (
          <select className="field" name={name} required defaultValue={saved || (listed.find((m) => m.sees) ?? listed[0]).name}>
            {saved && !listed.some((m) => m.name === saved) && <option value={saved}>{models!.some((m) => m.name === saved) ? tr`${saved} (não lê imagens)` : tr`${saved} (não instalado)`}</option>}
            {listed.map((m) => <option key={m.name} value={m.name}>{m.name}{m.sees && !pictures ? tr` (também lê imagens)` : ''}</option>)}
          </select>
        ) : <input className="field" name={name} required defaultValue={saved} placeholder={tr`Como aparece em “ollama list”`} />}
      </label>
      {models && !models.length && <p className="text-muted text-xs">{tr`O Ollama não respondeu. Abra o Ollama para eu listar os modelos.`}</p>}
      {!!models?.length && !listed?.length && pictures && <p className="text-muted text-xs">{tr`Nenhum dos modelos instalados lê imagens.`}</p>}
    </>
  );
}
