const BACKEND_URL = (process.env.REACT_APP_BACKEND_URL || '').replace(/\/+$/, '');

/**
 * Resuelve la URL de una imagen guardada en el sistema.
 *
 * El backend guarda los ficheros subidos como "/uploads/productos/x.jpg" y los sirve en dos lugares:
 * - Mismo dominio (sin REACT_APP_BACKEND_URL, lo recomendado): el proxy sólo manda /api al backend,
 *   así que se piden en /api/uploads/... (en /uploads/... respondería el frontend).
 * - Backend en otro dominio (instancias viejas): en ese dominio, /uploads/...
 * Las URLs externas (http/https) y los data: se devuelven sin tocar.
 */
export const resolverImagenUrl = (url) => {
  if (!url) return url;
  if (url.startsWith('/uploads/')) return BACKEND_URL ? `${BACKEND_URL}${url}` : `/api${url}`;
  return url;
};

export default resolverImagenUrl;
