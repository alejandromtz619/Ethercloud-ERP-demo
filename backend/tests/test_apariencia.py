"""
Apariencia de la instancia (Configuración › Marca y nombres): colores de la empresa y cómo se llama la
categoría de un producto ("Sector" en una tienda). Se leen sin sesión para que el login ya salga con la marca.

    pytest backend/tests/test_apariencia.py
"""
import pytest

CLAVES = ("apariencia.color_primario", "apariencia.color_menu", "apariencia.nombre_categoria",
          "apariencia.nombre_categorias", "apariencia.genero_categoria")


@pytest.fixture
def restaurar(client, admin):
    yield
    client.put("/api/configuracion/apariencia", headers=admin, json={"valores": {
        "apariencia.color_primario": "", "apariencia.color_menu": "", "apariencia.nombre_categoria": "Categoría",
        "apariencia.nombre_categorias": "Categorías", "apariencia.genero_categoria": "f"}})


def test_por_defecto(client):
    r = client.get("/api/empresas/1/publico")  # sin sesión
    assert r.status_code == 200
    assert r.json()["apariencia"] == {"color_primario": "", "color_menu": "", "nombre_categoria": "Categoría",
                                      "nombre_categorias": "Categorías", "genero_categoria": "f"}


def test_la_seccion_aparece_en_configuracion(client, admin):
    secciones = {s["seccion"]: s for s in client.get("/api/configuracion", headers=admin).json()["secciones"]}
    assert "apariencia" in secciones
    tipos = {c["clave"]: c["tipo"] for c in secciones["apariencia"]["campos"]}
    assert tipos["apariencia.color_primario"] == "color"
    assert set(tipos) == set(CLAVES)


def test_guardar_marca_y_nombres(client, admin, restaurar):
    r = client.put("/api/configuracion/apariencia", headers=admin, json={"valores": {
        "apariencia.color_primario": "ed1c24", "apariencia.color_menu": "#1d1c63",
        "apariencia.nombre_categoria": "Sector", "apariencia.nombre_categorias": "Sectores",
        "apariencia.genero_categoria": "m"}})
    assert r.status_code == 200, r.text
    ap = client.get("/api/empresas/1/publico").json()["apariencia"]
    assert ap == {"color_primario": "#ED1C24", "color_menu": "#1D1C63", "nombre_categoria": "Sector",
                  "nombre_categorias": "Sectores", "genero_categoria": "m"}


@pytest.mark.parametrize("clave,valor", [
    ("apariencia.color_primario", "rojo"),
    ("apariencia.color_menu", "#12345"),
    ("apariencia.nombre_categoria", "X"),
    ("apariencia.genero_categoria", "n"),
])
def test_valores_invalidos(client, admin, clave, valor):
    r = client.put("/api/configuracion/apariencia", headers=admin, json={"valores": {clave: valor}})
    assert r.status_code == 422


def test_lo_publico_es_solo_la_apariencia(client):
    datos = client.get("/api/empresas/1/publico").json()
    assert set(datos) == {"id", "nombre", "logo_url", "apariencia"}
    assert all(not k.startswith(("fe", "api", "integracion")) for k in datos["apariencia"])
