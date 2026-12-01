"""
Cobranzas y recibos (módulo `recibos`).

Sobre los créditos que el ERP ya registra (CreditoCliente, uno por venta a crédito o saldo importado, y sus
PagoCredito) se agrega:
- Cuentas por cobrar por cliente: saldo, vencido, atraso, lo que vence en 7 días.
- Recibo de dinero numerado (numeración "recibo"): un cobro que se reparte entre varias facturas del cliente.
  Cada parte es un PagoCredito del crédito, así lo ven también Clientes y los reportes de siempre.
- Anular un recibo deshace sus pagos (las facturas vuelven a quedar pendientes); el número no se reutiliza.

Los créditos se bloquean (SELECT ... FOR UPDATE) mientras se aplica el cobro: dos cajas cobrando la misma factura
a la vez no la pueden pagar de más.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Callable, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import numeracion
from database import get_db
from models import (Cliente, CreditoCliente, Empresa, PagoCredito, Recibo, ReciboAplicacion, Usuario, Venta,
                    now_paraguay)

FORMAS_PAGO = ("EFECTIVO", "TRANSFERENCIA", "CHEQUE", "TARJETA")


async def _recibos_usado(db: AsyncSession, empresa_id: int, _prefijo: str) -> int:
    return int(await db.scalar(select(func.max(Recibo.numero)).where(Recibo.empresa_id == empresa_id)) or 0)

numeracion.registrar_tipo(numeracion.TipoDocumento("recibo", "Recibo de dinero", numeracion.INTERNO, 104,
                                                   usado=_recibos_usado, modulo="recibos"))


class Aplicacion(BaseModel):
    credito_id: int
    monto: Decimal = Field(..., gt=0, le=Decimal("9999999999999"))


class ReciboCreate(BaseModel):
    empresa_id: int
    cliente_id: int
    forma_pago: Literal["EFECTIVO", "TRANSFERENCIA", "CHEQUE", "TARJETA"] = "EFECTIVO"
    referencia: Optional[str] = Field(None, max_length=120)
    observacion: Optional[str] = Field(None, max_length=500)
    aplicaciones: List[Aplicacion] = Field(..., min_length=1, max_length=500)


class Anulacion(BaseModel):
    motivo: str = Field(..., min_length=3, max_length=500)


def _nombre(c) -> str:
    return " ".join(p for p in (getattr(c, "nombre", None), getattr(c, "apellido", None)) if p) or "—"


def crear_router(usuario_actual: Callable, hoy: Callable[[], date], numero_a_letras: Callable[[int], str]) -> APIRouter:
    """Rutas /cobranzas y /recibos. Se incluyen en el api_router de server.py (token, permiso por ruta y módulo)."""
    router = APIRouter(tags=["recibos"])

    async def _pendientes(db: AsyncSession, empresa_id: int, cliente_id: Optional[int] = None) -> list:
        consulta = (select(CreditoCliente, Cliente, Venta)
                    .join(Cliente, Cliente.id == CreditoCliente.cliente_id)
                    .outerjoin(Venta, Venta.id == CreditoCliente.venta_id)
                    .where(Cliente.empresa_id == empresa_id, CreditoCliente.pagado.is_(False),
                           CreditoCliente.monto_pendiente > 0)
                    .order_by(func.coalesce(CreditoCliente.fecha_vencimiento, CreditoCliente.fecha_venta),
                              CreditoCliente.id))
        if cliente_id:
            consulta = consulta.where(CreditoCliente.cliente_id == cliente_id)
        return (await db.execute(consulta)).all()

    def _credito(c: CreditoCliente, v: Optional[Venta], hoy_: date) -> dict:
        vence = c.fecha_vencimiento
        return {"id": c.id, "venta_id": c.venta_id, "nota": v.numero_nota if v else None,
                "factura": v.numero_factura if v else None, "descripcion": c.descripcion,
                "fecha_venta": c.fecha_venta, "fecha_vencimiento": vence,
                "monto_original": float(c.monto_original), "monto_pendiente": float(c.monto_pendiente),
                "dias_atraso": (hoy_ - vence).days if vence else 0}

    @router.get("/cobranzas/cuentas")
    async def cuentas_por_cobrar(empresa_id: int, cliente_id: Optional[int] = None, db: AsyncSession = Depends(get_db)):
        """Por cliente: lo que debe, lo vencido y sus facturas pendientes (de la más vieja a la más nueva)."""
        hoy_ = hoy()
        cuentas: dict = {}
        for credito, cliente, venta in await _pendientes(db, empresa_id, cliente_id):
            cuenta = cuentas.setdefault(cliente.id, {
                "cliente_id": cliente.id, "cliente_nombre": _nombre(cliente), "cliente_numero": cliente.numero,
                "ruc": cliente.ruc or cliente.cedula, "telefono": cliente.telefono, "dias_credito": cliente.dias_credito,
                "saldo": 0.0, "vencido": 0.0, "vence_7_dias": 0.0, "max_atraso": 0, "proximo_vencimiento": None,
                "creditos": []})
            c = _credito(credito, venta, hoy_)
            cuenta["creditos"].append(c)
            cuenta["saldo"] += c["monto_pendiente"]
            if c["dias_atraso"] > 0:
                cuenta["vencido"] += c["monto_pendiente"]
                cuenta["max_atraso"] = max(cuenta["max_atraso"], c["dias_atraso"])
            elif c["fecha_vencimiento"]:
                if c["fecha_vencimiento"] <= hoy_ + timedelta(days=7):
                    cuenta["vence_7_dias"] += c["monto_pendiente"]
                if not cuenta["proximo_vencimiento"] or c["fecha_vencimiento"] < cuenta["proximo_vencimiento"]:
                    cuenta["proximo_vencimiento"] = c["fecha_vencimiento"]
        return sorted(cuentas.values(), key=lambda x: (-x["vencido"], -x["saldo"]))

    @router.get("/cobranzas/resumen")
    async def resumen_cobranzas(empresa_id: int, db: AsyncSession = Depends(get_db)):
        """Para el dashboard: por cobrar, vencido y los clientes más atrasados."""
        cuentas = await cuentas_por_cobrar(empresa_id, None, db)
        vencidas = [c for c in cuentas if c["vencido"] > 0]
        return {"por_cobrar": sum(c["saldo"] for c in cuentas), "vencido": sum(c["vencido"] for c in vencidas),
                "clientes": len(cuentas), "clientes_vencidos": len(vencidas),
                "mas_atrasados": [{k: c[k] for k in ("cliente_id", "cliente_nombre", "vencido", "max_atraso")}
                                  for c in sorted(vencidas, key=lambda x: -x["max_atraso"])[:5]]}

    async def _dto(db: AsyncSession, recibos: List[Recibo], detalle: bool = False) -> List[dict]:
        if not recibos:
            return []
        ids = [r.id for r in recibos]
        clientes = {c.id: c for c in (await db.execute(
            select(Cliente).where(Cliente.id.in_({r.cliente_id for r in recibos})))).scalars()}
        usuarios = {u.id: u for u in (await db.execute(
            select(Usuario).where(Usuario.id.in_({r.usuario_id for r in recibos if r.usuario_id})))).scalars()}
        aplicaciones: dict = {}
        for a, credito, venta in (await db.execute(
                select(ReciboAplicacion, CreditoCliente, Venta)
                .join(CreditoCliente, CreditoCliente.id == ReciboAplicacion.credito_id)
                .outerjoin(Venta, Venta.id == CreditoCliente.venta_id)
                .where(ReciboAplicacion.recibo_id.in_(ids)).order_by(ReciboAplicacion.id))).all():
            aplicaciones.setdefault(a.recibo_id, []).append({
                "credito_id": credito.id, "venta_id": credito.venta_id, "monto": float(a.monto),
                "nota": venta.numero_nota if venta else None, "factura": venta.numero_factura if venta else None,
                "descripcion": credito.descripcion, "fecha_venta": credito.fecha_venta,
                "vencimiento": credito.fecha_vencimiento, "saldo": float(credito.monto_pendiente)})
        salida = []
        for r in recibos:
            cliente = clientes.get(r.cliente_id)
            u = usuarios.get(r.usuario_id)
            salida.append({
                "id": r.id, "numero": r.numero, "fecha": r.fecha, "cliente_id": r.cliente_id,
                "cliente_nombre": _nombre(cliente), "forma_pago": r.forma_pago, "referencia": r.referencia,
                "observacion": r.observacion, "total": float(r.total), "anulado": r.anulado,
                "anulado_en": r.anulado_en, "motivo_anulacion": r.motivo_anulacion,
                "usuario_nombre": f"{u.nombre} {u.apellido or ''}".strip() if u else None,
                "aplicaciones": aplicaciones.get(r.id, [])})
        if detalle and salida:
            r, d = recibos[0], salida[0]
            empresa = await db.get(Empresa, r.empresa_id)
            cliente = clientes.get(r.cliente_id)
            saldo = await db.scalar(select(func.coalesce(func.sum(CreditoCliente.monto_pendiente), 0)).where(
                CreditoCliente.cliente_id == r.cliente_id, CreditoCliente.pagado.is_(False)))
            d.update({"empresa": {"nombre": empresa.nombre, "ruc": empresa.ruc, "direccion": empresa.direccion,
                                  "telefono": empresa.telefono},
                      "cliente": {"nombre": _nombre(cliente), "ruc": cliente.ruc or cliente.cedula,
                                  "numero": cliente.numero, "direccion": cliente.direccion},
                      "total_letras": numero_a_letras(int(round(r.total))).strip(), "saldo_cliente": float(saldo or 0)})
        return salida

    @router.get("/recibos")
    async def listar_recibos(empresa_id: int, cliente_id: Optional[int] = None, desde: Optional[date] = None,
                             hasta: Optional[date] = None, q: Optional[str] = Query(None, max_length=100),
                             limit: int = Query(300, ge=1, le=2000), db: AsyncSession = Depends(get_db)):
        consulta = select(Recibo).join(Cliente, Cliente.id == Recibo.cliente_id).where(Recibo.empresa_id == empresa_id)
        if cliente_id:
            consulta = consulta.where(Recibo.cliente_id == cliente_id)
        if desde:
            consulta = consulta.where(Recibo.fecha >= datetime.combine(desde, datetime.min.time()))
        if hasta:
            consulta = consulta.where(Recibo.fecha < datetime.combine(hasta + timedelta(days=1), datetime.min.time()))
        if q and q.strip():
            t = q.strip()
            filtro = Cliente.nombre.ilike(f"%{t}%") | Cliente.ruc.ilike(f"%{t}%")
            if t.isdigit():
                filtro = filtro | (Recibo.numero == int(t))
            consulta = consulta.where(filtro)
        recibos = (await db.execute(consulta.order_by(Recibo.fecha.desc(), Recibo.id.desc()).limit(limit))).scalars().all()
        return await _dto(db, recibos)

    @router.get("/recibos/{recibo_id}")
    async def ver_recibo(recibo_id: int, db: AsyncSession = Depends(get_db)):
        recibo = await db.get(Recibo, recibo_id)
        if not recibo:
            raise HTTPException(status_code=404, detail="Recibo no encontrado")
        return (await _dto(db, [recibo], detalle=True))[0]

    @router.post("/recibos")
    async def emitir_recibo(data: ReciboCreate, usuario: Usuario = Depends(usuario_actual),
                            db: AsyncSession = Depends(get_db)):
        cliente = await db.get(Cliente, data.cliente_id)
        if not cliente or cliente.empresa_id != data.empresa_id:
            raise HTTPException(status_code=404, detail="Cliente no encontrado")
        referencia = (data.referencia or "").strip() or None
        if data.forma_pago in ("TRANSFERENCIA", "CHEQUE") and not referencia:
            raise HTTPException(status_code=400, detail="Cargá la referencia (N.º de transferencia o banco y N.º de cheque)")
        ids = [a.credito_id for a in data.aplicaciones]
        if len(set(ids)) != len(ids):
            raise HTTPException(status_code=400, detail="Una factura aparece dos veces en el recibo")
        creditos = {c.id: c for c in (await db.execute(
            select(CreditoCliente).where(CreditoCliente.id.in_(ids)).with_for_update())).scalars()}
        total = Decimal(0)
        for a in data.aplicaciones:
            c = creditos.get(a.credito_id)
            if not c or c.cliente_id != cliente.id:
                raise HTTPException(status_code=400, detail="Una de las facturas no es de este cliente")
            if c.pagado or c.monto_pendiente <= 0:
                raise HTTPException(status_code=409, detail=f"La factura ({c.descripcion}) ya está pagada")
            if Decimal(a.monto) > Decimal(c.monto_pendiente):
                raise HTTPException(status_code=400, detail=f"Se aplica más de lo pendiente ({float(c.monto_pendiente):,.0f} Gs) "
                                                            f"en {c.descripcion}".replace(",", "."))
            total += Decimal(a.monto)
        numero = (await numeracion.siguiente(db, data.empresa_id, "recibo"))["numero"]
        ahora = now_paraguay()
        recibo = Recibo(empresa_id=data.empresa_id, numero=numero, cliente_id=cliente.id, fecha=ahora,
                        forma_pago=data.forma_pago, referencia=referencia, total=total,
                        observacion=(data.observacion or "").strip() or None, usuario_id=usuario.id)
        db.add(recibo)
        await db.flush()
        for a in data.aplicaciones:
            c = creditos[a.credito_id]
            pago = PagoCredito(credito_id=c.id, monto=a.monto, fecha_pago=ahora,
                               observacion=f"Recibo N.º {numero} · {data.forma_pago.lower()}" + (f" {referencia}" if referencia else ""))
            db.add(pago)
            await db.flush()
            c.monto_pendiente = Decimal(c.monto_pendiente) - Decimal(a.monto)
            if c.monto_pendiente <= 0:
                c.monto_pendiente, c.pagado = Decimal(0), True
            db.add(ReciboAplicacion(recibo_id=recibo.id, credito_id=c.id, pago_id=pago.id, monto=a.monto))
        await db.commit()
        return (await _dto(db, [recibo]))[0]

    @router.post("/recibos/{recibo_id}/anular")
    async def anular_recibo(recibo_id: int, data: Anulacion, db: AsyncSession = Depends(get_db)):
        """Deshace el cobro: borra sus pagos y las facturas vuelven a quedar pendientes por lo que se había aplicado."""
        recibo = await db.get(Recibo, recibo_id)
        if not recibo:
            raise HTTPException(status_code=404, detail="Recibo no encontrado")
        if recibo.anulado:
            raise HTTPException(status_code=400, detail="El recibo ya está anulado")
        aplicaciones = (await db.execute(select(ReciboAplicacion).where(ReciboAplicacion.recibo_id == recibo.id))).scalars().all()
        creditos = {c.id: c for c in (await db.execute(select(CreditoCliente).where(
            CreditoCliente.id.in_([a.credito_id for a in aplicaciones])).with_for_update())).scalars()}
        for a in aplicaciones:
            c = creditos[a.credito_id]
            c.monto_pendiente = min(Decimal(c.monto_original), Decimal(c.monto_pendiente) + Decimal(a.monto))
            c.pagado = c.monto_pendiente <= 0
            if a.pago_id:
                pago = await db.get(PagoCredito, a.pago_id)
                if pago:
                    await db.delete(pago)
            a.pago_id = None
        recibo.anulado, recibo.anulado_en, recibo.motivo_anulacion = True, now_paraguay(), data.motivo.strip()
        await db.commit()
        return {"message": f"Recibo N.º {recibo.numero} anulado: las facturas vuelven a quedar pendientes"}

    return router
