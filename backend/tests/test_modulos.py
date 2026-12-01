"""
Módulos por instancia: los opcionales se prenden con MODULOS y los de la base se apagan con
MODULOS_OCULTOS. Un módulo oculto no aparece en /sistema/modulos y sus rutas responden 404.

    pytest backend/tests/test_modulos.py
"""
import pytest

import server


@pytest.fixture
def ocultos(monkeypatch):
    """Cambia MODULOS_OCULTOS sólo durante la prueba."""
    def poner(*modulos):
        monkeypatch.setattr(server, "MODULOS_OCULTOS", set(modulos))
    return poner


def test_sin_variable_todo_como_siempre(client, admin, ocultos):
    ocultos()
    estado = client.get("/api/sistema/modulos", headers=admin).json()
    for modulo in ("laboratorio", "delivery", "funcionarios", "flota"):
        assert estado[modulo] is True
    for modulo in ("compras", "seriales", "recibos", "remisiones", "importar"):
        assert modulo in estado
    assert client.get("/api/materias-laboratorio", headers=admin, params={"empresa_id": 1}).status_code == 200
    assert client.get("/api/entregas", headers=admin, params={"empresa_id": 1}).status_code == 200


def test_modulo_oculto_responde_404(client, admin, ocultos):
    ocultos("laboratorio", "delivery")
    estado = client.get("/api/sistema/modulos", headers=admin).json()
    assert estado["laboratorio"] is False and estado["delivery"] is False
    assert estado["funcionarios"] is True and estado["flota"] is True

    assert client.get("/api/materias-laboratorio", headers=admin, params={"empresa_id": 1}).status_code == 404
    assert client.get("/api/materias-laboratorio/disponibles", headers=admin, params={"empresa_id": 1}).status_code == 404
    assert client.put("/api/entregas/1/estado", headers=admin, json={}).status_code == 404
    # lo que no es del módulo sigue andando
    assert client.get("/api/vehiculos", headers=admin, params={"empresa_id": 1}).status_code == 200
    assert client.get("/api/productos", headers=admin, params={"empresa_id": 1}).status_code == 200


def test_oculto_da_404_tambien_sin_sesion(client, ocultos):
    """No se anuncia que la ruta existe: 404 antes que 401."""
    ocultos("funcionarios")
    assert client.get("/api/funcionarios", params={"empresa_id": 1}).status_code == 404
    assert client.get("/api/ciclos-salario", params={"empresa_id": 1}).status_code == 404
    ocultos()
    assert client.get("/api/funcionarios", params={"empresa_id": 1}).status_code == 401


def test_prefijo_exacto():
    """/vehiculos-x no es del módulo flota: se compara por segmento, no por texto."""
    server.MODULOS_OCULTOS = {"flota"}
    try:
        assert server.modulo_oculto_de_ruta("/vehiculos") == "flota"
        assert server.modulo_oculto_de_ruta("/vehiculos/{vehiculo_id}") == "flota"
        assert server.modulo_oculto_de_ruta("/vehiculos-x") is None
    finally:
        server.MODULOS_OCULTOS = set()


def test_oculto_saca_su_seccion_de_configuracion(client, admin, ocultos):
    def secciones():
        return [s["seccion"] for s in client.get("/api/configuracion", headers=admin).json()["secciones"]]
    ocultos()
    assert "laboratorio" in secciones()
    ocultos("laboratorio")
    assert "laboratorio" not in secciones()
    r = client.put("/api/configuracion/laboratorio", headers=admin, json={"valores": {"laboratorio.margen": 0.4}})
    assert r.status_code == 404
