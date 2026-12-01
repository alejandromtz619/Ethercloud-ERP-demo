"""
Libro de ventas (permiso libro_ventas.ver): las facturas del período con lo gravado al 10 % y al 5 % (IVA
incluido), su IVA y lo exento, y las notas de crédito en negativo. Filtro por régimen de turismo. Se exporta a
Excel para el contador.

Cuadre con el B.I.: el cierre del B.I. suma todas las ventas confirmadas del período; el libro, sólo las que
tienen factura. El resumen muestra las dos partes (facturadas + sin factura = ventas del cierre) y las NC.

Las fechas son las de Paraguay (como /bi/cierre): una venta de las 23:30 cuenta en ese día.
"""
import io
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable, Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from iva import desglose_iva
from models import Cliente, EstadoVenta, NotaCredito, NotaCreditoItem, TipoPago, Venta, VentaItem

PARAGUAY = ZoneInfo("America/Asuncion")
COLUMNAS = [("fecha", "Fecha"), ("tipo", "Tipo"), ("numero", "N.º"), ("timbrado", "Timbrado"), ("cliente", "Cliente"),
            ("documento", "RUC / documento"), ("condicion", "Condición"), ("gravada_10", "Gravada 10 % (IVA incl.)"),
            ("iva_10", "IVA 10 %"), ("gravada_5", "Gravada 5 % (IVA incl.)"), ("iva_5", "IVA 5 %"),
            ("exenta", "Exenta"), ("total", "Total")]
NUMERICAS = ("gravada_10", "iva_10", "gravada_5", "iva_5", "exenta", "total")


def _g(x) -> int:
    """Guaraníes enteros."""
    return int(Decimal(x).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def crear_router(documento_cliente: Callable) -> APIRouter:
    router = APIRouter(tags=["libro de ventas"])

    async def armar(db: AsyncSession, empresa_id: int, desde: date, hasta: date, regimen: str) -> dict:
        if hasta < desde:
            raise HTTPException(status_code=400, detail="La fecha hasta es anterior a la fecha desde")
        if (hasta - desde).days > 400:
            raise HTTPException(status_code=400, detail="El período no puede pasar de un año")
        inicio = datetime.combine(desde, time.min, tzinfo=PARAGUAY)
        fin = datetime.combine(hasta, time(23, 59, 59), tzinfo=PARAGUAY)

        def filtro_regimen(consulta):
            if regimen == "turismo":
                return consulta.where(Venta.regimen_turismo.is_(True))
            if regimen == "normal":
                return consulta.where(Venta.regimen_turismo.is_(False))
            return consulta

        filas = []
        ventas = (await db.execute(filtro_regimen(
            select(Venta, Cliente).join(Cliente, Cliente.id == Venta.cliente_id)
            .where(Venta.empresa_id == empresa_id, Venta.estado == EstadoVenta.CONFIRMADA,
                   Venta.numero_factura.isnot(None), Venta.creado_en >= inicio, Venta.creado_en <= fin)
            .order_by(Venta.creado_en)))).all()
        items: dict = {}
        if ventas:
            for vid, total, tasa in (await db.execute(select(VentaItem.venta_id, VentaItem.total, VentaItem.tasa_iva)
                                                       .where(VentaItem.venta_id.in_([v.id for v, _ in ventas])))).all():
                items.setdefault(vid, []).append((total, tasa))
        for v, c in ventas:
            d = desglose_iva(items.get(v.id, []), v.total)
            g10, g5 = d.get(10, {}).get("neto", 0), d.get(5, {}).get("neto", 0)
            filas.append({"fecha": v.creado_en, "tipo": "FACTURA", "numero": v.numero_factura, "timbrado": v.timbrado,
                          "cliente": " ".join(x for x in (c.nombre, c.apellido) if x),
                          "documento": documento_cliente(v, c) or "—",
                          "condicion": "Crédito" if v.tipo_pago == TipoPago.CREDITO else "Contado",
                          "regimen_turismo": bool(v.regimen_turismo), "venta_id": v.id,
                          "gravada_10": _g(g10), "iva_10": _g(d.get(10, {}).get("iva", 0)), "gravada_5": _g(g5),
                          "iva_5": _g(d.get(5, {}).get("iva", 0)), "exenta": _g(Decimal(v.total) - Decimal(g10) - Decimal(g5)),
                          "total": _g(v.total)})

        notas = (await db.execute(filtro_regimen(
            select(NotaCredito, Venta, Cliente).join(Venta, Venta.id == NotaCredito.venta_id)
            .join(Cliente, Cliente.id == NotaCredito.cliente_id)
            .where(NotaCredito.empresa_id == empresa_id, NotaCredito.fecha >= inicio, NotaCredito.fecha <= fin)
            .order_by(NotaCredito.fecha)))).all()
        por_tasa: dict = {}
        if notas:
            for nid, total, tasa in (await db.execute(select(NotaCreditoItem.nota_id, NotaCreditoItem.total, NotaCreditoItem.tasa_iva)
                                                       .where(NotaCreditoItem.nota_id.in_([n.id for n, _, _ in notas])))).all():
                por_tasa.setdefault(nid, {}).setdefault(tasa, Decimal(0))
                por_tasa[nid][tasa] += Decimal(total)
        for n, v, c in notas:
            t = por_tasa.get(n.id, {})
            g10, g5 = t.get(10, Decimal(0)), t.get(5, Decimal(0))
            filas.append({"fecha": n.fecha, "tipo": "NC", "numero": n.numero, "timbrado": n.timbrado,
                          "cliente": " ".join(x for x in (c.nombre, c.apellido) if x),
                          "documento": documento_cliente(v, c) or "—",
                          "condicion": f"Modifica {v.numero_factura or f'nota {v.numero_nota}'}",
                          "regimen_turismo": bool(v.regimen_turismo), "venta_id": v.id,
                          "gravada_10": -_g(g10), "iva_10": -_g(g10 / 11), "gravada_5": -_g(g5), "iva_5": -_g(g5 / 21),
                          "exenta": -_g(Decimal(n.total) - g10 - g5), "total": -_g(n.total)})
        filas.sort(key=lambda f: f["fecha"])

        totales = {k: sum(f[k] for f in filas) for k in NUMERICAS}
        facturas = [f for f in filas if f["tipo"] == "FACTURA"]
        ncs = [f for f in filas if f["tipo"] == "NC"]
        turismo = [f for f in facturas if f["regimen_turismo"]]
        # cuadre con el cierre del B.I. (todas las ventas confirmadas del período, con o sin factura)
        sin_factura = (await db.execute(filtro_regimen(
            select(func.count(Venta.id), func.coalesce(func.sum(Venta.total), 0))
            .where(Venta.empresa_id == empresa_id, Venta.estado == EstadoVenta.CONFIRMADA,
                   Venta.numero_factura.is_(None), Venta.creado_en >= inicio, Venta.creado_en <= fin)))).one()
        facturado = sum(f["total"] for f in facturas)
        return {
            "desde": desde, "hasta": hasta, "regimen": regimen, "filas": filas,
            "totales": {**totales, "facturas": len(facturas), "ncs": len(ncs), "total_nc": sum(f["total"] for f in ncs),
                        "turismo": sum(f["total"] for f in turismo), "turismo_cant": len(turismo)},
            "cuadre": {"facturado": facturado, "sin_factura": _g(sin_factura[1]), "sin_factura_cant": sin_factura[0],
                       "ventas_del_periodo": facturado + _g(sin_factura[1])}}

    @router.get("/libro-ventas")
    async def libro_ventas(empresa_id: int, desde: date, hasta: date,
                           regimen: Literal["todos", "turismo", "normal"] = "todos", db: AsyncSession = Depends(get_db)):
        return await armar(db, empresa_id, desde, hasta, regimen)

    @router.get("/libro-ventas/excel")
    async def libro_ventas_excel(empresa_id: int, desde: date, hasta: date,
                                 regimen: Literal["todos", "turismo", "normal"] = "todos", db: AsyncSession = Depends(get_db)):
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
        libro = await armar(db, empresa_id, desde, hasta, regimen)
        wb = openpyxl.Workbook()
        hoja = wb.active
        hoja.title = "Libro de ventas"
        hoja.append([f"Libro de ventas del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}"
                     + {"turismo": " · sólo régimen turismo", "normal": " · sin régimen turismo"}.get(regimen, "")])
        hoja["A1"].font = Font(bold=True, size=13)
        hoja.append([])
        hoja.append([t for _, t in COLUMNAS])
        for celda in hoja[3]:
            celda.font = Font(bold=True, color="FFFFFF")
            celda.fill = PatternFill("solid", fgColor="1D1C63")
            celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for f in libro["filas"]:
            fila = []
            for k, _ in COLUMNAS:
                v = f[k]
                if k == "fecha":
                    v = v.astimezone(PARAGUAY).replace(tzinfo=None) if v.tzinfo else v
                fila.append(v)
            hoja.append(fila)
        hoja.append([])
        total = ["", "", "", "", "TOTALES", f"{libro['totales']['facturas']} facturas · {libro['totales']['ncs']} NC", ""] + \
            [libro["totales"][k] for k in NUMERICAS]
        hoja.append(total)
        for celda in hoja[hoja.max_row]:
            celda.font = Font(bold=True)
        hoja.append([])
        c = libro["cuadre"]
        hoja.append(["", "", "", "", "Ventas sin factura (no van al libro)", c["sin_factura_cant"], "", "", "", "", "", "",
                     c["sin_factura"]])
        hoja.append(["", "", "", "", "Ventas del período (cierre del B.I.)", "", "", "", "", "", "", "", c["ventas_del_periodo"]])
        anchos = [17, 8, 17, 11, 32, 24, 18, 18, 12, 18, 12, 14, 14]
        for i, ancho in enumerate(anchos, start=1):
            hoja.column_dimensions[get_column_letter(i)].width = ancho
        for fila in hoja.iter_rows(min_row=4, max_row=hoja.max_row):
            fila[0].number_format = "DD/MM/YYYY HH:MM"
            for celda in fila[7:13]:
                celda.number_format = "#,##0"
        hoja.freeze_panes = "A4"
        salida = io.BytesIO()
        wb.save(salida)
        salida.seek(0)
        nombre = f"libro-ventas-{desde:%Y%m%d}-{hasta:%Y%m%d}.xlsx"
        return StreamingResponse(salida, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 headers={"Content-Disposition": f'attachment; filename="{nombre}"'})

    return router
