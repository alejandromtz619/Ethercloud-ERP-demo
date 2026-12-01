"""
Numeración de documentos (numeracion.py): nota de pedido correlativa y factura preimpresa con timbrado,
que sigue al talonario (001-001-0004984). El número de la factura se asigna al imprimirla, no al verla.

    pytest backend/tests/test_numeracion.py
"""
from datetime import timedelta

import pytest

import server
from tests.test_configuracion import usuario_con

PREFIJO = "ZZNUM"


def cambiar_timbrado(client, admin, **valores):
    claves = {f"timbrado.{k}": v for k, v in valores.items()}
    r = client.put("/api/configuracion/numeracion", headers=admin, json={"valores": claves})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
def base(client, admin):
    def post(ruta, datos):
        r = client.post(ruta, headers=admin, json=datos)
        assert r.status_code == 200, r.text
        return r.json()
    producto = post("/api/productos", {"empresa_id": 1, "nombre": f"{PREFIJO} Mochila", "precio_venta": 200000,
                                       "es_servicio": True})
    cliente = post("/api/clientes", {"empresa_id": 1, "nombre": f"{PREFIJO} Empresa", "ruc": "80012345-0"})
    yo = client.get("/api/auth/me", headers=admin).json()
    yield {"producto": producto, "cliente": cliente, "yo": yo}
    cambiar_timbrado(client, admin, numero="", vigencia_desde="", vigencia_hasta="")


def vender(client, admin, base):
    r = client.post("/api/ventas", headers=admin, json={
        "empresa_id": 1, "usuario_id": base["yo"]["id"], "cliente_id": base["cliente"]["id"], "tipo_pago": "EFECTIVO",
        "items": [{"producto_id": base["producto"]["id"], "cantidad": 1, "precio_unitario": 200000}]})
    assert r.status_code == 200, r.text
    venta = r.json()
    assert client.post(f"/api/ventas/{venta['id']}/confirmar", headers=admin).status_code == 200
    return venta


def test_nota_de_pedido_correlativa(client, admin, base):
    a, b = vender(client, admin, base), vender(client, admin, base)
    assert a["numero_nota"] and b["numero_nota"] == a["numero_nota"] + 1
    boleta = client.get(f"/api/ventas/{b['id']}/boleta", headers=admin).json()
    assert boleta["numero"] == b["numero_nota"]


def test_seguir_desde_el_sistema_anterior(client, admin, base):
    r = client.put("/api/numeracion/nota_pedido", headers=admin, params={"empresa_id": 1}, json={"ultimo": 60190})
    assert r.status_code == 200, r.text
    assert vender(client, admin, base)["numero_nota"] == 60191
    # no se puede volver atrás: repetiría números
    r = client.put("/api/numeracion/nota_pedido", headers=admin, params={"empresa_id": 1}, json={"ultimo": 60000})
    assert r.status_code == 422
    # queda en el historial de Configuración
    cambios = client.get("/api/configuracion/cambios", headers=admin).json()
    assert any(c["clave"] == "numeracion.nota_pedido" and c["valor_nuevo"] == "60190" for c in cambios)


def test_sin_timbrado_la_factura_es_como_antes(client, admin, base):
    venta = vender(client, admin, base)
    factura = client.get(f"/api/ventas/{venta['id']}/factura", headers=admin).json()
    assert factura["numero"] == f"{venta['id']:07d}" and factura["numero_asignado"] is False
    r = client.post(f"/api/ventas/{venta['id']}/factura/numerar", headers=admin)
    assert r.status_code == 400 and "timbrado" in r.json()["detail"]


def test_factura_con_timbrado_sigue_el_talonario(client, admin, base):
    hoy = server.today_paraguay()
    cambiar_timbrado(client, admin, numero="17654321", vigencia_desde=str(hoy - timedelta(days=30)),
                     vigencia_hasta=str(hoy + timedelta(days=300)), establecimiento="1", punto="2")
    assert client.put("/api/numeracion/factura", headers=admin, params={"empresa_id": 1},
                      json={"ultimo": 4983}).status_code == 200
    venta = vender(client, admin, base)

    # ver la vista previa no gasta número
    previa = client.get(f"/api/ventas/{venta['id']}/factura", headers=admin).json()
    assert previa["numero"] == "001-002-0004984" and previa["numero_asignado"] is False
    assert client.get(f"/api/ventas/{venta['id']}/factura", headers=admin).json()["numero"] == "001-002-0004984"

    r = client.post(f"/api/ventas/{venta['id']}/factura/numerar", headers=admin).json()
    assert r == {"numero_factura": "001-002-0004984", "timbrado": "17654321", "nuevo": True}
    # reimprimir: el mismo número
    assert client.post(f"/api/ventas/{venta['id']}/factura/numerar", headers=admin).json()["nuevo"] is False
    factura = client.get(f"/api/ventas/{venta['id']}/factura", headers=admin).json()
    assert factura["numero"] == "001-002-0004984" and factura["numero_asignado"] and factura["timbrado"] == "17654321"
    detalle = client.get(f"/api/ventas/{venta['id']}", headers=admin).json()
    assert detalle["numero_factura"] == "001-002-0004984" and detalle["timbrado"] == "17654321"

    otra = vender(client, admin, base)
    assert client.post(f"/api/ventas/{otra['id']}/factura/numerar", headers=admin).json()["numero_factura"] == "001-002-0004985"

    prox = client.get("/api/ventas/proximo-numero", headers=admin, params={"empresa_id": 1}).json()
    assert prox["factura"] == "001-002-0004986" and prox["timbrado"] == "17654321"
    estado = client.get("/api/numeracion", headers=admin, params={"empresa_id": 1}).json()
    factura_estado = next(t for t in estado["tipos"] if t["clave"] == "factura")
    assert factura_estado["ultimo"] == 4985 and factura_estado["minimo"] == 4985
    # no se puede bajar de la última factura emitida
    assert client.put("/api/numeracion/factura", headers=admin, params={"empresa_id": 1},
                      json={"ultimo": 4984}).status_code == 422


def test_timbrado_vencido(client, admin, base):
    hoy = server.today_paraguay()
    cambiar_timbrado(client, admin, numero="11112222", vigencia_desde=str(hoy - timedelta(days=400)),
                     vigencia_hasta=str(hoy - timedelta(days=1)), establecimiento="1", punto="2")
    venta = vender(client, admin, base)
    r = client.post(f"/api/ventas/{venta['id']}/factura/numerar", headers=admin)
    assert r.status_code == 400 and "venció" in r.json()["detail"]
    alertas = client.get("/api/alertas", headers=admin, params={"empresa_id": 1}).json()
    assert any(a["tipo"] == "timbrado" and a["nivel"] == "danger" for a in alertas)

    cambiar_timbrado(client, admin, vigencia_hasta=str(hoy + timedelta(days=10)))
    alertas = client.get("/api/alertas", headers=admin, params={"empresa_id": 1}).json()
    assert any(a["tipo"] == "timbrado" and "10 días" in a["mensaje"] for a in alertas)


def test_validaciones_y_permisos(client, admin, base):
    r = client.put("/api/configuracion/numeracion", headers=admin, json={"valores": {"timbrado.numero": "123"}})
    assert r.status_code == 422
    r = client.put("/api/configuracion/numeracion", headers=admin, json={"valores": {"timbrado.vigencia_hasta": "31/12/2026"}})
    assert r.status_code == 422
    assert client.put("/api/numeracion/inexistente", headers=admin, params={"empresa_id": 1}, json={"ultimo": 1}).status_code == 404
    vendedor = usuario_con(client, admin, "num-vendedor@test.com", ["ventas.crear"])
    assert client.get("/api/numeracion", headers=vendedor, params={"empresa_id": 1}).status_code == 403
    assert client.get("/api/ventas/proximo-numero", headers=vendedor, params={"empresa_id": 1}).status_code == 200
