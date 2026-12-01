"""
Nota de pedido (etapa S4): N.º de cliente, vendedor, crédito con vencimiento, cajas y régimen turismo
(venta exenta a un turista extranjero, identificado con el pasaporte en la boleta y la factura).

    pytest backend/tests/test_nota_pedido.py
"""
from datetime import timedelta

import pytest

import server
from tests.test_configuracion import usuario_con

PREFIJO = "ZZNOTA"


@pytest.fixture(scope="module")
def base(client, admin):
    def post(ruta, datos):
        r = client.post(ruta, headers=admin, json=datos)
        assert r.status_code == 200, r.text
        return r.json()
    servicio = post("/api/productos", {"empresa_id": 1, "nombre": f"{PREFIJO} Instalación", "precio_venta": 110000,
                                       "es_servicio": True})
    servicio5 = post("/api/productos", {"empresa_id": 1, "nombre": f"{PREFIJO} Libro", "precio_venta": 105000,
                                        "es_servicio": True, "tasa_iva": 5})
    cliente = post("/api/clientes", {"empresa_id": 1, "nombre": f"{PREFIJO} Comercial", "ruc": "80099887-1",
                                     "limite_credito": 10_000_000, "dias_credito": 45})
    turista = post("/api/clientes", {"empresa_id": 1, "nombre": f"{PREFIJO} Turista", "es_turista": True,
                                     "pais": "Brasil", "pasaporte": "FX123456"})
    yo = client.get("/api/auth/me", headers=admin).json()
    yield {"servicio": servicio, "servicio5": servicio5, "cliente": cliente, "turista": turista, "yo": yo}
    server.MODULOS_ACTIVOS.discard("turismo")


def venta(client, admin, base, cliente, confirmar=True, pendiente=False, **extra):
    datos = {"empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": cliente["id"], "tipo_pago": "EFECTIVO",
             "items": [{"producto_id": base["servicio"]["id"], "cantidad": 2, "precio_unitario": 110000},
                       {"producto_id": base["servicio5"]["id"], "cantidad": 1, "precio_unitario": 105000}], **extra}
    r = client.post("/api/ventas" + ("?crear_pendiente=true" if pendiente else ""), headers=admin, json=datos)
    assert r.status_code == 200, r.text
    v = r.json()
    if confirmar and not pendiente:
        assert client.post(f"/api/ventas/{v['id']}/confirmar", headers=admin).status_code == 200
    return v


def test_numero_de_cliente(client, admin, base):
    a, b = base["cliente"], base["turista"]
    assert a["numero"] and b["numero"] == a["numero"] + 1
    # con el número del sistema anterior; el siguiente automático no lo repite
    r = client.post("/api/clientes", headers=admin, json={"empresa_id": 1, "nombre": f"{PREFIJO} Viejo", "numero": 7_000_001})
    assert r.status_code == 200 and r.json()["numero"] == 7_000_001
    r = client.post("/api/clientes", headers=admin, json={"empresa_id": 1, "nombre": f"{PREFIJO} Otro", "numero": 7_000_001})
    assert r.status_code == 409
    nuevo = client.post("/api/clientes", headers=admin, json={"empresa_id": 1, "nombre": f"{PREFIJO} Nuevo"}).json()
    assert nuevo["numero"] == 7_000_002
    # se busca por número
    r = client.get("/api/clientes/buscar", headers=admin, params={"empresa_id": 1, "q": "7000002"}).json()
    assert r["items"][0]["id"] == nuevo["id"]
    # se cambia (sin repetir) y no se puede dejar inválido
    assert client.put(f"/api/clientes/{nuevo['id']}", headers=admin, json={"numero": 7_000_001}).status_code == 409
    assert client.put(f"/api/clientes/{nuevo['id']}", headers=admin, json={"numero": "abc"}).status_code == 422
    assert client.put(f"/api/clientes/{nuevo['id']}", headers=admin, json={"numero": 7_000_010, "dias_credito": 30}).json()["numero"] == 7_000_010
    assert client.put(f"/api/clientes/{nuevo['id']}", headers=admin, json={"dias_credito": 400}).status_code == 422
    estado = client.get("/api/numeracion", headers=admin, params={"empresa_id": 1}).json()
    assert next(t for t in estado["tipos"] if t["clave"] == "cliente")["proximo"] == "7000011"


def test_credito_con_vencimiento(client, admin, base):
    hoy = server.today_paraguay()
    # sin indicar días: los del cliente (45)
    v = venta(client, admin, base, base["cliente"], tipo_pago="CREDITO")
    assert v["dias_credito"] == 45
    creditos = client.get(f"/api/clientes/{base['cliente']['id']}/creditos", headers=admin).json()
    credito = next(c for c in creditos if c["venta_id"] == v["id"])
    assert credito["fecha_vencimiento"] == str(hoy + timedelta(days=45))
    boleta = client.get(f"/api/ventas/{v['id']}/boleta", headers=admin).json()
    assert boleta["dias_credito"] == 45 and boleta["vencimiento"] == (hoy + timedelta(days=45)).strftime("%d/%m/%Y")
    # con días propios
    v = venta(client, admin, base, base["cliente"], tipo_pago="CREDITO", dias_credito=15)
    creditos = client.get(f"/api/clientes/{base['cliente']['id']}/creditos", headers=admin).json()
    assert next(c for c in creditos if c["venta_id"] == v["id"])["fecha_vencimiento"] == str(hoy + timedelta(days=15))
    # al contado no hay plazo
    v = venta(client, admin, base, base["cliente"], dias_credito=15)
    assert v["dias_credito"] is None
    assert client.get(f"/api/ventas/{v['id']}/boleta", headers=admin).json()["vencimiento"] is None


def test_vendedor(client, admin, base):
    vendedora = usuario_con(client, admin, "nota-vendedora@test.com", ["ventas.crear"])
    yo_vendedora = client.get("/api/auth/me", headers=vendedora).json()
    v = venta(client, admin, base, base["cliente"], vendedor_id=yo_vendedora["id"])
    assert v["vendedor_id"] == yo_vendedora["id"]
    detalle = client.get(f"/api/ventas/{v['id']}", headers=admin).json()
    assert detalle["vendedor_nombre"].startswith(yo_vendedora["nombre"])
    assert client.get(f"/api/ventas/{v['id']}/boleta", headers=admin).json()["vendedor"].startswith(yo_vendedora["nombre"])
    lista = client.get("/api/ventas", headers=admin, params={"empresa_id": 1, "vendedor_id": yo_vendedora["id"]}).json()
    assert [x["id"] for x in lista] == [v["id"]]
    # sin indicarlo, quien carga la venta
    otra = venta(client, admin, base, base["cliente"])
    assert otra["vendedor_id"] == base["yo"]["id"]
    r = client.post("/api/ventas", headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": base["cliente"]["id"], "vendedor_id": 999_999,
        "items": [{"producto_id": base["servicio"]["id"], "cantidad": 1, "precio_unitario": 110000}]})
    assert r.status_code == 400


def test_cajas_y_referencia(client, admin, base):
    r = client.post("/api/ventas", headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": base["cliente"]["id"],
        "items": [{"producto_id": base["servicio"]["id"], "cantidad": 24, "cajas": 2, "precio_unitario": 110000,
                   "observaciones": "ref. 55"}]})
    assert r.status_code == 200, r.text
    detalle = client.get(f"/api/ventas/{r.json()['id']}", headers=admin).json()
    assert detalle["items"][0]["cajas"] == 2
    boleta = client.get(f"/api/ventas/{r.json()['id']}/boleta", headers=admin).json()
    assert boleta["items"][0]["cajas"] == 2 and "ref. 55" in boleta["items"][0]["descripcion"]


def test_regimen_turismo(client, admin, base):
    server.MODULOS_ACTIVOS.discard("turismo")
    r = client.post("/api/ventas", headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": base["turista"]["id"], "regimen_turismo": True,
        "items": [{"producto_id": base["servicio"]["id"], "cantidad": 1, "precio_unitario": 110000}]})
    assert r.status_code == 400 and "no está habilitado" in r.json()["detail"]

    server.MODULOS_ACTIVOS.add("turismo")
    normal = venta(client, admin, base, base["cliente"])
    assert float(normal["iva"]) == pytest.approx(20000 + 5000)  # 220.000 al 10 % y 105.000 al 5 %
    v = venta(client, admin, base, base["turista"], regimen_turismo=True)
    assert float(v["iva"]) == 0 and v["pasaporte"] == "FX123456" and v["pais"] == "Brasil"
    detalle = client.get(f"/api/ventas/{v['id']}", headers=admin).json()
    assert {i["tasa_iva"] for i in detalle["items"]} == {0}
    # la factura sale a nombre del pasaporte (el turista no tiene RUC), todo en exentas
    factura = client.get(f"/api/ventas/{v['id']}/factura", headers=admin).json()
    assert factura["cliente"]["ruc"] == "Pasaporte FX123456 (Brasil)" and factura["regimen_turismo"] is True
    assert factura["subtotal_exenta"] == 325000 and factura["liquidacion_iva"]["total_iva"] == 0
    boleta = client.get(f"/api/ventas/{v['id']}/boleta", headers=admin).json()
    assert boleta["cliente"]["ruc"] == "Pasaporte FX123456 (Brasil)"

    # sin pasaporte no se puede
    sin_pasaporte = client.post("/api/clientes", headers=admin, json={"empresa_id": 1, "nombre": f"{PREFIJO} Sin pasaporte"}).json()
    r = client.post("/api/ventas", headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": sin_pasaporte["id"], "regimen_turismo": True,
        "items": [{"producto_id": base["servicio"]["id"], "cantidad": 1, "precio_unitario": 110000}]})
    assert r.status_code == 400 and "pasaporte" in r.json()["detail"]
    # el pasaporte se puede cargar en la venta
    r = client.post("/api/ventas", headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": sin_pasaporte["id"], "regimen_turismo": True,
        "pasaporte": " AR998877 ", "pais": "Argentina",
        "items": [{"producto_id": base["servicio"]["id"], "cantidad": 1, "precio_unitario": 110000}]})
    assert r.status_code == 200 and r.json()["pasaporte"] == "AR998877"


def test_editar_pendiente_cambia_el_regimen(client, admin, base):
    server.MODULOS_ACTIVOS.add("turismo")
    v = venta(client, admin, base, base["turista"], pendiente=True)
    assert float(v["iva"]) > 0
    r = client.put(f"/api/ventas/{v['id']}", headers=admin, json={"regimen_turismo": True})
    assert r.status_code == 200, r.text
    assert float(r.json()["iva"]) == 0 and r.json()["pasaporte"] == "FX123456"
    r = client.put(f"/api/ventas/{v['id']}", headers=admin, json={"regimen_turismo": False})
    assert float(r.json()["iva"]) == pytest.approx(25000) and r.json()["pasaporte"] is None
    # con renglones nuevos también respeta el régimen
    r = client.put(f"/api/ventas/{v['id']}", headers=admin, json={
        "regimen_turismo": True, "items": [{"producto_id": base["servicio"]["id"], "cantidad": 3, "cajas": 1, "precio_unitario": 110000}]})
    assert float(r.json()["iva"]) == 0
    detalle = client.get(f"/api/ventas/{v['id']}", headers=admin).json()
    assert detalle["items"][0]["tasa_iva"] == 0 and detalle["items"][0]["cajas"] == 1
