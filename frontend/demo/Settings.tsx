import { type FormEvent, useState } from 'react';
import { api } from '../src/api';
import { Themes } from '../src/components/SettingsDialog';
import { LANG, type Language, keepLanguage, tr } from '../src/lang';
import { Dialog, ErrorNote, useAction } from '../src/ui';

export type { SettingsPart } from '../src/components/SettingsDialog';

/** What can be chosen in the demonstration. The rest of the settings is about the computer of who uses the program, its folders and the keys of its services. */
export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const [language, setLanguage] = useState<Language>(LANG);
  const { busy, error, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    run(async () => { await api.saveSettings({ language }); onClose(); keepLanguage(language); });
  };
  return (
    <Dialog title={tr`Configurações`} onClose={onClose}>
      <form onSubmit={submit}>
        <Themes />
        <label className="block mb-3">
          <span className="label">{LANG === 'pt' ? 'Idioma' : 'Language'} <span lang={LANG === 'pt' ? 'en' : 'pt-BR'}>· {LANG === 'pt' ? 'Language' : 'Idioma'}</span></span>
          <select className="field" value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
            <option value="pt" lang="pt-BR">Português (Brasil)</option>
            <option value="en" lang="en">English</option>
          </select>
        </label>
        {language !== LANG && <p className="text-warn text-xs mb-3" role="status">{tr`Para trocar o idioma, a página abre de novo, e o que você mudou nesta demonstração some.`}</p>}
        <p className="text-muted text-xs mb-3">{tr`No programa instalado, aqui também se escolhem as pastas do Zotero e do Obsidian, o tradutor, os modelos de IA, todos desligados no começo, e a medida da qualidade dos PDFs digitalizados.`}</p>
        <ErrorNote>{error}</ErrorNote>
        <button className="btn btn-primary" disabled={busy}>{tr`Salvar`}</button>
      </form>
    </Dialog>
  );
}
