// Before anything is drawn, or a light theme would open with a flash of the dark one. The CSP refuses a script inside the page. See src/theme.ts.
document.documentElement.dataset.theme = localStorage.getItem('cotejo.tema') || 'azul';
