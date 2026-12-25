/**
 * [v2.2] Inventario en memoria para fiados: la pantalla de fiado lo tiene al instante
 * (autocompletado y alertas) y se refresca en segundo plano. Se precarga al abrir
 * el perfil del cliente, antes de entrar a registrar el fiado.
 */
import { inventarioApi } from './api';
import { ProductoBase } from '../utils/matchProducto';

let productos: ProductoBase[] = [];
let cargadoEn = 0;
let enCurso: Promise<ProductoBase[]> | null = null;
const VIGENCIA_MS = 2 * 60 * 1000;

export function catalogoEnMemoria(): ProductoBase[] {
  return productos;
}

/** Descarga el inventario si no hay copia o tiene más de 2 minutos. Nunca lanza error. */
export function refrescarCatalogo(forzar = false): Promise<ProductoBase[]> {
  if (!forzar && productos.length && Date.now() - cargadoEn < VIGENCIA_MS) return Promise.resolve(productos);
  if (enCurso) return enCurso;
  enCurso = inventarioApi.listarProductos()
    .then(r => { productos = r.data || []; cargadoEn = Date.now(); return productos; })
    .catch(() => productos)
    .finally(() => { enCurso = null; });
  return enCurso;
}
