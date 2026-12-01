import React, { lazy, Suspense } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AppProvider, useApp } from './context/AppContext';
import { Toaster } from './components/ui/sonner';
import Layout from './components/Layout';
import { useModulos, moduloBaseActivo, modulosCargados } from './lib/modulos';
import './App.css';

// Login y Home van en el bundle inicial: son la primera pantalla y partirlas
// solo anadiria una ida y vuelta mas antes de poder entrar.
import Login from './pages/Login';
import Alta from './pages/Alta';
import Home from './pages/Home';

// El resto de paginas se cargan bajo demanda. Antes las 22 viajaban en un unico
// bundle de 1,38 MB que habia que descargar y parsear antes de pintar el login.
const Dashboard = lazy(() => import('./pages/Dashboard'));
const Ventas = lazy(() => import('./pages/Ventas'));
const Delivery = lazy(() => import('./pages/Delivery'));
const Laboratorio = lazy(() => import('./pages/Laboratorio'));
const Productos = lazy(() => import('./pages/Productos'));
const Proveedores = lazy(() => import('./pages/Proveedores'));
const Compras = lazy(() => import('./pages/Compras'));
const Seriales = lazy(() => import('./pages/Seriales'));
const Importar = lazy(() => import('./pages/Importar'));
const Recibos = lazy(() => import('./pages/Recibos'));
const NotasCredito = lazy(() => import('./pages/NotasCredito'));
const LibroVentas = lazy(() => import('./pages/LibroVentas'));
const Remisiones = lazy(() => import('./pages/Remisiones'));
const Clientes = lazy(() => import('./pages/Clientes'));
const Funcionarios = lazy(() => import('./pages/Funcionarios'));
const Stock = lazy(() => import('./pages/Stock'));
const Flota = lazy(() => import('./pages/Flota'));
const Facturas = lazy(() => import('./pages/Facturas'));
const DocumentosElectronicos = lazy(() => import('./pages/DocumentosElectronicos'));
const Usuarios = lazy(() => import('./pages/Usuarios'));
const Sistema = lazy(() => import('./pages/Sistema'));
const Configuracion = lazy(() => import('./pages/Configuracion'));
const Marcas = lazy(() => import('./pages/Marcas'));
const Categorias = lazy(() => import('./pages/Categorias'));
const Permisos = lazy(() => import('./pages/Permisos'));
const HistorialVentas = lazy(() => import('./pages/HistorialVentas'));
const Reportes = lazy(() => import('./pages/Reportes'));
const Gastos = lazy(() => import('./pages/Gastos'));
const BusinessIntelligence = lazy(() => import('./pages/BusinessIntelligence'));
const Presupuestos = lazy(() => import('./pages/Presupuestos'));

const PantallaCarga = () => (
  <div className="min-h-screen flex items-center justify-center bg-background">
    <div className="animate-spin h-8 w-8 border-4 border-primary border-t-transparent rounded-full" />
  </div>
);


// Protected Route Component
// ocultable: módulo de la base (delivery, laboratorio...) que la instancia puede ocultar (MODULOS_OCULTOS)
// ocultable: módulo de la base que la instancia puede ocultar; modulo: opcional que tiene que estar prendido
const ProtectedRoute = ({ children, permission, ocultable, modulo }) => {
  const { user, loading, hasPermission } = useApp();
  const modulos = useModulos();
  
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <div className="animate-spin h-8 w-8 border-4 border-primary border-t-transparent rounded-full" />
      </div>
    );
  }
  
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  
  // Validar permiso si se especifica
  if (permission) {
    // Si permission es array, verificar si tiene al menos uno
    if (Array.isArray(permission)) {
      const hasAnyPermission = permission.some(perm => hasPermission(perm));
      if (!hasAnyPermission) {
        return <Navigate to="/home" replace />;
      }
    } else {
      // Si es string, verificar ese permiso
      if (!hasPermission(permission)) {
        return <Navigate to="/home" replace />;
      }
    }
  }
  
  if (ocultable && !moduloBaseActivo(modulos, ocultable)) {
    return <Navigate to="/home" replace />;
  }

  if (modulo) {
    // hasta saber qué módulos tiene la instancia, se espera (si no, se echaría a todos al inicio)
    if (!modulosCargados(modulos)) return null;
    if (modulos[modulo] !== true) return <Navigate to="/home" replace />;
  }

  return children;
};

// Routes with Layout
const AppRoutes = () => {
  const { user } = useApp();
  
  return (
    <Routes>
      {/* Public Routes */}
      {/* Con sesión (recién hecha el alta) sigue en Configuración: logo, facturación electrónica... */}
      <Route path="/alta" element={user ? <Navigate to="/configuracion" replace /> : <Alta />} />
      <Route 
        path="/login" 
        element={user ? <Navigate to="/home" replace /> : <Login />} 
      />
      
      {/* Protected Routes */}
      <Route 
        path="/home" 
        element={
          <ProtectedRoute>
            <Home />
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/dashboard" 
        element={
          <ProtectedRoute permission="dashboard.ver">
            <Layout>
              <Dashboard />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/ventas" 
        element={
          <ProtectedRoute permission={['ventas.crear', 'ventas.ver']}>
            <Layout>
              <Ventas />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/delivery" 
        element={
          <ProtectedRoute permission="delivery.ver" ocultable="delivery">
            <Layout>
              <Delivery />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/historial-ventas" 
        element={
          <ProtectedRoute permission="ventas.ver_historial">
            <Layout>
              <HistorialVentas />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/laboratorio" 
        element={
          <ProtectedRoute permission="laboratorio.ver" ocultable="laboratorio">
            <Layout>
              <Laboratorio />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/productos" 
        element={
          <ProtectedRoute permission="productos.ver">
            <Layout>
              <Productos />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route
        path="/presupuestos"
        element={
          <ProtectedRoute permission="presupuestos.ver">
            <Layout>
              <Presupuestos />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/proveedores"
        element={
          <ProtectedRoute permission="proveedores.ver">
            <Layout>
              <Proveedores />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route
        path="/compras"
        element={
          <ProtectedRoute permission="compras.ver" modulo="compras">
            <Layout>
              <Compras />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/remisiones"
        element={
          <ProtectedRoute permission={['remisiones.ver', 'remisiones.crear']} modulo="remisiones">
            <Layout>
              <Remisiones />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/libro-ventas"
        element={
          <ProtectedRoute permission={['libro_ventas.ver', 'reportes.ver']}>
            <Layout>
              <LibroVentas />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/notas-credito"
        element={
          <ProtectedRoute permission={['notas_credito.ver', 'notas_credito.crear']} modulo="recibos">
            <Layout>
              <NotasCredito />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/recibos"
        element={
          <ProtectedRoute permission="recibos.ver" modulo="recibos">
            <Layout>
              <Recibos />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/importar"
        element={
          <ProtectedRoute permission="importar.usar" modulo="importar">
            <Layout>
              <Importar />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/seriales"
        element={
          <ProtectedRoute permission="seriales.ver" modulo="seriales">
            <Layout>
              <Seriales />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route 
        path="/clientes" 
        element={
          <ProtectedRoute permission="clientes.ver">
            <Layout>
              <Clientes />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/funcionarios" 
        element={
          <ProtectedRoute permission="funcionarios.ver" ocultable="funcionarios">
            <Layout>
              <Funcionarios />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/stock" 
        element={
          <ProtectedRoute permission="stock.ver">
            <Layout>
              <Stock />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/flota" 
        element={
          <ProtectedRoute permission="flota.ver" ocultable="flota">
            <Layout>
              <Flota />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/facturas" 
        element={
          <ProtectedRoute permission="facturas.ver">
            <Layout>
              <Facturas />
            </Layout>
          </ProtectedRoute>
        } 
      />
      <Route
        path="/documentos-electronicos"
        element={
          <ProtectedRoute permission={['facturas.ver', 'ventas.crear', 'ventas.ver', 'ventas.ver_historial']}>
            <Layout>
              <DocumentosElectronicos />
            </Layout>
          </ProtectedRoute>
        }
      />
      
      <Route 
        path="/usuarios" 
        element={
          <ProtectedRoute permission="usuarios.ver">
            <Layout>
              <Usuarios />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/marcas" 
        element={
          <ProtectedRoute permission="productos.ver">
            <Layout>
              <Marcas />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/categorias" 
        element={
          <ProtectedRoute permission="productos.ver">
            <Layout>
              <Categorias />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/permisos" 
        element={
          <ProtectedRoute permission="roles.gestionar">
            <Layout>
              <Permisos />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      <Route 
        path="/reportes" 
        element={
          <ProtectedRoute permission="reportes.ver">
            <Layout>
              <Reportes />
            </Layout>
          </ProtectedRoute>
        } 
      />

      <Route
        path="/bi"
        element={
          <ProtectedRoute permission="bi.ver">
            <Layout>
              <BusinessIntelligence />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/gastos"
        element={
          <ProtectedRoute permission="gastos.ver">
            <Layout>
              <Gastos />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/configuracion"
        element={
          <ProtectedRoute permission={['sistema.configurar', 'sistema.integraciones']}>
            <Layout>
              <Configuracion />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route 
        path="/sistema" 
        element={
          <ProtectedRoute permission="sistema.configurar">
            <Layout>
              <Sistema />
            </Layout>
          </ProtectedRoute>
        } 
      />
      
      {/* Default Route */}
      <Route path="/" element={<Navigate to="/login" replace />} />
      <Route path="*" element={<Navigate to="/login" replace />} />
    </Routes>
  );
};

function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Suspense fallback={<PantallaCarga />}>
          <AppRoutes />
        </Suspense>
        <Toaster position="top-right" richColors />
      </BrowserRouter>
    </AppProvider>
  );
}

export default App;
