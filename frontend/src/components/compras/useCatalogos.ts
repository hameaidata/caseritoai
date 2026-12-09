/** [v2.2] Catálogos de compras del país del negocio (se piden una vez por sesión). */
import { useEffect, useState } from 'react';
import { comprasApi } from '../../services/api';
import type { Catalogos } from '../../types/compras';

let cache: Catalogos | null = null;
let negocioCache: string | null = null;

export function useCatalogos(negocioId?: string | null) {
  const [cat, setCat] = useState<Catalogos | null>(negocioCache === negocioId ? cache : null);
  useEffect(() => {
    if (cache && negocioCache === negocioId) { setCat(cache); return; }
    let vivo = true;
    comprasApi.catalogos().then((r) => {
      cache = r.data; negocioCache = negocioId ?? null;
      if (vivo) setCat(r.data);
    }).catch(() => {});
    return () => { vivo = false; };
  }, [negocioId]);
  return cat;
}
