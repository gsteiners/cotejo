/**
 * The line of the pages of a PDF to draw, as in the tablet: the server draws few at once, so what is on the screen goes first, whatever was asked
 * before, and pages that only pass by in a fast scroll are not asked for. It has no page and no network.
 */

/** `after` is how many pages it is after the one being read, or before it if negative. */
export interface Turn { onScreen: boolean; after: number }
/** Begins to draw, and calls `done` when it ends, well or not. */
type Draw = (done: () => void) => void;
interface Asked { turn: Turn; since: number; draw: Draw }

/** For how long, in ms, a page has to stay on the screen, or near it, before it is drawn. */
const STAY = { seen: 80, near: 350 };
/** How many at once: with those near the screen, as many as the processes of `drawing.py`. */
const AT_ONCE = { seen: 2, near: 1 };

const ripe = ({ turn, since }: Asked) => since + (turn.onScreen ? STAY.seen : STAY.near);
/** The next pages are more likely to be read than those before. */
const rank = ({ turn: { onScreen, after } }: Asked) => (onScreen ? 0 : 1e6) + (after < 0 ? 0.5 - after : after);

export class Line {
  private waiting = new Set<Asked>();
  private drawing = new Set<Asked>();
  private timer: ReturnType<typeof setTimeout> | undefined;
  /** When the reading went to another page, how long after the time before, and how long the last page took to draw. */
  private turned = -Infinity;
  private gap = Infinity;
  private took = 0;

  ask(turn: Turn, draw: Draw) {
    const asked: Asked = { turn, since: performance.now(), draw };
    this.waiting.add(asked);
    this.look();
    return {
      /** The reading went on, and the page is in another place of it. */
      move: (to: Turn) => {
        if (to.onScreen !== asked.turn.onScreen) asked.since = performance.now();
        asked.turn = to;
        this.look();
      },
      /** It is not wanted any more. What the server has begun it finishes, but nothing waits for it. */
      leave: () => {
        this.waiting.delete(asked);
        this.drawing.delete(asked);
        this.look();
      },
    };
  }

  /** The reading went to another page. */
  turn() {
    const now = performance.now();
    this.gap = now - this.turned;
    this.turned = now;
  }

  /** Until when to wait because the pages pass faster than they are drawn. A jump is one turn alone, and waits for nothing. */
  private hurried() { return this.gap < Math.min(this.took / 2, 300) ? this.turned + 1.5 * this.gap : 0; }

  /** Later, even if at once: the pages move one by one, and it is to choose when all have. */
  private look(ms = 0) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.next(), ms);
  }

  private next() {
    const first = [...this.waiting].sort((a, b) => rank(a) - rank(b))[0];
    if (!first) return;
    // What is on the screen does not wait for what is not.
    const before = [...this.drawing].filter((d) => d.turn.onScreen || !first.turn.onScreen).length;
    if (before >= (first.turn.onScreen ? AT_ONCE.seen : AT_ONCE.near)) return;
    const now = performance.now();
    const left = Math.max(ripe(first), this.hurried()) - now;
    if (left > 0) return this.look(left);
    this.waiting.delete(first);
    this.drawing.add(first);
    first.draw(() => {
      if (!this.drawing.delete(first)) return; // it had left
      this.took = performance.now() - now;
      this.look();
    });
    this.look();
  }
}
