"""
Notas de crédito internas o preimpresas (con el módulo `recibos`): devoluciones y ajustes sobre los renglones de
una venta confirmada. La NC electrónica (SIFEN) sigue en fiscal/: es otro documento y no mueve stock ni deuda.

Por renglón: cantidad, precio (menor o igual al de la venta: una diferencia de precio es una NC sin devolución),
si la mercadería vuelve al stock y, en productos con serial, cuáles vuelven. Al emitirla:
- lo que reingresa vuelve al almacén del que salió (a sus lotes FIFO, como la anulación de una venta);
- los seriales vuelven DISPONIBLES (si reingresan) o quedan DEVUELTOS (falla, sin reingreso);
- si la venta fue a crédito y tiene saldo, se descuenta de esa deuda; lo que sobra es un reintegro al cliente.

Topes: no se acredita más que el importe de cada renglón ni se reingresan más unidades que las vendidas, sumando
las NC anteriores. Una venta con NC no se puede anular (se devolvería dos veces).

Numeración: con timbrado, el talonario de notas de crédito (preimpreso, 001-001-0000001); sin timbrado, un
número interno.
"""
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Awaitable, Callable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import numeracion
from database import get_db
from models import (Cliente, CreditoCliente, Empresa, EstadoVenta, MovimientoStock, NotaCredito, NotaCreditoItem,
                    Producto, ProductoSerial, StockActual, TipoMovimientoStock, Usuario, Venta, VentaItem,
                    now_paraguay)


async def _nc_usado(db: AsyncSession, empresa_id: int, prefijo: str) -> int:
    textos = (await db.execute(select(NotaCredito.numero).where(NotaCredito.empresa_id == empresa_id,
                                                                NotaCredito.numero.like(f"{prefijo}%")))).scalars()
    return max((int(t[len(prefijo):]) for t in textos if t[len(prefijo):].isdigit()), default=0)


async def _nc_interna_usado(db: AsyncSession, empresa_id: int, _prefijo: str) -> int:
    return await _nc_usado(db, empresa_id, "NC-")

numeracion.registrar_tipo(numeracion.TipoDocumento("nota_credito", "Nota de crédito (preimpresa)", numeracion.PREIMPRESO, 5,
                                                   usado=_nc_usado, modulo="recibos"))
numeracion.registrar_tipo(numeracion.TipoDocumento("nota_credito_interna", "Nota de crédito (sin timbrado)",
                                                   numeracion.INTERNO, 105, usado=_nc_interna_usado, modulo="recibos"))


class ItemNC(BaseModel):
    venta_item_id: int
    cantidad: int = Field(..., ge=1, le=1_000_000)
    precio_unitario: Optional[Decimal] = Field(None, ge=0)     # vacío: el de la venta
    reingresa: bool = True
    seriales: List[str] = Field(default_factory=list, max_length=10000)


class NCCreate(BaseModel):
    empresa_id: int
    venta_id: int
    motivo: str = Field(..., min_length=3, max_length=200)
    items: List[ItemNC] = Field(..., min_length=1, max_length=500)


def _redondo(x: Decimal) -> Decimal:
    return x.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


async def tiene_notas(db: AsyncSession, venta_id: int) -> bool:
    return bool(await db.scalar(select(NotaCredito.id).where(NotaCredito.venta_id == venta_id).limit(1)))


async def _acreditado(db: AsyncSession, venta_id: int) -> dict:
    """Por renglón de la venta: importe ya acreditado y unidades ya reingresadas en NC anteriores."""
    filas = (await db.execute(select(NotaCreditoItem.venta_item_id, func.sum(NotaCreditoItem.total),
                                     func.sum(NotaCreditoItem.cantidad).filter(NotaCreditoItem.reingresa.is_(True)),
                                     func.sum(NotaCreditoItem.cantidad))
                              .join(NotaCredito, NotaCredito.id == NotaCreditoItem.nota_id)
                              .where(NotaCredito.venta_id == venta_id).group_by(NotaCreditoItem.venta_item_id))).all()
    return {vi: {"importe": Decimal(t or 0), "reingresado": int(r or 0), "cantidad": int(c or 0)} for vi, t, r, c in filas}


def crear_router(usuario_actual: Callable, hoy: Callable[[], date], numero_a_letras: Callable[[int], str],
                 restaurar_fifo: Callable[..., Awaitable], recalcular_costo: Callable[..., Awaitable],
                 seriales_activo: Callable[[], bool], documento_cliente: Callable) -> APIRouter:
    """Rutas /notas-credito y /ventas/{id}/devolvible (en el api_router de server.py)."""
    router = APIRouter(tags=["notas de crédito"])

    async def _venta(db: AsyncSession, venta_id: int, empresa_id: Optional[int] = None) -> Venta:
        venta = await db.get(Venta, venta_id)
        if not venta or (empresa_id and venta.empresa_id != empresa_id):
            raise HTTPException(status_code=404, detail="Venta no encontrada")
        if venta.estado != EstadoVenta.CONFIRMADA:
            raise HTTPException(status_code=400, detail="Sólo se emiten notas de crédito sobre ventas confirmadas")
        return venta

    def _factor(venta: Venta, items: List[VentaItem]) -> Decimal:
        """El descuento del cliente se aplicó sobre el total: la NC lo respeta en la misma proporción."""
        subtotal = sum((Decimal(i.total) for i in items), Decimal(0))
        return Decimal(venta.total) / subtotal if subtotal > 0 else Decimal(1)

    @router.get("/ventas/{venta_id}/devolvible")
    async def devolvible(venta_id: int, db: AsyncSession = Depends(get_db)):
        """Lo que todavía se puede devolver o acreditar de cada renglón de la venta."""
        venta = await _venta(db, venta_id)
        cliente = await db.get(Cliente, venta.cliente_id)
        items = (await db.execute(select(VentaItem, Producto).outerjoin(Producto, Producto.id == VentaItem.producto_id)
                                  .where(VentaItem.venta_id == venta.id).order_by(VentaItem.id))).all()
        previo = await _acreditado(db, venta.id)
        factor = _factor(venta, [i for i, _ in items])
        vendidos = {}
        for s in (await db.execute(select(ProductoSerial).where(ProductoSerial.venta_id == venta.id,
                                                                ProductoSerial.estado == "VENDIDO"))).scalars():
            vendidos.setdefault(s.venta_item_id, []).append(s.serial)
        credito = await db.scalar(select(CreditoCliente).where(CreditoCliente.venta_id == venta.id))
        salida = []
        for item, producto in items:
            p = previo.get(item.id, {"importe": Decimal(0), "reingresado": 0, "cantidad": 0})
            importe = _redondo(Decimal(item.total) * factor)
            salida.append({
                "venta_item_id": item.id, "producto_id": item.producto_id,
                "producto_nombre": producto.nombre if producto else "Ítem", "cantidad": item.cantidad,
                "precio_unitario": float(_redondo(Decimal(item.precio_unitario) * factor)), "tasa_iva": item.tasa_iva,
                "ya_devuelto": p["reingresado"], "ya_acreditado": float(p["importe"]),
                "devolvible": max(0, item.cantidad - p["reingresado"]),
                "importe_disponible": float(max(Decimal(0), importe - p["importe"])),
                "es_servicio": bool(producto and producto.es_servicio),
                "controla_serial": bool(producto and producto.controla_serial and seriales_activo()),
                "seriales_devolvibles": vendidos.get(item.id, [])})
        return {"venta_id": venta.id, "nota": venta.numero_nota, "factura": venta.numero_factura,
                "fecha": venta.creado_en, "tipo_pago": venta.tipo_pago.value if venta.tipo_pago else None,
                "regimen_turismo": venta.regimen_turismo, "cliente_nombre": cliente.nombre if cliente else None,
                "pendiente": float(credito.monto_pendiente) if credito and not credito.pagado else 0.0, "items": salida}

    async def _reingresar(db: AsyncSession, venta_id: int, producto_id: int, cantidad: int, nota_id: int) -> None:
        """Vuelve al almacén del que salió (el de la mayor salida de esa venta), a sus lotes FIFO."""
        salidas = (await db.execute(select(MovimientoStock).where(
            MovimientoStock.referencia_tipo == "venta", MovimientoStock.referencia_id == venta_id,
            MovimientoStock.producto_id == producto_id, MovimientoStock.tipo == TipoMovimientoStock.SALIDA)
            .order_by(MovimientoStock.cantidad))).scalars().all()
        if not salidas:
            raise HTTPException(status_code=400, detail="No se encontró la salida de stock de esa venta")
        almacen_id = salidas[0].almacen_id
        stock = await db.scalar(select(StockActual).where(StockActual.producto_id == producto_id,
                                                          StockActual.almacen_id == almacen_id))
        if stock:
            stock.cantidad += cantidad
        else:
            db.add(StockActual(producto_id=producto_id, almacen_id=almacen_id, cantidad=cantidad))
        await restaurar_fifo(db, producto_id, almacen_id, cantidad)
        db.add(MovimientoStock(producto_id=producto_id, almacen_id=almacen_id, tipo=TipoMovimientoStock.ENTRADA,
                               cantidad=cantidad, referencia_tipo="NOTA_CREDITO", referencia_id=nota_id,
                               cantidad_restante=None, notas="Devolución (nota de crédito)", creado_en=now_paraguay()))
        await recalcular_costo(db, producto_id)

    @router.post("/notas-credito")
    async def emitir_nc(data: NCCreate, usuario: Usuario = Depends(usuario_actual), db: AsyncSession = Depends(get_db)):
        venta = await _venta(db, data.venta_id, data.empresa_id)
        items = {i.id: i for i in (await db.execute(select(VentaItem).where(VentaItem.venta_id == venta.id))).scalars()}
        productos = {p.id: p for p in (await db.execute(select(Producto).where(
            Producto.id.in_({i.producto_id for i in items.values() if i.producto_id})))).scalars()}
        previo = await _acreditado(db, venta.id)
        factor = _factor(venta, list(items.values()))
        vistos, renglones = set(), []
        for x in data.items:
            item = items.get(x.venta_item_id)
            if not item:
                raise HTTPException(status_code=400, detail="Un renglón no es de esta venta")
            if item.id in vistos:
                raise HTTPException(status_code=400, detail="Un renglón aparece dos veces")
            vistos.add(item.id)
            producto = productos.get(item.producto_id)
            nombre = producto.nombre if producto else "Ítem"
            p = previo.get(item.id, {"importe": Decimal(0), "reingresado": 0, "cantidad": 0})
            precio_venta = _redondo(Decimal(item.precio_unitario) * factor)
            precio = Decimal(x.precio_unitario) if x.precio_unitario is not None else precio_venta
            if precio > precio_venta:
                raise HTTPException(status_code=400, detail=f"{nombre}: el precio no puede ser mayor al de la venta")
            if x.cantidad > item.cantidad:
                raise HTTPException(status_code=400, detail=f"{nombre}: se vendieron {item.cantidad}")
            reingresa = x.reingresa and bool(producto) and not producto.es_servicio
            if reingresa and x.cantidad > item.cantidad - p["reingresado"]:
                raise HTTPException(status_code=400, detail=f"{nombre}: ya volvieron {p['reingresado']} de {item.cantidad}")
            total = _redondo(precio * x.cantidad)
            disponible = _redondo(Decimal(item.total) * factor) - p["importe"]
            if total > disponible:
                raise HTTPException(status_code=400, detail=f"{nombre}: ya se acreditó lo que valía el renglón "
                                                            f"(quedan {float(max(disponible, 0)):,.0f} Gs)".replace(",", "."))
            seriales = [" ".join(s.split()) for s in x.seriales if s and s.strip()]
            if producto and producto.controla_serial and seriales_activo():
                if reingresa and len(seriales) != x.cantidad:
                    raise HTTPException(status_code=400, detail=f"{nombre}: indicá los {x.cantidad} seriales que vuelven")
                vendidos = set((await db.execute(select(ProductoSerial.serial).where(
                    ProductoSerial.venta_item_id == item.id, ProductoSerial.estado == "VENDIDO"))).scalars())
                malos = [s for s in seriales if s not in vendidos]
                if malos or len(set(seriales)) != len(seriales):
                    raise HTTPException(status_code=400, detail=f"{nombre}: el serial {(malos or seriales)[0]} no es de esta venta "
                                                                "o ya volvió")
            elif seriales:
                seriales = []
            renglones.append((item, producto, nombre, x.cantidad, precio, total, reingresa, seriales))

        total = sum((r[5] for r in renglones), Decimal(0))
        if total <= 0:
            raise HTTPException(status_code=400, detail="La nota de crédito no tiene importe")
        try:
            n = await numeracion.siguiente(db, venta.empresa_id, "nota_credito")
            numero, timbrado = n["texto"], n["timbrado"]
        except numeracion.SinTimbrado:
            n = await numeracion.siguiente(db, venta.empresa_id, "nota_credito_interna")
            numero, timbrado = f"NC-{n['numero']:07d}", None
        except numeracion.TimbradoNoVigente as e:
            raise HTTPException(status_code=400, detail=f"{e}: cargá el timbrado nuevo en Configuración")

        credito = await db.scalar(select(CreditoCliente).where(CreditoCliente.venta_id == venta.id).with_for_update())
        descontado = Decimal(0)
        if credito and not credito.pagado and credito.monto_pendiente > 0:
            descontado = min(Decimal(credito.monto_pendiente), total)
            credito.monto_pendiente = Decimal(credito.monto_pendiente) - descontado
            if credito.monto_pendiente <= 0:
                credito.monto_pendiente, credito.pagado = Decimal(0), True
        iva_10, iva_5 = _iva_por_tasa(renglones)
        nota = NotaCredito(empresa_id=venta.empresa_id, numero=numero, timbrado=timbrado, venta_id=venta.id,
                           cliente_id=venta.cliente_id, motivo=data.motivo.strip(), total=total, iva_10=iva_10,
                           iva_5=iva_5, descontado_credito=descontado, reintegro=total - descontado,
                           usuario_id=usuario.id, fecha=now_paraguay())
        db.add(nota)
        await db.flush()
        for item, producto, nombre, cantidad, precio, tot, reingresa, seriales in renglones:
            db.add(NotaCreditoItem(nota_id=nota.id, venta_item_id=item.id, producto_id=item.producto_id, descripcion=nombre,
                                   cantidad=cantidad, precio_unitario=precio, tasa_iva=item.tasa_iva, total=tot,
                                   reingresa=reingresa, seriales=seriales or None))
            if reingresa:
                await _reingresar(db, venta.id, item.producto_id, cantidad, nota.id)
            if seriales:
                for s in (await db.execute(select(ProductoSerial).where(ProductoSerial.venta_item_id == item.id,
                                                                        ProductoSerial.serial.in_(seriales)))).scalars():
                    if reingresa:
                        s.estado, s.venta_id, s.venta_item_id, s.vendido_en = "DISPONIBLE", None, None, None
                    else:
                        s.estado = "DEVUELTO"
        await db.commit()
        return (await _dtos(db, [nota]))[0]

    def _iva_por_tasa(renglones) -> tuple:
        """IVA incluido de lo acreditado, por tasa (como la factura: 10 % → /11, 5 % → /21)."""
        por_tasa = {10: Decimal(0), 5: Decimal(0)}
        for r in renglones:
            if r[0].tasa_iva in por_tasa:
                por_tasa[r[0].tasa_iva] += r[5]
        return _redondo(por_tasa[10] / 11), _redondo(por_tasa[5] / 21)

    async def _dtos(db: AsyncSession, notas: List[NotaCredito], detalle: bool = False) -> List[dict]:
        if not notas:
            return []
        ventas = {v.id: v for v in (await db.execute(select(Venta).where(Venta.id.in_({n.venta_id for n in notas})))).scalars()}
        clientes = {c.id: c for c in (await db.execute(select(Cliente).where(Cliente.id.in_({n.cliente_id for n in notas})))).scalars()}
        items: dict = {}
        for i in (await db.execute(select(NotaCreditoItem).where(NotaCreditoItem.nota_id.in_([n.id for n in notas]))
                                   .order_by(NotaCreditoItem.id))).scalars():
            items.setdefault(i.nota_id, []).append({
                "venta_item_id": i.venta_item_id, "producto_id": i.producto_id, "descripcion": i.descripcion,
                "cantidad": i.cantidad, "precio_unitario": float(i.precio_unitario), "tasa_iva": i.tasa_iva,
                "total": float(i.total), "reingresa": i.reingresa, "seriales": i.seriales or []})
        salida = []
        for n in notas:
            v, c = ventas.get(n.venta_id), clientes.get(n.cliente_id)
            salida.append({
                "id": n.id, "numero": n.numero, "timbrado": n.timbrado, "fecha": n.fecha, "venta_id": n.venta_id,
                "nota": v.numero_nota if v else None, "factura": v.numero_factura if v else None,
                "cliente_id": n.cliente_id, "cliente_nombre": c.nombre if c else None, "motivo": n.motivo,
                "total": float(n.total), "iva_10": float(n.iva_10), "iva_5": float(n.iva_5),
                "descontado_credito": float(n.descontado_credito), "reintegro": float(n.reintegro),
                "regimen_turismo": bool(v and v.regimen_turismo), "items": items.get(n.id, [])})
        if detalle:
            n, d = notas[0], salida[0]
            empresa = await db.get(Empresa, n.empresa_id)
            u = await db.get(Usuario, n.usuario_id) if n.usuario_id else None
            v, c = ventas.get(n.venta_id), clientes.get(n.cliente_id)
            if n.descontado_credito > 0:
                aplicacion = f"Descontado de la cuenta del cliente: Gs. {float(n.descontado_credito):,.0f}".replace(",", ".")
                if n.reintegro > 0:
                    aplicacion += f" · reintegro Gs. {float(n.reintegro):,.0f}".replace(",", ".")
            else:
                aplicacion = f"Reintegro al cliente: Gs. {float(n.reintegro):,.0f}".replace(",", ".")
            d.update({"empresa": {"nombre": empresa.nombre, "ruc": empresa.ruc, "direccion": empresa.direccion,
                                  "telefono": empresa.telefono},
                      "cliente": {"nombre": " ".join(x for x in (c.nombre, c.apellido) if x),
                                  "documento": documento_cliente(v, c) or "—", "direccion": c.direccion},
                      "usuario_nombre": f"{u.nombre} {u.apellido or ''}".strip() if u else None,
                      "total_letras": numero_a_letras(int(round(n.total))).strip(), "aplicacion": aplicacion})
        return salida

    @router.get("/notas-credito")
    async def listar_nc(empresa_id: int, cliente_id: Optional[int] = None, venta_id: Optional[int] = None,
                        desde: Optional[date] = None, hasta: Optional[date] = None,
                        q: Optional[str] = Query(None, max_length=100), limit: int = Query(300, ge=1, le=2000),
                        db: AsyncSession = Depends(get_db)):
        consulta = (select(NotaCredito).join(Cliente, Cliente.id == NotaCredito.cliente_id)
                    .join(Venta, Venta.id == NotaCredito.venta_id).where(NotaCredito.empresa_id == empresa_id))
        if cliente_id:
            consulta = consulta.where(NotaCredito.cliente_id == cliente_id)
        if venta_id:
            consulta = consulta.where(NotaCredito.venta_id == venta_id)
        if desde:
            consulta = consulta.where(NotaCredito.fecha >= datetime.combine(desde, datetime.min.time()))
        if hasta:
            consulta = consulta.where(NotaCredito.fecha < datetime.combine(hasta + timedelta(days=1), datetime.min.time()))
        if q and q.strip():
            t = f"%{q.strip()}%"
            consulta = consulta.where(Cliente.nombre.ilike(t) | NotaCredito.numero.ilike(t) | Venta.numero_factura.ilike(t))
        notas = (await db.execute(consulta.order_by(NotaCredito.fecha.desc(), NotaCredito.id.desc()).limit(limit))).scalars().all()
        return await _dtos(db, notas)

    @router.get("/notas-credito/{nota_id}")
    async def ver_nc(nota_id: int, db: AsyncSession = Depends(get_db)):
        nota = await db.get(NotaCredito, nota_id)
        if not nota:
            raise HTTPException(status_code=404, detail="Nota de crédito no encontrada")
        return (await _dtos(db, [nota], detalle=True))[0]

    return router
