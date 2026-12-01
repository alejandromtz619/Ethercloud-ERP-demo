"""
Importar desde Excel (etapa S11, módulo importar): leer la planilla tal como está, simulacro sin grabar nada e
importación en una transacción de productos (con stock), clientes y saldos.

    pytest backend/tests/test_importar.py
"""
import io
from datetime import timedelta
from decimal import Decimal

import openpyxl
import pytest

import server
from importar import numero
from tests.test_configuracion import usuario_con

P = "ZZIMP"


@pytest.fixture(scope="module", autouse=True)
def modulo():
    server.MODULOS_ACTIVOS.add("importar")
    yield
    server.MODULOS_ACTIVOS.discard("importar")


def xlsx(hojas: dict) -> bytes:
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    for nombre, filas in hojas.items():
        hoja = libro.create_sheet(nombre)
        for fila in filas:
            hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def leer(client, admin, tipo, contenido, nombre="planilla.xlsx", hoja=None):
    return client.post("/api/importar/leer", headers=admin, params={"tipo": tipo, **({"hoja": hoja} if hoja else {})},
                       files={"archivo": (nombre, contenido, "application/octet-stream")})


def mapear(lectura) -> list:
    """Lo que hace la pantalla: cada fila como {campo: valor} según el mapeo, con su número de fila."""
    filas = []
    for i, fila in enumerate(lectura["filas"]):
        f = {k: (fila[j] if j is not None and j < len(fila) else "") for k, j in lectura["mapeo"].items()}
        f["_fila"] = lectura["fila_titulos"] + 1 + i
        filas.append(f)
    return filas


def importar(client, admin, tipo, filas, simular, **extra):
    r = client.post(f"/api/importar/{tipo}", headers=admin, json={"empresa_id": 1, "filas": filas, "simular": simular, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def producto_por_codigo(client, admin, codigo):
    r = client.get(f"/api/productos/codigo/{codigo}", headers=admin)
    return r.json() if r.status_code == 200 else None


PLANILLA = {
    "MENU PRINCIPAL": [["MENU PRINCIPAL"], ["(botones)"]],
    "PRODUCTOS": [
        ["", "", "", "MENU", "", "", "", "389.215.000"],
        ["Cod. Barra", "Cod. Proveedor", "Cod. Interno", "SECTOR", "STOCK", "MARCA", "DESCRIPCION", "COSTO GS", "VENTA GS",
         "REMIGEN", "PROVEEDOR", "MARGEN"],
        [f"{P}001", "AND-1", f"{P}001", "BICICLETAS", 14, "VELOX", f"{P} Bicicleta", "780.000", "1.150.000", "SI", f"{P} Andina", "47%"],
        [7790000123456, "", "", "CAMPING", 5, "...", f"{P} Termo", 95000, 89000, "", "", "-6%"],
        [f"{P}001", "", "", "BICICLETAS", 3, "", f"{P} Bicicleta repetida", "780.000", "1.150.000", "", "", ""],
        ["", "", "", "CAMPING", 4, "", f"{P} Linterna sin código", "30.000", "59.000", "SI", "", "97%"],
        [f"{P}003", "", "", "F", 1500, "", f"{P} Guantes", "#¡DIV/0!", "24.000", "", "", "#¡DIV/0!"],
        [f"{P}004", "", "", "ELECTRONICA", 7, "", f"{P} Proyector sin precio", "420.000", "", "", "", ""],
    ],
}


def test_numero():
    assert numero("2.300.000") == 2300000 and numero("Gs. 6.000") == 6000 and numero(125000) == 125000
    assert numero("1.234,5") == Decimal("1234.5") and numero("#¡DIV/0!") is None and numero("-") is None
    assert numero("") is None and numero("abc") is None and numero(7.5) == Decimal("7.5")


def test_sin_el_modulo_no_existe(client, admin):
    server.MODULOS_ACTIVOS.discard("importar")
    try:
        assert leer(client, admin, "productos", xlsx(PLANILLA)).status_code == 404
    finally:
        server.MODULOS_ACTIVOS.add("importar")


def test_leer_la_planilla_tal_como_esta(client, admin):
    r = leer(client, admin, "productos", xlsx(PLANILLA))
    assert r.status_code == 200, r.text
    lectura = r.json()
    assert lectura["hojas"] == ["MENU PRINCIPAL", "PRODUCTOS"] and lectura["hoja"] == "PRODUCTOS"
    assert lectura["fila_titulos"] == 2 and lectura["total"] == 6
    m = lectura["mapeo"]
    assert (m["codigo_barra"], m["nombre"], m["venta"], m["stock"], m["regimen"], m["proveedor"]) == (0, 6, 8, 4, 9, 10)
    assert m["iva"] is None and lectura["filas"][1][0] == 7790000123456  # el código numérico sin ".0"
    # CSV con punto y coma; Excel viejo: se pide guardarlo como .xlsx
    csv = "Descripción;Precio\nUno;10.000\n".encode("utf-8")
    r = leer(client, admin, "productos", csv, "lista.csv")
    assert r.status_code == 200 and r.json()["mapeo"]["venta"] == 1 and r.json()["filas"] == [["Uno", "10.000"]]
    r = leer(client, admin, "productos", b"xx", "viejo.xls")
    assert r.status_code == 400 and ".xlsx" in r.json()["detail"]


def test_productos_simulacro_e_importacion(client, admin):
    filas = mapear(leer(client, admin, "productos", xlsx(PLANILLA)).json())
    antes = client.get("/api/productos/buscar", headers=admin, params={"empresa_id": 1, "q": P}).json()["total"]

    sim = importar(client, admin, "productos", filas, True)
    assert sim["simulacro"] is True
    assert sim["resumen"]["nuevos"] == 4 and sim["resumen"]["errores"] == 2 and sim["resumen"]["actualizados"] == 0
    por_fila = {f["fila"]: f for f in sim["filas"]}
    assert "Código repetido en la fila 3" in por_fila[5]["errores"]
    assert por_fila[8]["errores"] == ["Sin precio de venta"]
    assert any("Sin código" in a for a in por_fila[6]["avisos"])
    assert any("una letra" in a for a in por_fila[7]["avisos"]) and any("Costo ilegible" in a for a in por_fila[7]["avisos"])
    assert any("debajo del costo" in a for a in por_fila[4]["avisos"])
    assert "Bicicletas" in sim["resumen"]["categorias_nuevas"] and sim["resumen"]["proveedores_nuevos"] == [f"{P} Andina"]
    # el simulacro no grabó nada
    assert client.get("/api/productos/buscar", headers=admin, params={"empresa_id": 1, "q": P}).json()["total"] == antes

    real = importar(client, admin, "productos", filas, False)
    assert real["simulacro"] is False and real["resumen"]["nuevos"] == 4 and real["resumen"]["codigos_generados"] == 1
    bici = producto_por_codigo(client, admin, f"{P}001")
    assert bici["stock_total"] == 14 and float(bici["precio_venta"]) == 1150000 and float(bici["precio_costo"]) == 780000
    assert bici["apto_regimen"] is True and bici["categoria_nombre"] == "Bicicletas" and bici["marca_nombre"] == "Velox"
    assert bici["proveedor_nombre"] == f"{P} Andina" and bici["codigo_proveedor"] == "AND-1"
    termo = producto_por_codigo(client, admin, "7790000123456")
    assert termo["marca_nombre"] is None and termo["stock_total"] == 5
    guantes = producto_por_codigo(client, admin, f"{P}003")
    assert float(guantes["precio_costo"]) == 0 and guantes["categoria_nombre"] is None and guantes["stock_total"] == 1500
    linterna = client.get("/api/productos/buscar", headers=admin, params={"empresa_id": 1, "q": f"{P} Linterna"}).json()["items"][0]
    assert linterna["codigo_barra"].startswith("20") and len(linterna["codigo_barra"]) == 13

    # segunda vez: actualiza; sumar el stock y cambiar el precio; lo vacío no borra
    otra = [{"_fila": 3, "codigo_barra": f"{P}001", "nombre": "", "venta": "1.200.000", "stock": 6, "marca": ""}]
    r = importar(client, admin, "productos", otra, False, stock="sumar")
    assert r["resumen"]["actualizados"] == 1
    bici = producto_por_codigo(client, admin, f"{P}001")
    assert bici["stock_total"] == 20 and float(bici["precio_venta"]) == 1200000 and bici["nombre"] == f"{P} Bicicleta"
    assert bici["marca_nombre"] == "Velox"
    # reemplazar por menos: baja el stock
    importar(client, admin, "productos", [{"codigo_barra": f"{P}001", "stock": 8}], False, stock="reemplazar")
    assert producto_por_codigo(client, admin, f"{P}001")["stock_total"] == 8
    # no tocar el stock
    importar(client, admin, "productos", [{"codigo_barra": f"{P}001", "stock": 99}], False, stock="no")
    assert producto_por_codigo(client, admin, f"{P}001")["stock_total"] == 8


def test_productos_validaciones(client, admin):
    r = importar(client, admin, "productos", [
        {"_fila": 2, "nombre": f"{P} Malo", "venta": 1000, "stock": -1},
        {"_fila": 3, "nombre": f"{P} Malo2", "venta": 1000, "stock": "1,5"},
        {"_fila": 4, "nombre": f"{P} Malo3", "venta": 1000, "iva": "22"},
        {"_fila": 5, "nombre": f"{P} Servicio", "venta": 50000, "servicio": "si", "stock": 4, "iva": "5%"},
    ], False)
    errores = {f["fila"]: f["errores"] for f in r["filas"]}
    assert errores[2] == ["Stock negativo"] and errores[3] == ["Stock con decimales"] and errores[4][0].startswith("IVA")
    servicio = client.get("/api/productos/buscar", headers=admin, params={"empresa_id": 1, "q": f"{P} Servicio"}).json()["items"][0]
    assert servicio["es_servicio"] is True and servicio["tasa_iva"] == 5 and servicio["stock_total"] == 0


def test_clientes(client, admin):
    hoja = {"CLIENTES": [
        ["N°", "Nombre / Razón social", "RUC", "CI", "Teléfono", "Días crédito", "Límite"],
        [6_100_001, f"{P} Comercial", "80054321", "", "0981 111", 30, "5.000.000"],
        [6_100_002, f"{P} Persona", "", "1.234.567", "", "", ""],
        [6_100_003, f"{P} RUC malo", "80054321-9", "", "", "", ""],
        [6_100_001, f"{P} Repetido", "", "", "", "", ""],
        ["", f"{P} Sin número", "", "", "", "", ""],
    ]}
    lectura = leer(client, admin, "clientes", xlsx(hoja)).json()
    assert lectura["mapeo"]["numero"] == 0 and lectura["mapeo"]["nombre"] == 1 and lectura["mapeo"]["cedula"] == 3
    filas = mapear(lectura)
    sim = importar(client, admin, "clientes", filas, True)
    assert sim["resumen"]["nuevos"] == 3 and sim["resumen"]["errores"] == 2
    por_fila = {f["fila"]: f for f in sim["filas"]}
    assert "dígito verificador" in por_fila[4]["errores"][0] and "Repetido" in por_fila[5]["errores"][0]
    assert client.get("/api/clientes/buscar", headers=admin, params={"empresa_id": 1, "q": "6100001"}).json()["items"] == []

    importar(client, admin, "clientes", filas, False)
    c = client.get("/api/clientes/buscar", headers=admin, params={"empresa_id": 1, "q": "6100001"}).json()["items"][0]
    assert c["ruc"].startswith("80054321-") and c["dias_credito"] == 30 and float(c["limite_credito"]) == 5_000_000
    p = client.get("/api/clientes/buscar", headers=admin, params={"empresa_id": 1, "q": f"{P} Persona"}).json()["items"][0]
    assert p["cedula"] == "1234567" and p["numero"] == 6_100_002
    # el que vino sin número toma el siguiente; los nuevos siguen desde el más alto importado
    s = client.get("/api/clientes/buscar", headers=admin, params={"empresa_id": 1, "q": f"{P} Sin número"}).json()["items"][0]
    assert s["numero"] == 6_100_003
    nuevo = client.post("/api/clientes", headers=admin, json={"empresa_id": 1, "nombre": f"{P} Nuevo"}).json()
    assert nuevo["numero"] == 6_100_004
    # reimportar actualiza por N.º (o RUC) en vez de duplicar
    r = importar(client, admin, "clientes", [{"_fila": 2, "numero": 6_100_001, "nombre": "", "telefono": "0982 222"}], False)
    assert r["resumen"]["actualizados"] == 1


def test_saldos(client, admin):
    hoy = server.today_paraguay()
    filas = [
        {"_fila": 2, "cliente_numero": 6_100_001, "documento": "001-001-0000100", "fecha": (hoy - timedelta(days=40)).isoformat(),
         "vencimiento": "", "monto": "1.500.000"},
        {"_fila": 3, "cliente_ruc": "1.234.567", "documento": "001-001-0000101", "fecha": hoy.strftime("%d/%m/%Y"),
         "vencimiento": 15, "monto": 200000},
        {"_fila": 4, "cliente_numero": 9_999_999, "monto": 1000},
        {"_fila": 5, "cliente_numero": 6_100_001, "documento": "X", "monto": "-"},
    ]
    sim = importar(client, admin, "saldos", filas, True)
    assert sim["resumen"]["nuevos"] == 2 and sim["resumen"]["errores"] == 2 and sim["resumen"]["total"] == 1_700_000
    importar(client, admin, "saldos", filas, False)
    cliente = client.get("/api/clientes/buscar", headers=admin, params={"empresa_id": 1, "q": "6100001"}).json()["items"][0]
    creditos = client.get(f"/api/clientes/{cliente['id']}/creditos", headers=admin).json()
    saldo = next(c for c in creditos if c["descripcion"] == "Saldo inicial · 001-001-0000100")
    # sin vencimiento en la planilla: el plazo del cliente (30 días)
    assert float(saldo["monto_pendiente"]) == 1_500_000 and saldo["fecha_vencimiento"] == str(hoy - timedelta(days=10))
    persona = client.get("/api/clientes/buscar", headers=admin, params={"empresa_id": 1, "q": f"{P} Persona"}).json()["items"][0]
    c2 = client.get(f"/api/clientes/{persona['id']}/creditos", headers=admin).json()[0]
    assert c2["fecha_vencimiento"] == str(hoy + timedelta(days=15))
    # la misma factura no se importa dos veces
    r = importar(client, admin, "saldos", filas[:1], True)
    assert r["resumen"]["errores"] == 1 and "Ya está importado" in r["filas"][0]["errores"][0]


def test_permisos(client, admin):
    existentes = {p["clave"] for p in client.get("/api/permisos", headers=admin).json()}
    if "importar.usar" not in existentes:
        assert client.post("/api/permisos", headers=admin, json={"clave": "importar.usar"}).status_code == 200
    sin = usuario_con(client, admin, "importar-no@test.com", ["productos.crear"])
    assert leer(client, sin, "productos", xlsx(PLANILLA)).status_code == 403
    con = usuario_con(client, admin, "importar-si@test.com", ["importar.usar"])
    assert leer(client, con, "productos", xlsx(PLANILLA)).status_code == 200
