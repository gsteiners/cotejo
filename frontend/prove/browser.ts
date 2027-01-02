import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

/** A browser without a window and with a profile of its own, for `demo.ts`, spoken to by the protocol of its tools. */
const PLACES = [
  process.env.BROWSER,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/usr/bin/google-chrome', '/usr/bin/microsoft-edge', '/usr/bin/chromium',
];
const wait = (ms: number) => new Promise((go) => setTimeout(go, ms));

type Answer = { id?: number; sessionId?: string; method?: string; params?: any; result?: any; error?: { message: string } };

export class Tab {
  /** What the page said on its console as a mistake. */
  readonly wrong: string[] = [];
  constructor(private readonly browser: Browser, readonly session: string, readonly target: string) {}
  send = (method: string, params: object = {}) => this.browser.send(method, params, this.session);

  async run<T>(code: string): Promise<T> {
    const late = wait(30_000).then(() => { throw new Error(`It never ended: ${code.slice(0, 200)}`); });
    const { result, exceptionDetails } = await Promise.race([this.send('Runtime.evaluate', { expression: `(async () => { ${code} })()`, awaitPromise: true, returnByValue: true }), late]);
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result.value;
  }
  /** Waits until it is true, and says what was on the screen when it never was. */
  async until(what: string, code: string, seconds = 20) {
    for (const end = Date.now() + seconds * 1000; Date.now() < end; await wait(100)) {
      const value = await this.run<unknown>(`return ${code}`).catch(() => null); // the page may be changing
      if (value) return value;
    }
    throw new Error(`${what}: it never came. On the screen: ${await this.run<string>('return document.body.innerText.slice(0, 800)').catch(String)}`);
  }
  /** A browser draws nothing in a tab that is behind another. */
  front = () => this.send('Page.bringToFront');
  /** As a person would: where the element is, by a mouse. By the name it has or, without one, its text. */
  async press(name: string, inside = 'body') {
    const found = `[...document.querySelectorAll(${JSON.stringify(`${inside} :is(button, a, summary, [role=tab])`)})].find((e) => e.checkVisibility() && !e.disabled && (e.getAttribute('aria-label') ?? e.textContent).trim() === ${JSON.stringify(name)})`;
    await this.until(`“${name}”`, `!!${found}`);
    const [x, y] = await this.run<number[]>(`const e = ${found}; e.scrollIntoView({ block: 'nearest' }); const b = e.getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]`);
    for (const type of ['mousePressed', 'mouseReleased']) await this.send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 });
  }
  async type(field: string, text: string) {
    await this.until(field, `!!document.querySelector(${JSON.stringify(field)})`);
    await this.run(`const f = document.querySelector(${JSON.stringify(field)}); f.focus(); f.select?.()`);
    await this.send('Input.insertText', { text });
  }
  async picture(file: string) {
    writeFileSync(file, Buffer.from((await this.send('Page.captureScreenshot')).data, 'base64'));
  }
  close = () => this.browser.send('Target.closeTarget', { targetId: this.target });
}

export class Browser {
  private turn = 0;
  private readonly waiting = new Map<number, { go: (a: any) => void; stop: (e: Error) => void }>();
  private readonly tabs = new Map<string, Tab>();
  private constructor(private readonly socket: WebSocket, private readonly process: Bun.Subprocess, private readonly profile: string) {
    socket.onmessage = ({ data }) => {
      const said: Answer = JSON.parse(data as string);
      const asked = said.id && this.waiting.get(said.id);
      if (asked) { this.waiting.delete(said.id!); said.error ? asked.stop(new Error(said.error.message)) : asked.go(said.result); }
      const tab = said.sessionId && this.tabs.get(said.sessionId);
      if (!tab) return;
      if (said.method === 'Runtime.exceptionThrown') tab.wrong.push(said.params.exceptionDetails.exception?.description ?? said.params.exceptionDetails.text);
      if (said.method === 'Runtime.consoleAPICalled' && said.params.type === 'error') tab.wrong.push(said.params.args.map((a: any) => a.value ?? a.description).join(' '));
      if (said.method === 'Log.entryAdded' && said.params.entry.level === 'error') tab.wrong.push(`${said.params.entry.text} ${said.params.entry.url ?? ''}`);
    };
  }

  static async open(language = 'pt-BR'): Promise<Browser> {
    const program = PLACES.find((p) => p && existsSync(p));
    if (!program) throw new Error('No browser was found: say where one is, in BROWSER');
    const profile = mkdtempSync(join(tmpdir(), 'cotejo-demo-'));
    const process = Bun.spawn([program, '--headless=new', `--user-data-dir=${profile}`, '--remote-debugging-port=0', '--no-first-run', '--no-default-browser-check', `--lang=${language}`, `--accept-lang=${language}`, '--window-size=1400,900', 'about:blank'], { stdout: 'ignore', stderr: 'pipe' });
    let said = '';
    for await (const part of process.stderr.pipeThrough(new TextDecoderStream())) if (/ws:\S+/.test((said += part))) break;
    const address = /ws:\S+/.exec(said)?.[0];
    if (!address) throw new Error(`The browser did not open: ${said}`);
    const socket = new WebSocket(address);
    await new Promise((go, stop) => { socket.onopen = go; socket.onerror = stop; });
    return new Browser(socket, process, profile);
  }

  send(method: string, params: object = {}, sessionId?: string): Promise<any> {
    const id = ++this.turn;
    this.socket.send(JSON.stringify({ id, method, params, sessionId }));
    return new Promise((go, stop) => this.waiting.set(id, { go, stop }));
  }

  async tab(address: string): Promise<Tab> {
    const { targetId } = await this.send('Target.createTarget', { url: 'about:blank' });
    const { sessionId } = await this.send('Target.attachToTarget', { targetId, flatten: true });
    const tab = new Tab(this, sessionId, targetId);
    this.tabs.set(sessionId, tab);
    for (const part of ['Runtime', 'Page', 'Log']) await tab.send(`${part}.enable`);
    await tab.send('Page.navigate', { url: address });
    return tab;
  }

  async close() {
    await Promise.race([this.send('Browser.close').catch(() => {}), wait(3000)]);
    await Promise.race([this.process.exited, wait(5000)]);
    this.process.kill();
    for (let n = 0; n < 20; n++) { // Windows lets go of the files a little later
      try { rmSync(this.profile, { recursive: true, force: true }); return; } catch { await wait(250); }
    }
  }
}
