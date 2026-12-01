"""
Productos para comercio (migración 0005): código interno, código del proveedor, servicios sin stock,
apto para régimen, unidades por caja, seriales, generador de códigos y stock valorizado.

    pytest backend/tests/test_productos_comercio.py
"""
import itertools

import pytest

from tests.test_configuracion import usuario_con

PREFIJO = "ZZCOM"
_n = itertools.count(1)


@pytest.fixture(scope="module")
def base(client, admin):
    def post(ruta, datos):
        r = client.post(ruta, headers=admin, json=datos)
        assert r.status_code == 200, r.text
        return r.json()
    return {
        "proveedor": post("/api/proveedores", {"empresa_id": 1, "nombre": f"{PREFIJO} Importadora"}),
        "categoria": post("/api/categorias", {"empresa_id": 1, "nombre": f"Bicicletas {PREFIJO}"}),
        "almacen": post("/api/almacenes", {"empresa_id": 1, "nombre": f"{PREFIJO} Depósito"}),
        "cliente": post("/api/clientes", {"empresa_id": 1, "nombre": f"{PREFIJO} Cliente"}),
        "yo": client.get("/api/auth/me", headers=admin).json(),
    }


def nuevo(client, admin, **datos):
    datos = {"empresa_id": 1, "nombre": f"{PREFIJO} producto {next(_n)}", "precio_venta": 100000, "precio_costo": 60000, **datos}
    return client.post("/api/productos", headers=admin, json=datos)


def test_codigo_interno_y_del_proveedor(client, admin, base):
    r = nuevo(client, admin, codigo_interno=" BI0001 ", codigo_proveedor="MTB-29", proveedor_id=base["proveedor"]["id"],
              unidades_por_caja=1, apto_regimen=True)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["codigo_interno"] == "BI0001" and p["codigo_proveedor"] == "MTB-29"
    assert p["es_servicio"] is False and p["controla_serial"] is False

    # el código del proveedor queda en el vínculo proveedor-producto (lo muestra Proveedores)
    vinculos = client.get(f"/api/proveedores/{base['proveedor']['id']}/productos", headers=admin)
    if vinculos.status_code == 200:
        assert any(v.get("sku") == "MTB-29" for v in vinculos.json())

    # repetido
    assert nuevo(client, admin, codigo_interno="BI0001").status_code == 400
    # código del proveedor sin proveedor
    assert nuevo(client, admin, codigo_proveedor="X1").status_code == 400

    # se encuentra por los dos códigos y el lector reconoce el interno
    for texto in ("BI0001", "MTB-29"):
        items = client.get("/api/productos/buscar", headers=admin, params={"empresa_id": 1, "q": texto}).json()["items"]
        assert items and items[0]["id"] == p["id"] and items[0]["codigo_proveedor"] == "MTB-29"
    leido = client.get("/api/productos/codigo/BI0001", headers=admin)
    assert leido.status_code == 200 and leido.json()["id"] == p["id"]

    # editar: el código del proveedor se actualiza en el vínculo; vacío lo borra
    r = client.put(f"/api/productos/{p['id']}", headers=admin, json={"codigo_proveedor": "MTB-29-B", "unidades_por_caja": 2})
    assert r.status_code == 200 and r.json()["codigo_proveedor"] == "MTB-29-B" and r.json()["unidades_por_caja"] == 2
    assert client.get(f"/api/productos/{p['id']}", headers=admin).json()["codigo_proveedor"] == "MTB-29-B"
    assert client.put(f"/api/productos/{p['id']}", headers=admin, json={"codigo_proveedor": ""}).json()["codigo_proveedor"] is None
    # validaciones de edición
    assert client.put(f"/api/productos/{p['id']}", headers=admin, json={"unidades_por_caja": 0}).status_code == 422
    assert client.put(f"/api/productos/{p['id']}", headers=admin, json={"apto_regimen": "no"}).status_code == 422


def test_servicio_se_vende_sin_stock(client, admin, base):
    s = nuevo(client, admin, nombre=f"{PREFIJO} Honorarios", es_servicio=True, precio_costo=0).json()
    assert s["es_servicio"] is True
    venta = client.post("/api/ventas", headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": base["cliente"]["id"], "tipo_pago": "EFECTIVO",
        "items": [{"producto_id": s["id"], "cantidad": 3, "precio_unitario": 100000}]})
    assert venta.status_code == 200, venta.text
    assert client.post(f"/api/ventas/{venta.json()['id']}/confirmar", headers=admin).status_code == 200
    # no lleva stock
    r = client.post("/api/stock/entrada", headers=admin, json={"producto_id": s["id"], "almacen_id": base["almacen"]["id"],
                                                              "tipo": "ENTRADA", "cantidad": 5, "costo_unitario": 1})
    assert r.status_code == 400


def test_un_producto_comun_sigue_pidiendo_stock(client, admin, base):
    p = nuevo(client, admin).json()
    venta = client.post("/api/ventas", headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": base["cliente"]["id"], "tipo_pago": "EFECTIVO",
        "items": [{"producto_id": p["id"], "cantidad": 1, "precio_unitario": 100000}]})
    assert venta.status_code == 400 and "Stock insuficiente" in venta.json()["detail"]


def test_servicio_no_lleva_seriales_ni_stock_previo(client, admin, base):
    assert nuevo(client, admin, es_servicio=True, controla_serial=True).status_code == 422
    p = nuevo(client, admin).json()
    client.post("/api/stock/entrada", headers=admin, json={"producto_id": p["id"], "almacen_id": base["almacen"]["id"],
                                                          "tipo": "ENTRADA", "cantidad": 4, "costo_unitario": 60000})
    r = client.put(f"/api/productos/{p['id']}", headers=admin, json={"es_servicio": True})
    assert r.status_code == 400 and "stock" in r.json()["detail"]


def _digito_ean13(base12):
    return (10 - sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(base12)) % 10) % 10


def test_generar_codigos(client, admin, base):
    a = client.get("/api/productos/generar-codigo", headers=admin, params={"empresa_id": 1}).json()["codigo"]
    b = client.get("/api/productos/generar-codigo", headers=admin, params={"empresa_id": 1}).json()["codigo"]
    for c in (a, b):
        assert len(c) == 13 and c.startswith("20") and int(c[-1]) == _digito_ean13(c[:12])
    assert a != b
    # no repite uno que ya usa un producto
    siguiente = str(int(b[2:12]) + 1).zfill(10)
    ocupado = "20" + siguiente + str(_digito_ean13("20" + siguiente))
    assert nuevo(client, admin, codigo_barra=ocupado).status_code == 200
    c = client.get("/api/productos/generar-codigo", headers=admin, params={"empresa_id": 1}).json()["codigo"]
    assert c != ocupado and c.startswith("20")

    cat = base["categoria"]["id"]
    s1 = client.get("/api/productos/generar-codigo", headers=admin, params={"empresa_id": 1, "tipo": "sector", "categoria_id": cat}).json()
    assert s1["codigo"].startswith("BI") and len(s1["codigo"]) == 6
    assert client.get("/api/productos/generar-codigo", headers=admin,
                      params={"empresa_id": 1, "tipo": "sector"}).status_code == 400


def test_stock_valorizado(client, admin, base):
    p = nuevo(client, admin, precio_costo=1000, precio_venta=1500).json()
    antes = client.get("/api/productos/resumen-stock", headers=admin, params={"empresa_id": 1}).json()
    client.post("/api/stock/entrada", headers=admin, json={"producto_id": p["id"], "almacen_id": base["almacen"]["id"],
                                                          "tipo": "ENTRADA", "cantidad": 10, "costo_unitario": 1000})
    despues = client.get("/api/productos/resumen-stock", headers=admin, params={"empresa_id": 1}).json()
    assert despues["unidades"] - antes["unidades"] == 10
    assert float(despues["valor_costo"]) - float(antes["valor_costo"]) == 10000
    assert float(despues["valor_venta"]) - float(antes["valor_venta"]) == 15000
    # al costo: sólo quien puede ver costos
    solo_ver = usuario_con(client, admin, "comercio-ver@test.com", ["productos.ver"])
    assert client.get("/api/productos/resumen-stock", headers=solo_ver, params={"empresa_id": 1}).status_code == 403
