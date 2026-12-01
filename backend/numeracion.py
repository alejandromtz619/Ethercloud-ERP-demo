"""
Numeración de los documentos impresos y de los internos (no electrónicos).

- Preimpresos con timbrado (factura, nota de crédito, remisión): el número sigue al talonario de la
  imprenta autorizada por la SET, con el formato 001-001-0004984 (establecimiento, punto de expedición y
  número). El timbrado vigente se carga en Configuración › Timbrado y numeración.
- Internos (nota de pedido, recibo): un número correlativo simple.

Los contadores van en secuencias_documento (la misma tabla que la factura electrónica, con un ambiente
propio: PREIMPRESO o INTERNO) y se toman con UPDATE ... RETURNING: la fila queda bloqueada hasta el commit,
así dos cajas a la vez nunca reciben el mismo número.

Cada tipo de documento registra (registrar_tipo) cómo averiguar el número más alto ya usado: al cargar a
mano el último número (por ejemplo, al migrar desde otro sistema) no se puede bajar de ahí, porque se
repetirían números.
"""
from dataclasses import dataclass
from datetime import date
from typing import Awaitable, Callable, Optional

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

import configuracion
from models import SecuenciaDocumento

PREIMPRESO = "PREIMPRESO"
INTERNO = "INTERNO"


class SinTimbrado(Exception):
    """No hay timbrado cargado: el documento se imprime como antes (sin numeración fiscal)."""


class TimbradoNoVigente(ValueError):
    """El timbrado venció o todavía no empieza."""


class NumeroInvalido(ValueError):
    """El último número que se quiere cargar repetiría números ya usados."""


@dataclass(frozen=True)
class TipoDocumento:
    clave: str
    etiqueta: str
    ambiente: str
    codigo: int                                    # tipo_documento en secuencias_documento (1 = factura, como SIFEN)
    # número más alto ya usado por un documento (prefijo "001-001-" en los preimpresos; "" en los internos)
    usado: Callable[[AsyncSession, int, str], Awaitable[int]]
    # valor con el que arranca la secuencia la primera vez (p. ej. continuar desde los id de venta)
    inicial: Optional[Callable[[AsyncSession, int], Awaitable[int]]] = None
    modulo: Optional[str] = None                   # sólo se muestra si la instancia tiene el módulo


TIPOS: dict = {}


def registrar_tipo(tipo: TipoDocumento) -> None:
    TIPOS[tipo.clave] = tipo


# ------------------------------------------------------------------ timbrado

async def timbrado() -> Optional[dict]:
    """El timbrado cargado en Configuración, o None si no hay. Se lee de la base, sin la caché de 30 s de
    configuracion.py: con varios procesos, uno podría seguir numerando con el timbrado anterior."""
    configuracion.invalidar_cache()
    numero = await configuracion.obtener("timbrado.numero")
    if not numero:
        return None
    return {"numero": numero,
            "vigencia_desde": await configuracion.obtener("timbrado.vigencia_desde") or None,
            "vigencia_hasta": await configuracion.obtener("timbrado.vigencia_hasta") or None,
            "establecimiento": await configuracion.obtener("timbrado.establecimiento"),
            "punto": await configuracion.obtener("timbrado.punto")}


async def timbrado_vigente(hoy: date) -> dict:
    """El timbrado para emitir hoy. SinTimbrado si no hay; TimbradoNoVigente si está fuera de fecha."""
    t = await timbrado()
    if t is None:
        raise SinTimbrado()
    if t["vigencia_hasta"] and hoy > date.fromisoformat(t["vigencia_hasta"]):
        raise TimbradoNoVigente(f"El timbrado {t['numero']} venció el {_fecha(t['vigencia_hasta'])}: "
                                f"cargá el nuevo en Configuración › Timbrado y numeración")
    if t["vigencia_desde"] and hoy < date.fromisoformat(t["vigencia_desde"]):
        raise TimbradoNoVigente(f"El timbrado {t['numero']} rige desde el {_fecha(t['vigencia_desde'])}")
    return t


def _fecha(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def formatear(establecimiento: str, punto: str, numero: int) -> str:
    return f"{establecimiento}-{punto}-{numero:07d}"


async def _serie(tipo: TipoDocumento, hoy: Optional[date] = None, exigir_vigente: bool = True) -> tuple:
    """(establecimiento, punto, timbrado) de la serie del tipo. Los internos no tienen timbrado."""
    if tipo.ambiente == INTERNO:
        return "000", "000", None
    t = await timbrado_vigente(hoy or date.today()) if exigir_vigente else await timbrado()
    if t is None:
        raise SinTimbrado()
    return t["establecimiento"], t["punto"], t


# ------------------------------------------------------------------ contadores

def _filtro(empresa_id: int, tipo: TipoDocumento, establecimiento: str, punto: str):
    return (SecuenciaDocumento.empresa_id == empresa_id, SecuenciaDocumento.ambiente == tipo.ambiente,
            SecuenciaDocumento.tipo_documento == tipo.codigo, SecuenciaDocumento.establecimiento == establecimiento,
            SecuenciaDocumento.punto == punto)


async def _asegurar(db: AsyncSession, empresa_id: int, tipo: TipoDocumento, establecimiento: str, punto: str) -> None:
    """Crea la secuencia la primera vez, con su valor inicial; si otra caja la crea a la vez, se usa la suya."""
    if await db.scalar(select(SecuenciaDocumento.id).where(*_filtro(empresa_id, tipo, establecimiento, punto))):
        return
    inicial = max(await tipo.inicial(db, empresa_id) if tipo.inicial else 0,
                  await tipo.usado(db, empresa_id, _prefijo(tipo, establecimiento, punto)))
    try:
        async with db.begin_nested():
            db.add(SecuenciaDocumento(empresa_id=empresa_id, ambiente=tipo.ambiente, tipo_documento=tipo.codigo,
                                      establecimiento=establecimiento, punto=punto, ultimo_numero=inicial))
    except IntegrityError:
        pass


def _prefijo(tipo: TipoDocumento, establecimiento: str, punto: str) -> str:
    return "" if tipo.ambiente == INTERNO else f"{establecimiento}-{punto}-"


async def _ultimo(db: AsyncSession, empresa_id: int, tipo: TipoDocumento, establecimiento: str, punto: str) -> int:
    await _asegurar(db, empresa_id, tipo, establecimiento, punto)
    return await db.scalar(select(SecuenciaDocumento.ultimo_numero).where(*_filtro(empresa_id, tipo, establecimiento, punto)))


async def siguiente(db: AsyncSession, empresa_id: int, clave: str, hoy: Optional[date] = None) -> dict:
    """Toma el número siguiente (queda reservado al hacer commit). Devuelve numero (int), texto
    (001-001-0004984 en los preimpresos, el número en los internos) y timbrado (o None)."""
    tipo = TIPOS[clave]
    establecimiento, punto, t = await _serie(tipo, hoy)
    await _asegurar(db, empresa_id, tipo, establecimiento, punto)
    numero = (await db.execute(
        update(SecuenciaDocumento).where(*_filtro(empresa_id, tipo, establecimiento, punto))
        .values(ultimo_numero=SecuenciaDocumento.ultimo_numero + 1)
        .returning(SecuenciaDocumento.ultimo_numero)
        .execution_options(synchronize_session=False))).scalar_one()
    texto = str(numero) if tipo.ambiente == INTERNO else formatear(establecimiento, punto, numero)
    return {"numero": numero, "texto": texto, "timbrado": t["numero"] if t else None}


async def proximo(db: AsyncSession, empresa_id: int, clave: str) -> Optional[str]:
    """El número que va a tocar (sin reservarlo), o None si el tipo necesita timbrado y no hay."""
    tipo = TIPOS[clave]
    try:
        establecimiento, punto, _ = await _serie(tipo, exigir_vigente=False)
    except SinTimbrado:
        return None
    numero = await _ultimo(db, empresa_id, tipo, establecimiento, punto) + 1
    return str(numero) if tipo.ambiente == INTERNO else formatear(establecimiento, punto, numero)


async def estado(db: AsyncSession, empresa_id: int, visible: Callable[[str], bool]) -> dict:
    """Para la pantalla: timbrado y, por tipo de documento, el último número usado y el próximo."""
    t = await timbrado()
    tipos = []
    for tipo in TIPOS.values():
        if tipo.modulo and not visible(tipo.modulo):
            continue
        fila = {"clave": tipo.clave, "etiqueta": tipo.etiqueta, "con_timbrado": tipo.ambiente == PREIMPRESO,
                "ultimo": None, "proximo": None, "minimo": None}
        if tipo.ambiente == INTERNO or t:
            establecimiento, punto, _ = await _serie(tipo, exigir_vigente=False)
            fila["ultimo"] = await _ultimo(db, empresa_id, tipo, establecimiento, punto)
            fila["minimo"] = await tipo.usado(db, empresa_id, _prefijo(tipo, establecimiento, punto))
            fila["proximo"] = await proximo(db, empresa_id, tipo.clave)
        tipos.append(fila)
    await db.commit()  # _asegurar pudo crear secuencias
    return {"timbrado": t, "tipos": tipos}


async def fijar_ultimo(db: AsyncSession, empresa_id: int, clave: str, ultimo: int) -> tuple:
    """Carga a mano el último número usado (el próximo documento lleva el siguiente). No deja bajar del
    más alto ya usado. Devuelve (anterior, nuevo). Hace commit."""
    tipo = TIPOS[clave]
    establecimiento, punto, _ = await _serie(tipo, exigir_vigente=False)
    if ultimo < 0 or ultimo > 9_999_999:
        raise NumeroInvalido("El número debe estar entre 0 y 9.999.999")
    usado = await tipo.usado(db, empresa_id, _prefijo(tipo, establecimiento, punto))
    if ultimo < usado:
        raise NumeroInvalido(f"Ya hay {tipo.etiqueta.lower()} con el número {usado}: el último no puede ser menor")
    anterior = await _ultimo(db, empresa_id, tipo, establecimiento, punto)
    await db.execute(update(SecuenciaDocumento).where(*_filtro(empresa_id, tipo, establecimiento, punto))
                     .values(ultimo_numero=ultimo).execution_options(synchronize_session=False))
    await db.commit()
    return anterior, ultimo


async def avanzar_hasta(db: AsyncSession, empresa_id: int, clave: str, numero: int) -> None:
    """Un documento interno se guardó con un número cargado a mano (p. ej. el código de cliente del sistema
    anterior): si la secuencia quedó atrás, la adelanta, así el próximo automático no lo repite. Sin commit."""
    tipo = TIPOS[clave]
    establecimiento, punto, _ = await _serie(tipo, exigir_vigente=False)
    await _asegurar(db, empresa_id, tipo, establecimiento, punto)
    await db.execute(update(SecuenciaDocumento)
                     .where(*_filtro(empresa_id, tipo, establecimiento, punto), SecuenciaDocumento.ultimo_numero < numero)
                     .values(ultimo_numero=numero).execution_options(synchronize_session=False))
