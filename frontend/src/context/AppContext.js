import React, { createContext, useContext, useState, useEffect, useCallback, useMemo, useRef } from 'react';

// Sin REACT_APP_BACKEND_URL la API está en el mismo dominio (/api): el mismo build sirve para todas las
// instancias (Coolify enruta /api al backend). La variable queda para desarrollo e instancias viejas.
const BACKEND_URL = (process.env.REACT_APP_BACKEND_URL || '').replace(/\/+$/, '');
const API_URL = `${BACKEND_URL}/api`;

const AppContext = createContext(null);

export const useApp = () => {
  const context = useContext(AppContext);
  if (!context) throw new Error('useApp must be used within AppProvider');
  return context;
};

// Map de permisos requeridos por ruta
const ROUTE_PERMISSIONS = {
  '/dashboard': 'dashboard.ver',
  '/ventas': 'ventas.crear',
  '/delivery': 'delivery.ver',
  '/laboratorio': 'laboratorio.ver',
  '/productos': 'productos.ver',
  '/marcas': 'productos.ver',
  '/categorias': 'productos.ver',
  '/proveedores': 'proveedores.ver',
  '/compras': 'compras.ver',
  '/seriales': 'seriales.ver',
  '/importar': 'importar.usar',
  '/recibos': 'recibos.ver',
  '/libro-ventas': ['libro_ventas.ver', 'reportes.ver'],
  '/remisiones': ['remisiones.ver', 'remisiones.crear'],
  '/notas-credito': ['notas_credito.ver', 'notas_credito.crear'],
  '/clientes': 'clientes.ver',
  '/funcionarios': 'funcionarios.ver',
  '/stock': 'stock.ver',
  '/flota': 'flota.ver',
  '/facturas': 'facturas.ver',
  // Los mismos permisos que emitir la factura electrónica de una venta (backend/fiscal/rutas.py, EMITIR)
  '/documentos-electronicos': ['facturas.ver', 'ventas.crear', 'ventas.ver', 'ventas.ver_historial'],
  '/usuarios': 'usuarios.ver',
  '/permisos': 'usuarios.gestionar',
  '/sistema': 'sistema.configurar',
  '/configuracion': ['sistema.configurar', 'sistema.integraciones'],
  '/historial-ventas': 'ventas.ver_historial',
  '/reportes': 'reportes.ver',
  '/bi': 'bi.ver',
  '/gastos': 'gastos.ver',
  '/presupuestos': 'presupuestos.ver',
};

// Apariencia de la instancia (Configuración › Marca y nombres). Es pública: el login ya sale con la marca.
const APARIENCIA_DEFECTO = {
  color_primario: '', color_menu: '', nombre_categoria: 'Categoría', nombre_categorias: 'Categorías', genero_categoria: 'f',
};

// "#ED1C24" -> "358 85% 52%" (el formato de las variables de color de index.css)
const hexAHsl = (hex) => {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => v / 255);
  const max = Math.max(r, g, b); const min = Math.min(r, g, b); const l = (max + min) / 2;
  let h = 0; let sat = 0;
  if (max !== min) {
    const d = max - min;
    sat = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    h /= 6;
  }
  return `${(h * 360).toFixed(1)} ${(sat * 100).toFixed(1)}% ${(l * 100).toFixed(1)}%`;
};

// Texto blanco o negro según lo claro que sea el color de fondo (luminancia relativa)
const textoSobre = (hex) => {
  const n = parseInt(hex.slice(1), 16);
  const lin = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
  const lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
  return lum > 0.4 ? '0 0% 9%' : '0 0% 100%';
};

// Decode JWT payload without verification (for client-side expiration check)
const decodeTokenPayload = (token) => {
  try {
    const base64Url = token.split('.')[1];
    const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
    const jsonPayload = decodeURIComponent(
      atob(base64).split('').map(c => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2)).join('')
    );
    return JSON.parse(jsonPayload);
  } catch {
    return null;
  }
};

// Check if a JWT token is expired client-side
const isTokenExpired = (token) => {
  if (!token) return true;
  const payload = decodeTokenPayload(token);
  if (!payload || !payload.exp) return true;
  // Token expired if exp is in the past (with 30s buffer)
  return (payload.exp * 1000) < (Date.now() - 30000);
};

export const AppProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [empresa, setEmpresa] = useState(null);
  const [userPermisos, setUserPermisos] = useState([]);
  const [token, setToken] = useState(() => {
    const stored = localStorage.getItem('token');
    // Immediately discard expired tokens on init
    if (stored && isTokenExpired(stored)) {
      localStorage.removeItem('token');
      localStorage.removeItem('user');
      localStorage.removeItem('userPermisos');
      return null;
    }
    return stored;
  });
  // Token cuya sesion ya esta completamente cargada. Evita que checkAuth repita
  // las peticiones que login() acaba de hacer al fijar el token.
  const tokenCargadoRef = useRef(null);
  const [theme, setTheme] = useState(localStorage.getItem('theme') || 'light');
  // Marca de la instancia: nombre y apariencia públicos (GET /empresas/1/publico; una empresa por instancia)
  const [marca, setMarca] = useState({ nombre: null, logo_url: null, apariencia: APARIENCIA_DEFECTO });
  // Con `nueva` (lo que se acaba de guardar en Configuración) se aplica sin volver a pedirla: con varios
  // procesos de API, otro podría responder todavía con lo anterior (caché de 30 s)
  const recargarMarca = useCallback(async (nueva) => {
    if (nueva) {
      setMarca((m) => ({ ...m, apariencia: { ...m.apariencia, ...nueva } }));
      return;
    }
    try {
      const res = await fetch(`${API_URL}/empresas/1/publico`);
      if (!res.ok) return;
      const data = await res.json();
      setMarca({ nombre: data.nombre, logo_url: data.logo_url, apariencia: { ...APARIENCIA_DEFECTO, ...(data.apariencia || {}) } });
    } catch (_) { /* sin marca: colores y nombres de siempre */ }
  }, []);
  useEffect(() => { recargarMarca(); }, [recargarMarca]);
  const apariencia = marca.apariencia;

  // Color: el que eligió la persona en Sistema; si no eligió, el de la empresa ("marca") o el azul de siempre
  const [colorElegido, setColorElegido] = useState(() => localStorage.getItem('primaryColor'));
  const primaryColor = colorElegido && !(colorElegido === 'marca' && !apariencia.color_primario)
    ? colorElegido
    : (apariencia.color_primario ? 'marca' : 'blue');
  const setPrimaryColor = useCallback((color) => {
    localStorage.setItem('primaryColor', color);
    setColorElegido(color);
  }, []);
  const [loading, setLoading] = useState(true);

  // Apply theme
  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    localStorage.setItem('theme', theme);
  }, [theme]);

  // Apply primary color
  useEffect(() => {
    document.documentElement.setAttribute('data-theme-color', primaryColor);
  }, [primaryColor]);

  // Colores de la empresa como variables CSS (las usa el tema "marca" de index.css)
  useEffect(() => {
    const raiz = document.documentElement.style;
    if (apariencia.color_primario) {
      raiz.setProperty('--marca-primary', hexAHsl(apariencia.color_primario));
      raiz.setProperty('--marca-primary-foreground', textoSobre(apariencia.color_primario));
    } else {
      raiz.removeProperty('--marca-primary');
      raiz.removeProperty('--marca-primary-foreground');
    }
  }, [apariencia.color_primario]);

  // Título de la pestaña con el nombre de la empresa
  const nombreEmpresa = empresa?.nombre || marca.nombre;
  useEffect(() => {
    document.title = nombreEmpresa ? `${nombreEmpresa} · ERP` : 'Ethercloud ERP';
  }, [nombreEmpresa]);

  // Cómo se llama la categoría de un producto en esta instancia ("Sector" en una tienda), con su género
  const etiquetas = useMemo(() => {
    const m = apariencia.genero_categoria === 'm';
    const categoria = apariencia.nombre_categoria;
    const categorias = apariencia.nombre_categorias;
    return {
      categoria, categorias,
      categoriaMin: categoria.toLowerCase(), categoriasMin: categorias.toLowerCase(),
      nueva: m ? 'Nuevo' : 'Nueva', todas: m ? 'Todos los' : 'Todas las', esta: m ? 'este' : 'esta',
      creada: m ? 'creado' : 'creada', actualizada: m ? 'actualizado' : 'actualizada', eliminada: m ? 'eliminado' : 'eliminada',
      registradas: m ? 'registrados' : 'registradas',
      dela: m ? 'del' : 'de la',
      la: m ? 'el' : 'la',
    };
  }, [apariencia]);

  const logout = useCallback(() => {
    tokenCargadoRef.current = null;
    setToken(null);
    setUser(null);
    setEmpresa(null);
    setUserPermisos([]);
    localStorage.removeItem('token');
    localStorage.removeItem('user');
    localStorage.removeItem('userPermisos');
  }, []);

  // Fetch user permissions when user changes
  const fetchUserPermisos = useCallback(async (userId, authToken) => {
    try {
      const res = await fetch(`${API_URL}/usuarios/${userId}/permisos`, {
        headers: { 'Authorization': `Bearer ${authToken}` }
      });
      if (res.ok) {
        const permisos = await res.json();
        setUserPermisos(permisos.map(p => p.clave));
        localStorage.setItem('userPermisos', JSON.stringify(permisos.map(p => p.clave)));
      } else if (res.status === 401) {
        // Token rejected by backend
        logout();
      }
    } catch (e) {
      console.error('Failed to fetch user permissions:', e);
    }
  }, [logout]);

  // Check auth on mount - validate token against backend
  useEffect(() => {
    const checkAuth = async () => {
      if (token) {
        // login() ya cargo la sesion de este token; no repetir las peticiones
        if (tokenCargadoRef.current === token) {
          setLoading(false);
          return;
        }

        // Client-side expiration check first
        if (isTokenExpired(token)) {
          console.info('Token expirado, cerrando sesión.');
          logout();
          setLoading(false);
          return;
        }

        try {
          // Validate token against backend /auth/me
          const meRes = await fetch(`${API_URL}/auth/me`, {
            headers: { 'Authorization': `Bearer ${token}` }
          });

          if (!meRes.ok) {
            console.info('Sesión inválida o expirada (backend rechazó el token).');
            logout();
            setLoading(false);
            return;
          }

          const userData = await meRes.json();
          setUser(userData);
          localStorage.setItem('user', JSON.stringify(userData));

          // Load cached permissions temporarily, then refresh
          const cachedPermisos = JSON.parse(localStorage.getItem('userPermisos') || '[]');
          setUserPermisos(cachedPermisos);

          // Empresa y permisos no dependen entre si: en paralelo en vez de en cascada
          const [empresaRes] = await Promise.all([
            fetch(`${API_URL}/empresas/${userData.empresa_id}`, {
              headers: { 'Authorization': `Bearer ${token}` }
            }),
            fetchUserPermisos(userData.id, token),
          ]);
          if (empresaRes.ok) {
            const empresaData = await empresaRes.json();
            setEmpresa(empresaData);
          }

          tokenCargadoRef.current = token;
        } catch (e) {
          console.error('Auth check failed:', e);
          logout();
        }
      }
      setLoading(false);
    };
    checkAuth();
  }, [token, logout, fetchUserPermisos]);

  // Periodic token expiration check (every 60 seconds)
  useEffect(() => {
    if (!token) return;

    const interval = setInterval(() => {
      if (isTokenExpired(token)) {
        console.info('Sesión expirada. Requiere nuevo inicio de sesión.');
        logout();
      }
    }, 60000); // Check every minute

    return () => clearInterval(interval);
  }, [token, logout]);

  const login = useCallback(async (email, password) => {
    const res = await fetch(`${API_URL}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password })
    });

    if (!res.ok) {
      const error = await res.json();
      throw new Error(error.detail || 'Error de autenticación');
    }

    const data = await res.json();
    localStorage.setItem('token', data.access_token);
    localStorage.setItem('user', JSON.stringify(data.usuario));

    // Empresa y permisos en paralelo, antes de fijar el token: asi checkAuth ve
    // la sesion ya cargada y no vuelve a pedir /auth/me, /empresas ni /permisos.
    const [empresaRes] = await Promise.all([
      fetch(`${API_URL}/empresas/${data.usuario.empresa_id}`, {
        headers: { 'Authorization': `Bearer ${data.access_token}` }
      }),
      fetchUserPermisos(data.usuario.id, data.access_token),
    ]);
    if (empresaRes.ok) {
      setEmpresa(await empresaRes.json());
    }

    tokenCargadoRef.current = data.access_token;
    setUser(data.usuario);
    setToken(data.access_token);

    return data;
  }, [fetchUserPermisos]);

  const api = useCallback(async (endpoint, options = {}) => {
    // options va primero: si trae su propio `headers`, no debe pisar el Authorization
    const config = {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(token && { 'Authorization': `Bearer ${token}` }),
        ...options.headers
      }
    };
    
    try {
      const res = await fetch(`${API_URL}${endpoint}`, config);
      
      if (!res.ok) {
        // Try to extract detailed error message
        let errorMessage = 'Error en la solicitud';
        try {
          const error = await res.json();
          errorMessage = error.detail || error.message || errorMessage;
        } catch (e) {
          // If response is not JSON, use status-based messages
          if (res.status === 400) {
            errorMessage = 'Datos inv\u00e1lidos en la solicitud';
          } else if (res.status === 401) {
            errorMessage = 'Sesi\u00f3n expirada. Por favor inicie sesi\u00f3n nuevamente';
            logout();
          } else if (res.status === 403) {
            errorMessage = 'No tiene permisos para realizar esta acci\u00f3n';
          } else if (res.status === 404) {
            errorMessage = 'Recurso no encontrado';
          } else if (res.status === 409) {
            errorMessage = 'Conflicto: el recurso ya existe o tiene dependencias';
          } else if (res.status === 422) {
            errorMessage = 'Error de validaci\u00f3n de datos';
          } else if (res.status >= 500) {
            errorMessage = 'Error del servidor. Contacte al administrador.';
          } else {
            errorMessage = `Error ${res.status}: ${res.statusText}`;
          }
        }
        throw new Error(errorMessage);
      }
      
      // 204 No Content — no body to parse
      if (res.status === 204) return null;
      return await res.json();
    } catch (error) {
      // Network errors or fetch failures
      if (error.name === 'TypeError' || error.message.includes('Failed to fetch')) {
        throw new Error('Error de conexi\u00f3n. Verifique su internet e int\u00e9ntelo nuevamente.');
      }
      // Re-throw our custom errors
      throw error;
    }
  }, [token, logout]);

  // Check if user has a specific permission
  const hasPermission = useCallback((permiso) => {
    if (!permiso) return true; // null permission means everyone can access
    if (!user) return false;
    // Admin role has all permissions
    if (['ADMIN', 'Administrador'].includes(user.rol?.nombre) || user.rol_id === 1) return true;
    return userPermisos.includes(permiso);
  }, [user, userPermisos]);

  // Check if user can access a route
  const canAccessRoute = useCallback((path) => {
    const requiredPermission = ROUTE_PERMISSIONS[path];
    // Una lista: alcanza con tener alguno
    if (Array.isArray(requiredPermission)) return requiredPermission.some((p) => hasPermission(p));
    return hasPermission(requiredPermission);
  }, [hasPermission]);

  // Memoizado: sin esto cada render del provider crea un objeto nuevo y obliga a
  // re-renderizar a todos los consumidores del contexto.
  const value = useMemo(() => ({
    user,
    empresa,
    setEmpresa,
    token,
    theme,
    primaryColor,
    loading,
    userPermisos,
    login,
    logout,
    setTheme,
    setPrimaryColor,
    api,
    API_URL,
    hasPermission,
    canAccessRoute,
    ROUTE_PERMISSIONS,
    apariencia,
    etiquetas,
    recargarMarca,
  }), [
    user, empresa, token, theme, primaryColor, loading, userPermisos,
    login, logout, api, hasPermission, canAccessRoute, setPrimaryColor, apariencia, etiquetas, recargarMarca
  ]);

  return (
    <AppContext.Provider value={value}>
      {children}
    </AppContext.Provider>
  );
};

export default AppContext;
