"""
Compras (módulo `compras`): la factura de un proveedor como documento.

Al grabar una compra:
- cada renglón hace una entrada de stock con la misma lógica que POST /stock/entrada (registrar_entrada en
  server.py): suma al almacén, deja el movimiento como lote FIFO, actualiza el costo del producto con el costo
  promedio ponderado (CPP) y, si se indica, el precio de venta;
- los gastos de la compra (flete, despacho) se reparten entre los renglones según su valor y suben el costo
  unitario que entra al stock, pero no la deuda: se le deben al transportista o al despachante, no al proveedor;
- a crédito, la factura entera queda como UNA deuda con el proveedor (se paga desde Proveedores), con el
  vencimiento a los días de crédito desde la fecha de la factura.

La misma factura del mismo proveedor no se puede cargar dos veces. Cada compra lleva un N.º interno propio
(numeración "compra", Configuración › Timbrado y numeración).

Con el módulo `seriales`, los productos que controlan número de serie piden uno por unidad recibida
(seriales.py): entran DISPONIBLES, ligados a la compra.
"""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Awaitable, Callable, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

import numeracion
import seriales as seriales_
from database import get_db
from models import (Almacen, Categoria, Compra, CompraGasto, CompraItem, DeudaProveedor, Marca, Producto,
                    ProductoSerial, Proveedor, ProveedorProducto, StockActual, Usuario)

CONTADO, CREDITO = "CONTADO", "CREDITO"
DIAS_CREDITO_POR_DEFECTO = 30


# ------------------------------------------------------------------ numeración

async def _compras_usado(db: AsyncSession, empresa_id: int, _prefijo: str) -> int:
    return int(await db.scalar(select(func.max(Compra.numero)).where(Compra.empresa_id == empresa_id)) or 0)

numeracion.registrar_tipo(numeracion.TipoDocumento("compra", "Compra (N.º interno)", numeracion.INTERNO, 103,
                                                   usado=_compras_usado, modulo="compras"))


# ------------------------------------------------------------------ esquemas

class GastoCompra(BaseModel):
    concepto: str = Field("Gastos de la compra", min_length=1, max_length=100)
    monto: Decimal = Field(..., gt=0, le=Decimal("9999999999999"))


class RenglonCompra(BaseModel):
    producto_id: int
    cantidad: int = Field(..., ge=1, le=1_000_000)
    cajas: Optional[int] = Field(None, ge=1, le=1_000_000)
    costo_unitario: Decimal = Field(..., ge=0, le=Decimal("9999999999999"))   # el de la factura del proveedor
    precio_venta: Optional[Decimal] = Field(None, gt=0, le=Decimal("9999999999999"))
    codigo_proveedor: Optional[str] = Field(None, max_length=100)               # se guarda en el producto
    seriales: List[str] = Field(default_factory=list, max_length=10000)         # módulo seriales: uno por unidad


class CompraCreate(BaseModel):
    empresa_id: int
    proveedor_id: int
    almacen_id: Optional[int] = None
    factura_proveedor: str = Field(..., max_length=50)
    timbrado: Optional[str] = Field(None, max_length=20)
    fecha: Optional[date] = None
    condicion: Literal["CONTADO", "CREDITO"] = CONTADO
    dias_credito: Optional[int] = Field(None, ge=0, le=365)
    gastos: List[GastoCompra] = Field(default_factory=list, max_length=20)
    observaciones: Optional[str] = Field(None, max_length=1000)
    items: List[RenglonCompra] = Field(..., min_length=1, max_length=500)

    @field_validator("factura_proveedor")
    @classmethod
    def _factura(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Falta el número de factura del proveedor")
        return v

    @field_validator("timbrado", "observaciones")
    @classmethod
    def _texto(cls, v: Optional[str]) -> Optional[str]:
        return (v or "").strip() or None


# ------------------------------------------------------------------ cálculos

def _entero(x: Decimal) -> Decimal:
    """Guaraníes: sin decimales."""
    return x.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def prorratear(renglones: List[RenglonCompra], total_gastos: Decimal) -> List[Decimal]:
    """Costo unitario final de cada renglón: el de la factura más su parte de los gastos, repartidos según el
    valor del renglón (si la factura vale 0, según la cantidad)."""
    if not total_gastos:
        return [Decimal(r.costo_unitario) for r in renglones]
    valores = [Decimal(r.costo_unitario) * r.cantidad for r in renglones]
    total = sum(valores)
    pesos = valores if total > 0 else [Decimal(r.cantidad) for r in renglones]
    base = total if total > 0 else sum(pesos)
    return [_entero(Decimal(r.costo_unitario) + total_gastos * peso / base / r.cantidad)
            for r, peso in zip(renglones, pesos)]


def costo_ponderado(stock_anterior: int, costo_anterior: Decimal, cantidad: int, costo: Decimal) -> Decimal:
    """Costo promedio ponderado entre lo que había en stock y lo que entra. Sin stock (o sin costo) previo,
    el de la compra."""
    if stock_anterior <= 0 or not costo_anterior:
        return _entero(costo)
    return _entero((stock_anterior * costo_anterior + cantidad * costo) / (stock_anterior + cantidad))


# ------------------------------------------------------------------ router

def crear_router(usuario_actual: Callable, registrar_entrada: Callable[..., Awaitable], hoy: Callable[[], date],
                 seriales_activo: Callable[[], bool] = lambda: False) -> APIRouter:
    """Rutas /compras. Se incluyen en el api_router de server.py (token, permiso por ruta y módulo)."""
    router = APIRouter(tags=["compras"])

    async def _dtos(db: AsyncSession, compras: List[Compra]) -> List[dict]:
        if not compras:
            return []
        ids = [c.id for c in compras]
        items = (await db.execute(select(CompraItem, Producto.nombre, Producto.codigo_barra, Producto.codigo_interno)
                                  .join(Producto, Producto.id == CompraItem.producto_id)
                                  .where(CompraItem.compra_id.in_(ids)).order_by(CompraItem.id))).all()
        gastos = (await db.execute(select(CompraGasto).where(CompraGasto.compra_id.in_(ids))
                                   .order_by(CompraGasto.id))).scalars().all()
        proveedores = dict((await db.execute(select(Proveedor.id, Proveedor.nombre)
                                             .where(Proveedor.id.in_({c.proveedor_id for c in compras})))).all())
        almacenes = dict((await db.execute(select(Almacen.id, Almacen.nombre)
                                           .where(Almacen.id.in_({c.almacen_id for c in compras})))).all())
        usuarios = {u.id: u for u in (await db.execute(
            select(Usuario).where(Usuario.id.in_({c.usuario_id for c in compras if c.usuario_id})))).scalars()}
        deudas = {d.id: d for d in (await db.execute(
            select(DeudaProveedor).where(DeudaProveedor.id.in_({c.deuda_id for c in compras if c.deuda_id})))).scalars()}
        # seriales que entraron con cada compra, por producto (van en el primer renglón de ese producto)
        series: dict = {}
        for compra_id, producto_id, serial in (await db.execute(
                select(ProductoSerial.compra_id, ProductoSerial.producto_id, ProductoSerial.serial)
                .where(ProductoSerial.compra_id.in_(ids)).order_by(ProductoSerial.id))).all():
            series.setdefault((compra_id, producto_id), []).append(serial)
        por_compra: dict = {}
        for it, nombre, barra, interno in items:
            por_compra.setdefault(it.compra_id, []).append({
                "id": it.id, "producto_id": it.producto_id, "producto_nombre": nombre, "codigo": barra or interno,
                "codigo_interno": interno, "cantidad": it.cantidad, "cajas": it.cajas,
                "costo_factura": float(it.costo_factura), "costo_unitario": float(it.costo_unitario),
                "precio_venta": float(it.precio_venta) if it.precio_venta is not None else None,
                "subtotal": float(it.subtotal), "seriales": series.pop((it.compra_id, it.producto_id), [])})
        gastos_por_compra: dict = {}
        for g in gastos:
            gastos_por_compra.setdefault(g.compra_id, []).append({"concepto": g.concepto, "monto": float(g.monto)})
        salida = []
        for c in compras:
            u = usuarios.get(c.usuario_id)
            d = deudas.get(c.deuda_id)
            salida.append({
                "id": c.id, "numero": c.numero, "empresa_id": c.empresa_id,
                "proveedor_id": c.proveedor_id, "proveedor_nombre": proveedores.get(c.proveedor_id),
                "almacen_id": c.almacen_id, "almacen_nombre": almacenes.get(c.almacen_id),
                "factura_proveedor": c.factura_proveedor, "timbrado": c.timbrado, "fecha": c.fecha,
                "condicion": c.condicion, "dias_credito": c.dias_credito, "vencimiento": c.vencimiento,
                "total": float(c.total), "total_gastos": float(c.total_gastos or 0),
                "gastos": gastos_por_compra.get(c.id, []), "observaciones": c.observaciones,
                "usuario_nombre": f"{u.nombre} {u.apellido or ''}".strip() if u else None, "creado_en": c.creado_en,
                "deuda": {"id": d.id, "monto": float(d.monto), "pagado": bool(d.pagado), "fecha_pago": d.fecha_pago}
                         if d else None,
                "items": por_compra.get(c.id, [])})
        return salida

    def _filtros(empresa_id: int, proveedor_id: Optional[int], desde: Optional[date], hasta: Optional[date],
                 q: Optional[str]) -> list:
        condiciones = [Compra.empresa_id == empresa_id]
        if proveedor_id:
            condiciones.append(Compra.proveedor_id == proveedor_id)
        if desde:
            condiciones.append(Compra.fecha >= desde)
        if hasta:
            condiciones.append(Compra.fecha <= hasta)
        if q and q.strip():
            patron = f"%{q.strip()}%"
            # alias propios: el listado por renglones ya tiene compra_items y productos en el FROM
            item, prod = aliased(CompraItem), aliased(Producto)
            condiciones.append(or_(Compra.factura_proveedor.ilike(patron), exists(
                select(item.id).join(prod, prod.id == item.producto_id)
                .where(item.compra_id == Compra.id, or_(prod.nombre.ilike(patron), prod.codigo_barra.ilike(patron),
                                                        prod.codigo_interno.ilike(patron)))
                .correlate(Compra))))
        return condiciones

    @router.get("/compras")
    async def listar_compras(empresa_id: int, proveedor_id: Optional[int] = None, desde: Optional[date] = None,
                             hasta: Optional[date] = None, q: Optional[str] = Query(None, max_length=100),
                             limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0),
                             db: AsyncSession = Depends(get_db)):
        """Compras por factura, de la más nueva a la más vieja, con sus renglones y el estado de la deuda."""
        compras = (await db.execute(select(Compra).where(*_filtros(empresa_id, proveedor_id, desde, hasta, q))
                                    .order_by(Compra.fecha.desc(), Compra.id.desc())
                                    .limit(limit).offset(offset))).scalars().all()
        return await _dtos(db, compras)

    @router.get("/compras/renglones")
    async def renglones_de_compras(empresa_id: int, proveedor_id: Optional[int] = None, desde: Optional[date] = None,
                                   hasta: Optional[date] = None, q: Optional[str] = Query(None, max_length=100),
                                   limit: int = Query(2000, ge=1, le=10000), db: AsyncSession = Depends(get_db)):
        """Un renglón por producto comprado (como la hoja COMPRAS del Excel), para ver y exportar."""
        filas = (await db.execute(
            select(CompraItem, Compra, Producto, Categoria.nombre, Marca.nombre, Proveedor.nombre, ProveedorProducto.sku)
            .join(Compra, Compra.id == CompraItem.compra_id)
            .join(Producto, Producto.id == CompraItem.producto_id)
            .join(Proveedor, Proveedor.id == Compra.proveedor_id)
            .outerjoin(Categoria, Categoria.id == Producto.categoria_id)
            .outerjoin(Marca, Marca.id == Producto.marca_id)
            .outerjoin(ProveedorProducto, and_(ProveedorProducto.proveedor_id == Compra.proveedor_id,
                                               ProveedorProducto.producto_id == Producto.id))
            .where(*_filtros(empresa_id, proveedor_id, desde, hasta, q))
            .order_by(Compra.fecha.desc(), Compra.id.desc(), CompraItem.id)
            .limit(limit))).all()
        return [{
            "fecha": c.fecha, "compra_id": c.id, "compra_numero": c.numero, "producto_id": p.id,
            "codigo_barra": p.codigo_barra, "codigo_interno": p.codigo_interno, "codigo_proveedor": sku,
            "sector": sector, "marca": marca, "descripcion": p.nombre, "cantidad": it.cantidad, "cajas": it.cajas,
            "costo_factura": float(it.costo_factura), "costo_unitario": float(it.costo_unitario),
            "precio_venta": float(it.precio_venta) if it.precio_venta is not None else None,
            "subtotal": float(it.subtotal), "proveedor_nombre": proveedor, "factura_proveedor": c.factura_proveedor,
        } for it, c, p, sector, marca, proveedor, sku in filas]

    @router.get("/compras/producto")
    async def producto_para_compra(empresa_id: int, codigo: str = Query(..., min_length=1, max_length=100),
                                   proveedor_id: Optional[int] = None, db: AsyncSession = Depends(get_db)):
        """El producto que corresponde a un código escaneado o tipeado: el de barras, el interno o el código
        que le da el proveedor a ese producto. 404 si no existe (la pantalla ofrece darlo de alta)."""
        codigo = codigo.strip()
        por_proveedor = select(ProveedorProducto.producto_id).where(ProveedorProducto.sku == codigo)
        if proveedor_id:
            por_proveedor = por_proveedor.where(ProveedorProducto.proveedor_id == proveedor_id)
        producto = (await db.execute(
            select(Producto).where(Producto.empresa_id == empresa_id, or_(
                Producto.codigo_barra == codigo, Producto.codigo_interno == codigo, Producto.id.in_(por_proveedor)))
            .order_by(Producto.activo.desc(), Producto.id).limit(1))).scalar_one_or_none()
        if not producto:
            raise HTTPException(status_code=404, detail="Producto no encontrado")
        sku = None
        if proveedor_id:
            sku = await db.scalar(select(ProveedorProducto.sku).where(
                ProveedorProducto.proveedor_id == proveedor_id, ProveedorProducto.producto_id == producto.id))
        stock = await db.scalar(select(func.coalesce(func.sum(StockActual.cantidad), 0))
                                .where(StockActual.producto_id == producto.id))
        return {"id": producto.id, "nombre": producto.nombre, "codigo_barra": producto.codigo_barra,
                "codigo_interno": producto.codigo_interno, "codigo_proveedor": sku,
                "precio_costo": float(producto.precio_costo or 0), "precio_venta": float(producto.precio_venta or 0),
                "unidades_por_caja": producto.unidades_por_caja or 1, "controla_serial": bool(producto.controla_serial),
                "es_servicio": bool(producto.es_servicio), "activo": bool(producto.activo), "stock_total": int(stock or 0)}

    @router.get("/compras/{compra_id}")
    async def ver_compra(compra_id: int, db: AsyncSession = Depends(get_db)):
        compra = await db.get(Compra, compra_id)
        if not compra:
            raise HTTPException(status_code=404, detail="Compra no encontrada")
        return (await _dtos(db, [compra]))[0]

    @router.post("/compras")
    async def crear_compra(data: CompraCreate, usuario: Usuario = Depends(usuario_actual),
                           db: AsyncSession = Depends(get_db)):
        proveedor = await db.get(Proveedor, data.proveedor_id)
        if not proveedor or proveedor.empresa_id != data.empresa_id or proveedor.estado is False:
            raise HTTPException(status_code=400, detail="Elegí un proveedor activo")
        almacen = await _almacen(db, data.empresa_id, data.almacen_id)
        fecha = data.fecha or hoy()
        if fecha > hoy():
            raise HTTPException(status_code=400, detail="La fecha de la factura no puede ser futura")
        if await db.scalar(select(Compra.id).where(Compra.empresa_id == data.empresa_id,
                                                   Compra.proveedor_id == proveedor.id,
                                                   Compra.factura_proveedor == data.factura_proveedor)):
            raise HTTPException(status_code=409,
                                detail=f"La factura {data.factura_proveedor} de {proveedor.nombre} ya está cargada")

        productos = {p.id: p for p in (await db.execute(
            select(Producto).where(Producto.id.in_({r.producto_id for r in data.items})))).scalars()}
        for r in data.items:
            p = productos.get(r.producto_id)
            if not p or p.empresa_id != data.empresa_id:
                raise HTTPException(status_code=400, detail=f"Producto {r.producto_id} inexistente")
            if p.es_servicio:
                raise HTTPException(status_code=400, detail=f"{p.nombre} es un servicio: no lleva stock")
        # seriales de lo recibido: se validan todos antes de tocar nada (también repetidos entre renglones)
        lista_seriales = [[] for _ in data.items]
        if seriales_activo():
            vistos: dict = {}
            for k, r in enumerate(data.items):
                p = productos[r.producto_id]
                lista_seriales[k] = await seriales_.validar_alta(db, data.empresa_id, p, r.seriales, r.cantidad)
                for serial in lista_seriales[k]:
                    if (p.id, serial) in vistos:
                        raise HTTPException(status_code=400, detail=f"{p.nombre}: el serial {serial} está repetido")
                    vistos[(p.id, serial)] = True

        total_gastos = sum((Decimal(g.monto) for g in data.gastos), Decimal(0))
        costos = prorratear(data.items, total_gastos)
        total = sum((Decimal(r.costo_unitario) * r.cantidad for r in data.items), Decimal(0))
        dias = (data.dias_credito if data.dias_credito is not None else DIAS_CREDITO_POR_DEFECTO) \
            if data.condicion == CREDITO else None
        vencimiento = fecha + timedelta(days=dias) if dias is not None else None

        numero = (await numeracion.siguiente(db, data.empresa_id, "compra"))["numero"]
        compra = Compra(empresa_id=data.empresa_id, numero=numero, proveedor_id=proveedor.id, almacen_id=almacen.id,
                        factura_proveedor=data.factura_proveedor, timbrado=data.timbrado, fecha=fecha,
                        condicion=data.condicion, dias_credito=dias, vencimiento=vencimiento, total=total,
                        total_gastos=total_gastos, observaciones=data.observaciones, usuario_id=usuario.id)
        db.add(compra)
        await db.flush()
        nota = f"Compra N.º {numero} · Fact. {data.factura_proveedor}"
        for r, costo, lista in zip(data.items, costos, lista_seriales):
            producto = productos[r.producto_id]
            stock_anterior = int(await db.scalar(select(func.coalesce(func.sum(StockActual.cantidad), 0))
                                                 .where(StockActual.producto_id == producto.id)) or 0)
            cpp = costo_ponderado(stock_anterior, Decimal(producto.precio_costo or 0), r.cantidad, costo)
            movimiento = await registrar_entrada(
                db, producto_id=producto.id, almacen_id=almacen.id, cantidad=r.cantidad, costo_unitario=costo,
                costo_ponderado=cpp, proveedor_id=proveedor.id, precio_venta=r.precio_venta,
                condicion_pago=data.condicion.lower(), fecha_limite_pago=vencimiento, notas=nota,
                referencia_tipo="COMPRA", referencia_id=compra.id)
            db.add(CompraItem(compra_id=compra.id, producto_id=producto.id, cantidad=r.cantidad, cajas=r.cajas,
                              costo_factura=r.costo_unitario, costo_unitario=costo,
                              precio_venta=r.precio_venta if r.precio_venta is not None else producto.precio_venta,
                              subtotal=Decimal(r.costo_unitario) * r.cantidad, movimiento_id=movimiento.id))
            await _vincular_proveedor(db, proveedor.id, producto.id, (r.codigo_proveedor or "").strip() or None,
                                      Decimal(r.costo_unitario))
            seriales_.agregar(db, data.empresa_id, producto.id, lista, compra_id=compra.id, movimiento_id=movimiento.id,
                              usuario_id=usuario.id)
        for g in data.gastos:
            db.add(CompraGasto(compra_id=compra.id, concepto=g.concepto.strip(), monto=g.monto))
        if data.condicion == CREDITO and total > 0:
            deuda = DeudaProveedor(proveedor_id=proveedor.id, monto=total, fecha_emision=fecha, fecha_limite=vencimiento,
                                   descripcion=f"Factura {data.factura_proveedor} (compra N.º {numero})", pagado=False)
            db.add(deuda)
            await db.flush()
            compra.deuda_id = deuda.id
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(status_code=409,
                                detail=f"La factura {data.factura_proveedor} de {proveedor.nombre} ya está cargada")
        await db.refresh(compra)
        return (await _dtos(db, [compra]))[0]

    return router


async def _almacen(db: AsyncSession, empresa_id: int, almacen_id: Optional[int]) -> Almacen:
    """El almacén indicado, o el de la empresa: "Tienda" si existe (como la entrada de stock), si no el primero."""
    if almacen_id:
        almacen = await db.get(Almacen, almacen_id)
        if not almacen or almacen.empresa_id != empresa_id:
            raise HTTPException(status_code=400, detail="Almacén inexistente")
        return almacen
    almacenes = (await db.execute(select(Almacen).where(Almacen.empresa_id == empresa_id)
                                  .order_by(Almacen.id))).scalars().all()
    if not almacenes:
        raise HTTPException(status_code=400, detail="La empresa no tiene almacenes: creá uno en Stock")
    return next((a for a in almacenes if a.nombre == "Tienda"), almacenes[0])


async def _vincular_proveedor(db: AsyncSession, proveedor_id: int, producto_id: int, sku: Optional[str],
                              costo: Decimal) -> None:
    """Deja el producto vinculado al proveedor con su último costo (y su código, si vino)."""
    vinculo = (await db.execute(select(ProveedorProducto).where(ProveedorProducto.proveedor_id == proveedor_id,
                                                                ProveedorProducto.producto_id == producto_id)
                                .limit(1))).scalar_one_or_none()
    if vinculo:
        vinculo.costo = costo
        if sku:
            vinculo.sku = sku
    else:
        db.add(ProveedorProducto(proveedor_id=proveedor_id, producto_id=producto_id, sku=sku, costo=costo))
