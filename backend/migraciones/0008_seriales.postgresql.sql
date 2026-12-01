-- Seriales (etapa S6): los números de serie que se eligen en cada renglón de venta. Se guardan con el renglón
-- (también en una venta pendiente) y pasan a VENDIDO en producto_seriales al confirmar la venta.
-- La tabla producto_seriales es nueva: la crea create_all() desde los modelos.
ALTER TABLE venta_items ADD COLUMN seriales JSON;
