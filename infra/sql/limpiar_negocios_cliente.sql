-- =============================================================================
-- [v2.1] LIMPIEZA: borra TODOS los negocios cliente y sus datos.
--
-- Se CONSERVAN:
--   • el/los negocio(s) de los usuarios con es_superadmin = true (hameaidata) y todos sus datos
--   • configuracion_sistema (claves de Culqi/OpenAI, precios, trial)
--   • alembic_version (las tablas NO se eliminan: solo se vacían las filas de los clientes)
--
-- ⚠ IRREVERSIBLE. Antes: crear un branch de respaldo en Neon (ver README).
-- Cómo correrlo: Neon → SQL Editor → pegar TODO el archivo → Run.
-- El orden de borrado (hijos → padres) es el mismo de app/services/cuenta_service.py
-- (ORDEN_PURGA), que tests/test_cuenta_v2.py verifica que cubre todas las tablas.
-- =============================================================================
begin;

-- 1. Negocios a borrar: todos los que NO tienen un usuario superadmin.
create temp table _purgar on commit drop as
  select n.id from negocios n
  where not exists (select 1 from usuarios u where u.negocio_id = n.id and u.es_superadmin);

-- 2. Seguridad: si no hay ningún superadmin activo, se cancela TODO (no borra nada).
do $$
begin
  if not exists (select 1 from usuarios where es_superadmin and activo) then
    raise exception 'Cancelado: no hay ningún superadmin activo. No se borró nada.';
  end if;
end $$;

-- 3. Vista previa: qué se va a borrar (aparece en el resultado del SQL Editor).
select (select count(*) from _purgar)                                        as negocios_a_borrar,
       (select count(*) from usuarios where negocio_id in (select id from _purgar)) as usuarios_a_borrar,
       (select string_agg(email, ', ') from usuarios where es_superadmin)   as se_conserva_superadmin;

-- 4. Borrado, de tablas hijas a padres.
delete from enlaces_pago               where negocio_id in (select id from _purgar);
delete from actividad_diaria           where negocio_id in (select id from _purgar);
delete from reporte_cliente_resumen    where negocio_id in (select id from _purgar);
delete from reporte_producto_resumen   where negocio_id in (select id from _purgar);
delete from reporte_ventas_diario      where negocio_id in (select id from _purgar);
delete from reporte_ventas_hora        where negocio_id in (select id from _purgar);
delete from reporte_ventas_dia_semana  where negocio_id in (select id from _purgar);
delete from reporte_financiero_mensual where negocio_id in (select id from _purgar);
delete from pagos_venta                where negocio_id in (select id from _purgar);
delete from cambios_venta              where negocio_id in (select id from _purgar);
delete from detalles_venta             where negocio_id in (select id from _purgar);
delete from ventas                     where negocio_id in (select id from _purgar);
delete from movimientos_clientes       where negocio_id in (select id from _purgar);
delete from alias_productos            where negocio_id in (select id from _purgar);
delete from historial_precios          where negocio_id in (select id from _purgar);
delete from aplicaciones_pago          where negocio_id in (select id from _purgar);
delete from productos_proveedor        where negocio_id in (select id from _purgar);
delete from kardex                     where negocio_id in (select id from _purgar);
delete from detalles_compra            where negocio_id in (select id from _purgar);
delete from movimientos_proveedores    where negocio_id in (select id from _purgar);
delete from productos                  where negocio_id in (select id from _purgar);
delete from categorias                 where negocio_id in (select id from _purgar);
delete from proveedores                where negocio_id in (select id from _purgar);
delete from clientes                   where negocio_id in (select id from _purgar);
delete from pagos_suscripcion          where suscripcion_id IN (SELECT id FROM suscripciones WHERE negocio_id in (select id from _purgar));
delete from suscripciones              where negocio_id in (select id from _purgar);
delete from operaciones_diarias        where negocio_id in (select id from _purgar);
delete from tokens_recuperacion        where negocio_id in (select id from _purgar);
delete from sesiones_usuario           where negocio_id in (select id from _purgar);
delete from configuracion_negocio      where negocio_id in (select id from _purgar);
delete from usuarios                   where negocio_id in (select id from _purgar);
delete from negocios                   where id in (select id from _purgar);

-- 5. Comprobación final: debe quedar solo el negocio del superadmin.
select n.nombre as negocio_que_queda, u.email, u.es_superadmin
from negocios n join usuarios u on u.negocio_id = n.id;

commit;
