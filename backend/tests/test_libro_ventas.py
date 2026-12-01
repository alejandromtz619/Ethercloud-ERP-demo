"""
Libro de ventas (etapa S10): facturas del período por tasa, NC en negativo, filtro de régimen turismo, Excel y
cuadre con el cierre del B.I.

    pytest backend/tests/test_libro_ventas.py
"""
import io
from datetime import timedelta

import openpyxl
import pytest

import server
from tests.test_configuracion import usuario_con
from tests.test_numeracion import cambiar_timbrado

P = "ZZLIBRO"


@pytest.fixture(scope="module")
def base(client, admin):
    server.MODULOS_ACTIVOS.update({"recibos", "turismo"})
    hoy = server.today_paraguay()
    cambiar_timbrado(client, admin, numero="15556667", vigencia_desde=str(hoy - timedelta(days=30)),
                     vigencia_hasta=str(hoy + timedelta(days=300)), establecimiento="001", punto="002")

    def post(ruta, datos):
        r = client.post(ruta, headers=admin, json=datos)
        assert r.status_code == 200, r.text
        return r.json()
    s10 = post("/api/productos", {"empresa_id": 1, "nombre": f"{P} Servicio 10", "precio_venta": 110_000, "es_servicio": True})
    s5 = post("/api/productos", {"empresa_id": 1, "nombre": f"{P} Libro 5", "precio_venta": 105_000, "es_servicio": True, "tasa_iva": 5})
    s0 = post("/api/productos", {"empresa_id": 1, "nombre": f"{P} Exento", "precio_venta": 50_000, "es_servicio": True, "tasa_iva": 0})
    cliente = post("/api/clientes", {"empresa_id": 1, "nombre": f"{P} Cliente", "ruc": "80033333-2", "limite_credito": 90_000_000})
    turista = post("/api/clientes", {"empresa_id": 1, "nombre": f"{P} Turista", "es_turista": True, "pasaporte": "BR1234", "pais": "Brasil"})
    yo = client.get("/api/auth/me", headers=admin).json()

    def vender(c, items, facturar=True, **extra):
        v = post("/api/ventas", {"empresa_id": 1, "usuario_id": yo["id"], "cliente_id": c["id"], "items": items, **extra})
        assert client.post(f"/api/ventas/{v['id']}/confirmar", headers=admin).status_code == 200
        if facturar:
            assert client.post(f"/api/ventas/{v['id']}/factura/numerar", headers=admin).status_code == 200
        return v
    normal = vender(cliente, [{"producto_id": s10["id"], "cantidad": 2, "precio_unitario": 110_000},
                              {"producto_id": s5["id"], "cantidad": 1, "precio_unitario": 105_000},
                              {"producto_id": s0["id"], "cantidad": 1, "precio_unitario": 50_000}], tipo_pago="CREDITO")
    turismo = vender(turista, [{"producto_id": s10["id"], "cantidad": 1, "precio_unitario": 110_000}], regimen_turismo=True)
    sin_factura = vender(cliente, [{"producto_id": s10["id"], "cantidad": 1, "precio_unitario": 110_000}], facturar=False)
    item = client.get(f"/api/ventas/{normal['id']}/devolvible", headers=admin).json()["items"][0]
    nc = post("/api/notas-credito", {"empresa_id": 1, "venta_id": normal["id"], "motivo": "Descuento posterior",
                                     "items": [{"venta_item_id": item["venta_item_id"], "cantidad": 1}]})
    yield {"hoy": hoy, "normal": normal, "turismo": turismo, "sin_factura": sin_factura, "nc": nc}
    cambiar_timbrado(client, admin, numero="", vigencia_desde="", vigencia_hasta="", establecimiento="001", punto="001")
    server.MODULOS_ACTIVOS.difference_update({"recibos", "turismo"})


def libro(client, headers, base, **extra):
    r = client.get("/api/libro-ventas", headers=headers, params={"empresa_id": 1, "desde": str(base["hoy"]),
                                                                "hasta": str(base["hoy"]), **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_facturas_por_tasa_y_nc_en_negativo(client, admin, base):
    lv = libro(client, admin, base)
    fila = next(f for f in lv["filas"] if f["tipo"] == "FACTURA" and f["venta_id"] == base["normal"]["id"])
    assert fila["numero"].startswith("001-002-") and fila["timbrado"] == "15556667" and fila["condicion"] == "Crédito"
    assert (fila["gravada_10"], fila["iva_10"], fila["gravada_5"], fila["iva_5"], fila["exenta"], fila["total"]) == \
        (220_000, 20_000, 105_000, 5_000, 50_000, 375_000)
    assert fila["documento"] == "80033333-2"
    nc = next(f for f in lv["filas"] if f["tipo"] == "NC" and f["numero"] == base["nc"]["numero"])
    assert (nc["gravada_10"], nc["iva_10"], nc["total"]) == (-110_000, -10_000, -110_000)
    assert nc["condicion"] == f"Modifica {fila['numero']}"
    turista = next(f for f in lv["filas"] if f["venta_id"] == base["turismo"]["id"])
    assert turista["exenta"] == 110_000 and turista["iva_10"] == 0 and turista["documento"] == "Pasaporte BR1234 (Brasil)"
    # la venta sin factura no va al libro
    assert base["sin_factura"]["id"] not in [f["venta_id"] for f in lv["filas"]]
    t = lv["totales"]
    assert t["total"] == sum(f["total"] for f in lv["filas"]) and t["ncs"] >= 1 and t["turismo"] >= 110_000


def test_filtro_regimen(client, admin, base):
    turismo = libro(client, admin, base, regimen="turismo")
    assert {f["venta_id"] for f in turismo["filas"]} >= {base["turismo"]["id"]}
    assert all(f["regimen_turismo"] for f in turismo["filas"])
    normal = libro(client, admin, base, regimen="normal")
    assert base["turismo"]["id"] not in [f["venta_id"] for f in normal["filas"]]


def test_cuadra_con_el_cierre_del_bi(client, admin, base):
    lv = libro(client, admin, base)
    cierre = client.get("/api/bi/cierre", headers=admin, params={"empresa_id": 1, "fecha_desde": str(base["hoy"]),
                                                                "fecha_hasta": str(base["hoy"])}).json()
    total_bi = round(cierre["ventas"]["total"] if isinstance(cierre.get("ventas"), dict) else cierre["total_ventas"])
    assert lv["cuadre"]["ventas_del_periodo"] == total_bi
    assert lv["cuadre"]["sin_factura"] >= 110_000


def test_excel(client, admin, base):
    r = client.get("/api/libro-ventas/excel", headers=admin, params={"empresa_id": 1, "desde": str(base["hoy"]), "hasta": str(base["hoy"])})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    hoja = openpyxl.load_workbook(io.BytesIO(r.content)).active
    assert hoja["A1"].value.startswith("Libro de ventas") and hoja["H3"].value.startswith("Gravada 10")
    numeros = [hoja.cell(row=i, column=3).value for i in range(4, hoja.max_row + 1)]
    assert base["nc"]["numero"] in numeros


def test_validaciones_y_permisos(client, admin, base):
    r = client.get("/api/libro-ventas", headers=admin, params={"empresa_id": 1, "desde": str(base["hoy"]),
                                                               "hasta": str(base["hoy"] - timedelta(days=1))})
    assert r.status_code == 400
    existentes = {p["clave"] for p in client.get("/api/permisos", headers=admin).json()}
    assert "libro_ventas.ver" in existentes
    contador = usuario_con(client, admin, "libro-contador@test.com", ["libro_ventas.ver"])
    assert libro(client, contador, base)["filas"]
    cajero = usuario_con(client, admin, "libro-cajero@test.com", ["ventas.crear"])
    assert client.get("/api/libro-ventas", headers=cajero, params={"empresa_id": 1, "desde": str(base["hoy"]),
                                                                   "hasta": str(base["hoy"])}).status_code == 403
