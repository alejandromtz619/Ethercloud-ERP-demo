"""
Notas de remisión (módulo `remisiones`): el documento legal para trasladar mercadería, desde una venta (trae sus
productos y seriales) o suelta (traslado entre locales, consignación, reparación...). El vehículo sale de Flota.

No mueve stock: el de una venta ya lo movió la venta. Desde una venta se puede remitir por partes (entregas
parciales), sin pasar de lo vendido de cada producto sumando las remisiones anteriores.

Numeración: con timbrado, el talonario de remisiones (preimpreso, 001-001-0000001); sin timbrado, interna.
La remisión electrónica (SIFEN tipo 7) queda para cuando la instancia tenga facturación electrónica.
"""
from datetime import date
from typing import Callable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import numeracion
from database import get_db
from models import (Cliente, Empresa, EstadoVenta, Producto, Remision, RemisionItem, Usuario, Vehiculo, Venta,
                    VentaItem, now_paraguay)

MOTIVOS = ("Venta", "Traslado entre locales", "Consignación", "Devolución al proveedor", "Exhibición / feria",
           "Reparación / garantía", "Otro")


async def _usado(db: AsyncSession, empresa_id: int, prefijo: str) -> int:
    textos = (await db.execute(select(Remision.numero).where(Remision.empresa_id == empresa_id,
                                                             Remision.numero.like(f"{prefijo}%")))).scalars()
    return max((int(t[len(prefijo):]) for t in textos if t[len(prefijo):].isdigit()), default=0)


async def _usado_interna(db: AsyncSession, empresa_id: int, _prefijo: str) -> int:
    return await _usado(db, empresa_id, "REM-")

numeracion.registrar_tipo(numeracion.TipoDocumento("remision", "Nota de remisión (preimpresa)", numeracion.PREIMPRESO, 7,
                                                   usado=_usado, modulo="remisiones"))
numeracion.registrar_tipo(numeracion.TipoDocumento("remision_interna", "Nota de remisión (sin timbrado)", numeracion.INTERNO,
                                                   106, usado=_usado_interna, modulo="remisiones"))


class ItemRemision(BaseModel):
    producto_id: Optional[int] = None
    descripcion: Optional[str] = Field(None, max_length=255)
    cantidad: int = Field(..., ge=1, le=1_000_000)
    seriales: List[str] = Field(default_factory=list, max_length=10000)


class RemisionCreate(BaseModel):
    empresa_id: int
    venta_id: Optional[int] = None
    destinatario: str = Field(..., max_length=255)
    destinatario_doc: Optional[str] = Field(None, max_length=60)
    motivo: str = Field("Venta", max_length=60)
    fecha_inicio: Optional[date] = None
    fecha_fin: Optional[date] = None
    partida: Optional[str] = Field(None, max_length=300)
    llegada: str = Field(..., max_length=300)
    transportista: Optional[str] = Field(None, max_length=255)
    transportista_ruc: Optional[str] = Field(None, max_length=30)
    vehiculo_id: Optional[int] = None
    chofer: str = Field(..., max_length=255)
    chofer_ci: Optional[str] = Field(None, max_length=30)
    items: List[ItemRemision] = Field(..., min_length=1, max_length=500)


def _t(x: Optional[str]) -> Optional[str]:
    return " ".join((x or "").split()) or None


def crear_router(usuario_actual: Callable, hoy: Callable[[], date]) -> APIRouter:
    router = APIRouter(tags=["remisiones"])

    async def _dtos(db: AsyncSession, remisiones: List[Remision], detalle: bool = False) -> List[dict]:
        if not remisiones:
            return []
        items: dict = {}
        for i in (await db.execute(select(RemisionItem).where(RemisionItem.remision_id.in_([r.id for r in remisiones]))
                                   .order_by(RemisionItem.id))).scalars():
            items.setdefault(i.remision_id, []).append({"producto_id": i.producto_id, "codigo": i.codigo,
                                                        "descripcion": i.descripcion, "cantidad": i.cantidad,
                                                        "seriales": i.seriales or []})
        ventas = {v.id: v for v in (await db.execute(select(Venta).where(
            Venta.id.in_({r.venta_id for r in remisiones if r.venta_id})))).scalars()}
        salida = []
        for r in remisiones:
            v = ventas.get(r.venta_id)
            salida.append({c: getattr(r, c) for c in (
                "id", "numero", "timbrado", "venta_id", "destinatario", "destinatario_doc", "motivo", "fecha_inicio",
                "fecha_fin", "partida", "llegada", "transportista", "transportista_ruc", "vehiculo_id", "vehiculo",
                "chofer", "chofer_ci", "creado_en")} | {
                "factura": v.numero_factura if v else None, "nota": v.numero_nota if v else None,
                "items": items.get(r.id, [])})
        if detalle:
            empresa = await db.get(Empresa, remisiones[0].empresa_id)
            salida[0]["empresa"] = {"nombre": empresa.nombre, "ruc": empresa.ruc, "direccion": empresa.direccion,
                                    "telefono": empresa.telefono}
        return salida

    @router.get("/remisiones")
    async def listar(empresa_id: int, venta_id: Optional[int] = None, desde: Optional[date] = None,
                     hasta: Optional[date] = None, q: Optional[str] = Query(None, max_length=100),
                     limit: int = Query(300, ge=1, le=2000), db: AsyncSession = Depends(get_db)):
        consulta = select(Remision).where(Remision.empresa_id == empresa_id)
        if venta_id:
            consulta = consulta.where(Remision.venta_id == venta_id)
        if desde:
            consulta = consulta.where(Remision.fecha_inicio >= desde)
        if hasta:
            consulta = consulta.where(Remision.fecha_inicio <= hasta)
        if q and q.strip():
            t = f"%{q.strip()}%"
            consulta = consulta.where(Remision.destinatario.ilike(t) | Remision.numero.ilike(t) | Remision.chofer.ilike(t))
        remisiones = (await db.execute(consulta.order_by(Remision.creado_en.desc(), Remision.id.desc()).limit(limit))).scalars().all()
        return await _dtos(db, remisiones)

    @router.get("/remisiones/desde-venta/{venta_id}")
    async def desde_venta(venta_id: int, db: AsyncSession = Depends(get_db)):
        """Lo que trae una remisión hecha desde esta venta: destinatario, su dirección y lo que queda por remitir
        de cada producto (con sus seriales)."""
        venta = await db.get(Venta, venta_id)
        if not venta or venta.estado != EstadoVenta.CONFIRMADA:
            raise HTTPException(status_code=400, detail="Sólo se remiten ventas confirmadas")
        cliente = await db.get(Cliente, venta.cliente_id)
        remitido = dict((await db.execute(select(RemisionItem.producto_id, func.sum(RemisionItem.cantidad))
                                           .join(Remision, Remision.id == RemisionItem.remision_id)
                                           .where(Remision.venta_id == venta.id).group_by(RemisionItem.producto_id))).all())
        items = []
        for item, producto in (await db.execute(select(VentaItem, Producto).join(Producto, Producto.id == VentaItem.producto_id)
                                                .where(VentaItem.venta_id == venta.id).order_by(VentaItem.id))).all():
            if producto.es_servicio:
                continue
            ya = min(int(remitido.get(producto.id) or 0), item.cantidad)
            remitido[producto.id] = int(remitido.get(producto.id) or 0) - ya
            if item.cantidad - ya > 0:
                items.append({"producto_id": producto.id, "codigo": producto.codigo_barra or producto.codigo_interno,
                              "descripcion": producto.nombre, "cantidad": item.cantidad - ya,
                              "seriales": (item.seriales or []) if not ya else []})
        documento = (f"Pasaporte {venta.pasaporte}" if venta.regimen_turismo and venta.pasaporte
                     else (cliente.ruc or cliente.cedula or cliente.pasaporte)) if cliente else None
        return {"venta_id": venta.id, "nota": venta.numero_nota, "factura": venta.numero_factura,
                "destinatario": " ".join(x for x in (cliente.nombre, cliente.apellido) if x) if cliente else "",
                "destinatario_doc": documento, "llegada": cliente.direccion if cliente else None, "items": items}

    @router.get("/remisiones/{remision_id}")
    async def ver(remision_id: int, db: AsyncSession = Depends(get_db)):
        r = await db.get(Remision, remision_id)
        if not r:
            raise HTTPException(status_code=404, detail="Remisión no encontrada")
        return (await _dtos(db, [r], detalle=True))[0]

    @router.post("/remisiones")
    async def emitir(data: RemisionCreate, usuario: Usuario = Depends(usuario_actual), db: AsyncSession = Depends(get_db)):
        destinatario, llegada, chofer = _t(data.destinatario), _t(data.llegada), _t(data.chofer)
        if not destinatario or not llegada or not chofer:
            raise HTTPException(status_code=400, detail="Faltan destinatario, punto de llegada o conductor")
        motivo = _t(data.motivo) or "Venta"
        inicio = data.fecha_inicio or hoy()
        fin = data.fecha_fin or inicio
        if fin < inicio:
            raise HTTPException(status_code=400, detail="El fin del traslado es anterior al inicio")
        vehiculo_txt = None
        if data.vehiculo_id:
            vehiculo = await db.get(Vehiculo, data.vehiculo_id)
            if not vehiculo or vehiculo.empresa_id != data.empresa_id:
                raise HTTPException(status_code=400, detail="Vehículo inexistente")
            tipo = vehiculo.tipo.value if hasattr(vehiculo.tipo, "value") else str(vehiculo.tipo)
            vehiculo_txt = f"{tipo.title()} · chapa {vehiculo.chapa}"

        productos = {p.id: p for p in (await db.execute(select(Producto).where(
            Producto.id.in_({i.producto_id for i in data.items if i.producto_id})))).scalars()}
        venta = None
        if data.venta_id:
            venta = await db.get(Venta, data.venta_id)
            if not venta or venta.empresa_id != data.empresa_id:
                raise HTTPException(status_code=404, detail="Venta no encontrada")
            if venta.estado != EstadoVenta.CONFIRMADA:
                raise HTTPException(status_code=400, detail="Sólo se remiten ventas confirmadas")
            vendido = dict((await db.execute(select(VentaItem.producto_id, func.sum(VentaItem.cantidad))
                                              .where(VentaItem.venta_id == venta.id).group_by(VentaItem.producto_id))).all())
            remitido = dict((await db.execute(select(RemisionItem.producto_id, func.sum(RemisionItem.cantidad))
                                               .join(Remision, Remision.id == RemisionItem.remision_id)
                                               .where(Remision.venta_id == venta.id).group_by(RemisionItem.producto_id))).all())
            pedido: dict = {}
            for i in data.items:
                if not i.producto_id or i.producto_id not in vendido:
                    raise HTTPException(status_code=400, detail="Desde una venta sólo se remiten sus productos")
                pedido[i.producto_id] = pedido.get(i.producto_id, 0) + i.cantidad
            for pid, cantidad in pedido.items():
                queda = int(vendido[pid]) - int(remitido.get(pid) or 0)
                if cantidad > queda:
                    nombre = productos[pid].nombre if pid in productos else "producto"
                    raise HTTPException(status_code=400, detail=f"{nombre}: quedan {max(queda, 0)} por remitir de esa venta")
        renglones = []
        for i in data.items:
            p = productos.get(i.producto_id) if i.producto_id else None
            if i.producto_id and (not p or p.empresa_id != data.empresa_id):
                raise HTTPException(status_code=400, detail="Producto inexistente")
            descripcion = _t(i.descripcion) or (p.nombre if p else None)
            if not descripcion:
                raise HTTPException(status_code=400, detail="Un renglón no tiene descripción")
            renglones.append((p, descripcion, i))

        try:
            n = await numeracion.siguiente(db, data.empresa_id, "remision")
            numero, timbrado = n["texto"], n["timbrado"]
        except numeracion.SinTimbrado:
            n = await numeracion.siguiente(db, data.empresa_id, "remision_interna")
            numero, timbrado = f"REM-{n['numero']:07d}", None
        except numeracion.TimbradoNoVigente as e:
            raise HTTPException(status_code=400, detail=f"{e}: cargá el timbrado nuevo en Configuración")
        empresa = await db.get(Empresa, data.empresa_id)
        remision = Remision(empresa_id=data.empresa_id, numero=numero, timbrado=timbrado, venta_id=venta.id if venta else None,
                            destinatario=destinatario, destinatario_doc=_t(data.destinatario_doc), motivo=motivo,
                            fecha_inicio=inicio, fecha_fin=fin, partida=_t(data.partida) or (empresa.direccion if empresa else None),
                            llegada=llegada, transportista=_t(data.transportista) or (empresa.nombre if empresa else None),
                            transportista_ruc=_t(data.transportista_ruc) or (empresa.ruc if empresa else None),
                            vehiculo_id=data.vehiculo_id, vehiculo=vehiculo_txt, chofer=chofer, chofer_ci=_t(data.chofer_ci),
                            usuario_id=usuario.id, creado_en=now_paraguay())
        db.add(remision)
        await db.flush()
        for p, descripcion, i in renglones:
            seriales = [s.strip() for s in i.seriales if s and s.strip()] or None
            db.add(RemisionItem(remision_id=remision.id, producto_id=p.id if p else None,
                                codigo=(p.codigo_barra or p.codigo_interno) if p else None, descripcion=descripcion,
                                cantidad=i.cantidad, seriales=seriales))
        await db.commit()
        return (await _dtos(db, [remision]))[0]

    return router
