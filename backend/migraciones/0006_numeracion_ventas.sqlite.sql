-- Numeración de las ventas. Ver la versión de PostgreSQL.
ALTER TABLE ventas ADD COLUMN numero_nota INTEGER;
ALTER TABLE ventas ADD COLUMN numero_factura VARCHAR(20);
ALTER TABLE ventas ADD COLUMN timbrado VARCHAR(8);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ventas_numero_nota ON ventas (empresa_id, numero_nota);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ventas_numero_factura ON ventas (empresa_id, numero_factura);
