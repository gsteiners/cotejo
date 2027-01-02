/** The worker where the program runs, and the one that takes to it what the page asks. */

export type Said = { step: 'bring' | 'python' | 'program'; done?: number } | { ready: true } | { problem: string } | { again: true };

export interface ProgramHere {
  /** The other tabs have the same program. Where a browser has no SharedWorker, each has its own. */
  shared: boolean;
  startAgain: () => void;
}

const MARK = document.documentElement.dataset.mark!;

export async function begin(language: string, hear: (said: Said) => void): Promise<ProgramHere> {
  if (!('serviceWorker' in navigator)) throw new Error('service worker');
  const sw = navigator.serviceWorker;
  await sw.register('./sw.js', { scope: './' });
  const { active } = await sw.ready;
  if (!sw.controller) {
    const taken = new Promise((go) => sw.addEventListener('controllerchange', go, { once: true }));
    active!.postMessage({ claim: true });
    await taken;
  }

  const address = new URL(`files/${MARK}/worker.js`, document.baseURI);
  const how: WorkerOptions = { type: 'module', name: 'cotejo-demo' };
  const shared = 'SharedWorker' in window;
  const worker = shared ? new SharedWorker(address, how) : new Worker(address, how);
  const port = worker instanceof Worker ? worker : worker.port;
  worker.onerror = () => hear({ problem: 'worker' });
  port.onmessage = ({ data }: MessageEvent<Said>) => ('again' in data ? location.reload() : hear(data));
  if (port instanceof MessagePort) port.start();

  const give = () => {
    const { port1, port2 } = new MessageChannel();
    port.postMessage({ port: true }, [port1]);
    sw.controller?.postMessage({ port: true }, [port2]);
  };
  sw.addEventListener('message', ({ data }) => { if (data.wants === 'port') give(); });
  sw.startMessages();
  port.postMessage({ open: language });
  return { shared, startAgain: () => port.postMessage({ again: true }) };
}
