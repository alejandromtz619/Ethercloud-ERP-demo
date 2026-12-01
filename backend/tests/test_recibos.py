"""
Cobranzas y recibos (etapa S7, módulo recibos): cuentas por cobrar con vencidos y un recibo numerado que reparte
el cobro entre varias facturas; anularlo deja todo como estaba.

    pytest backend/tests/test_recibos.py
"""
from datetime import timedelta

import pytest

import server
from tests.test_configuracion import usuario_con

P = "ZZRECIBO"


@pytest.fixture(scope="module")
def base(client, admin):
    server.MODULOS_ACTIVOS.update({"recibos", "importar"})

    def post(ruta, datos):
        r = client.post(ruta, headers=admin, json=datos)
        assert r.status_code == 200, r.text
        return r.json()
    hoy = server.today_paraguay()
    cliente = post("/api/clientes", {"empresa_id": 1, "nombre": f"{P} Deudor", "limite_credito": 50_000_000, "dias_credito": 30})
    otro = post("/api/clientes", {"empresa_id": 1, "nombre": f"{P} Otro", "limite_credito": 50_000_000})
    # dos facturas viejas (saldos importados, vencidas) y una venta a crédito de hoy
    r = client.post("/api/importar/saldos", headers=admin, json={"empresa_id": 1, "simular": False, "filas": [
        {"cliente_numero": cliente["numero"], "documento": "F-100", "fecha": str(hoy - timedelta(days=70)),
         "vencimiento": str(hoy - timedelta(days=40)), "monto": 1_000_000},
        {"cliente_numero": cliente["numero"], "documento": "F-101", "fecha": str(hoy - timedelta(days=50)),
         "vencimiento": str(hoy - timedelta(days=20)), "monto": 500_000},
        {"cliente_numero": otro["numero"], "documento": "F-900", "fecha": str(hoy), "monto": 300_000},
    ]})
    assert r.status_code == 200 and r.json()["resumen"]["nuevos"] == 3, r.text
    servicio = post("/api/productos", {"empresa_id": 1, "nombre": f"{P} Servicio", "precio_venta": 800_000, "es_servicio": True})
    yo = client.get("/api/auth/me", headers=admin).json()
    venta = post("/api/ventas", {"empresa_id": 1, "usuario_id": yo["id"], "cliente_id": cliente["id"], "tipo_pago": "CREDITO",
                                 "items": [{"producto_id": servicio["id"], "cantidad": 1, "precio_unitario": 800_000}]})
    assert client.post(f"/api/ventas/{venta['id']}/confirmar", headers=admin).status_code == 200
    yield {"cliente": cliente, "otro": otro, "venta": venta, "hoy": hoy}
    server.MODULOS_ACTIVOS.difference_update({"recibos", "importar"})


def cuenta_de(client, admin, cliente_id):
    cuentas = client.get("/api/cobranzas/cuentas", headers=admin, params={"empresa_id": 1, "cliente_id": cliente_id}).json()
    return cuentas[0] if cuentas else None


def emitir(client, admin, cliente_id, aplicaciones, **extra):
    return client.post("/api/recibos", headers=admin, json={"empresa_id": 1, "cliente_id": cliente_id,
                                                             "aplicaciones": aplicaciones, **extra})


def test_sin_el_modulo_no_existe(client, admin, base):
    server.MODULOS_ACTIVOS.discard("recibos")
    try:
        assert client.get("/api/cobranzas/cuentas", headers=admin, params={"empresa_id": 1}).status_code == 404
        assert client.get("/api/recibos", headers=admin, params={"empresa_id": 1}).status_code == 404
    finally:
        server.MODULOS_ACTIVOS.add("recibos")


def test_cuentas_por_cobrar(client, admin, base):
    c = cuenta_de(client, admin, base["cliente"]["id"])
    assert c["saldo"] == 2_300_000 and c["vencido"] == 1_500_000 and c["max_atraso"] == 40
    assert [x["descripcion"] for x in c["creditos"]][:2] == ["Saldo inicial · F-100", "Saldo inicial · F-101"]
    hoy = base["hoy"]
    venta = c["creditos"][2]
    assert venta["nota"] == base["venta"]["numero_nota"] and venta["fecha_vencimiento"] == str(hoy + timedelta(days=30))
    assert c["proximo_vencimiento"] == str(hoy + timedelta(days=30)) and c["vence_7_dias"] == 0
    todas = client.get("/api/cobranzas/cuentas", headers=admin, params={"empresa_id": 1}).json()
    assert todas.index(next(x for x in todas if x["cliente_id"] == base["cliente"]["id"])) < \
        todas.index(next(x for x in todas if x["cliente_id"] == base["otro"]["id"]))  # los vencidos primero
    resumen = client.get("/api/cobranzas/resumen", headers=admin, params={"empresa_id": 1}).json()
    assert resumen["vencido"] >= 1_500_000 and resumen["clientes_vencidos"] >= 1


def test_un_cobro_salda_dos_y_deja_parcial_la_tercera(client, admin, base):
    creditos = cuenta_de(client, admin, base["cliente"]["id"])["creditos"]
    a, b, c = creditos
    r = emitir(client, admin, base["cliente"]["id"], [{"credito_id": a["id"], "monto": 1_000_000},
                                                      {"credito_id": b["id"], "monto": 500_000},
                                                      {"credito_id": c["id"], "monto": 300_000}],
               forma_pago="TRANSFERENCIA", referencia="Op. 4455")
    assert r.status_code == 200, r.text
    recibo = r.json()
    assert recibo["total"] == 1_800_000 and recibo["numero"] >= 1 and len(recibo["aplicaciones"]) == 3
    cuenta = cuenta_de(client, admin, base["cliente"]["id"])
    assert cuenta["saldo"] == 500_000 and cuenta["vencido"] == 0 and [x["id"] for x in cuenta["creditos"]] == [c["id"]]
    # cada parte es un pago del crédito, como los de siempre
    creditos = {x["id"]: x for x in client.get(f"/api/clientes/{base['cliente']['id']}/creditos", headers=admin).json()}
    assert creditos[a["id"]]["pagado"] and float(creditos[c["id"]]["monto_pendiente"]) == 500_000
    doc = client.get(f"/api/recibos/{recibo['id']}", headers=admin).json()
    assert doc["total_letras"].startswith("un millón ochocientos mil") and doc["saldo_cliente"] == 500_000
    assert doc["cliente"]["nombre"] == f"{P} Deudor" and doc["empresa"]["nombre"]
    assert doc["aplicaciones"][2]["nota"] == base["venta"]["numero_nota"] and doc["aplicaciones"][2]["saldo"] == 500_000
    # el siguiente recibo lleva el número que sigue
    otro = emitir(client, admin, base["otro"]["id"], [{"credito_id": cuenta_de(client, admin, base["otro"]["id"])["creditos"][0]["id"],
                                                       "monto": 100_000}]).json()
    assert otro["numero"] == recibo["numero"] + 1
    lista = client.get("/api/recibos", headers=admin, params={"empresa_id": 1, "q": P}).json()
    assert {x["id"] for x in lista} >= {recibo["id"], otro["id"]}
    assert [x["id"] for x in client.get("/api/recibos", headers=admin, params={"empresa_id": 1, "q": str(recibo["numero"])}).json()] == [recibo["id"]]


def test_validaciones(client, admin, base):
    pendiente = cuenta_de(client, admin, base["cliente"]["id"])["creditos"][0]
    del_otro = cuenta_de(client, admin, base["otro"]["id"])["creditos"][0]
    casos = [
        (400, [{"credito_id": pendiente["id"], "monto": 999_999_999}], {}),
        (400, [{"credito_id": del_otro["id"], "monto": 1}], {}),
        (400, [{"credito_id": pendiente["id"], "monto": 1}, {"credito_id": pendiente["id"], "monto": 1}], {}),
        (400, [{"credito_id": pendiente["id"], "monto": 1}], {"forma_pago": "CHEQUE"}),
        (422, [{"credito_id": pendiente["id"], "monto": 0}], {}),
        (422, [], {}),
    ]
    for codigo, aplicaciones, extra in casos:
        r = emitir(client, admin, base["cliente"]["id"], aplicaciones, **extra)
        assert r.status_code == codigo, (aplicaciones, extra, r.text)
    pagado = next(x for x in client.get(f"/api/clientes/{base['cliente']['id']}/creditos", headers=admin).json() if x["pagado"])
    assert emitir(client, admin, base["cliente"]["id"], [{"credito_id": pagado["id"], "monto": 1}]).status_code == 409


def test_anular_un_recibo(client, admin, base):
    pendiente = cuenta_de(client, admin, base["cliente"]["id"])["creditos"][0]
    recibo = emitir(client, admin, base["cliente"]["id"], [{"credito_id": pendiente["id"], "monto": 500_000}]).json()
    assert cuenta_de(client, admin, base["cliente"]["id"]) is None  # quedó al día
    r = client.post(f"/api/recibos/{recibo['id']}/anular", headers=admin, json={"motivo": "Cheque rechazado"})
    assert r.status_code == 200, r.text
    assert cuenta_de(client, admin, base["cliente"]["id"])["saldo"] == 500_000
    assert client.post(f"/api/recibos/{recibo['id']}/anular", headers=admin, json={"motivo": "Otra vez"}).status_code == 400
    doc = client.get(f"/api/recibos/{recibo['id']}", headers=admin).json()
    assert doc["anulado"] is True and doc["motivo_anulacion"] == "Cheque rechazado"


def test_permisos(client, admin, base):
    existentes = {p["clave"] for p in client.get("/api/permisos", headers=admin).json()}
    for clave in ("recibos.ver", "recibos.crear"):
        if clave not in existentes:
            assert client.post("/api/permisos", headers=admin, json={"clave": clave}).status_code == 200
    ver = usuario_con(client, admin, "recibos-ver@test.com", ["recibos.ver"])
    assert client.get("/api/cobranzas/cuentas", headers=ver, params={"empresa_id": 1}).status_code == 200
    pendiente = cuenta_de(client, admin, base["cliente"]["id"])["creditos"][0]
    assert emitir(client, ver, base["cliente"]["id"], [{"credito_id": pendiente["id"], "monto": 1}]).status_code == 403
    tablero = usuario_con(client, admin, "recibos-tablero@test.com", ["dashboard.ver"])
    assert client.get("/api/cobranzas/resumen", headers=tablero, params={"empresa_id": 1}).status_code == 200
    assert client.get("/api/recibos", headers=tablero, params={"empresa_id": 1}).status_code == 403
