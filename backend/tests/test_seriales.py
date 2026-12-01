"""
Seriales (etapa S6, módulo seriales): un serial por unidad de los productos que lo controlan. Entra con la compra
o la entrada de stock, se elige en la venta, se vende al confirmar, vuelve al anular y se busca con la garantía.

    pytest backend/tests/test_seriales.py
"""
from datetime import date

import pytest

import server
from seriales import sumar_meses
from tests.test_configuracion import cambiar, usuario_con

PREFIJO = "ZZSERIAL"


@pytest.fixture(scope="module")
def base(client, admin):
    server.MODULOS_ACTIVOS.update({"seriales", "compras"})

    def post(ruta, datos):
        r = client.post(ruta, headers=admin, json=datos)
        assert r.status_code == 200, r.text
        return r.json()
    almacen = post("/api/almacenes", {"empresa_id": 1, "nombre": f"{PREFIJO} Depósito"})
    proveedor = post("/api/proveedores", {"empresa_id": 1, "nombre": f"{PREFIJO} Importadora"})
    celular = post("/api/productos", {"empresa_id": 1, "nombre": f"{PREFIJO} Celular", "precio_venta": 2_000_000,
                                      "controla_serial": True})
    funda = post("/api/productos", {"empresa_id": 1, "nombre": f"{PREFIJO} Funda", "precio_venta": 50000})
    cliente = post("/api/clientes", {"empresa_id": 1, "nombre": f"{PREFIJO} Comprador", "ruc": "4555123-5"})
    yo = client.get("/api/auth/me", headers=admin).json()
    yield {"almacen": almacen, "proveedor": proveedor, "celular": celular, "funda": funda, "cliente": cliente, "yo": yo}
    server.MODULOS_ACTIVOS.difference_update({"seriales", "compras"})


def comprar(client, admin, base, factura, seriales, cantidad=None, **extra):
    return client.post("/api/compras", headers=admin, json={
        "empresa_id": 1, "proveedor_id": base["proveedor"]["id"], "almacen_id": base["almacen"]["id"],
        "factura_proveedor": factura, **extra,
        "items": [{"producto_id": base["celular"]["id"], "cantidad": cantidad or len(seriales), "costo_unitario": 1_500_000,
                   "seriales": seriales}]})


def vender(client, admin, base, seriales, cantidad=None, confirmar=True, pendiente=False):
    r = client.post("/api/ventas" + ("?crear_pendiente=true" if pendiente else ""), headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": base["cliente"]["id"],
        "items": [{"producto_id": base["celular"]["id"], "cantidad": cantidad or max(len(seriales), 1),
                   "precio_unitario": 2_000_000, "seriales": seriales}]})
    if r.status_code != 200 or not confirmar or pendiente:
        return r
    c = client.post(f"/api/ventas/{r.json()['id']}/confirmar", headers=admin)
    return c if c.status_code != 200 else r


def estado_de(client, admin, base, serial):
    lista = client.get("/api/seriales", headers=admin, params={"empresa_id": 1, "q": serial, "detalle": True}).json()
    return next(s for s in lista if s["serial"] == serial)


def test_sumar_meses():
    assert sumar_meses(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert sumar_meses(date(2026, 11, 30), 12) == date(2027, 11, 30)
    assert sumar_meses(date(2026, 3, 15), -12) == date(2025, 3, 15)


def test_sin_el_modulo_no_se_exige(client, admin, base):
    server.MODULOS_ACTIVOS.discard("seriales")
    try:
        assert client.get("/api/seriales", headers=admin, params={"empresa_id": 1}).status_code == 404
        r = client.post("/api/stock/entrada", headers=admin, json={"producto_id": base["celular"]["id"],
                                                                     "almacen_id": base["almacen"]["id"], "tipo": "ENTRADA",
                                                                     "cantidad": 2})
        assert r.status_code == 200, r.text
        r = vender(client, admin, base, [], cantidad=1)
        assert r.status_code == 200, r.text
    finally:
        server.MODULOS_ACTIVOS.add("seriales")


def test_compra_con_seriales(client, admin, base):
    r = comprar(client, admin, base, "S-1", ["IMEI-001", "IMEI-002"], cantidad=3)
    assert r.status_code == 400 and "cargá 3 seriales" in r.json()["detail"]
    r = comprar(client, admin, base, "S-1", ["IMEI-001", " IMEI-001 "])
    assert r.status_code == 400 and "repetido" in r.json()["detail"]
    r = client.post("/api/compras", headers=admin, json={
        "empresa_id": 1, "proveedor_id": base["proveedor"]["id"], "factura_proveedor": "S-1",
        "items": [{"producto_id": base["funda"]["id"], "cantidad": 1, "costo_unitario": 1, "seriales": ["X"]}]})
    assert r.status_code == 400 and "no controla" in r.json()["detail"]

    r = comprar(client, admin, base, "S-1", ["IMEI-001", "IMEI-002", "IMEI-003"])
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["seriales"] == ["IMEI-001", "IMEI-002", "IMEI-003"]
    # el mismo serial del mismo producto no entra dos veces
    r = comprar(client, admin, base, "S-2", ["IMEI-003"])
    assert r.status_code == 409 and "IMEI-003" in r.json()["detail"]
    disponibles = client.get("/api/seriales", headers=admin, params={
        "empresa_id": 1, "producto_id": base["celular"]["id"], "estado": "DISPONIBLE"}).json()
    assert {s["serial"] for s in disponibles} >= {"IMEI-001", "IMEI-002", "IMEI-003"}
    s = estado_de(client, admin, base, "IMEI-001")
    assert s["compra"]["proveedor"] == f"{PREFIJO} Importadora" and s["compra"]["factura"] == "S-1" and s["venta"] is None


def test_entrada_de_stock_con_seriales(client, admin, base):
    entrada = {"producto_id": base["celular"]["id"], "almacen_id": base["almacen"]["id"], "tipo": "ENTRADA", "cantidad": 1}
    r = client.post("/api/stock/entrada", headers=admin, json=entrada)
    assert r.status_code == 400 and "cargá 1 serial" in r.json()["detail"]
    r = client.post("/api/stock/entrada", headers=admin, json={**entrada, "seriales": ["IMEI-010"]})
    assert r.status_code == 200, r.text
    assert estado_de(client, admin, base, "IMEI-010")["estado"] == "DISPONIBLE"


def test_venta_elige_y_confirma(client, admin, base):
    # una pendiente puede guardar los seriales que van; para confirmar tienen que estar todos
    r = vender(client, admin, base, ["IMEI-001"], cantidad=2, pendiente=True)
    assert r.status_code == 200, r.text
    v = r.json()
    r = client.post(f"/api/ventas/{v['id']}/confirmar-pendiente", headers=admin)
    assert r.status_code == 400 and "Faltan seriales" in r.json()["detail"]
    r = client.put(f"/api/ventas/{v['id']}", headers=admin, json={"items": [
        {"producto_id": base["celular"]["id"], "cantidad": 2, "precio_unitario": 2_000_000, "seriales": ["IMEI-001", "IMEI-002"]}]})
    assert r.status_code == 200, r.text
    assert client.post(f"/api/ventas/{v['id']}/confirmar-pendiente", headers=admin).status_code == 200

    s = estado_de(client, admin, base, "IMEI-001")
    hoy = server.today_paraguay()
    assert s["estado"] == "VENDIDO" and s["venta"]["cliente"] == f"{PREFIJO} Comprador" and s["venta"]["nota"]
    assert s["garantia_hasta"] == str(sumar_meses(hoy, 12)) and s["en_garantia"] is True
    detalle = client.get(f"/api/ventas/{v['id']}", headers=admin).json()
    assert detalle["items"][0]["seriales"] == ["IMEI-001", "IMEI-002"]
    assert "S/N IMEI-001, IMEI-002" in client.get(f"/api/ventas/{v['id']}/boleta", headers=admin).json()["items"][0]["descripcion"]
    assert "S/N IMEI-001" in client.get(f"/api/ventas/{v['id']}/factura", headers=admin).json()["items"][0]["descripcion"]

    # vendido no se puede elegir otra vez; más seriales que unidades tampoco
    r = vender(client, admin, base, ["IMEI-001"])
    assert r.status_code == 400 and "no está disponible" in r.json()["detail"]
    r = vender(client, admin, base, ["IMEI-003", "IMEI-010"], cantidad=1)
    assert r.status_code == 400 and "elegiste 2" in r.json()["detail"]
    # una venta directa sin seriales no se confirma
    r = vender(client, admin, base, [], cantidad=1)
    assert r.status_code == 400 and "Faltan seriales" in r.json()["detail"]


def test_dos_cajas_el_mismo_serial(client, admin, base):
    a = vender(client, admin, base, ["IMEI-003"], confirmar=False).json()
    b = vender(client, admin, base, ["IMEI-003"], confirmar=False).json()
    stock = lambda: client.get(f"/api/productos/codigo/{'IMEI-010'}", headers=admin).json()["stock_total"]  # noqa: E731
    antes = stock()
    assert client.post(f"/api/ventas/{a['id']}/confirmar", headers=admin).status_code == 200
    r = client.post(f"/api/ventas/{b['id']}/confirmar", headers=admin)
    assert r.status_code == 409 and "ya no está disponible" in r.json()["detail"]
    assert stock() == antes - 1  # la segunda no descontó nada
    assert estado_de(client, admin, base, "IMEI-003")["venta"]["id"] == a["id"]


def test_anular_devuelve_los_seriales(client, admin, base):
    v = vender(client, admin, base, ["IMEI-010"]).json()
    assert estado_de(client, admin, base, "IMEI-010")["estado"] == "VENDIDO"
    r = client.post(f"/api/ventas/{v['id']}/anular", headers=admin, json={"motivo": "Prueba"})
    assert r.status_code == 200, r.text
    s = estado_de(client, admin, base, "IMEI-010")
    assert s["estado"] == "DISPONIBLE" and s["venta"] is None and s["garantia_hasta"] is None


def test_escaner_lee_el_serial(client, admin, base):
    r = client.get("/api/productos/codigo/IMEI-010", headers=admin)
    assert r.status_code == 200 and r.json()["id"] == base["celular"]["id"] and r.json()["serial_escaneado"] == "IMEI-010"
    assert client.get("/api/productos/codigo/IMEI-001", headers=admin).status_code == 404  # vendido
    server.MODULOS_ACTIVOS.discard("seriales")
    try:
        assert client.get("/api/productos/codigo/IMEI-010", headers=admin).status_code == 404
    finally:
        server.MODULOS_ACTIVOS.add("seriales")


def test_busqueda_resumen_y_garantia(client, admin, base):
    por_cliente = client.get("/api/seriales", headers=admin, params={"empresa_id": 1, "q": f"{PREFIJO} compr",
                                                                     "detalle": True}).json()
    assert {"IMEI-001", "IMEI-002", "IMEI-003"} <= {s["serial"] for s in por_cliente}
    resumen = client.get("/api/seriales/resumen", headers=admin, params={"empresa_id": 1}).json()
    assert resumen["vendidos"] >= 3 and resumen["en_garantia"] >= 3 and resumen["productos"] >= 1
    assert resumen["garantia_meses"] == 12
    # stock que entró sin el módulo (test_sin_el_modulo...): 2 entraron, 1 se vendió → quedan unidades sin serial
    assert resumen["unidades_sin_serial"] >= 1

    assert cambiar(client, admin, "seriales", {"seriales.garantia_meses": 0}).status_code == 200
    try:
        s = estado_de(client, admin, base, "IMEI-001")
        assert s["garantia_hasta"] is None and s["en_garantia"] is False
    finally:
        cambiar(client, admin, "seriales", {"seriales.garantia_meses": 12})


def test_cargar_seriales_del_stock_que_ya_estaba(client, admin, base):
    libres = client.get("/api/seriales/resumen", headers=admin, params={"empresa_id": 1}).json()["unidades_sin_serial"]
    datos = {"empresa_id": 1, "producto_id": base["celular"]["id"]}
    r = client.post("/api/seriales", headers=admin, json={**datos, "seriales": [f"VIEJO-{i}" for i in range(libres + 1)]})
    assert r.status_code == 400 and "sin serial" in r.json()["detail"]
    r = client.post("/api/seriales", headers=admin, json={**datos, "seriales": ["VIEJO-1"]})
    assert r.status_code == 200 and r.json() == {"cargados": 1, "sin_serial": libres - 1}
    assert client.post("/api/seriales", headers=admin, json={**datos, "seriales": ["VIEJO-1"]}).status_code in (400, 409)
    s = estado_de(client, admin, base, "VIEJO-1")
    assert s["estado"] == "DISPONIBLE" and s["compra"] is None
    r = client.post("/api/seriales", headers=admin, json={"empresa_id": 1, "producto_id": base["funda"]["id"], "seriales": ["F"]})
    assert r.status_code == 400


def test_permisos(client, admin, base):
    existentes = {p["clave"] for p in client.get("/api/permisos", headers=admin).json()}
    if "seriales.ver" not in existentes:
        assert client.post("/api/permisos", headers=admin, json={"clave": "seriales.ver"}).status_code == 200
    cajero = usuario_con(client, admin, "seriales-cajero@test.com", ["ventas.crear"])
    assert client.get("/api/seriales", headers=cajero, params={"empresa_id": 1, "producto_id": base["celular"]["id"],
                                                               "estado": "DISPONIBLE"}).status_code == 200
    assert client.get("/api/seriales/resumen", headers=cajero, params={"empresa_id": 1}).status_code == 403
    assert client.post("/api/seriales", headers=cajero, json={"empresa_id": 1, "producto_id": base["celular"]["id"],
                                                              "seriales": ["Z"]}).status_code == 403
    consulta = usuario_con(client, admin, "seriales-ver@test.com", ["seriales.ver"])
    assert client.get("/api/seriales/resumen", headers=consulta, params={"empresa_id": 1}).status_code == 200
