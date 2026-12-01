-- Productos para comercio (tiendas que venden mercadería y servicios):
-- código interno propio de la tienda (único por empresa, aparte del código de barras), servicios sin stock
-- (honorarios, mano de obra), apto para el régimen de turismo, unidades por caja (la nota de pedido carga
-- cajas) y control de seriales (bicicletas, electrónica: uno por unidad).
ALTER TABLE productos ADD COLUMN IF NOT EXISTS codigo_interno VARCHAR(50);
ALTER TABLE productos ADD COLUMN IF NOT EXISTS es_servicio BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE productos ADD COLUMN IF NOT EXISTS apto_regimen BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE productos ADD COLUMN IF NOT EXISTS unidades_por_caja INTEGER NOT NULL DEFAULT 1;
ALTER TABLE productos ADD COLUMN IF NOT EXISTS controla_serial BOOLEAN NOT NULL DEFAULT FALSE;
CREATE UNIQUE INDEX IF NOT EXISTS uq_productos_codigo_interno ON productos (empresa_id, codigo_interno);
