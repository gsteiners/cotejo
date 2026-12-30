import { CaptureUpdateAction, Excalidraw, MainMenu, getCommonBounds, hashElementsVersion, isElementLink, restoreElements, serializeAsJSON, viewportCoordsToSceneCoords } from '@excalidraw/excalidraw';
import '@excalidraw/excalidraw/index.css';
import type { ExcalidrawElement } from '@excalidraw/excalidraw/element/types';
import type { AppState, BinaryFileData, BinaryFiles, ExcalidrawImperativeAPI, ExcalidrawInitialDataState } from '@excalidraw/excalidraw/types';
import { PointerEvent as ReactPointerEvent, useEffect, useRef } from 'react';
import type { Drawn } from '../cards/draw';
import { LANG } from '../lang';
import type { MarkLink } from '../reader/links';
import type { Scene } from './scene';

/** The part of Excalidraw, apart so that it is only brought when a board is opened. It knows nothing of files or of the server. */

const BETWEEN = 24;
/** What a card says of the highlight, or the citation, it is of: in both its boxes, and not in the text inside them. */
const markOf = (e: ExcalidrawElement): MarkLink | undefined => e.customData?.cotejo;

/** What the board asks of the drawing. */
export interface Drawing {
  /** The text of the file, and what to say when it is written, which answers whether nothing was drawn since. */
  take: () => { text: string; written: () => boolean };
  /** Puts cards where the mouse is or, without it, in a free place of what is on the screen. */
  put: (cards: Drawn, at?: { x: number; y: number }) => void;
  /** What is on the screen, for when the drawing is opened again. */
  view: () => Pick<AppState, 'scrollX' | 'scrollY' | 'zoom'>;
}

export default function Canvas({ scene, view, saved, locked, onReady, onDirty, onMark, onAddress }: {
  scene: Scene;
  view?: ReturnType<Drawing['view']>;
  /** Whether the scene is as it is in the file. */
  saved: boolean;
  locked: boolean;
  onReady: (drawing: Drawing | null) => void;
  onDirty: (dirty: boolean) => void;
  onMark: (mark: MarkLink) => void;
  onAddress: (address: string) => void;
}) {
  const api = useRef<ExcalidrawImperativeAPI>(null);
  /** As it was last told, and null until it is loaded. It is kept as the drawing empties itself when it goes away, and it may be asked for then. */
  const now = useRef<{ elements: readonly ExcalidrawElement[]; appState: AppState; files: BinaryFiles } | null>(null);
  const known = useRef<string | null>(null);
  const said = useRef(false);
  const versionOf = () => { const { elements, appState } = now.current!; return `${hashElementsVersion(elements.filter((e) => !e.isDeleted))} ${appState.viewBackgroundColor}`; };
  const tell = () => {
    const dirty = versionOf() !== known.current;
    if (dirty === said.current) return;
    said.current = dirty;
    onDirty(dirty);
  };
  const change = (elements: readonly ExcalidrawElement[], appState: AppState, files: BinaryFiles) => {
    const first = !now.current;
    now.current = { elements, appState, files };
    if (first) { // only now it has what is in the file
      known.current = saved ? versionOf() : '';
      onReady(drawing.current);
    }
    tell();
  };

  const drawing = useRef<Drawing>({
    take: () => {
      const version = versionOf();
      const { elements, appState, files } = now.current!;
      const ours = JSON.parse(serializeAsJSON(elements, appState, files, 'local'));
      // What the plugin of Obsidian keeps besides the drawing goes back as it came.
      const text = JSON.stringify({ ...scene, ...ours, appState: { ...scene.appState, ...ours.appState } }, null, 2);
      return { text, written: () => { known.current = version; tell(); return !said.current; } };
    },
    view: () => { const { scrollX, scrollY, zoom } = now.current!.appState; return { scrollX, scrollY, zoom }; },
    put: ({ elements: cards, files }, at) => {
      const { getAppState, getSceneElements, getSceneElementsIncludingDeleted, addFiles, updateScene, scrollToContent } = api.current!;
      const drawn = restoreElements(cards as unknown as ExcalidrawElement[], null);
      const [, , width, height] = getCommonBounds(drawn);
      const state = getAppState();
      let x: number, y: number, hidden = false;
      if (at) {
        const there = viewportCoordsToSceneCoords({ clientX: at.x, clientY: at.y }, state);
        [x, y] = [there.x - Math.min(width, 420) / 2, there.y - BETWEEN];
      } else {
        const corner = viewportCoordsToSceneCoords({ clientX: state.offsetLeft, clientY: state.offsetTop }, state);
        const [seenX, seenY] = [state.width / state.zoom.value, state.height / state.zoom.value];
        const [left, top] = [corner.x + 2 * BETWEEN, corner.y + 80 / state.zoom.value]; // under the bar of tools
        const there = getSceneElements().map((e) => getCommonBounds([e]));
        const free = (x: number, y: number) => !there.some(([x0, y0, x1, y1]) => x0 < x + width + BETWEEN && x1 > x - BETWEEN && y0 < y + height + BETWEEN && y1 > y - BETWEEN);
        const steps = (from: number, to: number) => Array.from({ length: Math.min(40, Math.max(1, Math.ceil((to - from) / 40))) }, (_, i) => from + i * 40);
        const place = steps(left, corner.x + seenX - width).flatMap((x) => steps(top, corner.y + seenY - Math.min(height, seenY / 2)).map((y) => [x, y])).find(([x, y]) => free(x, y));
        [x, y] = place ?? [left, Math.max(top, ...there.filter(([x0, , x1]) => x0 < left + width && x1 > left).map((b) => b[3] + BETWEEN))];
        hidden = !place || y + height > corner.y + seenY;
      }
      const placed = drawn.map((e) => ({ ...e, x: e.x + x, y: e.y + y, index: null }));
      addFiles(Object.values(files) as unknown as BinaryFileData[]);
      updateScene({
        elements: [...getSceneElementsIncludingDeleted(), ...placed],
        appState: { selectedElementIds: Object.fromEntries(placed.filter((e) => !('containerId' in e && e.containerId)).map((e) => [e.id, true as const])), selectedGroupIds: Object.fromEntries(placed.flatMap((e) => e.groupIds.map((g) => [g, true]))) },
        captureUpdate: CaptureUpdateAction.IMMEDIATELY,
      });
      if (hidden) scrollToContent(placed, { animate: true, fitToViewport: false });
    },
  });
  useEffect(() => () => onReady(null), []);

  // A link that was clicked opens what it says, and the card is not followed too.
  const following = useRef(0);
  const goTo = (mark?: MarkLink) => { if (mark) following.current = window.setTimeout(() => onMark(mark)); };
  const click = (tool: AppState['activeTool'], { hit, drag, resize, withCmdOrCtrl }: Parameters<Parameters<ExcalidrawImperativeAPI['onPointerUp']>[0]>[1], e: PointerEvent) => {
    if (tool.type !== 'selection' || !hit.element || drag.hasOccurred || resize.isResizing || withCmdOrCtrl || e.shiftKey || e.altKey || e.button) return;
    const { containerId } = hit.element as { containerId?: string | null };
    const box = containerId ? api.current!.getSceneElements().find((x) => x.id === containerId) : hit.element;
    goTo(box && markOf(box));
  };
  // Excalidraw does not say what is clicked in a drawing that is only to be seen.
  const pressed = useRef({ x: 0, y: 0 });
  const look = {
    onPointerDownCapture: (e: ReactPointerEvent) => { pressed.current = { x: e.clientX, y: e.clientY }; },
    onPointerUpCapture: (e: ReactPointerEvent) => {
      if (e.button || !(e.target instanceof HTMLCanvasElement) || Math.hypot(e.clientX - pressed.current.x, e.clientY - pressed.current.y) > 4) return;
      const { x, y } = viewportCoordsToSceneCoords(e, api.current!.getAppState());
      goTo(api.current!.getSceneElements().filter((b) => markOf(b) && x >= b.x && x <= b.x + b.width && y >= b.y && y <= b.y + b.height).map(markOf).at(-1));
    },
  };
  const clicked = useRef(click);
  clicked.current = click;

  const initial = useRef<ExcalidrawInitialDataState>({
    elements: scene.elements as unknown as ExcalidrawElement[], files: scene.files as BinaryFiles, appState: { ...(scene.appState as Partial<AppState>), ...view }, scrollToContent: !view,
  });
  return (
    <div className="h-full" {...(locked && look)}>
    <Excalidraw initialData={initial.current} onChange={change} theme="light" langCode={LANG === 'pt' ? 'pt-BR' : 'en'} viewModeEnabled={locked} validateEmbeddable={false} aiEnabled={false}
      excalidrawAPI={(it) => { api.current = it; it.onPointerUp((...all) => clicked.current(...all)); }}
      onLinkOpen={(element, e) => {
        e.preventDefault();
        clearTimeout(following.current);
        const link = element.link ?? '';
        if (isElementLink(link)) {
          const id = new URL(link).searchParams.get('element');
          const to = api.current!.getSceneElements().filter((x) => x.id === id || x.groupIds.includes(id ?? ''));
          if (to.length) api.current!.scrollToContent(to, { animate: true });
        } else onAddress(link);
      }}
      UIOptions={{ canvasActions: { export: false, loadScene: false, saveToActiveFile: false, toggleTheme: false, saveAsImage: false } }}>
      <MainMenu>
        <MainMenu.DefaultItems.SearchMenu />
        <MainMenu.DefaultItems.Help />
        <MainMenu.Separator />
        <MainMenu.DefaultItems.ChangeCanvasBackground />
      </MainMenu>
    </Excalidraw>
    </div>
  );
}
