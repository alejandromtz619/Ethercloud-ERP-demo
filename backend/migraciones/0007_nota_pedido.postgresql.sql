-- Nota de pedido (etapa S4): vendedor, días de crédito, régimen turismo (venta exenta a un turista extranjero,
-- con su pasaporte y país) y cajas por renglón. El crédito de la venta guarda su vencimiento. Los clientes
-- tienen número propio (el código del sistema anterior), días de crédito y datos de turista.
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS vendedor_id INTEGER REFERENCES usuarios(id);
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS dias_credito INTEGER;
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS regimen_turismo BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS pasaporte VARCHAR(50);
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS pais VARCHAR(100);
ALTER TABLE venta_items ADD COLUMN IF NOT EXISTS cajas INTEGER;
ALTER TABLE creditos_clientes ADD COLUMN IF NOT EXISTS fecha_vencimiento DATE;
ALTER TABLE clientes ADD COLUMN IF NOT EXISTS numero INTEGER;
ALTER TABLE clientes ADD COLUMN IF NOT EXISTS dias_credito INTEGER NOT NULL DEFAULT 0;
ALTER TABLE clientes ADD COLUMN IF NOT EXISTS es_turista BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE clientes ADD COLUMN IF NOT EXISTS pais VARCHAR(100);
ALTER TABLE clientes ADD COLUMN IF NOT EXISTS pasaporte VARCHAR(50);
-- Los clientes que ya existen toman su id como número
UPDATE clientes SET numero = id WHERE numero IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_clientes_numero ON clientes (empresa_id, numero);
CREATE INDEX IF NOT EXISTS ix_ventas_vendedor_id ON ventas (vendedor_id);
