import { useEffect, useState } from 'react';
import { useApp } from '../context/AppContext';

// Módulos de la instancia (GET /api/sistema/modulos). Se piden una vez por sesión. Dos clases:
// - opcionales (MODULOS: fe, crm, compras, seriales, recibos, remisiones, importar): sólo si están en true.
// - de la base (laboratorio, delivery, funcionarios, flota): salvo que la instancia los oculte
//   (MODULOS_OCULTOS) y vengan en false. Mientras no llegó la respuesta, se muestran.
let pedido = null;

export function useModulos() {
  const { api, token } = useApp();
  const [modulos, setModulos] = useState({});
  useEffect(() => {
    if (!token) return undefined;
    let vigente = true;
    // Si falla, { error: true }: cuenta como respuesta (los de la base quedan prendidos) para no
    // dejar esperando a las pantallas que aguardan los módulos
    pedido = pedido || api('/sistema/modulos').catch(() => { pedido = null; return { error: true }; });
    pedido.then((m) => vigente && setModulos(m || {}));
    return () => { vigente = false; };
  }, [api, token]);
  return modulos;
}

/** ¿Ya llegó la respuesta de /sistema/modulos? (antes, `modulos` es {}) */
export const modulosCargados = (modulos) => !!modulos && Object.keys(modulos).length > 0;

/** ¿Un módulo de la base sigue prendido? (true hasta que la instancia diga que está oculto) */
export const moduloBaseActivo = (modulos, nombre) => modulos?.[nombre] !== false;

/** Para listas de menú: `modulo` = opcional que tiene que estar prendido; `ocultable` = de la base. */
export const visibleEnInstancia = (item, modulos) =>
  (!item.modulo || modulos?.[item.modulo] === true) && (!item.ocultable || moduloBaseActivo(modulos, item.ocultable));
