"""
Notas de crédito (etapa S8, con el módulo recibos): sobre los renglones de una venta confirmada; reingreso al
stock, seriales, descuento de la deuda o reintegro, y topes por lo ya acreditado.

    pytest backend/tests/test_notas_credito.py
"""
import pytest

import server
from tests.test_configuracion import usuario_con

P = "ZZNC"


@pytest.fixture(scope="module")
def base(client, admin):
    server.MODULOS_ACTIVOS.update({"recibos", "seriales"})

    def post(ruta, datos):
        r = client.post(ruta, headers=admin, json=datos)
        assert r.status_code == 200, r.text
        return r.json()
    almacen = post("/api/almacenes", {"empresa_id": 1, "nombre": f"{P} Depósito"})
    casco = post("/api/productos", {"empresa_id": 1, "nombre": f"{P} Casco", "precio_venta": 150_000, "precio_costo": 100_000})
    post("/api/stock/entrada", {"producto_id": casco["id"], "almacen_id": almacen["id"], "tipo": "ENTRADA", "cantidad": 10,
                                "costo_unitario": 100_000})
    moto = post("/api/productos", {"empresa_id": 1, "nombre": f"{P} Moto", "precio_venta": 1_000_000, "controla_serial": True})
    post("/api/stock/entrada", {"producto_id": moto["id"], "almacen_id": almacen["id"], "tipo": "ENTRADA", "cantidad": 3,
                                "costo_unitario": 700_000, "seriales": [f"{P}-M1", f"{P}-M2", f"{P}-M3"]})
    cliente = post("/api/clientes", {"empresa_id": 1, "nombre": f"{P} Cliente", "limite_credito": 90_000_000, "dias_credito": 30})
    yo = client.get("/api/auth/me", headers=admin).json()

    def vender(tipo_pago="CREDITO", items=None):
        v = post("/api/ventas", {"empresa_id": 1, "usuario_id": yo["id"], "cliente_id": cliente["id"], "tipo_pago": tipo_pago,
                                 "items": items or [
                                     {"producto_id": casco["id"], "cantidad": 3, "precio_unitario": 150_000},
                                     {"producto_id": moto["id"], "cantidad": 2, "precio_unitario": 1_000_000,
                                      "seriales": [f"{P}-M1", f"{P}-M2"]}]})
        assert client.post(f"/api/ventas/{v['id']}/confirmar", headers=admin).status_code == 200
        return v
    venta = vender()
    yield {"almacen": almacen, "casco": casco, "moto": moto, "cliente": cliente, "venta": venta, "vender": vender, "yo": yo}
    server.MODULOS_ACTIVOS.difference_update({"recibos", "seriales"})


def devolvible(client, admin, venta_id):
    return client.get(f"/api/ventas/{venta_id}/devolvible", headers=admin).json()


def nc(client, admin, venta_id, items, motivo="Devolución de mercadería"):
    return client.post("/api/notas-credito", headers=admin, json={"empresa_id": 1, "venta_id": venta_id, "motivo": motivo,
                                                                   "items": items})


def stock_de(client, admin, producto):
    items = client.get("/api/productos/buscar", headers=admin, params={"empresa_id": 1, "q": producto["nombre"]}).json()["items"]
    return next(p for p in items if p["id"] == producto["id"])["stock_total"]


def pendiente(client, admin, venta_id, cliente_id):
    creditos = client.get(f"/api/clientes/{cliente_id}/creditos", headers=admin).json()
    return float(next(c for c in creditos if c["venta_id"] == venta_id)["monto_pendiente"])


def test_sin_el_modulo_no_existe(client, admin, base):
    server.MODULOS_ACTIVOS.discard("recibos")
    try:
        assert client.get("/api/notas-credito", headers=admin, params={"empresa_id": 1}).status_code == 404
        assert client.get(f"/api/ventas/{base['venta']['id']}/devolvible", headers=admin).status_code == 404
    finally:
        server.MODULOS_ACTIVOS.add("recibos")


def test_devolvible(client, admin, base):
    d = devolvible(client, admin, base["venta"]["id"])
    assert d["pendiente"] == 2_450_000 and d["tipo_pago"] == "CREDITO"
    casco, moto = d["items"]
    assert (casco["cantidad"], casco["devolvible"], casco["importe_disponible"]) == (3, 3, 450_000)
    assert moto["controla_serial"] and sorted(moto["seriales_devolvibles"]) == [f"{P}-M1", f"{P}-M2"]


def test_nc_parcial_baja_la_deuda_y_devuelve_el_stock(client, admin, base):
    v = base["venta"]
    d = devolvible(client, admin, v["id"])
    casco, moto = d["items"]
    stock_casco = stock_de(client, admin, base["casco"])
    r = nc(client, admin, v["id"], [{"venta_item_id": casco["venta_item_id"], "cantidad": 1},
                                    {"venta_item_id": moto["venta_item_id"], "cantidad": 1, "seriales": [f"{P}-M1"]}])
    assert r.status_code == 200, r.text
    n = r.json()
    assert n["total"] == 1_150_000 and n["descontado_credito"] == 1_150_000 and n["reintegro"] == 0
    assert n["numero"] and n["iva_10"] == round(1_150_000 / 11)
    assert pendiente(client, admin, v["id"], base["cliente"]["id"]) == 1_300_000
    assert stock_de(client, admin, base["casco"]) == stock_casco + 1
    serial = next(s for s in client.get("/api/seriales", headers=admin, params={"empresa_id": 1, "q": f"{P}-M1"}).json())
    assert serial["estado"] == "DISPONIBLE" and serial["venta_id"] is None
    d = devolvible(client, admin, v["id"])
    assert d["items"][0]["devolvible"] == 2 and d["items"][0]["ya_devuelto"] == 1
    assert d["items"][1]["seriales_devolvibles"] == [f"{P}-M2"]
    doc = client.get(f"/api/notas-credito/{n['id']}", headers=admin).json()
    assert doc["cliente"]["nombre"] == f"{P} Cliente" and "Descontado de la cuenta" in doc["aplicacion"]
    assert doc["total_letras"].startswith("un millón ciento cincuenta mil") and doc["nota"] == v["numero_nota"]


def test_diferencia_de_precio_y_topes(client, admin, base):
    v = base["venta"]
    casco, moto = devolvible(client, admin, v["id"])["items"]
    stock_casco = stock_de(client, admin, base["casco"])
    # diferencia de precio: no vuelve mercadería
    r = nc(client, admin, v["id"], [{"venta_item_id": casco["venta_item_id"], "cantidad": 1, "precio_unitario": 50_000,
                                     "reingresa": False}], motivo="Diferencia de precio")
    assert r.status_code == 200, r.text
    assert stock_de(client, admin, base["casco"]) == stock_casco
    assert pendiente(client, admin, v["id"], base["cliente"]["id"]) == 1_250_000
    casos = [
        # quedan 2 por volver, pero el renglón sólo tiene 250.000 por acreditar
        ([{"venta_item_id": casco["venta_item_id"], "cantidad": 2}], "ya se acreditó"),
        ([{"venta_item_id": casco["venta_item_id"], "cantidad": 1, "precio_unitario": 999_999}], "mayor al de la venta"),
        ([{"venta_item_id": moto["venta_item_id"], "cantidad": 1}], "seriales que vuelven"),
        ([{"venta_item_id": moto["venta_item_id"], "cantidad": 1, "seriales": [f"{P}-M3"]}], "no es de esta venta"),
        ([{"venta_item_id": moto["venta_item_id"], "cantidad": 1, "seriales": [f"{P}-M1"]}], "no es de esta venta"),
        ([{"venta_item_id": 999_999, "cantidad": 1}], "no es de esta venta"),
    ]
    for items, texto in casos:
        r = nc(client, admin, v["id"], items)
        assert r.status_code == 400 and texto in r.json()["detail"], (items, r.text)
    # moto con falla: no reingresa, el serial queda DEVUELTO
    r = nc(client, admin, v["id"], [{"venta_item_id": moto["venta_item_id"], "cantidad": 1, "reingresa": False,
                                     "seriales": [f"{P}-M2"]}], motivo="Producto con falla")
    assert r.status_code == 200, r.text
    serial = next(s for s in client.get("/api/seriales", headers=admin, params={"empresa_id": 1, "q": f"{P}-M2"}).json())
    assert serial["estado"] == "DEVUELTO"
    assert pendiente(client, admin, v["id"], base["cliente"]["id"]) == 250_000


def test_venta_pagada_queda_como_reintegro(client, admin, base):
    v = base["vender"]("EFECTIVO", [{"producto_id": base["casco"]["id"], "cantidad": 2, "precio_unitario": 150_000}])
    item = devolvible(client, admin, v["id"])["items"][0]
    n = nc(client, admin, v["id"], [{"venta_item_id": item["venta_item_id"], "cantidad": 1}]).json()
    assert n["reintegro"] == 150_000 and n["descontado_credito"] == 0
    assert "Reintegro" in client.get(f"/api/notas-credito/{n['id']}", headers=admin).json()["aplicacion"]


def test_venta_con_nc_no_se_anula(client, admin, base):
    r = client.post(f"/api/ventas/{base['venta']['id']}/anular", headers=admin, json={"motivo": "x"})
    assert r.status_code == 409 and "notas de crédito" in r.json()["detail"]
    pendiente_v = client.post("/api/ventas?crear_pendiente=true", headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": base["cliente"]["id"],
        "items": [{"producto_id": base["casco"]["id"], "cantidad": 1, "precio_unitario": 150_000}]}).json()
    assert client.get(f"/api/ventas/{pendiente_v['id']}/devolvible", headers=admin).status_code == 400


def test_listados_y_busqueda_de_ventas(client, admin, base):
    lista = client.get("/api/notas-credito", headers=admin, params={"empresa_id": 1, "q": P}).json()
    assert len(lista) >= 4 and all(n["cliente_nombre"] == f"{P} Cliente" for n in lista)
    por_venta = client.get("/api/notas-credito", headers=admin, params={"empresa_id": 1, "venta_id": base["venta"]["id"]}).json()
    assert len(por_venta) == 3
    ventas = client.get("/api/ventas", headers=admin, params={"empresa_id": 1, "q": str(base["venta"]["numero_nota"])}).json()
    assert base["venta"]["id"] in [x["id"] for x in ventas]
    assert base["venta"]["id"] in [x["id"] for x in client.get("/api/ventas", headers=admin, params={"empresa_id": 1, "q": f"{P} cli"}).json()]


def test_permisos(client, admin, base):
    existentes = {p["clave"] for p in client.get("/api/permisos", headers=admin).json()}
    for clave in ("notas_credito.ver",):
        if clave not in existentes:
            assert client.post("/api/permisos", headers=admin, json={"clave": clave}).status_code == 200
    ver = usuario_con(client, admin, "nc-ver@test.com", ["notas_credito.ver"])
    assert client.get("/api/notas-credito", headers=ver, params={"empresa_id": 1}).status_code == 200
    assert client.get(f"/api/ventas/{base['venta']['id']}/devolvible", headers=ver).status_code == 403
    assert nc(client, ver, base["venta"]["id"], [{"venta_item_id": 1, "cantidad": 1}]).status_code == 403
