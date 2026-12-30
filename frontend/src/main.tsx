import '@fontsource-variable/bricolage-grotesque/opsz.css';
import '@fontsource-variable/geist';
import '@fontsource-variable/geist/wght-italic.css';
import '@fontsource-variable/source-serif-4/opsz.css';
import '@fontsource-variable/source-serif-4/opsz-italic.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './index.css';

// The program was called Stacks: what the browser kept with that name, as the widths and where each reading stopped, goes on being used.
for (const was of Object.keys(localStorage).filter((k) => k.startsWith('stacks.'))) {
  // The focus of the library and the reading mode had the same name, and `1` is only of the second.
  const now = was === 'stacks.foco' && localStorage.getItem(was) === '1' ? 'cotejo.leitura' : was.replace('stacks.', 'cotejo.');
  if (localStorage.getItem(now) === null) localStorage.setItem(now, localStorage.getItem(was)!);
  localStorage.removeItem(was);
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
