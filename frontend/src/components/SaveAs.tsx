import { ReactNode, useState } from 'react';
import { tr } from '../lang';
import { inTheme, isLight, ProgramTheme, useTheme } from '../theme';
import { Dialog, ErrorNote, useAction } from '../ui';

const KEPT = 'cotejo.fundo';

/** What the user takes away has no background, so its colours must be those for the page it goes in, and not those of the screen. The choice is kept. */
export function SaveDialog({ title, children, busy, label, onSave, onClose }: { title: string; children?: ReactNode; busy?: boolean; label: string; onSave: (theme: ProgramTheme) => void; onClose: () => void }) {
  const now = useTheme();
  const [dark, setDark] = useState(() => localStorage.getItem(KEPT) === 'escuro');
  const choose = (on: boolean) => { localStorage.setItem(KEPT, on ? 'escuro' : 'claro'); setDark(on); };
  return (
    <Dialog title={title} onClose={onClose}>
      <fieldset className="mb-4 space-y-1.5" disabled={busy}>
        <legend className="label">{tr`Cores para usar sobre`}</legend>
        <label className="flex gap-2"><input data-first={!dark || undefined} type="radio" name="fundo" checked={!dark} onChange={() => choose(false)} />{tr`Um fundo claro, como o de um texto ou de um slide branco`}</label>
        <label className="flex gap-2"><input data-first={dark || undefined} type="radio" name="fundo" checked={dark} onChange={() => choose(true)} />{tr`Um fundo escuro`}</label>
      </fieldset>
      {children}
      <button className="btn btn-primary" disabled={busy} onClick={() => onSave(!dark ? 'branco' : isLight(now) ? 'azul' : now)}>{label}</button>
    </Dialog>
  );
}

/** Takes away a drawing. `save` reads it from the screen, which for a moment has the colours that were chosen. */
export function SaveSvg({ save, className = '' }: { save: () => void; className?: string }) {
  const [open, setOpen] = useState(false);
  const { error, run } = useAction();
  return (
    <>
      <button className={`btn saved:hidden ${className}`} onClick={() => setOpen(true)}>{tr`Salvar SVG`}</button>
      {open && (
        <SaveDialog title={tr`Salvar SVG`} label={tr`Salvar`} onClose={() => setOpen(false)} onSave={(theme) => run(async () => { inTheme(theme, save); setOpen(false); })}>
          <p className="mb-4 text-xs text-muted">{tr`O desenho sai sem fundo, e fica com o da página em que for posto.`}</p>
          <ErrorNote>{error}</ErrorNote>
        </SaveDialog>
      )}
    </>
  );
}
