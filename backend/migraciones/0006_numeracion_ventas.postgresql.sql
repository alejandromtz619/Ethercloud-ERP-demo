-- Numeración de las ventas (numeracion.py): número de nota de pedido (interno, correlativo) y número de la
-- factura preimpresa con su timbrado (001-001-0004984), que sigue al talonario de la imprenta. Únicos por
-- empresa: dos ventas nunca comparten número.
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS numero_nota INTEGER;
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS numero_factura VARCHAR(20);
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS timbrado VARCHAR(8);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ventas_numero_nota ON ventas (empresa_id, numero_nota);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ventas_numero_factura ON ventas (empresa_id, numero_factura);
