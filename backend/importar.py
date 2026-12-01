"""
Importar desde Excel (módulo `importar`): productos (con su stock inicial), clientes y saldos de clientes, desde
la planilla que el comercio ya usa, tal como está (títulos en cualquier fila, puntos de miles, "Gs.", #¡DIV/0!).

1. POST /importar/leer: sube el archivo (.xlsx, .xlsm o .csv). El servidor lo lee (openpyxl; en el navegador no se
   usa ninguna librería de Excel), encuentra la fila de títulos y propone qué columna va a cada campo.
2. La pantalla deja corregir ese mapeo y manda las filas ya mapeadas a POST /importar/{tipo} con simular=true:
   el SIMULACRO corre exactamente lo mismo que la importación y al final deshace todo. Muestra fila por fila
   qué pasaría (nuevo, actualiza, error) y los avisos.
3. Con simular=false graba las filas válidas en UNA transacción (si algo falla, no queda nada a medias). Las
   filas con errores no se importan: se corrigen en el Excel y se vuelve a subir.

Reglas comunes: al actualizar, una celda vacía no borra lo que ya está cargado; los repetidos dentro del mismo
archivo son error (la segunda aparición).
"""
import csv
import io
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import numeracion
from database import get_db
from fiscal.constructor import ruc_con_dv
from fiscal.puerto import DocumentoInvalido
from models import (Almacen, Categoria, Cliente, CreditoCliente, Marca, MovimientoStock, Producto, Proveedor,
                    ProveedorProducto, StockActual, TipoMovimientoStock, Usuario)

LIMITE_BYTES = 10 * 1024 * 1024
LIMITE_FILAS = 20000
LIMITE_COLUMNAS = 80


# ------------------------------------------------------------------ campos de cada importación

def _c(clave, titulo, alias, obligatorio=False):
    return {"k": clave, "t": titulo, "alias": alias, "obligatorio": obligatorio}

CAMPOS = {
    "productos": [
        _c("codigo_barra", "Código de barras", ["cod. barra", "cod barra", "codigo de barra", "codigo de barras", "bar code", "barcode", "codigo", "ean"]),
        _c("codigo_proveedor", "Código del proveedor", ["cod. proveedor", "cod proveedor", "codigo proveedor", "codigo del proveedor"]),
        _c("codigo_interno", "Código interno", ["cod. interno", "cod interno", "codigo interno"]),
        _c("nombre", "Descripción", ["descripcion", "producto", "nombre", "articulo", "detalle"], True),
        _c("sector", "Categoría / sector", ["sector", "rubro", "categoria", "familia"]),
        _c("marca", "Marca", ["marca"]),
        _c("proveedor", "Proveedor", ["proveedor"]),
        _c("stock", "Stock", ["stock", "existencia", "cantidad", "stock actual"]),
        _c("costo", "Costo", ["costo gs", "costo", "precio costo", "precio de costo"]),
        _c("venta", "Precio de venta", ["venta gs", "venta", "precio venta", "precio de venta", "precio", "pvp"], True),
        _c("iva", "IVA (10, 5 o exenta)", ["iva", "tasa iva", "% iva"]),
        _c("regimen", "Régimen turismo (sí/no)", ["remigen", "regimen", "regimen turismo"]),
        _c("servicio", "Servicio sin stock (sí/no)", ["servicio", "es servicio"]),
        _c("unidades_por_caja", "Unidades por caja", ["unidades por caja", "x caja", "por caja", "unid. caja"]),
        _c("controla_serial", "Controla serial (sí/no)", ["serial", "controla serial", "lleva serial"]),
    ],
    "clientes": [
        _c("numero", "N.º de cliente", ["n° cliente", "nro cliente", "numero de cliente", "numero cliente", "cod. cliente", "cod cliente", "codigo cliente", "n°", "nro", "numero", "codigo", "cod"]),
        _c("nombre", "Nombre o razón social", ["nombre", "razon social", "cliente", "nombre y apellido", "apellido y nombre", "nombre / razon social"], True),
        _c("ruc", "RUC", ["ruc", "r.u.c.", "r.u.c", "ruc/ci", "ruc / ci"]),
        _c("cedula", "Cédula", ["ci", "c.i.", "c.i", "cedula", "cedula de identidad"]),
        _c("telefono", "Teléfono", ["telefono", "tel", "tel.", "celular", "cel", "whatsapp"]),
        _c("email", "Email", ["email", "e-mail", "correo", "mail"]),
        _c("direccion", "Dirección", ["direccion", "domicilio"]),
        _c("dias_credito", "Días de crédito", ["dias credito", "dias de credito", "plazo", "dias"]),
        _c("limite_credito", "Límite de crédito", ["limite", "limite credito", "limite de credito", "credito"]),
        _c("pasaporte", "Pasaporte (turista)", ["pasaporte"]),
        _c("pais", "País (turista)", ["pais", "nacionalidad"]),
    ],
    "saldos": [
        _c("cliente_numero", "N.º de cliente", ["n° cliente", "nro cliente", "numero cliente", "numero de cliente", "cod. cliente", "cod cliente", "codigo cliente"]),
        _c("cliente_ruc", "RUC o cédula del cliente", ["ruc", "ci", "ruc/ci", "ruc / ci", "documento cliente"]),
        _c("documento", "Factura / documento", ["factura", "n° factura", "nro factura", "numero factura", "documento", "comprobante", "nota"]),
        _c("fecha", "Fecha", ["fecha", "fecha factura", "emision", "fecha emision"]),
        _c("vencimiento", "Vencimiento", ["vencimiento", "vence", "fecha vencimiento", "vto", "vto."]),
        _c("monto", "Saldo pendiente", ["saldo", "monto", "importe", "pendiente", "saldo pendiente", "deuda", "total"], True),
    ],
}
TIPOS = tuple(CAMPOS)


def normalizar(texto: Any) -> str:
    s = unicodedata.normalize("NFD", str(texto if texto is not None else "")).lower()
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("º", "°").replace("nº", "n°")
    return re.sub(r"\s+", " ", s).strip()


def numero(valor: Any) -> Optional[Decimal]:
    """2.300.000 · "125000" · 125000 · "Gs. 6.000" · "1.234,5" → Decimal; "-", "#¡DIV/0!", "" → None."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float, Decimal)):
        try:
            d = Decimal(str(valor))
        except InvalidOperation:
            return None
        return d if d.is_finite() else None
    s = re.sub(r"(?i)gs\.?|₲|\s", "", str(valor))
    if not s or s in ("-", "--") or s.startswith("#"):
        return None
    if "," in s:  # 1.234,50 → miles con punto, decimales con coma
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1 or re.fullmatch(r"-?\d{1,3}\.\d{3}", s):  # 2.300.000 o 6.000: puntos de miles
        s = s.replace(".", "")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def si_no(valor: Any) -> Optional[bool]:
    n = normalizar(valor)
    if n in ("si", "s", "x", "1", "true", "yes", "verdadero"):
        return True
    if n in ("no", "n", "0", "false", "falso"):
        return False
    return None


def texto(valor: Any, largo: int = 255) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return " ".join(str(valor).split())[:largo]


def codigo(valor: Any) -> str:
    """Los códigos numéricos que Excel guarda como número (7790001234567.0) vuelven a texto sin el .0."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return texto(valor, 100)


def fecha(valor: Any) -> Optional[date]:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    s = texto(valor)
    if not s:
        return None
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s[:10] if formato == "%Y-%m-%d" else s, formato).date()
        except ValueError:
            continue
    return None


# ------------------------------------------------------------------ lectura del archivo

def _celda(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat() if not (v.hour or v.minute or v.second) else v.isoformat(timespec="minutes")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return int(v)
    if isinstance(v, (int, float, str)):
        return v
    return str(v)


def leer_libro(nombre: str, contenido: bytes) -> Dict[str, List[list]]:
    """{hoja: filas} con valores simples (texto, números, fechas ISO). CSV: una hoja."""
    extension = nombre.lower().rsplit(".", 1)[-1] if "." in nombre else ""
    if extension in ("xlsx", "xlsm"):
        import openpyxl  # sólo acá: no hace falta para el resto de la API
        try:
            libro = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
        except Exception:
            raise HTTPException(status_code=400, detail="No se pudo leer el archivo: ¿es un Excel (.xlsx)?")
        hojas = {}
        try:
            for hoja in libro.worksheets:
                filas = []
                for fila in hoja.iter_rows(values_only=True, max_col=LIMITE_COLUMNAS):
                    filas.append([_celda(v) for v in fila])
                    if len(filas) > LIMITE_FILAS + 50:
                        break
                hojas[hoja.title] = filas
        finally:
            libro.close()
        return hojas
    if extension in ("csv", "txt"):
        for codificacion in ("utf-8-sig", "cp1252"):
            try:
                texto_csv = contenido.decode(codificacion)
                break
            except UnicodeDecodeError:
                continue
        muestra = texto_csv[:5000]
        separador = max((";", ",", "\t"), key=muestra.count)
        filas = [fila[:LIMITE_COLUMNAS] for fila in csv.reader(io.StringIO(texto_csv), delimiter=separador)]
        return {"CSV": filas[:LIMITE_FILAS + 50]}
    if extension == "xls":
        raise HTTPException(status_code=400, detail="Es un Excel viejo (.xls): abrilo y guardalo como .xlsx "
                                                    "(Archivo › Guardar como › Libro de Excel)")
    raise HTTPException(status_code=400, detail="Subí un archivo .xlsx, .xlsm o .csv")


def _sin_vacias(filas: List[list]) -> List[list]:
    salida = []
    for fila in filas:
        while fila and str(fila[-1]).strip() == "":
            fila = fila[:-1]
        salida.append(fila)
    return salida


def preparar_hoja(filas: List[list], tipo: str) -> dict:
    """Encuentra la fila de títulos (la primera, entre las 20 primeras, que nombra el campo obligatorio, o la de
    más títulos reconocidos) y propone el mapeo de columnas."""
    filas = _sin_vacias(filas)
    campos = CAMPOS[tipo]
    todos = {a for c in campos for a in c["alias"]}
    obligatorios = {a for c in campos if c["obligatorio"] for a in c["alias"]}
    mejor, puntaje_mejor = 0, -1
    for i, fila in enumerate(filas[:20]):
        nombres = {normalizar(v) for v in fila if str(v).strip()}
        puntaje = len(nombres & todos) + (5 if nombres & obligatorios else 0)
        if puntaje > puntaje_mejor:
            mejor, puntaje_mejor = i, puntaje
    titulos = [texto(v, 80) for v in (filas[mejor] if filas else [])]
    usadas, mapeo = set(), {}
    normalizados = [normalizar(t) for t in titulos]
    for c in campos:
        indice = next((i for alias in c["alias"] for i, t in enumerate(normalizados) if t == alias and i not in usadas), None)
        mapeo[c["k"]] = indice
        if indice is not None:
            usadas.add(indice)
    datos = [f for f in filas[mejor + 1:] if any(str(v).strip() for v in f)]
    return {"fila_titulos": mejor + 1, "titulos": titulos, "mapeo": mapeo, "filas": datos[:LIMITE_FILAS],
            "total": len(datos), "recortado": len(datos) > LIMITE_FILAS}


# ------------------------------------------------------------------ esquemas

class Importacion(BaseModel):
    empresa_id: int
    filas: List[Dict[str, Any]] = Field(..., min_length=1, max_length=LIMITE_FILAS)
    simular: bool = True


class ImportacionProductos(Importacion):
    stock: Literal["reemplazar", "sumar", "no"] = "reemplazar"
    almacen_id: Optional[int] = None


class Resultado:
    """Lo que pasó (o pasaría) con cada fila."""

    def __init__(self):
        self.filas: List[dict] = []
        self.cuenta = {"nuevos": 0, "actualizados": 0, "errores": 0, "con_avisos": 0}
        self.extra: dict = {}

    def fila(self, n: int, descripcion: str, accion: str, errores: List[str], avisos: List[str]) -> None:
        self.filas.append({"fila": n, "descripcion": descripcion[:120], "accion": accion, "errores": errores,
                           "avisos": avisos})
        self.cuenta[{"NUEVO": "nuevos", "ACTUALIZA": "actualizados", "ERROR": "errores"}[accion]] += 1
        if avisos:
            self.cuenta["con_avisos"] += 1

    def respuesta(self, simular: bool) -> dict:
        return {"simulacro": simular, "resumen": {**self.cuenta, **self.extra}, "filas": self.filas}


# ------------------------------------------------------------------ router

def crear_router(usuario_actual: Callable, registrar_entrada: Callable[..., Awaitable],
                 consumir_fifo: Callable[..., Awaitable], nuevo_codigo: Callable[..., Awaitable],
                 hoy: Callable[[], date]) -> APIRouter:
    """Rutas /importar. Se incluyen en el api_router de server.py (token, permiso por ruta y módulo)."""
    router = APIRouter(tags=["importar"])

    @router.get("/importar/campos")
    async def campos_de_importacion():
        return {t: [{k: v for k, v in c.items() if k != "alias"} for c in campos] for t, campos in CAMPOS.items()}

    @router.post("/importar/leer")
    async def leer(tipo: Literal["productos", "clientes", "saldos"] = Query(...), hoja: Optional[str] = None,
                   archivo: UploadFile = File(...)):
        contenido = await archivo.read(LIMITE_BYTES + 1)
        if len(contenido) > LIMITE_BYTES:
            raise HTTPException(status_code=413, detail="El archivo pasa de 10 MB: dejá sólo la hoja que se importa")
        if not contenido:
            raise HTTPException(status_code=400, detail="El archivo está vacío")
        libro = leer_libro(archivo.filename or "", contenido)
        nombres = list(libro)
        if hoja not in libro:
            preferidas = {"productos": ("productos", "articulos", "stock"), "clientes": ("clientes",),
                          "saldos": ("saldos", "cuentas por cobrar", "creditos", "deudores")}[tipo]
            hoja = next((n for n in nombres if normalizar(n) in preferidas), None) or \
                max(nombres, key=lambda n: sum(v is not None for v in preparar_hoja(libro[n][:25], tipo)["mapeo"].values()))
        return {"archivo": archivo.filename, "hojas": nombres, "hoja": hoja, "campos": [
            {k: v for k, v in c.items() if k != "alias"} for c in CAMPOS[tipo]], **preparar_hoja(libro[hoja], tipo)}

    # -------------------------------------------------------------- productos

    @router.post("/importar/productos")
    async def importar_productos(data: ImportacionProductos, usuario: Usuario = Depends(usuario_actual),
                                 db: AsyncSession = Depends(get_db)):
        empresa_id = data.empresa_id
        r = Resultado()
        almacen = None
        if data.stock != "no":
            almacenes = (await db.execute(select(Almacen).where(Almacen.empresa_id == empresa_id)
                                          .order_by(Almacen.id))).scalars().all()
            if data.almacen_id:
                almacen = next((a for a in almacenes if a.id == data.almacen_id), None)
                if not almacen:
                    raise HTTPException(status_code=400, detail="Almacén inexistente")
            else:
                almacen = next((a for a in almacenes if a.nombre == "Tienda"), almacenes[0] if almacenes else None)
            if not almacen:
                almacen = Almacen(empresa_id=empresa_id, nombre="Tienda")
                db.add(almacen)
                await db.flush()
                r.extra["almacen_creado"] = True

        productos = (await db.execute(select(Producto).where(Producto.empresa_id == empresa_id))).scalars().all()
        por_barra = {p.codigo_barra: p for p in productos if p.codigo_barra}
        por_interno = {p.codigo_interno: p for p in productos if p.codigo_interno}
        otras_barras = set((await db.execute(select(Producto.codigo_barra).where(
            Producto.empresa_id != empresa_id, Producto.codigo_barra.isnot(None)))).scalars())
        catalogos = {}
        for nombre_cat, modelo in (("categorias", Categoria), ("marcas", Marca), ("proveedores", Proveedor)):
            filas_cat = (await db.execute(select(modelo).where(modelo.empresa_id == empresa_id))).scalars().all()
            catalogos[nombre_cat] = {normalizar(x.nombre): x for x in filas_cat}
        nuevos_cat = {"categorias": [], "marcas": [], "proveedores": []}
        stock_actual = dict((await db.execute(select(StockActual.producto_id, func.sum(StockActual.cantidad))
                                              .group_by(StockActual.producto_id))).all())
        vistos: Dict[str, int] = {}
        codigos_generados = unidades = 0

        async def del_catalogo(clave: str, nombre: str):
            n = normalizar(nombre)
            if not n or n in ("...", "-", "--", "n/a", "s/m", "sin marca"):
                return None
            if n not in catalogos[clave]:
                modelo = {"categorias": Categoria, "marcas": Marca, "proveedores": Proveedor}[clave]
                visible = nombre.strip() if clave == "proveedores" else nombre.strip().title()
                x = modelo(empresa_id=empresa_id, nombre=visible[:255])
                db.add(x)
                await db.flush()
                catalogos[clave][n] = x
                nuevos_cat[clave].append(visible)
            return catalogos[clave][n]

        for i, f in enumerate(data.filas, start=1):
            n = int(f.get("_fila") or i)
            errores, avisos = [], []
            nombre = texto(f.get("nombre"))
            barra, interno, cod_prov = codigo(f.get("codigo_barra")), codigo(f.get("codigo_interno")), codigo(f.get("codigo_proveedor"))
            venta, costo, stock = numero(f.get("venta")), numero(f.get("costo")), numero(f.get("stock"))
            existente = por_barra.get(barra) if barra else None
            if not existente and not barra and interno:
                existente = por_interno.get(interno)
            clave = f"b:{barra}" if barra else (f"i:{interno}" if interno else None)

            if clave and clave in vistos:
                errores.append(f"Código repetido en la fila {vistos[clave]}")
            if barra and barra in otras_barras:
                errores.append(f"El código {barra} ya lo usa otra empresa")
            if not existente and not nombre:
                errores.append("Sin descripción")
            if not existente and (venta is None or venta <= 0):
                errores.append("Sin precio de venta" if venta is None else "Precio de venta inválido")
            elif existente and venta is not None and venta <= 0:
                errores.append("Precio de venta inválido")
            if costo is None and texto(f.get("costo")):
                avisos.append("Costo ilegible: queda como estaba" if existente else "Costo ilegible: queda en 0")
            if costo is not None and costo < 0:
                errores.append("Costo negativo")
            servicio = si_no(f.get("servicio"))
            tasa = None
            if texto(f.get("iva")):
                n_iva = normalizar(f.get("iva")).replace("%", "").strip()
                tasa = 0 if n_iva in ("exenta", "exento", "ex", "0") else (int(numero(n_iva)) if numero(n_iva) in (5, 10) else None)
                if tasa is None:
                    errores.append("IVA ilegible: 10, 5 o exenta")
            por_caja = numero(f.get("unidades_por_caja"))
            if por_caja is not None and (por_caja < 1 or por_caja != por_caja.to_integral_value()):
                errores.append("Unidades por caja inválidas")
            es_servicio = servicio if servicio is not None else (existente.es_servicio if existente else False)
            if stock is not None and not es_servicio:
                if stock < 0:
                    errores.append("Stock negativo")
                elif stock != stock.to_integral_value():
                    errores.append("Stock con decimales")
            if venta and costo and venta < costo:
                avisos.append("Se vende por debajo del costo")
            if errores:
                r.fila(n, nombre or barra or interno or "—", "ERROR", errores, avisos)
                if clave and clave not in vistos:
                    vistos[clave] = n
                continue
            if clave:
                vistos[clave] = n

            # catálogo
            sector = texto(f.get("sector"))
            categoria = None
            if sector:
                if len(normalizar(sector)) <= 1:
                    avisos.append(f"Categoría \"{sector}\" de una letra: no se usa")
                else:
                    categoria = await del_catalogo("categorias", sector)
            marca = await del_catalogo("marcas", texto(f.get("marca"))) if texto(f.get("marca")) else None
            proveedor = await del_catalogo("proveedores", texto(f.get("proveedor"))) if texto(f.get("proveedor")) else None

            datos = {"nombre": nombre or None, "precio_venta": venta, "precio_costo": costo,
                     "categoria_id": categoria.id if categoria else None, "marca_id": marca.id if marca else None,
                     "proveedor_id": proveedor.id if proveedor else None, "codigo_interno": interno or None,
                     "apto_regimen": si_no(f.get("regimen")), "es_servicio": servicio, "tasa_iva": tasa,
                     "unidades_por_caja": int(por_caja) if por_caja is not None else None,
                     "controla_serial": si_no(f.get("controla_serial"))}
            if existente:
                producto = existente
                for campo, valor in datos.items():
                    if valor is not None:  # vacío en el Excel: no borra lo cargado
                        setattr(producto, campo, valor)
                if producto.activo is False:
                    producto.activo = True
                    avisos.append("Estaba dado de baja: se reactiva")
                accion = "ACTUALIZA"
            else:
                if not barra:
                    barra = await nuevo_codigo(db, empresa_id)
                    codigos_generados += 1
                    avisos.append(f"Sin código: se le da el {barra}")
                producto = Producto(empresa_id=empresa_id, codigo_barra=barra, activo=True,
                                    **{k: v for k, v in datos.items() if v is not None})
                if producto.precio_costo is None:
                    producto.precio_costo = 0
                if not producto.codigo_interno:
                    producto.codigo_interno = barra
                db.add(producto)
                await db.flush()
                por_barra[barra] = producto
                accion = "NUEVO"
            if cod_prov and producto.proveedor_id:
                vinculo = await db.scalar(select(ProveedorProducto).where(
                    ProveedorProducto.proveedor_id == producto.proveedor_id, ProveedorProducto.producto_id == producto.id))
                if vinculo:
                    vinculo.sku = cod_prov
                else:
                    db.add(ProveedorProducto(proveedor_id=producto.proveedor_id, producto_id=producto.id, sku=cod_prov,
                                             costo=producto.precio_costo))
            elif cod_prov:
                avisos.append("Código del proveedor sin proveedor: no se guarda")

            # stock
            if almacen and stock is not None and not producto.es_servicio:
                antes = int(stock_actual.get(producto.id) or 0)
                despues = antes + int(stock) if data.stock == "sumar" else int(stock)
                diferencia = despues - antes
                if diferencia > 0:
                    await registrar_entrada(db, producto_id=producto.id, almacen_id=almacen.id, cantidad=diferencia,
                                            costo_unitario=producto.precio_costo or 0, notas="Importación desde Excel",
                                            referencia_tipo="IMPORTACION")
                elif diferencia < 0:
                    quitado = await _bajar_stock(db, producto.id, almacen.id, -diferencia, consumir_fifo)
                    if quitado < -diferencia:
                        avisos.append(f"Sólo se pudo bajar {quitado} del stock (hay unidades en otros almacenes)")
                        despues = antes - quitado
                stock_actual[producto.id] = despues
                unidades += despues
                if producto.controla_serial and diferencia > 0:
                    avisos.append("Controla serial: cargá los seriales de este stock en Seriales")
            elif stock is not None and producto.es_servicio and stock:
                avisos.append("Es un servicio: el stock no se carga")
            r.fila(n, producto.nombre, accion, [], avisos)

        r.extra.update({"codigos_generados": codigos_generados, "unidades": unidades,
                        "categorias_nuevas": nuevos_cat["categorias"], "marcas_nuevas": nuevos_cat["marcas"],
                        "proveedores_nuevos": nuevos_cat["proveedores"], "almacen": almacen.nombre if almacen else None})
        await _cerrar(db, data.simular)
        return r.respuesta(data.simular)

    # -------------------------------------------------------------- clientes

    @router.post("/importar/clientes")
    async def importar_clientes(data: Importacion, db: AsyncSession = Depends(get_db)):
        empresa_id = data.empresa_id
        r = Resultado()
        clientes = (await db.execute(select(Cliente).where(Cliente.empresa_id == empresa_id))).scalars().all()
        por_numero = {c.numero: c for c in clientes if c.numero}
        por_ruc = {c.ruc: c for c in clientes if c.ruc}
        por_cedula = {c.cedula: c for c in clientes if c.cedula}
        vistos: Dict[str, int] = {}

        for i, f in enumerate(data.filas, start=1):
            n = int(f.get("_fila") or i)
            errores, avisos = [], []
            nombre = texto(f.get("nombre"))
            num = numero(f.get("numero"))
            if texto(f.get("numero")) and (num is None or num < 1 or num > 9_999_999 or num != num.to_integral_value()):
                errores.append("N.º de cliente inválido")
                num = None
            num = int(num) if num is not None else None
            ruc_txt, ruc = texto(f.get("ruc"), 50), None
            if ruc_txt:
                try:
                    ruc = ruc_con_dv(ruc_txt)
                    if ruc is None:
                        errores.append(f"RUC ilegible: {ruc_txt}")
                except DocumentoInvalido as e:
                    errores.append(str(e.errores[0]) if getattr(e, "errores", None) else f"RUC inválido: {ruc_txt}")
            cedula = re.sub(r"[^\d]", "", texto(f.get("cedula"), 50)) or None
            existente = (por_numero.get(num) if num else None) or (por_ruc.get(ruc) if ruc else None) or \
                (por_cedula.get(cedula) if cedula else None)
            if num and ruc and por_numero.get(num) and por_ruc.get(ruc) and por_numero[num] is not por_ruc[ruc]:
                errores.append(f"El N.º {num} y el RUC {ruc} son de dos clientes distintos")
            for clave in (f"n:{num}" if num else None, f"r:{ruc}" if ruc else None, f"c:{cedula}" if cedula else None):
                if clave and clave in vistos:
                    errores.append(f"Repetido con la fila {vistos[clave]}")
                    break
            if not existente and not nombre:
                errores.append("Sin nombre")
            dias, limite = numero(f.get("dias_credito")), numero(f.get("limite_credito"))
            if dias is not None and not (0 <= dias <= 365):
                errores.append("Días de crédito fuera de 0 a 365")
            if limite is not None and limite < 0:
                errores.append("Límite de crédito negativo")
            for clave in (f"n:{num}" if num else None, f"r:{ruc}" if ruc else None, f"c:{cedula}" if cedula else None):
                if clave:
                    vistos.setdefault(clave, n)
            if errores:
                r.fila(n, nombre or ruc_txt or "—", "ERROR", errores, avisos)
                continue
            pasaporte = texto(f.get("pasaporte"), 50) or None
            datos = {"nombre": nombre or None, "ruc": ruc, "cedula": cedula, "telefono": texto(f.get("telefono"), 50) or None,
                     "email": texto(f.get("email")) or None, "direccion": texto(f.get("direccion"), 500) or None,
                     "dias_credito": int(dias) if dias is not None else None, "limite_credito": limite,
                     "pasaporte": pasaporte, "pais": texto(f.get("pais"), 100) or None,
                     "es_turista": True if pasaporte else None}
            if existente:
                for campo, valor in datos.items():
                    if valor is not None:
                        setattr(existente, campo, valor)
                if num and not existente.numero:
                    existente.numero = num
                accion = "ACTUALIZA"
                cliente = existente
            else:
                if not ruc and not cedula and not pasaporte:
                    avisos.append("Sin RUC ni cédula: no se le puede hacer factura con documento")
                cliente = Cliente(empresa_id=empresa_id, estado=True, **{k: v for k, v in datos.items() if v is not None})
                cliente.numero = num if num else (await numeracion.siguiente(db, empresa_id, "cliente"))["numero"]
                db.add(cliente)
                await db.flush()
                if num:  # el próximo sin número sigue desde acá (no repite uno cargado en esta misma planilla)
                    await numeracion.avanzar_hasta(db, empresa_id, "cliente", num)
                accion = "NUEVO"
            por_numero[cliente.numero] = cliente
            if cliente.ruc:
                por_ruc[cliente.ruc] = cliente
            if cliente.cedula:
                por_cedula[cliente.cedula] = cliente
            r.fila(n, cliente.nombre, accion, [], avisos)
        await _cerrar(db, data.simular)
        return r.respuesta(data.simular)

    # -------------------------------------------------------------- saldos de clientes

    @router.post("/importar/saldos")
    async def importar_saldos(data: Importacion, db: AsyncSession = Depends(get_db)):
        """Lo que cada cliente debe al empezar a usar el sistema: un crédito por factura (o un saldo por cliente),
        que se cobra con recibos como cualquier venta a crédito."""
        empresa_id = data.empresa_id
        r = Resultado()
        clientes = (await db.execute(select(Cliente).where(Cliente.empresa_id == empresa_id))).scalars().all()
        por_numero = {c.numero: c for c in clientes if c.numero}
        por_ruc = {c.ruc: c for c in clientes if c.ruc}
        por_cedula = {c.cedula: c for c in clientes if c.cedula}
        ya = set((await db.execute(select(CreditoCliente.cliente_id, CreditoCliente.descripcion)
                                   .join(Cliente, Cliente.id == CreditoCliente.cliente_id)
                                   .where(Cliente.empresa_id == empresa_id, CreditoCliente.venta_id.is_(None)))).all())
        hoy_ = hoy()
        total = Decimal(0)
        for i, f in enumerate(data.filas, start=1):
            n = int(f.get("_fila") or i)
            errores, avisos = [], []
            num = numero(f.get("cliente_numero"))
            doc_txt = texto(f.get("cliente_ruc"), 50)
            cliente = por_numero.get(int(num)) if num is not None and num == num.to_integral_value() else None
            if not cliente and doc_txt:
                try:
                    ruc = ruc_con_dv(doc_txt)
                except DocumentoInvalido:
                    ruc = None
                cliente = (por_ruc.get(ruc) if ruc else None) or por_cedula.get(re.sub(r"[^\d]", "", doc_txt))
            if not cliente:
                errores.append("Cliente no encontrado (importá primero los clientes)" if (num or doc_txt)
                               else "Falta el N.º o el RUC del cliente")
            monto = numero(f.get("monto"))
            if monto is None or monto <= 0:
                errores.append("Saldo vacío o inválido")
            documento = texto(f.get("documento"), 60)
            fecha_doc = fecha(f.get("fecha")) if texto(f.get("fecha")) else hoy_
            if fecha_doc is None:
                errores.append("Fecha ilegible (dd/mm/aaaa)")
            vence = fecha(f.get("vencimiento")) if texto(f.get("vencimiento")) else None
            if texto(f.get("vencimiento")) and vence is None:
                dias = numero(f.get("vencimiento"))  # también puede venir en días
                if dias is not None and 0 <= dias <= 365 and fecha_doc:
                    vence = fecha_doc + timedelta(days=int(dias))
                else:
                    errores.append("Vencimiento ilegible (fecha o días)")
            if cliente and not vence and fecha_doc and not errores:
                vence = fecha_doc + timedelta(days=cliente.dias_credito or 0) if cliente.dias_credito else None
                if not vence:
                    avisos.append("Sin vencimiento: queda sin plazo")
            descripcion = f"Saldo inicial · {documento}" if documento else "Saldo inicial"
            if cliente and (cliente.id, descripcion) in ya:
                errores.append(f"Ya está importado ({descripcion})" if documento
                               else "El cliente ya tiene un saldo inicial sin documento: indicá la factura")
            if errores:
                r.fila(n, cliente.nombre if cliente else (doc_txt or "—"), "ERROR", errores, avisos)
                continue
            ya.add((cliente.id, descripcion))
            db.add(CreditoCliente(cliente_id=cliente.id, venta_id=None, monto_original=monto, monto_pendiente=monto,
                                  descripcion=descripcion, fecha_venta=fecha_doc, fecha_vencimiento=vence, pagado=False))
            total += monto
            if not documento:
                avisos.append("Sin número de factura")
            r.fila(n, f"{cliente.nombre} · {documento or 'saldo'}", "NUEVO", [], avisos)
        r.extra["total"] = float(total)
        await db.flush()
        await _cerrar(db, data.simular)
        return r.respuesta(data.simular)

    return router


async def _bajar_stock(db: AsyncSession, producto_id: int, almacen_id: int, cantidad: int,
                       consumir_fifo: Callable[..., Awaitable]) -> int:
    """Ajuste a la baja en el almacén de la importación. Devuelve cuánto pudo bajar."""
    stock = await db.scalar(select(StockActual).where(StockActual.producto_id == producto_id,
                                                      StockActual.almacen_id == almacen_id))
    quitar = min(cantidad, max(0, stock.cantidad if stock else 0))
    if quitar <= 0:
        return 0
    stock.cantidad -= quitar
    await consumir_fifo(db, producto_id, almacen_id, quitar)
    db.add(MovimientoStock(producto_id=producto_id, almacen_id=almacen_id, tipo=TipoMovimientoStock.AJUSTE,
                           cantidad=-quitar, referencia_tipo="IMPORTACION", notas="Importación desde Excel"))
    return quitar


async def _cerrar(db: AsyncSession, simular: bool) -> None:
    """Simulacro: se deshace todo (también lo que se creó por el camino). Si no, una sola transacción."""
    if simular:
        await db.rollback()
    else:
        await db.commit()
