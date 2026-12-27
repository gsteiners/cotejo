/** A drawing as it is in its file. */
export interface Scene { elements: { type: string; isDeleted?: boolean }[]; appState?: Record<string, unknown>; files?: Record<string, unknown> }

/**
 * What the Excalidraw we have can draw. The plugin of Obsidian may have a newer one, with kinds of element that ours would throw away when
 * opening the file: a drawing with one of them is only shown, and never written.
 */
const DRAWN = new Set(['rectangle', 'diamond', 'ellipse', 'line', 'draw', 'arrow', 'freedraw', 'text', 'image', 'frame', 'magicframe', 'iframe', 'embeddable']);
export const strange = (scene: Scene) => [...new Set(scene.elements.filter((e) => !e.isDeleted && !DRAWN.has(e.type)).map((e) => e.type))];
