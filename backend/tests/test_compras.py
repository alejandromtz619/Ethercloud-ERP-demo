"""
Compras (etapa S5, módulo compras): la factura del proveedor suma stock con costo ponderado, reparte los gastos
en el costo y, a crédito, deja una sola deuda por factura.

    pytest backend/tests/test_compras.py
"""
from datetime import timedelta

import pytest

import server
from tests.test_configuracion import usuario_con

PREFIJO = "ZZCOMPRA"


@pytest.fixture(scope="module")
def base(client, admin):
    server.MODULOS_ACTIVOS.add("compras")

    def post(ruta, datos):
        r = client.post(ruta, headers=admin, json=datos)
        assert r.status_code == 200, r.text
        return r.json()
    almacen = post("/api/almacenes", {"empresa_id": 1, "nombre": f"{PREFIJO} Depósito"})
    proveedor = post("/api/proveedores", {"empresa_id": 1, "nombre": f"{PREFIJO} Importadora"})
    otro = post("/api/proveedores", {"empresa_id": 1, "nombre": f"{PREFIJO} Mayorista"})
    cubierta = post("/api/productos", {"empresa_id": 1, "nombre": f"{PREFIJO} Cubierta", "precio_venta": 150000,
                                       "precio_costo": 100000, "codigo_barra": "7790000000011"})
    post("/api/stock/entrada", {"producto_id": cubierta["id"], "almacen_id": almacen["id"], "tipo": "ENTRADA",
                                "cantidad": 10, "costo_unitario": 100000})
    camara = post("/api/productos", {"empresa_id": 1, "nombre": f"{PREFIJO} Cámara", "precio_venta": 200000})
    servicio = post("/api/productos", {"empresa_id": 1, "nombre": f"{PREFIJO} Instalación", "precio_venta": 50000,
                                       "es_servicio": True})
    yield {"almacen": almacen, "proveedor": proveedor, "otro": otro, "cubierta": cubierta, "camara": camara,
           "servicio": servicio}
    server.MODULOS_ACTIVOS.discard("compras")


def compra(base, factura, **extra):
    datos = {"empresa_id": 1, "proveedor_id": base["proveedor"]["id"], "almacen_id": base["almacen"]["id"],
             "factura_proveedor": factura, "items": [{"producto_id": base["camara"]["id"], "cantidad": 1,
                                                      "costo_unitario": 100000}]}
    datos.update(extra)
    return datos


def deudas(client, admin, proveedor_id):
    return client.get(f"/api/proveedores/{proveedor_id}/deudas", headers=admin).json()


def test_sin_el_modulo_no_existe(client, admin, base):
    server.MODULOS_ACTIVOS.discard("compras")
    try:
        assert client.get("/api/compras", headers=admin, params={"empresa_id": 1}).status_code == 404
        assert client.post("/api/compras", headers=admin, json=compra(base, "X-1")).status_code == 404
        tipos = client.get("/api/numeracion", headers=admin, params={"empresa_id": 1}).json()["tipos"]
        assert "compra" not in {t["clave"] for t in tipos}
    finally:
        server.MODULOS_ACTIVOS.add("compras")
    tipos = client.get("/api/numeracion", headers=admin, params={"empresa_id": 1}).json()["tipos"]
    assert "compra" in {t["clave"] for t in tipos}


def test_compra_a_credito(client, admin, base):
    hoy = server.today_paraguay()
    antes = len(deudas(client, admin, base["proveedor"]["id"]))
    r = client.post("/api/compras", headers=admin, json=compra(
        base, "001-001-0000123", timbrado="12345678", condicion="CREDITO", dias_credito=45,
        gastos=[{"concepto": "Flete", "monto": 100000}],
        items=[{"producto_id": base["cubierta"]["id"], "cantidad": 10, "cajas": 2, "costo_unitario": 120000,
                "codigo_proveedor": "PRV-CUB"},
               {"producto_id": base["camara"]["id"], "cantidad": 5, "costo_unitario": 160000, "precio_venta": 250000}]))
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["numero"] >= 1 and c["condicion"] == "CREDITO" and c["vencimiento"] == str(hoy + timedelta(days=45))
    assert c["total"] == 2_000_000 and c["total_gastos"] == 100_000 and c["gastos"] == [{"concepto": "Flete", "monto": 100000}]
    # los gastos se reparten por valor: 60 % a las cubiertas (+6.000 c/u), 40 % a las cámaras (+8.000 c/u)
    cub, cam = c["items"]
    assert (cub["costo_factura"], cub["costo_unitario"], cub["subtotal"], cub["cajas"]) == (120000, 126000, 1_200_000, 2)
    assert (cam["costo_factura"], cam["costo_unitario"]) == (160000, 168000)

    # stock y costo ponderado: 10 a 100.000 + 10 a 126.000 → 20 a 113.000; las cámaras no tenían stock
    cubierta = client.get(f"/api/productos/{base['cubierta']['id']}", headers=admin).json()
    camara = client.get(f"/api/productos/{base['camara']['id']}", headers=admin).json()
    assert float(cubierta["precio_costo"]) == 113000 and float(camara["precio_costo"]) == 168000
    assert float(camara["precio_venta"]) == 250000 and float(cubierta["precio_venta"]) == 150000
    assert camara["proveedor_id"] == base["proveedor"]["id"]
    stock = client.get("/api/stock", headers=admin, params={"empresa_id": 1, "almacen_id": base["almacen"]["id"]}).json()
    por_producto = {s["producto_id"]: s["cantidad"] for s in (stock["items"] if isinstance(stock, dict) else stock)}
    assert por_producto[base["cubierta"]["id"]] == 20 and por_producto[base["camara"]["id"]] == 5

    # una sola deuda, por la factura (sin los gastos), con el vencimiento
    lista = deudas(client, admin, base["proveedor"]["id"])
    assert len(lista) == antes + 1
    d = next(x for x in lista if x["id"] == c["deuda"]["id"])
    assert float(d["monto"]) == 2_000_000 and d["fecha_limite"] == c["vencimiento"] and "001-001-0000123" in d["descripcion"]
    assert c["deuda"]["pagado"] is False
    assert client.put(f"/api/deudas/{d['id']}/pagar", headers=admin).status_code == 200
    assert client.get(f"/api/compras/{c['id']}", headers=admin).json()["deuda"]["pagado"] is True

    # el código del proveedor queda vinculado y sirve para escanear
    r = client.get("/api/compras/producto", headers=admin,
                   params={"empresa_id": 1, "codigo": "PRV-CUB", "proveedor_id": base["proveedor"]["id"]})
    assert r.status_code == 200 and r.json()["id"] == base["cubierta"]["id"] and r.json()["codigo_proveedor"] == "PRV-CUB"
    assert r.json()["stock_total"] == 20
    assert client.get("/api/compras/producto", headers=admin,
                      params={"empresa_id": 1, "codigo": "7790000000011"}).json()["id"] == base["cubierta"]["id"]
    assert client.get("/api/compras/producto", headers=admin, params={"empresa_id": 1, "codigo": "NO-EXISTE"}).status_code == 404


def test_contado_sin_deuda_y_numeros_correlativos(client, admin, base):
    antes = len(deudas(client, admin, base["proveedor"]["id"]))
    a = client.post("/api/compras", headers=admin, json=compra(base, "C-1")).json()
    b = client.post("/api/compras", headers=admin, json=compra(base, "C-2")).json()
    assert a["deuda"] is None and a["vencimiento"] is None and a["condicion"] == "CONTADO"
    assert b["numero"] == a["numero"] + 1
    assert len(deudas(client, admin, base["proveedor"]["id"])) == antes
    # crédito sin días: 30
    c = client.post("/api/compras", headers=admin, json=compra(base, "C-3", condicion="CREDITO")).json()
    assert c["dias_credito"] == 30


def test_factura_repetida(client, admin, base):
    assert client.post("/api/compras", headers=admin, json=compra(base, "R-77")).status_code == 200
    r = client.post("/api/compras", headers=admin, json=compra(base, " R-77 "))
    assert r.status_code == 409 and "ya está cargada" in r.json()["detail"]
    # la misma numeración en otro proveedor sí
    assert client.post("/api/compras", headers=admin, json=compra(base, "R-77", proveedor_id=base["otro"]["id"])).status_code == 200


def test_validaciones_no_tocan_nada(client, admin, base):
    estado = client.get("/api/numeracion", headers=admin, params={"empresa_id": 1}).json()
    proximo = next(t for t in estado["tipos"] if t["clave"] == "compra")["proximo"]
    costo = client.get(f"/api/productos/{base['cubierta']['id']}", headers=admin).json()["precio_costo"]
    malos = [
        (400, compra(base, "V-1", items=[{"producto_id": base["cubierta"]["id"], "cantidad": 1, "costo_unitario": 1},
                                         {"producto_id": base["servicio"]["id"], "cantidad": 1, "costo_unitario": 1}])),
        (400, compra(base, "V-2", items=[{"producto_id": 999_999, "cantidad": 1, "costo_unitario": 1}])),
        (400, compra(base, "V-3", fecha=str(server.today_paraguay() + timedelta(days=1)))),
        (400, compra(base, "V-4", proveedor_id=999_999)),
        (400, compra(base, "V-5", almacen_id=999_999)),
        (422, compra(base, "V-6", items=[])),
        (422, compra(base, "   ")),
        (422, compra(base, "V-7", items=[{"producto_id": base["cubierta"]["id"], "cantidad": 0, "costo_unitario": 1}])),
        (422, compra(base, "V-8", condicion="FIADO")),
    ]
    for codigo, datos in malos:
        r = client.post("/api/compras", headers=admin, json=datos)
        assert r.status_code == codigo, (datos["factura_proveedor"], r.text)
    estado = client.get("/api/numeracion", headers=admin, params={"empresa_id": 1}).json()
    assert next(t for t in estado["tipos"] if t["clave"] == "compra")["proximo"] == proximo
    assert client.get(f"/api/productos/{base['cubierta']['id']}", headers=admin).json()["precio_costo"] == costo


def test_listados(client, admin, base):
    client.post("/api/compras", headers=admin, json=compra(base, "L-500", proveedor_id=base["otro"]["id"]))
    todas = client.get("/api/compras", headers=admin, params={"empresa_id": 1}).json()
    assert len(todas) >= 5 and todas[0]["fecha"] >= todas[-1]["fecha"]
    por_factura = client.get("/api/compras", headers=admin, params={"empresa_id": 1, "q": "0000123"}).json()
    assert [c["factura_proveedor"] for c in por_factura] == ["001-001-0000123"]
    assert por_factura[0]["proveedor_nombre"] == f"{PREFIJO} Importadora" and por_factura[0]["usuario_nombre"]
    por_producto = client.get("/api/compras", headers=admin, params={"empresa_id": 1, "q": f"{PREFIJO} cubierta"}).json()
    assert {c["factura_proveedor"] for c in por_producto} == {"001-001-0000123"}
    del_otro = client.get("/api/compras", headers=admin, params={"empresa_id": 1, "proveedor_id": base["otro"]["id"]}).json()
    assert {c["factura_proveedor"] for c in del_otro} == {"R-77", "L-500"}
    manana = server.today_paraguay() + timedelta(days=1)
    assert client.get("/api/compras", headers=admin, params={"empresa_id": 1, "desde": str(manana)}).json() == []

    renglones = client.get("/api/compras/renglones", headers=admin, params={"empresa_id": 1, "q": "0000123"}).json()
    assert [r["descripcion"] for r in renglones] == [f"{PREFIJO} Cubierta", f"{PREFIJO} Cámara"]
    assert renglones[0]["codigo_proveedor"] == "PRV-CUB" and renglones[0]["codigo_barra"] == "7790000000011"
    assert renglones[0]["cantidad"] == 10 and renglones[0]["costo_unitario"] == 126000
    assert client.get("/api/compras/999999", headers=admin).status_code == 404


def test_permisos(client, admin, base):
    existentes = {p["clave"] for p in client.get("/api/permisos", headers=admin).json()}
    for clave in ("compras.ver", "compras.crear"):
        if clave not in existentes:
            assert client.post("/api/permisos", headers=admin, json={"clave": clave}).status_code == 200
    solo_ver = usuario_con(client, admin, "compras-ver@test.com", ["compras.ver"])
    assert client.get("/api/compras", headers=solo_ver, params={"empresa_id": 1}).status_code == 200
    assert client.get("/api/proveedores", headers=solo_ver, params={"empresa_id": 1}).status_code == 200
    assert client.post("/api/compras", headers=solo_ver, json=compra(base, "P-1")).status_code == 403
    carga = usuario_con(client, admin, "compras-crear@test.com", ["compras.crear"])
    assert client.post("/api/compras", headers=carga, json=compra(base, "P-1")).status_code == 200
    assert client.get("/api/compras", headers=carga, params={"empresa_id": 1}).status_code == 403
    cajero = usuario_con(client, admin, "compras-cajero@test.com", ["ventas.crear"])
    assert client.get("/api/compras", headers=cajero, params={"empresa_id": 1}).status_code == 403


def test_almacen_por_defecto(client, admin, base):
    datos = compra(base, "D-1")
    del datos["almacen_id"]
    r = client.post("/api/compras", headers=admin, json=datos)
    assert r.status_code == 200 and r.json()["almacen_id"]
