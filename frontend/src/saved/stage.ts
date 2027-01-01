/**
 * The window of a map that was saved with a size (`data-size`, as `1600x900`).
 *
 * The map is not put in the page itself, but in a frame of that size inside it, which grows or shrinks whole to fit the place where the page is,
 * as a picture would. So it is always arranged in the same way, and what does not fit is reached by scrolling inside the frame: a presentation
 * may hide what is left over of the page, and take its bars away (`scrolling="no"`), and that does not reach here. The frame has the same page
 * again, made only of what is ours, with `data-inner`, which says whether the page outside is in another one (`framed`) or `alone`.
 */
const root = document.documentElement;
const code = document.currentScript; // only known while the page is being read

const sized = /^(\d+)x(\d+)$/.exec(root.dataset.inner ? '' : root.dataset.size ?? '');
/** Whether the page is in another one: a slide, and not only the window that is made here. */
export const FRAMED = root.dataset.inner ? root.dataset.inner === 'framed' : window.self !== window.top;
/** The page of the presentation, when there is one. */
export const outside = () => (root.dataset.inner ? window.parent.parent : window.parent);

/** Makes the window, and says whether there is one to make: then the map is opened in it, and not here. */
export function stage(): boolean {
  if (!sized) return false;
  const [width, height] = [Number(sized[1]), Number(sized[2])];
  const kept = document.getElementById('kept')!;
  const { language, theme } = root.dataset;
  const frame = document.createElement('iframe');
  frame.title = document.title;
  Object.assign(frame.style, { position: 'absolute', border: '0', width: `${width}px`, height: `${height}px`, maxWidth: 'none', maxHeight: 'none', transformOrigin: '0 0' });
  if (FRAMED) frame.style.colorScheme = 'normal'; // that of the page inside (`saved.css`), or the browser paints it white
  frame.srcdoc = `<!doctype html><html data-saved data-language="${language}" data-theme="${theme}" data-inner="${FRAMED ? 'framed' : 'alone'}"><head><meta charset="utf-8"><style>${document.querySelector('style')!.textContent}</style></head>`
    + `<body><div id="root"></div><script type="text/plain" id="kept">${kept.textContent}</script><script>${code!.textContent}</script>`;
  kept.remove(); // it is in the frame now, and has some megabytes
  const fit = () => {
    const scale = Math.min(innerWidth / width, innerHeight / height);
    if (!scale) return; // in a slide that is not shown yet
    Object.assign(frame.style, { transform: `scale(${scale})`, left: `${(innerWidth - width * scale) / 2}px`, top: `${(innerHeight - height * scale) / 2}px` });
  };
  const place = document.getElementById('root')!;
  Object.assign(place.style, { position: 'fixed', inset: '0', overflow: 'hidden' });
  place.append(frame);
  addEventListener('resize', fit);
  fit();
  return true;
}
