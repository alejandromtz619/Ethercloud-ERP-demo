"""
Seriales (módulo `seriales`): una fila por unidad de los productos que controlan número de serie.

Ciclo (el mismo que las materias de laboratorio, pero por unidad de un producto con stock):
- Entra DISPONIBLE con la compra (compras.py) o con la entrada de stock: uno por unidad, obligatorio.
  Para el stock que ya estaba antes de usar el módulo, se cargan sueltos (POST /seriales), sin mover stock.
- La venta guarda en cada renglón los seriales elegidos (venta_items.seriales); al confirmarla pasan a VENDIDO
  con la venta y la fecha, que es la que arranca la garantía. Si dos cajas eligen el mismo, la segunda falla.
- Si la venta se anula, vuelven a DISPONIBLE.

El serial es único por producto (dos marcas pueden repetir números). Sin el módulo, `controla_serial` no se
exige en ningún lado y nada de esto corre.
"""
from datetime import date
from typing import Callable, Iterable, List, Optional

import calendar
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

import configuracion
from database import get_db
from models import (Cliente, Compra, Producto, ProductoSerial, Proveedor, StockActual, Usuario, Venta, VentaItem)

DISPONIBLE, VENDIDO, DEVUELTO = "DISPONIBLE", "VENDIDO", "DEVUELTO"
MAX_SERIAL = 100


# ------------------------------------------------------------------ validaciones y ciclo

def normalizar(seriales: Optional[Iterable[str]], nombre: str) -> List[str]:
    """Sin espacios ni vacíos; un serial repetido en la misma carga es un error de escaneo."""
    lista = [" ".join(str(s).split()) for s in (seriales or [])]
    lista = [s for s in lista if s]
    vistos = set()
    for s in lista:
        if len(s) > MAX_SERIAL:
            raise HTTPException(status_code=400, detail=f"{nombre}: el serial {s[:20]}… es demasiado largo")
        if s in vistos:
            raise HTTPException(status_code=400, detail=f"{nombre}: el serial {s} está repetido")
        vistos.add(s)
    return lista


async def validar_alta(db: AsyncSession, empresa_id: int, producto: Producto, seriales: Optional[Iterable[str]],
                       cantidad: int) -> List[str]:
    """Seriales de una entrada de mercadería: uno por unidad y ninguno ya cargado. Devuelve la lista limpia
    (vacía si el producto no controla serial). No graba nada."""
    lista = normalizar(seriales, producto.nombre)
    if not producto.controla_serial:
        if lista:
            raise HTTPException(status_code=400, detail=f"{producto.nombre} no controla número de serie")
        return []
    if len(lista) != cantidad:
        raise HTTPException(status_code=400, detail=f"{producto.nombre}: cargá {cantidad} serial{'es' if cantidad > 1 else ''} "
                                                    f"(uno por unidad); van {len(lista)}")
    existente = await db.scalar(select(ProductoSerial.serial).where(
        ProductoSerial.empresa_id == empresa_id, ProductoSerial.producto_id == producto.id,
        ProductoSerial.serial.in_(lista)).limit(1))
    if existente:
        raise HTTPException(status_code=409, detail=f"El serial {existente} de {producto.nombre} ya está cargado")
    return lista


def agregar(db: AsyncSession, empresa_id: int, producto_id: int, seriales: List[str], *, compra_id: Optional[int] = None,
            movimiento_id: Optional[int] = None, usuario_id: Optional[int] = None) -> None:
    for s in seriales:
        db.add(ProductoSerial(empresa_id=empresa_id, producto_id=producto_id, serial=s, estado=DISPONIBLE,
                              compra_id=compra_id, movimiento_id=movimiento_id, usuario_id=usuario_id))


async def validar_eleccion(db: AsyncSession, empresa_id: int, producto_id: int, seriales: Optional[Iterable[str]],
                           cantidad: int) -> Optional[List[str]]:
    """Seriales elegidos en un renglón de venta (puede ser una venta pendiente: todavía pueden faltar). Deben
    estar DISPONIBLES. None si el producto no controla serial."""
    producto = await db.get(Producto, producto_id)
    if not producto or not producto.controla_serial:
        return None
    lista = normalizar(seriales, producto.nombre)
    if len(lista) > cantidad:
        raise HTTPException(status_code=400, detail=f"{producto.nombre}: son {cantidad} unidades y elegiste {len(lista)} seriales")
    if lista:
        disponibles = set((await db.execute(select(ProductoSerial.serial).where(
            ProductoSerial.empresa_id == empresa_id, ProductoSerial.producto_id == producto_id,
            ProductoSerial.serial.in_(lista), ProductoSerial.estado == DISPONIBLE))).scalars())
        faltan = [s for s in lista if s not in disponibles]
        if faltan:
            raise HTTPException(status_code=400, detail=f"{producto.nombre}: el serial {faltan[0]} no está disponible")
    return lista


async def vender(db: AsyncSession, venta: Venta, items: List[VentaItem], hoy: date) -> None:
    """Al confirmar la venta: cada renglón de un producto con serial tiene que tener uno por unidad, y pasan a
    VENDIDO. El UPDATE sólo toma los que siguen DISPONIBLES: si otra caja vendió uno en el medio, falla."""
    ids = {i.producto_id for i in items if i.producto_id}
    if not ids:
        return
    productos = {p.id: p for p in (await db.execute(
        select(Producto).where(Producto.id.in_(ids), Producto.controla_serial.is_(True)))).scalars()}
    for item in items:
        producto = productos.get(item.producto_id)
        if not producto:
            continue
        lista = list(item.seriales or [])
        if len(lista) != item.cantidad:
            raise HTTPException(status_code=400, detail=f"Faltan seriales de {producto.nombre}: elegí {item.cantidad} "
                                                        f"(van {len(lista)})")
        resultado = await db.execute(
            update(ProductoSerial)
            .where(ProductoSerial.empresa_id == venta.empresa_id, ProductoSerial.producto_id == producto.id,
                   ProductoSerial.serial.in_(lista), ProductoSerial.estado == DISPONIBLE)
            .values(estado=VENDIDO, venta_id=venta.id, venta_item_id=item.id, vendido_en=hoy)
            .execution_options(synchronize_session=False))
        if resultado.rowcount != len(lista):
            raise HTTPException(status_code=409, detail=f"{producto.nombre}: algún serial ya no está disponible "
                                                        "(¿se vendió en otra caja?). Elegilos de nuevo")


async def devolver_de_venta(db: AsyncSession, venta_id: int) -> int:
    """Al anular la venta, sus seriales vuelven al stock. Devuelve cuántos."""
    resultado = await db.execute(
        update(ProductoSerial).where(ProductoSerial.venta_id == venta_id, ProductoSerial.estado == VENDIDO)
        .values(estado=DISPONIBLE, venta_id=None, venta_item_id=None, vendido_en=None)
        .execution_options(synchronize_session=False))
    return resultado.rowcount or 0


async def disponible_por_serial(db: AsyncSession, serial: str) -> Optional[ProductoSerial]:
    """Para el escáner de Ventas: el serial DISPONIBLE con ese número (el más viejo si dos productos lo repiten)."""
    return (await db.execute(select(ProductoSerial).where(ProductoSerial.serial == serial.strip(),
                                                          ProductoSerial.estado == DISPONIBLE)
                             .order_by(ProductoSerial.id).limit(1))).scalar_one_or_none()


async def meses_de_garantia() -> int:
    return int(await configuracion.obtener("seriales.garantia_meses"))


def sumar_meses(d: date, meses: int) -> date:
    """El mismo día, `meses` después (o el último del mes si no existe: 31/01 + 1 → 28 o 29/02)."""
    total = d.month - 1 + meses
    anio, mes = d.year + total // 12, total % 12 + 1
    return d.replace(year=anio, month=mes, day=min(d.day, calendar.monthrange(anio, mes)[1]))


def garantia_hasta(vendido_en: Optional[date], meses: int) -> Optional[date]:
    return sumar_meses(vendido_en, meses) if vendido_en and meses else None


# ------------------------------------------------------------------ rutas

class AltaSeriales(BaseModel):
    empresa_id: int
    producto_id: int
    seriales: List[str] = Field(..., min_length=1, max_length=5000)


def crear_router(usuario_actual: Callable, hoy: Callable[[], date]) -> APIRouter:
    """Rutas /seriales. Se incluyen en el api_router de server.py (token, permiso por ruta y módulo)."""
    router = APIRouter(tags=["seriales"])

    def _filtros(empresa_id: int, producto_id: Optional[int], estado: Optional[str], q: Optional[str]) -> list:
        condiciones = [ProductoSerial.empresa_id == empresa_id]
        if producto_id:
            condiciones.append(ProductoSerial.producto_id == producto_id)
        if estado:
            condiciones.append(ProductoSerial.estado == estado)
        if q and q.strip():
            patron = f"%{q.strip()}%"
            condiciones.append(or_(ProductoSerial.serial.ilike(patron), Producto.nombre.ilike(patron),
                                   Cliente.nombre.ilike(patron)))
        return condiciones

    @router.get("/seriales")
    async def listar_seriales(empresa_id: int, producto_id: Optional[int] = None,
                              estado: Optional[str] = Query(None, pattern="^(DISPONIBLE|VENDIDO|DEVUELTO)$"),
                              q: Optional[str] = Query(None, max_length=100), detalle: bool = False,
                              limit: int = Query(200, ge=1, le=2000), db: AsyncSession = Depends(get_db)):
        """Seriales por producto/estado (la venta pide los DISPONIBLES de un producto) o, con detalle, la búsqueda
        con la compra de la que vino, la venta a la que fue y la garantía."""
        consulta = (select(ProductoSerial, Producto.nombre, Compra, Proveedor.nombre, Venta, Cliente.nombre)
                    .join(Producto, Producto.id == ProductoSerial.producto_id)
                    .outerjoin(Compra, Compra.id == ProductoSerial.compra_id)
                    .outerjoin(Proveedor, Proveedor.id == Compra.proveedor_id)
                    .outerjoin(Venta, Venta.id == ProductoSerial.venta_id)
                    .outerjoin(Cliente, Cliente.id == Venta.cliente_id)
                    .where(*_filtros(empresa_id, producto_id, estado, q)))
        orden = ((ProductoSerial.vendido_en.desc().nulls_last(), ProductoSerial.id.desc()) if detalle
                 else (ProductoSerial.id,))
        filas = (await db.execute(consulta.order_by(*orden).limit(limit))).all()
        meses = await meses_de_garantia()
        hoy_ = hoy()
        salida = []
        for s, producto, compra, proveedor, venta, cliente in filas:
            fila = {"id": s.id, "serial": s.serial, "producto_id": s.producto_id, "producto_nombre": producto,
                    "estado": s.estado, "compra_id": s.compra_id, "venta_id": s.venta_id}
            if detalle:
                hasta = garantia_hasta(s.vendido_en, meses) if s.estado == VENDIDO else None
                fila.update({
                    "creado_en": s.creado_en,
                    "compra": {"id": compra.id, "numero": compra.numero, "proveedor": proveedor,
                               "factura": compra.factura_proveedor, "fecha": compra.fecha} if compra else None,
                    "venta": {"id": venta.id, "nota": venta.numero_nota, "factura": venta.numero_factura,
                              "cliente": cliente, "fecha": s.vendido_en} if venta else None,
                    "garantia_hasta": hasta, "en_garantia": bool(hasta and hasta >= hoy_)})
            salida.append(fila)
        return salida

    @router.get("/seriales/resumen")
    async def resumen_seriales(empresa_id: int, db: AsyncSession = Depends(get_db)):
        por_estado = dict((await db.execute(
            select(ProductoSerial.estado, func.count()).where(ProductoSerial.empresa_id == empresa_id)
            .group_by(ProductoSerial.estado))).all())
        meses = await meses_de_garantia()
        en_garantia = 0
        if meses:
            desde = sumar_meses(hoy(), -meses)
            en_garantia = await db.scalar(select(func.count()).select_from(ProductoSerial).where(
                ProductoSerial.empresa_id == empresa_id, ProductoSerial.estado == VENDIDO,
                ProductoSerial.vendido_en >= desde)) or 0
        productos = await db.scalar(select(func.count()).select_from(Producto).where(
            Producto.empresa_id == empresa_id, Producto.controla_serial.is_(True), Producto.activo.is_(True))) or 0
        # unidades en stock de productos con serial que todavía no tienen su serial cargado
        stock = (select(StockActual.producto_id, func.sum(StockActual.cantidad).label("stock"))
                 .group_by(StockActual.producto_id).subquery())
        cargados = (select(ProductoSerial.producto_id, func.count().label("n"))
                    .where(ProductoSerial.estado == DISPONIBLE).group_by(ProductoSerial.producto_id).subquery())
        sin_serial = await db.scalar(
            select(func.coalesce(func.sum(stock.c.stock - func.coalesce(cargados.c.n, 0)), 0))
            .select_from(Producto)
            .join(stock, stock.c.producto_id == Producto.id)
            .outerjoin(cargados, cargados.c.producto_id == Producto.id)
            .where(Producto.empresa_id == empresa_id, Producto.controla_serial.is_(True),
                   stock.c.stock > func.coalesce(cargados.c.n, 0))) or 0
        return {"disponibles": por_estado.get(DISPONIBLE, 0), "vendidos": por_estado.get(VENDIDO, 0),
                "devueltos": por_estado.get(DEVUELTO, 0), "en_garantia": en_garantia, "productos": productos,
                "unidades_sin_serial": int(sin_serial), "garantia_meses": meses}

    @router.post("/seriales")
    async def cargar_seriales(data: AltaSeriales, usuario: Usuario = Depends(usuario_actual),
                              db: AsyncSession = Depends(get_db)):
        """Seriales del stock que ya estaba (antes de usar el módulo, o importado): no mueve el stock, así que no se
        pueden cargar más que las unidades en stock sin serial."""
        producto = await db.get(Producto, data.producto_id)
        if not producto or producto.empresa_id != data.empresa_id:
            raise HTTPException(status_code=404, detail="Producto no encontrado")
        if not producto.controla_serial:
            raise HTTPException(status_code=400, detail=f"{producto.nombre} no controla número de serie")
        lista = normalizar(data.seriales, producto.nombre)
        if not lista:
            raise HTTPException(status_code=400, detail="No hay seriales para cargar")
        stock = int(await db.scalar(select(func.coalesce(func.sum(StockActual.cantidad), 0))
                                    .where(StockActual.producto_id == producto.id)) or 0)
        cargados = int(await db.scalar(select(func.count()).select_from(ProductoSerial).where(
            ProductoSerial.producto_id == producto.id, ProductoSerial.estado == DISPONIBLE)) or 0)
        libres = max(0, stock - cargados)
        if len(lista) > libres:
            raise HTTPException(status_code=400, detail=f"{producto.nombre}: hay {libres} unidad{'es' if libres != 1 else ''} "
                                                        f"en stock sin serial y cargaste {len(lista)}. Los que entran "
                                                        "con una compra se cargan en la compra")
        lista = await validar_alta(db, data.empresa_id, producto, lista, len(lista))
        agregar(db, data.empresa_id, producto.id, lista, usuario_id=usuario.id)
        await db.commit()
        return {"cargados": len(lista), "sin_serial": libres - len(lista)}

    return router

