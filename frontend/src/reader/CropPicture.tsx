import { useEffect, useState } from 'react';
import { api } from '../api';
import { tr } from '../lang';
import type { Area } from '../types';

/** The picture of a crop, drawn from the page. `width` is how wide it may be on the screen, and until it comes its place is kept. */
export function CropPicture({ id, area, width, className = '' }: { id: number; area: Area; width: number; className?: string }) {
  const src = api.cropImage(id, area, Math.ceil(width * Math.min(2, devicePixelRatio)));
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  if (failed) return <span className="block text-xs text-muted">{tr`Não consegui desenhar este recorte.`}</span>;
  // In a page that is turned the picture has its sides changed, and once it comes the browser goes by it.
  return <img src={src} alt={tr`Recorte da página`} loading="lazy" draggable={false} width={Math.round(area[2] - area[0])} height={Math.round(area[3] - area[1])} className={`block w-auto h-auto max-w-full rounded-sm ${className}`} onError={() => setFailed(true)} />;
}
