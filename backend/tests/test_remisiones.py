"""
Notas de remisión (etapa S9, módulo remisiones): desde una venta (con sus productos y seriales, por partes) o
suelta; vehículo de Flota; numerada.

    pytest backend/tests/test_remisiones.py
"""
import pytest

import server
from tests.test_configuracion import usuario_con

P = "ZZREM"


@pytest.fixture(scope="module")
def base(client, admin):
    server.MODULOS_ACTIVOS.add("remisiones")

    def post(ruta, datos):
        r = client.post(ruta, headers=admin, json=datos)
        assert r.status_code == 200, r.text
        return r.json()
    almacen = post("/api/almacenes", {"empresa_id": 1, "nombre": f"{P} Depósito"})
    heladera = post("/api/productos", {"empresa_id": 1, "nombre": f"{P} Heladera", "precio_venta": 3_000_000, "codigo_barra": f"{P}-1"})
    post("/api/stock/entrada", {"producto_id": heladera["id"], "almacen_id": almacen["id"], "tipo": "ENTRADA", "cantidad": 10,
                                "costo_unitario": 2_000_000})
    flete = post("/api/productos", {"empresa_id": 1, "nombre": f"{P} Flete", "precio_venta": 100_000, "es_servicio": True})
    cliente = post("/api/clientes", {"empresa_id": 1, "nombre": f"{P} Cliente", "ruc": "80044444-1",
                                     "direccion": "Av. España 1234, Asunción"})
    vehiculo = post("/api/vehiculos", {"empresa_id": 1, "tipo": "CAMIONETA", "chapa": "ABC 123"})
    yo = client.get("/api/auth/me", headers=admin).json()
    venta = post("/api/ventas", {"empresa_id": 1, "usuario_id": yo["id"], "cliente_id": cliente["id"], "items": [
        {"producto_id": heladera["id"], "cantidad": 3, "precio_unitario": 3_000_000},
        {"producto_id": flete["id"], "cantidad": 1, "precio_unitario": 100_000}]})
    assert client.post(f"/api/ventas/{venta['id']}/confirmar", headers=admin).status_code == 200
    yield {"heladera": heladera, "cliente": cliente, "vehiculo": vehiculo, "venta": venta}
    server.MODULOS_ACTIVOS.discard("remisiones")


def emitir(client, headers, **datos):
    return client.post("/api/remisiones", headers=headers, json={"empresa_id": 1, "chofer": "Julio Ramírez",
                                                                  "chofer_ci": "3456789", **datos})


def test_sin_el_modulo_no_existe(client, admin, base):
    server.MODULOS_ACTIVOS.discard("remisiones")
    try:
        assert client.get("/api/remisiones", headers=admin, params={"empresa_id": 1}).status_code == 404
    finally:
        server.MODULOS_ACTIVOS.add("remisiones")


def test_remision_de_una_venta_con_sus_items(client, admin, base):
    pre = client.get(f"/api/remisiones/desde-venta/{base['venta']['id']}", headers=admin).json()
    assert pre["destinatario"] == f"{P} Cliente" and pre["destinatario_doc"] == "80044444-1"
    assert pre["llegada"] == "Av. España 1234, Asunción"
    assert [(i["descripcion"], i["cantidad"]) for i in pre["items"]] == [(f"{P} Heladera", 3)]  # el flete es servicio
    # entrega parcial: 2 de 3
    r = emitir(client, admin, venta_id=base["venta"]["id"], destinatario=pre["destinatario"], destinatario_doc=pre["destinatario_doc"],
               llegada=pre["llegada"], vehiculo_id=base["vehiculo"]["id"],
               items=[{"producto_id": base["heladera"]["id"], "cantidad": 2}])
    assert r.status_code == 200, r.text
    rem = r.json()
    assert rem["numero"] and rem["vehiculo"] == "Camioneta · chapa ABC 123" and rem["nota"] == base["venta"]["numero_nota"]
    assert rem["items"][0]["codigo"] == f"{P}-1" and rem["items"][0]["cantidad"] == 2 and rem["transportista"]
    assert client.get(f"/api/remisiones/desde-venta/{base['venta']['id']}", headers=admin).json()["items"][0]["cantidad"] == 1
    # no se remite más de lo vendido
    r = emitir(client, admin, venta_id=base["venta"]["id"], destinatario="X", llegada="Y",
               items=[{"producto_id": base["heladera"]["id"], "cantidad": 2}])
    assert r.status_code == 400 and "quedan 1" in r.json()["detail"]
    doc = client.get(f"/api/remisiones/{rem['id']}", headers=admin).json()
    assert doc["empresa"]["nombre"] and doc["chofer"] == "Julio Ramírez"


def test_remision_suelta_y_validaciones(client, admin, base):
    r = emitir(client, admin, destinatario="Sucursal Encarnación", motivo="Traslado entre locales", llegada="Ruta 1 km 5",
               items=[{"producto_id": base["heladera"]["id"], "cantidad": 5}, {"descripcion": "Exhibidor metálico", "cantidad": 1}])
    assert r.status_code == 200, r.text
    assert [i["descripcion"] for i in r.json()["items"]] == [f"{P} Heladera", "Exhibidor metálico"]
    casos = [
        dict(destinatario=" ", llegada="Y", items=[{"descripcion": "a", "cantidad": 1}]),
        dict(destinatario="X", llegada="Y", items=[{"cantidad": 1}]),
        dict(destinatario="X", llegada="Y", vehiculo_id=999_999, items=[{"descripcion": "a", "cantidad": 1}]),
        dict(destinatario="X", llegada="Y", venta_id=base["venta"]["id"], items=[{"descripcion": "ajeno", "cantidad": 1}]),
        dict(destinatario="X", llegada="Y", fecha_inicio="2026-12-10", fecha_fin="2026-12-01", items=[{"descripcion": "a", "cantidad": 1}]),
    ]
    for datos in casos:
        assert emitir(client, admin, **datos).status_code == 400, datos
    assert emitir(client, admin, destinatario="X", llegada="Y", items=[]).status_code == 422


def test_listado_y_permisos(client, admin, base):
    lista = client.get("/api/remisiones", headers=admin, params={"empresa_id": 1, "q": P}).json()
    assert len(lista) >= 1 and all(P in r["destinatario"] for r in lista)
    numeros = [r["numero"] for r in client.get("/api/remisiones", headers=admin, params={"empresa_id": 1}).json()]
    assert len(numeros) == len(set(numeros))
    existentes = {p["clave"] for p in client.get("/api/permisos", headers=admin).json()}
    if "remisiones.ver" not in existentes:
        assert client.post("/api/permisos", headers=admin, json={"clave": "remisiones.ver"}).status_code == 200
    ver = usuario_con(client, admin, "rem-ver@test.com", ["remisiones.ver"])
    assert client.get("/api/remisiones", headers=ver, params={"empresa_id": 1}).status_code == 200
    assert emitir(client, ver, destinatario="X", llegada="Y", items=[{"descripcion": "a", "cantidad": 1}]).status_code == 403
