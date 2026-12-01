-- Productos para comercio. Ver la versión de PostgreSQL.
ALTER TABLE productos ADD COLUMN codigo_interno VARCHAR(50);
ALTER TABLE productos ADD COLUMN es_servicio BOOLEAN NOT NULL DEFAULT 0;
ALTER TABLE productos ADD COLUMN apto_regimen BOOLEAN NOT NULL DEFAULT 1;
ALTER TABLE productos ADD COLUMN unidades_por_caja INTEGER NOT NULL DEFAULT 1;
ALTER TABLE productos ADD COLUMN controla_serial BOOLEAN NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS uq_productos_codigo_interno ON productos (empresa_id, codigo_interno);
