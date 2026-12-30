import { ReactNode, useEffect } from 'react';
import { IconButton } from '../icons';
import { tr } from '../lang';
import { Alone, openWindow, useWindowed } from '../popout';
import { Area, href, useRoute } from '../route';

/** The name of a group and its screens: the id in the address and the label. */
export type Groups = [string, Record<string, string>][];

/** The screen last open in each group, so that coming back to a group opens it again. Each window has its own. */
const lastKey = (area: Area, group: string) => `cotejo.aba.${area}.${group}`;

/** The menu of an area with many screens: the groups, and under them only the screens of the group that is open. It also takes the area to a window of its own. */
export function AreaNav({ area, label, groups, current, params, action }: {
  area: Alone; label: string; groups: Groups; current: string;
  /** What goes along in the address to another screen. */
  params?: (to: string) => Parameters<typeof href>[2];
  /** What can be done with the screen that is open, whichever it is. */
  action?: ReactNode;
}) {
  const [open, screens] = groups.find(([, all]) => current in all) ?? groups[0];
  const { params: now } = useRoute();
  const windowed = useWindowed();
  useEffect(() => sessionStorage.setItem(lastKey(area, open), current), [area, open, current]);

  const target = (group: string, all: Record<string, string>) => {
    if (group === open) return current;
    const last = sessionStorage.getItem(lastKey(area, group));
    return last && last in all ? last : Object.keys(all)[0];
  };
  const to = (id: string) => href(area, id, params?.(id));
  return (
    <nav aria-label={label} className="mb-4">
      <div className="flex flex-wrap gap-x-2 border-b border-line">
        {groups.map(([group, all]) => (
          <a key={group} className="group-tab" aria-selected={group === open} aria-current={group === open ? 'true' : undefined} href={to(target(group, all))}>{group}</a>
        ))}
      </div>
      <div role="group" aria-label={open} className="flex flex-wrap gap-1 pt-2">
        {Object.entries(screens).map(([id, name]) => (
          <a key={id} className="tab" aria-selected={id === current} aria-current={id === current ? 'page' : undefined} href={to(id)}>{name}</a>
        ))}
        <span className="ml-auto self-center flex items-center gap-2">
          {action}
          {!windowed && <IconButton picture="window" name={tr`Janela separada`} hint={tr`Esta área em uma janela ao lado do Leitor, em que cada citação clicada abre no livro`} onClick={() => openWindow(area, { id: current, params: now })} />}
        </span>
      </div>
    </nav>
  );
}
