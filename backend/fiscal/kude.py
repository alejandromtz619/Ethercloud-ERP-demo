"""
KuDE (representación gráfica del documento electrónico) en PDF, armado en el ERP.

Desde la versión 1.9.0 de SIFEN SIS, GET /de/{cdc}/kude devuelve los DATOS del KuDE en JSON (los del XML
firmado, con los montos ya formateados) en lugar del PDF, y se terminó el formato ticket del proveedor. Acá se
arma el PDF con esos datos: A4 (el formato de la DNIT) o ticket de 80 / 58 mm.

Función pura (datos -> bytes): no habla con el proveedor ni con la base.
Fuera de producción (SANDBOX u HOMOLOGACION) el documento sale con la marca "DOCUMENTO DE PRUEBA - SIN VALIDEZ
FISCAL", así se puede imprimir en una demo sin que parezca un comprobante real.
"""
import io
import re
from typing import Optional
from xml.sax.saxutils import escape

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Flowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FORMATOS = ("a4", "ticket", "ticket58")
CONSULTA_SET = "https://ekuatia.set.gov.py/consultas/"
LEYENDA = "ESTE DOCUMENTO ES UNA REPRESENTACIÓN GRÁFICA DE UN DOCUMENTO ELECTRÓNICO (XML)"
LEYENDA_ERROR = ("Si su documento electrónico presenta algún error, podrá solicitar la modificación dentro de las "
                 "72 horas siguientes de la emisión de este comprobante.")
MARCA_PRUEBA = "DOCUMENTO DE PRUEBA - SIN VALIDEZ FISCAL"
COLOR_DEFECTO = "#114E4C"
TAMANO_LOGO = {"s": (28 * mm, 14 * mm), "m": (40 * mm, 20 * mm), "l": (55 * mm, 26 * mm)}
NEGRO = colors.HexColor("#111111")
GRIS = colors.HexColor("#6B7280")
BORDE = colors.HexColor("#9CA3AF")


# ------------------------------------------------------------------ utilidades
def _t(valor) -> str:
    """Texto para un Paragraph: None -> '', con &, < y > escapados."""
    if valor is None:
        return ""
    return escape(str(valor).strip())


def _color(valor: Optional[str], defecto: str = COLOR_DEFECTO):
    if isinstance(valor, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", valor):
        return colors.HexColor(valor)
    return colors.HexColor(defecto)


def _ruc(dato: dict) -> str:
    ruc = str(dato.get("ruc") or "").strip()
    if not ruc:
        return ""
    dv = dato.get("dv")
    return ruc if "-" in ruc or dv in (None, "") else f"{ruc}-{dv}"


def _documento_receptor(receptor: dict) -> tuple[str, str]:
    """(etiqueta, valor) de la identificación del receptor."""
    ruc = _ruc(receptor)
    if ruc:
        return "RUC", ruc
    for clave in ("documentoNumero", "numeroDocumento", "documento", "cedula", "numDocIdentidad"):
        valor = str(receptor.get(clave) or "").strip()
        if valor and valor != "0":
            tipo = receptor.get("documentoTipoNombre") or receptor.get("tipoDocumentoNombre") or "Documento"
            return str(tipo), valor
    return "Documento", "Sin identificar"


def _numero(datos: dict) -> str:
    return "-".join(str(datos.get(k) or "").strip() for k in ("establecimiento", "puntoExpedicion", "numeroDocumento"))


def _cdc_agrupado(cdc: Optional[str]) -> str:
    cdc = re.sub(r"\D", "", cdc or "")
    return " ".join(cdc[i:i + 4] for i in range(0, len(cdc), 4))


def _subtotal_item(item: dict) -> str:
    for clave in ("subtotalIva10", "subtotalIva5", "subtotalExenta", "valorVenta"):
        valor = item.get(clave)
        if valor not in (None, "", "0"):
            return str(valor)
    return "0"


def _es_factura(datos: dict) -> bool:
    """Factura (y autofactura): ítems con subtotales por tasa. Notas: valor de venta por ítem."""
    return any(any(k in i for k in ("subtotalExenta", "subtotalIva5", "subtotalIva10")) for i in datos.get("items") or [])


def _logo(logo: Optional[bytes], ancho: float, alto: float) -> Optional[Image]:
    if not logo:
        return None
    try:
        lector = ImageReader(io.BytesIO(logo))
        w, h = lector.getSize()
    except Exception:  # un logo dañado no impide imprimir la factura
        return None
    escala = min(ancho / w, alto / h)
    return Image(io.BytesIO(logo), width=w * escala, height=h * escala, hAlign="LEFT")


class _Qr(Flowable):
    def __init__(self, contenido: str, lado: float):
        super().__init__()
        self.contenido, self.lado = contenido, lado

    def wrap(self, *_):
        return self.lado, self.lado

    def draw(self):
        widget = QrCodeWidget(self.contenido, barLevel="M")
        x1, y1, x2, y2 = widget.getBounds()
        dibujo = Drawing(self.lado, self.lado, transform=[self.lado / (x2 - x1), 0, 0, self.lado / (y2 - y1), 0, 0])
        dibujo.add(widget)
        renderPDF.draw(dibujo, self.canv, 0, 0)


def _estilos(base: float, color_primario) -> dict:
    def e(nombre, **kw):
        return ParagraphStyle(nombre, fontName=kw.pop("fontName", "Helvetica"), fontSize=kw.pop("fontSize", base),
                              leading=kw.pop("leading", base * 1.25), textColor=kw.pop("textColor", NEGRO), **kw)
    return {
        "normal": e("normal"),
        "chico": e("chico", fontSize=base - 1, leading=(base - 1) * 1.25, textColor=GRIS),
        "negrita": e("negrita", fontName="Helvetica-Bold"),
        "derecha": e("derecha", alignment=TA_RIGHT),
        "derecha_negrita": e("derecha_negrita", fontName="Helvetica-Bold", alignment=TA_RIGHT),
        "centro": e("centro", alignment=TA_CENTER),
        "centro_negrita": e("centro_negrita", fontName="Helvetica-Bold", alignment=TA_CENTER),
        "empresa": e("empresa", fontName="Helvetica-Bold", fontSize=base + 4, leading=(base + 4) * 1.2),
        "tipo": e("tipo", fontName="Helvetica-Bold", fontSize=base + 3, leading=(base + 3) * 1.25,
                  alignment=TA_CENTER, textColor=color_primario),
        "numero": e("numero", fontName="Helvetica-Bold", fontSize=base + 3, leading=(base + 3) * 1.25, alignment=TA_CENTER),
        "prueba": e("prueba", fontName="Helvetica-Bold", fontSize=base + 1, alignment=TA_CENTER,
                    textColor=colors.HexColor("#B91C1C")),
        "titulo_tabla": e("titulo_tabla", fontName="Helvetica-Bold", fontSize=base - 0.5, textColor=colors.white,
                          alignment=TA_CENTER, leading=(base - 0.5) * 1.2),
        "izq": e("izq", alignment=TA_LEFT),
    }


def _p(texto: str, estilo) -> Paragraph:
    return Paragraph(texto, estilo)


def _campo(etiqueta: str, valor, estilo) -> Optional[Paragraph]:
    if valor in (None, ""):
        return None
    return _p(f"<b>{_t(etiqueta)}:</b> {_t(valor)}", estilo)


def _marca_de_agua(canvas, doc, ancho, alto):
    canvas.saveState()
    canvas.setFillColor(colors.HexColor("#DC2626"))
    canvas.setFillAlpha(0.10)
    canvas.translate(ancho / 2, alto / 2)
    canvas.rotate(35)
    canvas.setFont("Helvetica-Bold", 30 if ancho > 150 * mm else 9)
    canvas.drawCentredString(0, 0, MARCA_PRUEBA)
    canvas.restoreState()


# ------------------------------------------------------------------ A4
def _a4(datos: dict, logo: Optional[bytes], prueba: bool) -> bytes:
    diseno = datos.get("diseno") or {}
    primario = _color(diseno.get("colorPrimario"))
    est = _estilos(8.5, primario)
    emisor, receptor = datos.get("emisor") or {}, datos.get("receptor") or {}
    ancho_util = A4[0] - 24 * mm
    historia = []

    if prueba:
        historia += [_p(MARCA_PRUEBA, est["prueba"]), Spacer(1, 2 * mm)]

    # Cabecera: emisor | timbrado y número
    izquierda = []
    imagen = _logo(logo, *TAMANO_LOGO.get(diseno.get("tamanoLogo") or "m", TAMANO_LOGO["m"]))
    if imagen:
        izquierda += [imagen, Spacer(1, 2 * mm)]
    nombre = emisor.get("nombreFantasia") or emisor.get("razonSocial")
    izquierda.append(_p(_t(nombre), est["empresa"]))
    if emisor.get("nombreFantasia") and emisor.get("razonSocial") and emisor["razonSocial"] != emisor["nombreFantasia"]:
        izquierda.append(_p(_t(emisor["razonSocial"]), est["normal"]))
    for texto in (emisor.get("actividadEconomica"),
                  ", ".join(str(x) for x in (emisor.get("direccion"), emisor.get("ciudad")) if x),
                  emisor.get("sucursal") and f"Sucursal: {emisor['sucursal']}",
                  " · ".join(str(x) for x in (emisor.get("telefono") and f"Tel.: {emisor['telefono']}", emisor.get("email")) if x)):
        if texto:
            izquierda.append(_p(_t(texto), est["normal"]))

    derecha = [x for x in (
        _campo("RUC", _ruc(emisor), est["centro"]),
        _campo("Timbrado N.º", datos.get("timbrado"), est["centro"]) if diseno.get("mostrarTimbrado", True) is not False else None,
        _campo("Inicio de vigencia", datos.get("fechaInicioVigencia"), est["centro"]),
    ) if x]
    derecha += [Spacer(1, 2 * mm), _p(_t(datos.get("tipoDocumentoNombre") or "DOCUMENTO ELECTRÓNICO"), est["tipo"]),
                _p(_t(_numero(datos)), est["numero"])]

    cabecera = Table([[izquierda, derecha]], colWidths=[ancho_util * 0.62, ancho_util * 0.38])
    cabecera.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, BORDE), ("LINEBEFORE", (1, 0), (1, 0), 0.8, BORDE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    historia += [cabecera, Spacer(1, 2.5 * mm)]

    # Operación | receptor
    condicion = datos.get("condicionNombre") or ""
    if datos.get("cuota"):
        condicion += f" ({datos['cuota']})" if not str(datos["cuota"]).isdigit() else f" ({datos['cuota']} cuotas)"
    fecha = " ".join(str(x) for x in (datos.get("fechaEmision"), datos.get("horaEmision")) if x)
    operacion = [x for x in (
        _campo("Fecha y hora de emisión", fecha, est["normal"]),
        _campo("Condición de venta", condicion, est["normal"]),
        _campo("Moneda", datos.get("monedaNombre"), est["normal"]),
        _campo("Tipo de cambio", datos.get("tipoCambio"), est["normal"]),
        _campo("Motivo", datos.get("motivoEmision"), est["normal"]),
        _campo("Documento asociado" + (f" ({datos['tipoDocumentoAsociado']})" if datos.get("tipoDocumentoAsociado") else ""),
               datos.get("documentoAsociado"), est["normal"]),
    ) if x]
    etiqueta, documento = _documento_receptor(receptor)
    cliente = [x for x in (
        _campo(etiqueta, documento, est["normal"]),
        _campo("Nombre o razón social", receptor.get("nombre") or receptor.get("razonSocial"), est["normal"]),
        _campo("Dirección", ", ".join(str(x) for x in (receptor.get("direccion"), receptor.get("ciudad")) if x), est["normal"]),
        _campo("Teléfono", receptor.get("telefono"), est["normal"]),
        _campo("Correo", receptor.get("email"), est["normal"]),
        _campo("Tipo de operación", datos.get("tipoOperacion"), est["normal"]),
    ) if x]
    bloque = Table([[operacion, cliente]], colWidths=[ancho_util * 0.42, ancho_util * 0.58])
    bloque.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, BORDE), ("LINEBEFORE", (1, 0), (1, 0), 0.8, BORDE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    historia += [bloque, Spacer(1, 2.5 * mm)]

    # Ítems
    factura = _es_factura(datos)
    items = datos.get("items") or []
    tit = est["titulo_tabla"]
    if factura:
        encabezado = ["Código", "Descripción", "Unidad", "Cant.", "Precio unitario", "Desc.", "Exentas", "5 %", "10 %"]
        anchos = [17, 0, 12, 12, 20, 16, 18, 18, 20]
        filas = [[_p(_t(i.get("codigo")), est["normal"]), _p(_t(i.get("descripcion")), est["normal"]),
                  _p(_t(i.get("unidadMedida")), est["centro"]), _p(_t(i.get("cantidad")), est["derecha"]),
                  _p(_t(i.get("precioUnitario")), est["derecha"]),
                  _p(_t(i.get("descuento") if i.get("descuento") not in ("0", 0) else ""), est["derecha"]),
                  _p(_t(i.get("subtotalExenta")), est["derecha"]), _p(_t(i.get("subtotalIva5")), est["derecha"]),
                  _p(_t(i.get("subtotalIva10")), est["derecha"])] for i in items]
        subtotal = [_p("<b>SUBTOTAL</b>", est["normal"]), "", "", "", "", "",
                    _p(_t(datos.get("totalExenta")), est["derecha_negrita"]),
                    _p(_t(datos.get("totalIva5")), est["derecha_negrita"]),
                    _p(_t(datos.get("totalIva10")), est["derecha_negrita"])]
    else:
        encabezado = ["Código", "Descripción", "Unidad", "Cant.", "Precio unitario", "Desc.", "Valor de venta"]
        anchos = [18, 0, 13, 13, 24, 20, 26]
        filas = [[_p(_t(i.get("codigo")), est["normal"]), _p(_t(i.get("descripcion")), est["normal"]),
                  _p(_t(i.get("unidadMedida")), est["centro"]), _p(_t(i.get("cantidad")), est["derecha"]),
                  _p(_t(i.get("precioUnitario")), est["derecha"]),
                  _p(_t(i.get("descuento") if i.get("descuento") not in ("0", 0) else ""), est["derecha"]),
                  _p(_t(_subtotal_item(i)), est["derecha"])] for i in items]
        subtotal = None
    anchos = [a * mm for a in anchos]
    anchos[1] = ancho_util - sum(anchos)
    tabla = [[_p(t, tit) for t in encabezado]] + filas + ([subtotal] if subtotal else [])
    t_items = Table(tabla, colWidths=anchos, repeatRows=1)
    estilo = [
        ("BACKGROUND", (0, 0), (-1, 0), primario), ("BOX", (0, 0), (-1, -1), 0.8, BORDE),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#D1D5DB")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
    if subtotal:
        estilo += [("SPAN", (0, -1), (5, -1)), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F3F4F6")),
                   ("LINEABOVE", (0, -1), (-1, -1), 0.8, BORDE)]
    t_items.setStyle(TableStyle(estilo))
    historia += [t_items, Spacer(1, 2.5 * mm)]

    # Totales y liquidación del IVA
    totales = []
    if datos.get("totalDescuento") not in (None, "", "0"):
        totales.append(["Total descuento", _t(datos.get("totalDescuento"))])
    if datos.get("redondeo") not in (None, "", "0"):
        totales.append(["Redondeo", _t(datos.get("redondeo"))])
    totales.append([f"<b>TOTAL DE LA OPERACIÓN ({_t(datos.get('monedaNombre') or 'Guaraní')})</b>",
                    f"<b>{_t(datos.get('totalGeneral'))}</b>"])
    filas_tot = [[_p(a, est["normal"]), _p(b, est["derecha"])] for a, b in totales]
    if diseno.get("mostrarLiquidacion", True) is not False:
        filas_tot.append([_p("<b>LIQUIDACIÓN DEL IVA</b> &nbsp; (5 %): " + _t(datos.get("totalIvaLiquidado5") or "0")
                             + " &nbsp; (10 %): " + _t(datos.get("totalIvaLiquidado10") or "0"), est["normal"]),
                          _p("<b>Total IVA:</b> " + _t(datos.get("totalIva") or "0"), est["derecha"])])
    t_tot = Table(filas_tot, colWidths=[ancho_util * 0.7, ancho_util * 0.3])
    t_tot.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, BORDE), ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.HexColor("#D1D5DB")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    historia += [t_tot, Spacer(1, 4 * mm)]

    # Pie: QR, CDC y leyendas
    textos = [_p(f"Consulte la validez de esta {_t((datos.get('tipoDocumentoNombre') or 'documento electrónico').title())} "
                 f"con el número de CDC impreso abajo en: <b>{CONSULTA_SET}</b>", est["normal"]),
              Spacer(1, 1.5 * mm),
              _p(f"<b>CDC:</b> <font name='Courier-Bold' size='10'>{_t(_cdc_agrupado(datos.get('cdc')))}</font>", est["normal"]),
              Spacer(1, 1.5 * mm),
              _p(f"<b>{LEYENDA}</b>", est["normal"]), _p(LEYENDA_ERROR, est["chico"])]
    if datos.get("observacion"):
        textos += [Spacer(1, 1.5 * mm), _p("<b>Información de interés del emisor:</b> " + _t(datos["observacion"]), est["normal"])]
    if datos.get("responsable"):
        textos.append(_p(f"<b>{_t(datos.get('responsableCargo') or 'Responsable')}:</b> {_t(datos['responsable'])}", est["normal"]))
    if diseno.get("textoPie"):
        textos += [Spacer(1, 1.5 * mm), _p(_t(diseno["textoPie"]), est["chico"])]
    qr_url = datos.get("qrUrl")
    if qr_url and diseno.get("mostrarQr", True) is not False:
        qr = _Qr(qr_url, 30 * mm)
    else:
        qr = _p("QR no disponible" + (" (documento emitido sin CSC)" if not qr_url else ""), est["chico"])
    pie = Table([[qr, textos]], colWidths=[34 * mm, ancho_util - 34 * mm])
    pie.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, BORDE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    historia.append(KeepTogether([pie]))

    salida = io.BytesIO()
    doc = SimpleDocTemplate(salida, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=10 * mm,
                            bottomMargin=10 * mm, title=f"{datos.get('tipoDocumentoNombre') or 'KuDE'} {_numero(datos)}",
                            author=str(emisor.get("razonSocial") or ""), creator="Ethercloud ERP")

    def pagina(canvas, documento):
        if prueba:
            _marca_de_agua(canvas, documento, *A4)
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(GRIS)
        canvas.drawRightString(A4[0] - 12 * mm, 6 * mm, f"Página {documento.page}")
        canvas.restoreState()

    doc.build(historia, onFirstPage=pagina, onLaterPages=pagina)
    return salida.getvalue()


# ------------------------------------------------------------------ ticket (80 / 58 mm)
def _ticket(datos: dict, logo: Optional[bytes], prueba: bool, ancho_papel: float) -> bytes:
    diseno = datos.get("diseno") or {}
    primario = _color(diseno.get("colorPrimario"))
    base = 7.5 if ancho_papel >= 70 * mm else 6.5
    est = _estilos(base, primario)
    est["empresa"].alignment = TA_CENTER
    est["empresa"].fontSize, est["empresa"].leading = base + 2.5, (base + 2.5) * 1.2
    est["tipo"].fontSize, est["tipo"].leading = base + 1.5, (base + 1.5) * 1.2
    est["numero"].fontSize, est["numero"].leading = base + 1.5, (base + 1.5) * 1.2
    margen = 3 * mm
    ancho = ancho_papel - 2 * margen
    emisor, receptor = datos.get("emisor") or {}, datos.get("receptor") or {}
    h = []

    def linea():
        t = Table([[""]], colWidths=[ancho], rowHeights=[1.5 * mm])
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.5, BORDE, None, (2, 2))]))
        return t

    if prueba:
        h.append(_p(MARCA_PRUEBA, est["prueba"]))
    imagen = _logo(logo, ancho * 0.6, 16 * mm)
    if imagen:
        imagen.hAlign = "CENTER"
        h += [imagen, Spacer(1, 1.5 * mm)]
    h.append(_p(_t(emisor.get("nombreFantasia") or emisor.get("razonSocial")), est["empresa"]))
    if emisor.get("nombreFantasia") and emisor.get("razonSocial") and emisor["razonSocial"] != emisor["nombreFantasia"]:
        h.append(_p(_t(emisor["razonSocial"]), est["centro"]))
    for texto in (f"RUC {_ruc(emisor)}" if _ruc(emisor) else None, emisor.get("actividadEconomica"),
                  ", ".join(str(x) for x in (emisor.get("direccion"), emisor.get("ciudad")) if x),
                  emisor.get("telefono") and f"Tel.: {emisor['telefono']}"):
        if texto:
            h.append(_p(_t(texto), est["centro"]))
    if diseno.get("mostrarTimbrado", True) is not False and datos.get("timbrado"):
        h.append(_p(f"Timbrado N.º {_t(datos['timbrado'])}" + (f" · Vigencia desde {_t(datos.get('fechaInicioVigencia'))}"
                                                                if datos.get("fechaInicioVigencia") else ""), est["centro"]))
    h += [Spacer(1, 1.5 * mm), _p(_t(datos.get("tipoDocumentoNombre") or "DOCUMENTO ELECTRÓNICO"), est["tipo"]),
          _p(_t(_numero(datos)), est["numero"]), linea()]

    fecha = " ".join(str(x) for x in (datos.get("fechaEmision"), datos.get("horaEmision")) if x)
    etiqueta, documento = _documento_receptor(receptor)
    for campo in (_campo("Fecha", fecha, est["normal"]), _campo("Condición", datos.get("condicionNombre"), est["normal"]),
                  _campo("Motivo", datos.get("motivoEmision"), est["normal"]),
                  _campo("Doc. asociado", datos.get("documentoAsociado"), est["normal"]),
                  _campo("Cliente", receptor.get("nombre") or receptor.get("razonSocial"), est["normal"]),
                  _campo(etiqueta, documento, est["normal"])):
        if campo:
            h.append(campo)
    h.append(linea())

    filas = []
    for i in datos.get("items") or []:
        filas.append([_p(_t(i.get("descripcion")), est["normal"]), ""])
        detalle = f"{_t(i.get('cantidad'))} x {_t(i.get('precioUnitario'))}"
        if i.get("descuento") not in (None, "", "0"):
            detalle += f" (desc. {_t(i['descuento'])})"
        filas.append([_p(detalle, est["chico"]), _p(_t(_subtotal_item(i)), est["derecha"])])
    if filas:
        t = Table(filas, colWidths=[ancho * 0.66, ancho * 0.34])
        t.setStyle(TableStyle([("SPAN", (0, r), (1, r)) for r in range(0, len(filas), 2)] +
                              [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 0.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5)]))
        h.append(t)
    h.append(linea())

    totales = []
    if datos.get("totalDescuento") not in (None, "", "0"):
        totales.append(("Descuento", datos["totalDescuento"], False))
    totales.append(("TOTAL", datos.get("totalGeneral"), True))
    if diseno.get("mostrarLiquidacion", True) is not False:
        totales += [("IVA 5 %", datos.get("totalIvaLiquidado5") or "0", False),
                    ("IVA 10 %", datos.get("totalIvaLiquidado10") or "0", False),
                    ("Total IVA", datos.get("totalIva") or "0", False)]
    t = Table([[_p(_t(a), est["negrita" if n else "normal"]), _p(_t(b), est["derecha_negrita" if n else "derecha"])]
               for a, b, n in totales], colWidths=[ancho * 0.5, ancho * 0.5])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5)]))
    h += [t, linea()]

    qr_url = datos.get("qrUrl")
    if qr_url and diseno.get("mostrarQr", True) is not False:
        qr = _Qr(qr_url, min(32 * mm, ancho * 0.7))
        qr.hAlign = "CENTER"
        h += [Spacer(1, 1 * mm), qr, Spacer(1, 1 * mm)]
    h += [_p(f"Consulte la validez en {CONSULTA_SET}", est["centro"]),
          _p(f"<b>CDC:</b> {_t(_cdc_agrupado(datos.get('cdc')))}", est["centro"]),
          Spacer(1, 1 * mm), _p(LEYENDA, est["centro_negrita"]), _p(LEYENDA_ERROR, est["chico"])]
    if datos.get("observacion"):
        h.append(_p(_t(datos["observacion"]), est["chico"]))
    if diseno.get("textoPie"):
        h.append(_p(_t(diseno["textoPie"]), est["centro"]))

    # Papel continuo: el alto de la página es el del contenido
    alto = 2 * margen + sum(f.wrap(ancho, 10_000)[1] for f in h) + len(h) * 0.5 + 8 * mm
    salida = io.BytesIO()
    doc = SimpleDocTemplate(salida, pagesize=(ancho_papel, alto), leftMargin=margen, rightMargin=margen,
                            topMargin=margen, bottomMargin=margen, creator="Ethercloud ERP",
                            title=f"{datos.get('tipoDocumentoNombre') or 'KuDE'} {_numero(datos)}")

    def pagina(canvas, documento):
        if prueba:
            _marca_de_agua(canvas, documento, ancho_papel, alto)

    doc.build(h, onFirstPage=pagina, onLaterPages=pagina)
    return salida.getvalue()


def pdf(datos: dict, formato: str = "a4", logo: Optional[bytes] = None, prueba: bool = False) -> bytes:
    """datos: el JSON de GET /de/{cdc}/kude. formato: a4 | ticket (80 mm) | ticket58. logo: PNG o JPG.
    prueba: marca "documento de prueba" (todo lo que no es PRODUCCION)."""
    if formato == "a4":
        return _a4(datos, logo, prueba)
    if formato in ("ticket", "ticket58"):
        return _ticket(datos, logo, prueba, (80 if formato == "ticket" else 58) * mm)
    raise ValueError(f"Formato de KuDE desconocido: {formato}")
