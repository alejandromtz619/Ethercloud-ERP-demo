-- Nota de pedido (etapa S4). Ver la versión de PostgreSQL.
ALTER TABLE ventas ADD COLUMN vendedor_id INTEGER REFERENCES usuarios(id);
ALTER TABLE ventas ADD COLUMN dias_credito INTEGER;
ALTER TABLE ventas ADD COLUMN regimen_turismo BOOLEAN NOT NULL DEFAULT 0;
ALTER TABLE ventas ADD COLUMN pasaporte VARCHAR(50);
ALTER TABLE ventas ADD COLUMN pais VARCHAR(100);
ALTER TABLE venta_items ADD COLUMN cajas INTEGER;
ALTER TABLE creditos_clientes ADD COLUMN fecha_vencimiento DATE;
ALTER TABLE clientes ADD COLUMN numero INTEGER;
ALTER TABLE clientes ADD COLUMN dias_credito INTEGER NOT NULL DEFAULT 0;
ALTER TABLE clientes ADD COLUMN es_turista BOOLEAN NOT NULL DEFAULT 0;
ALTER TABLE clientes ADD COLUMN pais VARCHAR(100);
ALTER TABLE clientes ADD COLUMN pasaporte VARCHAR(50);
UPDATE clientes SET numero = id WHERE numero IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_clientes_numero ON clientes (empresa_id, numero);
CREATE INDEX IF NOT EXISTS ix_ventas_vendedor_id ON ventas (vendedor_id);
