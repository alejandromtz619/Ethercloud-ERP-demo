import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Badge } from '../components/ui/badge';
import { Checkbox } from '../components/ui/checkbox';
import { ScrollArea } from '../components/ui/scroll-area';
import { Separator } from '../components/ui/separator';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../components/ui/select';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '../components/ui/dialog';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../components/ui/table';
import {
  Search, Plus, Trash2, ShoppingCart, User, Barcode,
  CreditCard, Truck, Loader2, Check, X, Package, Save, Plane, FileSpreadsheet, Eraser, ScanLine
} from 'lucide-react';
import { toast } from 'sonner';
import { cn } from '../lib/utils';
import { resolverImagenUrl } from '../lib/imagenes';
import { useModulos, moduloBaseActivo, modulosCargados } from '../lib/modulos';
import { useAjustesImpresion } from '../lib/ajustesImpresion';
import ClienteCombobox from '../components/ClienteCombobox';
import PrintModal from '../components/PrintModal';

const PRODUCTOS_POR_BUSQUEDA = 50;

// Lo que el renglón necesita saber del producto: tasa de IVA, si es servicio (sin stock), cajas y régimen turismo
const datosDeRenglon = (producto) => ({
  tasa_iva: producto.tasa_iva ?? 10,
  es_servicio: !!producto.es_servicio,
  unidades_por_caja: producto.unidades_por_caja || 1,
  apto_regimen: producto.apto_regimen,
  controla_serial: !!producto.controla_serial,
});

/** Seriales de un renglón (módulo seriales): se eligen de los disponibles o se escanean. Van en la nota y la
 *  factura, para la garantía; el servidor los marca vendidos al confirmar la venta. */
function SerialesDialog({ item, empresaId, onClose, onSave }) {
  const { api } = useApp();
  const [disponibles, setDisponibles] = useState([]);
  const [cargando, setCargando] = useState(false);
  const [sel, setSel] = useState([]);
  const [escaneo, setEscaneo] = useState('');
  useEffect(() => {
    if (!item) return;
    setSel(item.seriales || []); setEscaneo(''); setCargando(true);
    api(`/seriales?empresa_id=${empresaId}&producto_id=${item.producto_id}&estado=DISPONIBLE&limit=2000`)
      .then(setDisponibles).catch(() => setDisponibles([])).finally(() => setCargando(false));
  }, [item, api, empresaId]);
  if (!item) return null;
  const toggle = (serial) => setSel((l) => (l.includes(serial) ? l.filter((x) => x !== serial)
    : (l.length >= item.cantidad ? (toast.error(`Son ${item.cantidad} unidades`), l) : [...l, serial])));
  const escanear = () => {
    const serial = escaneo.trim();
    if (!serial) return;
    if (!disponibles.some((d) => d.serial === serial)) { toast.error('Ese serial no está disponible para este producto'); return; }
    if (!sel.includes(serial)) toggle(serial);
    setEscaneo('');
  };
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-md">
        <DialogDescription className="hidden">Seriales del renglón</DialogDescription>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><ScanLine className="h-5 w-5" />Seriales · {item.nombre}</DialogTitle></DialogHeader>
        <p className="text-sm text-muted-foreground">
          Elegí {item.cantidad} serial{item.cantidad > 1 ? 'es' : ''} ({sel.length} elegido{sel.length === 1 ? '' : 's'}). Quedan en la nota y en la factura, para la garantía.
        </p>
        <div className="flex gap-2">
          <Input value={escaneo} onChange={(e) => setEscaneo(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); escanear(); } }}
            placeholder="Escanear o escribir el serial" className="font-mono" autoFocus data-testid="serial-input" />
          <Button type="button" variant="outline" onClick={escanear}>Agregar</Button>
        </div>
        <ScrollArea className="h-56 rounded border">
          <div className="p-2 space-y-1">
            {cargando && <Loader2 className="h-5 w-5 animate-spin mx-auto my-4" />}
            {!cargando && disponibles.map((d) => (
              <label key={d.id} className="flex items-center gap-2 px-2 py-1 rounded hover:bg-secondary cursor-pointer font-mono text-sm" data-testid={`serial-opcion-${d.serial}`}>
                <Checkbox checked={sel.includes(d.serial)} onCheckedChange={() => toggle(d.serial)} />{d.serial}
              </label>
            ))}
            {!cargando && disponibles.length === 0 && <p className="text-sm text-muted-foreground p-2">No hay seriales disponibles de este producto.</p>}
          </div>
        </ScrollArea>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>Cancelar</Button>
          <Button onClick={() => onSave(sel)} disabled={sel.length > item.cantidad} data-testid="serial-guardar">Listo</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

// Cajas enteras que hacen la cantidad (null si no es por caja o no da justo)
const cajasDe = (item) => {
  const porCaja = item.unidades_por_caja || 1;
  return porCaja > 1 && item.cantidad % porCaja === 0 ? item.cantidad / porCaja : null;
};

const Ventas = () => {
  const { api, empresa, user, hasPermission } = useApp();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  
  // Editing existing sale
  const editVentaId = searchParams.get('edit');
  const [editingVenta, setEditingVenta] = useState(null);
  const [isEditMode, setIsEditMode] = useState(false);
  
  // State
  // Clientes del diálogo de selección: búsqueda en el servidor (GET /clientes/buscar)
  const [clientesResultado, setClientesResultado] = useState({ items: [], total: 0 });
// Productos que muestra la grilla: búsqueda paginada en el servidor (GET /productos/buscar)
  const [productosResultado, setProductosResultado] = useState({ items: [], total: 0 });
  const [materias, setMaterias] = useState([]);
  const [searchMaterias, setSearchMaterias] = useState('');
  const [vehiculos, setVehiculos] = useState([]);
  const [usuarios, setUsuarios] = useState([]);
  
  const [selectedCliente, setSelectedCliente] = useState(null);
  const [representante, setRepresentante] = useState(null);
  const [isRepresentante, setIsRepresentante] = useState(false);
  const [cart, setCart] = useState([]);
  const [tipoPago, setTipoPago] = useState('EFECTIVO');
  const [crearPendiente, setCrearPendiente] = useState(false);
  const [esDelivery, setEsDelivery] = useState(false);
  const [vehiculoId, setVehiculoId] = useState('');
  const [responsableId, setResponsableId] = useState('');
  
  const [searchCliente, setSearchCliente] = useState('');
  const [searchProducto, setSearchProducto] = useState('');
  
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [clienteDialogOpen, setClienteDialogOpen] = useState(false);
  
  // Print modal state
  const [printModalOpen, setPrintModalOpen] = useState(false);
  const [lastVentaId, setLastVentaId] = useState(null);
  const [lastVentaEstado, setLastVentaEstado] = useState(null);
  
  // Cash payment modal state
  const [cashModalOpen, setCashModalOpen] = useState(false);
  const [montoPagado, setMontoPagado] = useState('');
  const [vuelto, setVuelto] = useState(0);
  
  // Laboratorio y Delivery son módulos que la instancia puede ocultar (MODULOS_OCULTOS): sin ellos
  // no se piden sus datos (las rutas dan 404) ni se muestran sus controles
  const modulos = useModulos();
  const labActivo = moduloBaseActivo(modulos, 'laboratorio');
  const deliveryActivo = moduloBaseActivo(modulos, 'delivery');
  const modulosListos = modulosCargados(modulos);
  const turismoActivo = modulos?.turismo === true;
  const serialesActivo = modulos?.seriales === true;
  const [serialesIdx, setSerialesIdx] = useState(null);

  // Nota de pedido: número (el que va a tocar), vendedor, plazo del crédito y régimen turismo
  const [proximo, setProximo] = useState(null);
  const [vendedorId, setVendedorId] = useState(user?.id ? String(user.id) : '');
  const [diasCredito, setDiasCredito] = useState('');
  const [regimenTurismo, setRegimenTurismo] = useState(false);
  const [pasaporte, setPasaporte] = useState('');
  const [pais, setPais] = useState('');
  // Tope de renglones (Configuración › Documentos impresos; 0 = sin tope)
  const renglonesMax = Number(useAjustesImpresion().renglones_max) || 0;
  const cargarProximo = useCallback(() => {
    if (empresa?.id) api(`/ventas/proximo-numero?empresa_id=${empresa.id}`).then(setProximo).catch(() => {});
  }, [api, empresa?.id]);
  useEffect(() => { cargarProximo(); }, [cargarProximo]);
  // Al elegir el cliente: su plazo de crédito y, si es turista, el régimen turismo con su pasaporte
  useEffect(() => {
    if (!selectedCliente || isEditMode) return;
    setDiasCredito(String(selectedCliente.dias_credito || 0));
    const turista = turismoActivo && !!selectedCliente.es_turista;
    setRegimenTurismo(turista);
    setPasaporte(turista ? (selectedCliente.pasaporte || '') : '');
    setPais(turista ? (selectedCliente.pais || '') : '');
  }, [selectedCliente, isEditMode, turismoActivo]);
  // Materias disponibles; si no se pueden traer, la venta sigue sin ellas
  const cargarMaterias = useCallback(() => (
    labActivo && empresa?.id
      ? api(`/materias-laboratorio/disponibles?empresa_id=${empresa.id}`).catch(() => [])
      : Promise.resolve([])
  ), [labActivo, empresa?.id, api]);

  // Load data
  useEffect(() => {
    const fetchData = async () => {
      if (!empresa?.id || !modulosListos) return; // sin saber los módulos, no se piden las materias

      try {
        const [materiasData, vehiculosData, usuariosData] = await Promise.all([
          cargarMaterias(),
          api(`/vehiculos?empresa_id=${empresa.id}`).catch(() => []),
          api(`/usuarios?empresa_id=${empresa.id}`)
        ]);

setMaterias(materiasData);
        setVehiculos(vehiculosData);
        setUsuarios(usuariosData);
      } catch (e) {
        console.error('Error loading data:', e);
        toast.error('Error al cargar datos');
      } finally {
        setLoading(false);
      }
    };

    fetchData();
  }, [empresa?.id, api, cargarMaterias, modulosListos]);

  // Busca en el servidor los productos de la grilla (nombre, código o ID)
  const buscarProductos = useCallback(async (texto) => {
    if (!empresa?.id) return;
    const params = new URLSearchParams({ empresa_id: empresa.id, limit: PRODUCTOS_POR_BUSQUEDA });
    if (texto.trim()) params.set('q', texto.trim());
    const data = await api(`/productos/buscar?${params}`);
    setProductosResultado(data);
  }, [empresa?.id, api]);

  // Silent background refresh of products/materials to pick up changes from other PCs
  // (sólo la búsqueda visible: antes se volvía a descargar el catálogo entero)
  const searchProductoRef = useRef('');
  const refreshProductosAndMaterias = useCallback(async () => {
    if (!empresa?.id) return;
    try {
      const [, materiasData] = await Promise.all([
        buscarProductos(searchProductoRef.current),
        cargarMaterias()
      ]);
      setMaterias(materiasData);
    } catch (_) {}
  }, [empresa?.id, buscarProductos, cargarMaterias]);

  useEffect(() => {
    const id = setInterval(refreshProductosAndMaterias, 45000);
    return () => clearInterval(id);
  }, [refreshProductosAndMaterias]);

  // Clientes del diálogo "Seleccionar Cliente": buscar en el servidor mientras está abierto
  useEffect(() => {
    if (!clienteDialogOpen || !empresa?.id) return undefined;
    let vigente = true;
    const t = setTimeout(async () => {
      try {
        const params = new URLSearchParams({ empresa_id: empresa.id, limit: 30 });
        if (searchCliente.trim()) params.set('q', searchCliente.trim());
        const data = await api(`/clientes/buscar?${params}`);
        if (vigente) setClientesResultado(data);
      } catch (e) {
        if (vigente) toast.error('Error al buscar clientes');
      }
    }, searchCliente ? 250 : 0);
    return () => {
      vigente = false;
      clearTimeout(t);
    };
  }, [clienteDialogOpen, searchCliente, empresa?.id, api]);

  // Buscar mientras se escribe (con un pequeño retraso para no consultar en cada tecla)
  useEffect(() => {
    searchProductoRef.current = searchProducto;
    const t = setTimeout(() => {
      buscarProductos(searchProducto).catch(() => toast.error('Error al buscar productos'));
    }, searchProducto ? 250 : 0);
    return () => clearTimeout(t);
  }, [searchProducto, buscarProductos]);

  // Load existing sale if editing
  useEffect(() => {
    const loadEditVenta = async () => {
      if (!editVentaId || !empresa?.id) return;
      
      try {
        const venta = await api(`/ventas/${editVentaId}`);
        
        if (venta.estado !== 'PENDIENTE') {
          toast.error('Solo se pueden editar ventas PENDIENTES');
          navigate('/ventas');
          return;
        }
        
        setEditingVenta(venta);
        setIsEditMode(true);
        
        // Load cliente (se consulta por ID: ya no se descarga la lista completa)
        try {
          setSelectedCliente(await api(`/clientes/${venta.cliente_id}`));
        } catch (_) {}

        // Load representante if exists
        if (venta.representante_cliente_id) {
          try {
            setRepresentante(await api(`/clientes/${venta.representante_cliente_id}`));
            setIsRepresentante(true);
          } catch (_) {}
        }
        
        // Load cart items (el costo actual del producto, para la ganancia, se consulta al servidor)
        const cartItems = await Promise.all(venta.items.map(async item => {
          let producto = {};
          if (item.producto_id) {
            try {
              producto = await api(`/productos/${item.producto_id}`);
            } catch (_) {}
          }
          return {
            producto_id: item.producto_id || null,
            materia_laboratorio_id: item.materia_laboratorio_id || null,
            nombre: item.producto_nombre || item.materia_nombre || 'Producto',
            cantidad: item.cantidad,
            precio_unitario: parseFloat(item.precio_unitario),
            precio_costo: parseFloat(producto.precio_costo) || 0,
            observaciones: item.observaciones || '',
            ...datosDeRenglon(producto),
            stock_disponible: producto.es_servicio ? Infinity : (producto.stock_total ?? 0) + item.cantidad,
            cajas: item.cajas || null,
            seriales: item.seriales || [],
          };
        }));
        setCart(cartItems);

        // Load other fields
        setTipoPago(venta.tipo_pago || 'EFECTIVO');
        setEsDelivery(venta.es_delivery || false);
        if (venta.vendedor_id) setVendedorId(String(venta.vendedor_id));
        setDiasCredito(venta.dias_credito != null ? String(venta.dias_credito) : '');
        setRegimenTurismo(!!venta.regimen_turismo);
        setPasaporte(venta.pasaporte || '');
        setPais(venta.pais || '');
        
        toast.info('Venta pendiente cargada - Puede editarla');
      } catch (e) {
        console.error('Error loading venta:', e);
        toast.error('Error al cargar la venta');
        navigate('/ventas');
      }
    };
    
    loadEditVenta();
  }, [editVentaId, empresa?.id, api, navigate]);

  const addToCart = useCallback((item, type, serial = null) => {
    if (!selectedCliente) {
      toast.error('Primero seleccione un cliente');
      return;
    }
    
    const existingIndex = cart.findIndex(c => 
      type === 'producto' ? c.producto_id === item.id : c.materia_laboratorio_id === item.id
    );
    
    if (type === 'materia') {
      // Materias can only be added once
      if (existingIndex >= 0) {
        toast.error('Esta materia ya está en el carrito');
        return;
      }
      
      if (renglonesMax && cart.length >= renglonesMax) {
        toast.error(`Máximo ${renglonesMax} renglones por venta. Cree una nueva venta para más.`);
        return;
      }

      setCart([{
        materia_laboratorio_id: item.id,
        nombre: item.nombre,
        cantidad: 1,
        precio_unitario: parseFloat(item.precio),
        observaciones: ''
      }, ...cart]);
      
      if (renglonesMax && cart.length + 1 >= renglonesMax - 2) {
        toast.warning(`${cart.length + 1}/${renglonesMax} renglones: el documento impreso tiene espacio limitado.`);
      }
    } else {
      // Products can be added multiple times
      if (existingIndex >= 0) {
        const newCart = [...cart];
        const newQty = newCart[existingIndex].cantidad + 1;
        
        // Check stock (los servicios no llevan stock)
        if (!item.es_servicio && newQty > item.stock_total) {
          toast.error(`Stock insuficiente. Disponible: ${item.stock_total}`);
          return;
        }
        
        const actuales = newCart[existingIndex].seriales || [];
        if (serial && actuales.includes(serial)) {
          toast.error(`El serial ${serial} ya está en la venta`);
          return;
        }
        newCart[existingIndex].cantidad = newQty;
        newCart[existingIndex].cajas = cajasDe(newCart[existingIndex]);
        if (serial) newCart[existingIndex].seriales = [...actuales, serial];
        setCart(newCart);
      } else {
        if (!item.es_servicio && item.stock_total < 1) {
          toast.error('Producto sin stock');
          return;
        }

        if (renglonesMax && cart.length >= renglonesMax) {
          toast.error(`Máximo ${renglonesMax} renglones por venta. Cree una nueva venta para más.`);
          return;
        }

        setCart([{
          producto_id: item.id,
          nombre: item.nombre,
          cantidad: 1,
          precio_unitario: parseFloat(item.precio_venta),
          precio_costo: parseFloat(item.precio_costo) || 0,
          stock_disponible: item.es_servicio ? Infinity : item.stock_total,
          observaciones: '',
          ...datosDeRenglon(item),
          cajas: null,
          seriales: serial ? [serial] : [],
        }, ...cart]);

        if (renglonesMax && cart.length + 1 >= renglonesMax - 2) {
          toast.warning(`${cart.length + 1}/${renglonesMax} renglones: el documento impreso tiene espacio limitado.`);
        }
      }
    }

    toast.success(serial ? `${item.nombre} · S/N ${serial}` : `${item.nombre} agregado`);
  }, [cart, selectedCliente, renglonesMax]);

  // Barcode scanner handler
  const handleBarcodeSearch = useCallback(async (code) => {
    if (!code.trim()) return;

    if (!selectedCliente) {
      toast.error('Primero seleccione un cliente');
      return;
    }

    try {
      // El producto se consulta siempre al servidor: está al día aunque lo hayan
      // cargado desde otra PC. Los inactivos no se venden.
      let product = null;
      try {
        product = await api(`/productos/codigo/${encodeURIComponent(code.trim())}`);
      } catch (_) {
        product = null;
      }
      if (product && product.activo) {
        // el lector pudo leer el serial de la caja: el renglón viene con ese serial elegido
        addToCart(product, 'producto', product.serial_escaneado || null);
        setSearchProducto('');
        return;
      }

      const materia = materias.find(m => m.codigo_barra === code);
      if (materia) {
        addToCart(materia, 'materia');
        setSearchProducto('');
        return;
      }

      // Materia no encontrada en memoria: refrescar (pudo cargarse desde otra PC)
      const freshMaterias = await cargarMaterias();
      setMaterias(freshMaterias);

      const freshMateria = freshMaterias.find(m => m.codigo_barra === code);
      if (freshMateria) {
        addToCart(freshMateria, 'materia');
        setSearchProducto('');
        return;
      }

      toast.error('Producto no encontrado');
    } catch (e) {
      toast.error('Error al buscar producto');
    }
  }, [materias, selectedCliente, addToCart, api, cargarMaterias]);



  const updateCartItem = (index, field, value) => {
    const newCart = [...cart];

    // Por cajas: la cantidad es cajas x unidades por caja
    if (field === 'cajas') {
      const item = newCart[index];
      const cajas = Math.max(1, value || 1);
      const cantidad = cajas * (item.unidades_por_caja || 1);
      if (item.producto_id && cantidad > item.stock_disponible) {
        toast.error(`Stock máximo: ${item.stock_disponible}`);
        return;
      }
      newCart[index] = { ...item, cajas, cantidad, seriales: (item.seriales || []).slice(0, cantidad) };
      setCart(newCart);
      return;
    }

    if (field === 'cantidad') {
      const item = newCart[index];
      if (item.producto_id && value > item.stock_disponible) {
        toast.error(`Stock máximo: ${item.stock_disponible}`);
        return;
      }
      if (value < 1) return;
    }
    
    // Validar permiso para modificar precio
    if (field === 'precio_unitario') {
      if (!hasPermission('ventas.modificar_precio')) {
        toast.error('No tiene permiso para modificar precios');
        return;
      }
      if (value < 0) return;
    }
    
    newCart[index][field] = value;
    if (field === 'cantidad') {
      newCart[index].cajas = cajasDe(newCart[index]);
      newCart[index].seriales = (newCart[index].seriales || []).slice(0, value);
    }
    setCart(newCart);
  };

  const removeFromCart = (index) => {
    setCart(cart.filter((_, i) => i !== index));
  };

  // Calculate totals - usar privilegios del representante si existe
  const clientePrivilegios = isRepresentante && representante ? representante : selectedCliente;
  const subtotal = cart.reduce((sum, item) => sum + (item.cantidad * item.precio_unitario), 0);
  
  // Aplicar descuento solo si el usuario tiene el permiso
  const descuentoPorcentaje = (hasPermission('ventas.aplicar_descuento') && clientePrivilegios?.descuento_porcentaje) || 0;
  const descuento = subtotal * descuentoPorcentaje / 100;
  const subtotalConDescuento = subtotal - descuento;
  // IVA incluido según la tasa de cada producto (como backend/iva.py); con régimen turismo todo exento
  const factorDescuento = subtotal > 0 ? subtotalConDescuento / subtotal : 1;
  const montoATasa = (tasa) => regimenTurismo ? 0 : cart
    .filter((i) => (i.tasa_iva ?? 10) === tasa)
    .reduce((s, i) => s + i.cantidad * i.precio_unitario, 0) * factorDescuento;
  const iva10 = montoATasa(10) / 11;
  const iva5 = montoATasa(5) / 21;
  const exentas = subtotalConDescuento - montoATasa(10) - montoATasa(5);
  const total = subtotalConDescuento;

  // Ganancia: precio de venta final (con descuento proporcional) - costo
  const costoTotal = cart.reduce((sum, item) => {
    const costo = item.precio_costo || 0;
    return sum + item.cantidad * parseFloat(costo);
  }, 0);
  const gananciaTotal = total - costoTotal;
  const gananciaPct = costoTotal > 0 ? Math.round((gananciaTotal / costoTotal) * 100) : null;

  // Vencimiento de una venta a crédito (se calcula igual en el servidor al confirmarla)
  const fechaVencimiento = (() => {
    const dias = Number(diasCredito) || 0;
    if (!dias) return null;
    const d = new Date();
    d.setDate(d.getDate() + dias);
    return d.toLocaleDateString('es-PY');
  })();

  // Datos de la nota de pedido que viajan con la venta
  const datosNota = () => ({
    vendedor_id: vendedorId ? Number(vendedorId) : null,
    dias_credito: tipoPago === 'CREDITO' && diasCredito !== '' ? Number(diasCredito) || 0 : null,
    regimen_turismo: regimenTurismo,
    pasaporte: regimenTurismo ? pasaporte.trim() : null,
    pais: regimenTurismo ? pais.trim() : null,
  });
  const itemsParaEnviar = () => cart.map(item => ({
    producto_id: item.producto_id || null,
    materia_laboratorio_id: item.materia_laboratorio_id || null,
    cantidad: item.cantidad,
    precio_unitario: item.precio_unitario,
    observaciones: item.observaciones || null,
    cajas: item.cajas || null,
    seriales: serialesActivo && item.controla_serial ? (item.seriales || []) : null,
  }));
  // Renglones con serial a los que les faltan (para confirmar tiene que haber uno por unidad)
  const faltanSeriales = () => (serialesActivo ? cart.findIndex((i) => i.controla_serial && (i.seriales || []).length !== i.cantidad) : -1);

  const limpiarNota = () => {
    setSelectedCliente(null);
    setRepresentante(null);
    setIsRepresentante(false);
    setCart([]);
    setTipoPago('EFECTIVO');
    setCrearPendiente(false);
    setEsDelivery(false);
    setDiasCredito('');
    setRegimenTurismo(false);
    setPasaporte('');
    setPais('');
    setVendedorId(user?.id ? String(user.id) : '');
  };

  // Guardar el carrito como presupuesto (no toca stock ni ventas)
  const handleGuardarPresupuesto = async () => {
    if (!selectedCliente || cart.length === 0) {
      toast.error('Elegí el cliente y cargá productos');
      return;
    }
    if (cart.some((i) => !i.producto_id)) {
      toast.error('El presupuesto es sólo de productos');
      return;
    }
    setSubmitting(true);
    try {
      const presupuesto = await api('/presupuestos', {
        method: 'POST',
        body: JSON.stringify({
          empresa_id: empresa.id, cliente_id: selectedCliente.id, usuario_id: user.id, notas: null,
          items: cart.map((i) => ({ producto_id: i.producto_id, cantidad: i.cantidad, precio_venta_unitario: i.precio_unitario })),
        }),
      });
      toast.success(`Presupuesto N.º ${presupuesto.numero ?? presupuesto.id} guardado`, {
        action: { label: 'Ver', onClick: () => navigate('/presupuestos') },
      });
      limpiarNota();
    } catch (e) {
      toast.error(e.message || 'No se pudo guardar el presupuesto');
    } finally {
      setSubmitting(false);
    }
  };

  const formatCurrency = (value) => {
    return new Intl.NumberFormat('es-PY', {
      style: 'currency',
      currency: 'PYG',
      minimumFractionDigits: 0,
      maximumFractionDigits: 0
    }).format(value);
  };

  // Calculate change when cash amount changes
  useEffect(() => {
    if (montoPagado && !isNaN(montoPagado)) {
      const cambio = parseFloat(montoPagado) - total;
      setVuelto(cambio > 0 ? cambio : 0);
    } else {
      setVuelto(0);
    }
  }, [montoPagado, total]);

  // Guardar venta pendiente sin confirmar (se queda en la página para seguir editando)
  const handleGuardarPendiente = async () => {
    if (!selectedCliente) {
      toast.error('Seleccione un cliente');
      return;
    }
    if (cart.length === 0) {
      toast.error('Agregue productos al carrito');
      return;
    }
    setSubmitting(true);
    try {
      const updateData = {
        cliente_id: selectedCliente.id,
        representante_cliente_id: isRepresentante ? representante?.id : null,
        tipo_pago: tipoPago,
        es_delivery: esDelivery,
        ...datosNota(),
        items: itemsParaEnviar(),
      };
      await api(`/ventas/${editingVenta.id}`, {
        method: 'PUT',
        body: JSON.stringify(updateData)
      });
      toast.success('Cambios guardados - Venta sigue pendiente');
    } catch (e) {
      toast.error(e.message || 'Error al guardar cambios');
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmarVentaClick = () => {
    if (!selectedCliente) {
      toast.error('Seleccione un cliente');
      return;
    }
    
    if (cart.length === 0) {
      toast.error('Agregue productos al carrito');
      return;
    }
    
    // Validaciones de pago
    if (tipoPago === 'CHEQUE' && !selectedCliente.acepta_cheque) {
      toast.error('Este cliente no tiene habilitado el pago con cheque');
      return;
    }
    if (tipoPago === 'CREDITO' && Number(selectedCliente.limite_credito) <= 0) {
      toast.error('Este cliente no tiene crédito habilitado. Asigne un límite de crédito mayor a 0.');
      return;
    }
    if (regimenTurismo && !pasaporte.trim()) {
      toast.error('Régimen turismo: cargá el pasaporte del cliente');
      return;
    }
    const sinSerial = crearPendiente ? -1 : faltanSeriales();
    if (sinSerial >= 0) {
      toast.error(`Faltan seriales de ${cart[sinSerial].nombre}: elegilos con el botón Seriales`);
      setSerialesIdx(sinSerial);
      return;
    }
    // If cash payment and NOT pendiente, open cash modal
    if (tipoPago === 'EFECTIVO' && !crearPendiente) {
      setMontoPagado('');
      setVuelto(0);
      setCashModalOpen(true);
    } else {
      // For other payment types, proceed directly
      handleSubmit();
    }
  };

  const handleSubmit = async () => {
    if (!selectedCliente) {
      toast.error('Seleccione un cliente');
      return;
    }
    
    if (cart.length === 0) {
      toast.error('Agregue productos al carrito');
      return;
    }
    
    setSubmitting(true);
    setCashModalOpen(false);
    
    try {
      // Caso 1: EDITAR venta pendiente existente → actualizar e inmediatamente confirmar
      if (isEditMode && editingVenta) {
        const updateData = {
          cliente_id: selectedCliente.id,
          representante_cliente_id: isRepresentante ? representante?.id : null,
          tipo_pago: tipoPago,
          es_delivery: esDelivery,
          ...datosNota(),
          items: itemsParaEnviar(),
        };
        
        // Update the sale
        await api(`/ventas/${editingVenta.id}`, {
          method: 'PUT',
          body: JSON.stringify(updateData)
        });
        
        // Confirmar directamente (validar stock y crédito)
        await api(`/ventas/${editingVenta.id}/confirmar-pendiente`, { method: 'POST' });
        toast.success('Venta confirmada exitosamente');
        
        // Redirect to historial
        navigate('/historial-ventas');
        return;
      }
      
      // Caso 2: CREAR nueva venta
      const ventaData = {
        empresa_id: empresa.id,
        cliente_id: selectedCliente.id,
        representante_cliente_id: isRepresentante ? representante?.id : null,
        usuario_id: user.id,
        es_delivery: esDelivery,
        tipo_pago: tipoPago,
        ...datosNota(),
        items: itemsParaEnviar(),
      };
      
      // Si crear como pendiente
      if (crearPendiente) {
        const venta = await api('/ventas?crear_pendiente=true', {
          method: 'POST',
          body: JSON.stringify(ventaData)
        });
        
        toast.success(`Nota de pedido N.º ${venta.numero_nota} guardada como PENDIENTE - Puede confirmarla desde Historial de Ventas`);
        
        // Store venta ID for printing and show print modal
        setLastVentaId(venta.id);
        setLastVentaEstado('PENDIENTE');
        setPrintModalOpen(true);
      } else {
        // Flujo normal: crear y confirmar
        const venta = await api('/ventas', {
          method: 'POST',
          body: JSON.stringify(ventaData)
        });
        
        // Confirm sale (this creates the delivery entry if es_delivery=true)
        await api(`/ventas/${venta.id}/confirmar`, { method: 'POST' });

        toast.success(esDelivery
          ? `Nota de pedido N.º ${venta.numero_nota} grabada - Asigne delivery desde el módulo Delivery`
          : `Nota de pedido N.º ${venta.numero_nota} grabada`);
        
        // Store venta ID for printing and show print modal
        setLastVentaId(venta.id);
        setLastVentaEstado('CONFIRMADA');
        setPrintModalOpen(true);
      }
      
      // Reset form
      limpiarNota();
      setVehiculoId('');
      setResponsableId('');
      cargarProximo();
      
      // Reload materias
      const newMaterias = await cargarMaterias();
      setMaterias(newMaterias);
      
    } catch (e) {
      toast.error(e.message || 'Error al procesar venta');
    } finally {
      setSubmitting(false);
    }
  };

  // Productos de la búsqueda actual (filtrados en el servidor)
  const filteredProductos = productosResultado.items;

  // Clientes del diálogo (filtrados en el servidor)
  const filteredClientes = clientesResultado.items;

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4" data-testid="ventas-page">
      {/* Products Section - Left/Main */}
      <div className="lg:col-span-2 space-y-4">
        {/* Cabecera de la nota de pedido: número, fecha, vendedor y la factura que va a tocar */}
        <Card data-testid="nota-cabecera">
          <CardContent className="py-3">
            <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
              <div>
                <p className="text-xs text-muted-foreground uppercase tracking-wide">Nota de pedido</p>
                <p className="text-2xl font-bold font-mono-data" data-testid="nota-numero">
                  N.º {isEditMode && editingVenta ? (editingVenta.numero_nota ?? editingVenta.id) : (proximo?.nota ?? '—')}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Fecha</p>
                <p className="font-mono-data">{new Date().toLocaleDateString('es-PY')}</p>
              </div>
              <div className="min-w-[200px]">
                <Label className="text-xs">Vendedor/a</Label>
                <Select value={vendedorId} onValueChange={setVendedorId}>
                  <SelectTrigger className="h-9" data-testid="vendedor-select"><SelectValue placeholder="Elegir" /></SelectTrigger>
                  <SelectContent>
                    {(usuarios.length ? usuarios : [user].filter(Boolean)).map((u) => (
                      <SelectItem key={u.id} value={String(u.id)}>{u.nombre} {u.apellido || ''}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              {proximo?.factura && (
                <div data-testid="nota-factura">
                  <p className="text-xs text-muted-foreground">Próxima factura</p>
                  <p className="font-mono-data">{proximo.factura}</p>
                  <p className="text-[11px] text-muted-foreground">Timbrado {proximo.timbrado}</p>
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Client Selection */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2">
              <User className="h-5 w-5" />
              Cliente
            </CardTitle>
          </CardHeader>
          <CardContent>
            {selectedCliente ? (
              <div className="flex items-center justify-between p-3 bg-secondary rounded-lg">
                <div>
                  <p className="font-medium">{selectedCliente.nombre} {selectedCliente.apellido}</p>
                  <p className="text-sm text-muted-foreground">
                    {selectedCliente.numero ? `Cliente N.º ${selectedCliente.numero} | ` : ''}
                    {selectedCliente.es_turista && selectedCliente.pasaporte
                      ? `Pasaporte ${selectedCliente.pasaporte}${selectedCliente.pais ? ` (${selectedCliente.pais})` : ''}`
                      : `RUC: ${selectedCliente.ruc || selectedCliente.cedula || 'N/A'}`} | Tel: {selectedCliente.telefono || 'N/A'}
                  </p>
                  {selectedCliente.descuento_porcentaje > 0 && (
                    <Badge className={cn(
                      "mt-1",
                      hasPermission('ventas.aplicar_descuento') ? "badge-success" : "badge-muted"
                    )}>
                      {selectedCliente.descuento_porcentaje}% descuento
                      {!hasPermission('ventas.aplicar_descuento') && " (sin permiso)"}
                    </Badge>
                  )}
                </div>
                <Button variant="ghost" size="icon" onClick={() => setSelectedCliente(null)}>
                  <X className="h-4 w-4" />
                </Button>
              </div>
            ) : (
              <Dialog open={clienteDialogOpen} onOpenChange={setClienteDialogOpen}>
                <DialogTrigger asChild>
                  <Button variant="outline" className="w-full" data-testid="select-cliente-btn">
                    <User className="mr-2 h-4 w-4" />
                    Seleccionar Cliente
                  </Button>
                </DialogTrigger>
                <DialogContent className="max-w-lg">
                  <DialogDescription className="hidden">Selección de cliente para la venta</DialogDescription>
                  <DialogHeader>
                    <DialogTitle>Seleccionar Cliente</DialogTitle>
                  </DialogHeader>
                  <div className="space-y-4">
                    <div className="relative">
                      <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                      <Input
                        placeholder="Buscar por nombre, N.º, RUC o pasaporte..."
                        className="pl-9"
                        value={searchCliente}
                        onChange={(e) => setSearchCliente(e.target.value)}
                        data-testid="search-cliente"
                      />
                    </div>
                    <ScrollArea className="h-64">
                      <div className="space-y-2">
                        {filteredClientes.map((cliente) => (
                          <div
                            key={cliente.id}
                            className="p-3 rounded-lg border hover:bg-secondary cursor-pointer transition-colors"
                            onClick={() => {
                              setSelectedCliente(cliente);
                              setClienteDialogOpen(false);
                            }}
                            data-testid={`cliente-option-${cliente.id}`}
                          >
                            <p className="font-medium">{cliente.nombre} {cliente.apellido}</p>
                            <p className="text-sm text-muted-foreground">
                              {cliente.numero ? `N.º ${cliente.numero} · ` : ''}
                              {cliente.es_turista && cliente.pasaporte
                                ? `Turista · pasaporte ${cliente.pasaporte}${cliente.pais ? ` (${cliente.pais})` : ''}`
                                : `RUC: ${cliente.ruc || cliente.cedula || 'N/A'}`}
                            </p>
                          </div>
                        ))}
                        {clientesResultado.total > filteredClientes.length && (
                        <p className="text-center text-xs text-muted-foreground py-1">
                          Mostrando {filteredClientes.length} de {clientesResultado.total.toLocaleString('es-PY')} — escriba para afinar la búsqueda
                        </p>
                      )}
                      {filteredClientes.length === 0 && (
                          <div className="text-center py-8">
                            <p className="text-muted-foreground mb-4">No se encontraron clientes</p>
                            <Button onClick={() => navigate('/clientes')}>
                              <Plus className="mr-2 h-4 w-4" />
                              Crear Cliente
                            </Button>
                          </div>
                        )}
                      </div>
                    </ScrollArea>
                  </div>
                </DialogContent>
              </Dialog>
            )}

            {/* Representante checkbox */}
            {selectedCliente && (
              <div className="mt-4 space-y-3">
                <div className="flex items-center space-x-2">
                  <Checkbox
                    id="representante"
                    checked={isRepresentante}
                    onCheckedChange={setIsRepresentante}
                  />
                  <Label htmlFor="representante">Representa a otro cliente</Label>
                </div>
                
                {isRepresentante && (
                  <ClienteCombobox
                    value={representante}
                    onChange={setRepresentante}
                    excluir={(c) => c.id === selectedCliente.id}
                    placeholder="Seleccionar cliente representado"
                  />
                )}

                {turismoActivo && (
                  <div className={cn('rounded-lg border p-3 space-y-2', regimenTurismo && 'border-sky-400 bg-sky-50 dark:bg-sky-950/30')}
                       data-testid="regimen-turismo">
                    <div className="flex items-center space-x-2">
                      <Checkbox id="regimen" checked={regimenTurismo} onCheckedChange={(v) => setRegimenTurismo(!!v)}
                                data-testid="regimen-check" />
                      <Label htmlFor="regimen" className="flex items-center gap-2">
                        <Plane className="h-4 w-4" />Régimen turismo
                        <span className="text-muted-foreground font-normal">(turista extranjero: venta exenta de IVA)</span>
                      </Label>
                    </div>
                    {regimenTurismo && (
                      <div className="grid grid-cols-2 gap-2">
                        <Input placeholder="N.º de pasaporte" value={pasaporte} onChange={(e) => setPasaporte(e.target.value)}
                               className="h-8 font-mono" data-testid="pasaporte" />
                        <Input placeholder="País" value={pais} onChange={(e) => setPais(e.target.value)} className="h-8" data-testid="pais" />
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Products Grid */}
        <Card>
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <CardTitle>Productos</CardTitle>
              <div className="relative w-72">
                <Barcode className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input
                  placeholder="Buscar por nombre, ID o código de barras..."
                  className="pl-9"
                  value={searchProducto}
                  onChange={(e) => setSearchProducto(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter' && searchProducto) handleBarcodeSearch(searchProducto); }}
                  data-testid="search-producto"
                />
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <ScrollArea className="h-[520px]">
              {/* Table header */}
              <div className="grid grid-cols-[40px_1fr_110px_110px_80px_80px] gap-2 px-2 pb-1 border-b text-xs font-semibold text-muted-foreground uppercase tracking-wide sticky top-0 bg-card z-10">
                <span></span>
                <span>Producto</span>
                <span className="text-right">P. Costo</span>
                <span className="text-right">P. Venta</span>
                <span className="text-right">Ganancia</span>
                <span className="text-center">Stock</span>
              </div>
              <div className="space-y-0.5 mt-1">
                {filteredProductos.map((producto) => {
                  const ganancia = (producto.precio_venta || 0) - (producto.precio_costo || 0);
                  const pct = producto.precio_costo > 0
                    ? Math.round((ganancia / producto.precio_costo) * 100)
                    : null;
                  return (
                    <div
                      key={producto.id}
                      className={cn(
                        "grid grid-cols-[40px_1fr_110px_110px_80px_80px] gap-2 items-center px-2 py-1.5 rounded-md cursor-pointer transition-colors hover:bg-secondary",
                        !producto.es_servicio && producto.stock_total < 1 && "opacity-40 cursor-not-allowed"
                      )}
                      onClick={() => (producto.es_servicio || producto.stock_total > 0) && addToCart(producto, 'producto')}
                      data-testid={`producto-card-${producto.id}`}
                    >
                      {/* Thumbnail. Las imagenes apuntan a ~250 dominios de terceros;
                          sin loading="lazy" se piden tambien los cientos que estan
                          fuera de pantalla y muchos hosts cuelgan hasta el timeout. */}
                      <div className="w-8 h-8 rounded overflow-hidden bg-muted flex items-center justify-center flex-shrink-0">
                        {producto.imagen_url ? (
                          <img
                            src={resolverImagenUrl(producto.imagen_url)}
                            alt={producto.nombre}
                            className="w-full h-full object-cover"
                            loading="lazy"
                            decoding="async"
                            referrerPolicy="no-referrer"
                            onError={(e) => { e.currentTarget.style.display = 'none'; }}
                            onClick={(e) => {
                              e.stopPropagation();
                              window.open(resolverImagenUrl(producto.imagen_url), '_blank');
                            }}
                          />
                        ) : (
                          <Package className="h-4 w-4 text-muted-foreground" />
                        )}
                      </div>
                      {/* Name + ID */}
                      <div className="min-w-0">
                        <p className="text-xs text-muted-foreground">
                          {producto.codigo_interno || producto.codigo_barra || `ID: ${producto.id}`}
                          {regimenTurismo && producto.apto_regimen === false && (
                            <span className="text-amber-600"> · no apto para régimen turismo</span>
                          )}
                        </p>
                        <p className="text-sm font-medium leading-tight">{producto.nombre}</p>
                      </div>
                      {/* Precio costo */}
                      <p className="font-mono-data text-xs text-right text-muted-foreground">
                        {formatCurrency(producto.precio_costo)}
                      </p>
                      {/* Precio venta */}
                      <p className="font-mono-data text-sm text-right text-primary font-semibold">
                        {formatCurrency(producto.precio_venta)}
                      </p>
                      {/* Ganancia */}
                      <div className="text-right">
                        <p className="font-mono-data text-xs text-green-600 font-semibold">
                          {formatCurrency(ganancia)}
                        </p>
                        {pct !== null && (
                          <p className="text-xs text-muted-foreground">{pct}%</p>
                        )}
                      </div>
                      {/* Stock */}
                      <div className="flex justify-center">
                        <Badge
                          variant={producto.es_servicio || producto.stock_total > 0 ? "secondary" : "destructive"}
                          className="text-xs"
                        >
                          {producto.es_servicio ? 'Serv.' : producto.stock_total}
                        </Badge>
                      </div>
                    </div>
                  );
                })}
              </div>
            </ScrollArea>
            {productosResultado.total > filteredProductos.length && (
              <p className="pt-2 text-xs text-muted-foreground">
                Mostrando {filteredProductos.length} de {productosResultado.total.toLocaleString('es-PY')} productos — escriba para afinar la búsqueda
              </p>
            )}

            {/* Materias Laboratorio Section */}
            {materias.length > 0 && (
              <>
                <Separator className="my-4" />
                <div>
                  <div className="flex items-center justify-between mb-3">
                    <h4 className="font-semibold">Materias de Laboratorio</h4>
                    <div className="relative w-48">
                      <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                      <Input
                        className="pl-8 h-8 text-sm"
                        placeholder="Buscar materia..."
                        value={searchMaterias}
                        onChange={(e) => setSearchMaterias(e.target.value)}
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                    {materias.filter(m => m.nombre.toLowerCase().includes(searchMaterias.toLowerCase())).map((materia) => (
                      <div
                        key={materia.id}
                        className="p-3 rounded-lg border border-dashed cursor-pointer hover:bg-secondary transition-colors"
                        onClick={() => addToCart(materia, 'materia')}
                        data-testid={`materia-card-${materia.id}`}
                      >
                        <p className="font-medium text-sm">{materia.nombre}</p>
                        <p className="text-xs text-muted-foreground truncate">{materia.descripcion}</p>
                        <p className="font-mono-data text-sm text-primary font-semibold mt-1">
                          {formatCurrency(materia.precio)}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Cart Section - Right */}
      <div className="space-y-4">
        <Card className="sticky top-20">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2">
              <ShoppingCart className="h-5 w-5" />
              Carrito
              {cart.length > 0 && (
                <Badge
                  className="ml-auto"
                  variant={renglonesMax && cart.length >= renglonesMax - 2 ? "destructive" : "secondary"}
                >
                  {renglonesMax ? `${cart.length}/${renglonesMax}` : `${cart.length} ${cart.length === 1 ? 'renglón' : 'renglones'}`}
                </Badge>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {cart.length === 0 ? (
              <p className="text-center text-muted-foreground py-8">
                El carrito está vacío
              </p>
            ) : (
              <ScrollArea className="h-80">
                <div className="space-y-3">
                  {cart.map((item, idx) => (
                    <div key={idx} className="p-3 bg-secondary rounded-lg">
                      <div className="flex items-start justify-between">
                        <div className="flex-1">
                          <p className="font-medium text-sm">{item.nombre}</p>
                          <p className="font-mono-data text-xs text-muted-foreground">
                            {formatCurrency(item.precio_unitario)} x {item.cantidad}
                          </p>
                        </div>
                        <Button 
                          variant="ghost" 
                          size="icon" 
                          className="h-6 w-6"
                          onClick={() => removeFromCart(idx)}
                        >
                          <Trash2 className="h-3 w-3 text-destructive" />
                        </Button>
                      </div>
                      <div className="flex items-center gap-2 mt-2">
                        <Button
                          variant="outline"
                          size="icon"
                          className="h-7 w-7"
                          onClick={() => updateCartItem(idx, 'cantidad', item.cantidad - 1)}
                          disabled={item.materia_laboratorio_id}
                        >
                          -
                        </Button>
                        <Input
                          type="number"
                          value={item.cantidad}
                          onChange={(e) => updateCartItem(idx, 'cantidad', parseInt(e.target.value) || 1)}
                          className="w-14 h-7 text-center"
                          disabled={item.materia_laboratorio_id}
                        />
                        <Button
                          variant="outline"
                          size="icon"
                          className="h-7 w-7"
                          onClick={() => updateCartItem(idx, 'cantidad', item.cantidad + 1)}
                          disabled={item.materia_laboratorio_id}
                        >
                          +
                        </Button>
                      </div>
                      {/* Precio editable */}
                      <div className="flex items-center gap-2 mt-2">
                        <Label className="text-xs">Precio:</Label>
                        <Input
                          type="number"
                          value={item.precio_unitario}
                          onChange={(e) => updateCartItem(idx, 'precio_unitario', parseFloat(e.target.value) || 0)}
                          className="w-28 h-7 text-right font-mono-data"
                          disabled={!hasPermission('ventas.modificar_precio')}
                        />
                        <span className="text-sm font-mono-data font-semibold ml-auto">
                          = {formatCurrency(item.cantidad * item.precio_unitario)}
                        </span>
                      </div>
                      {/* Cajas y referencia del renglón */}
                      {item.producto_id && (
                        <div className="flex flex-wrap items-center gap-2 mt-2">
                          {item.unidades_por_caja > 1 && (
                            <>
                              <Label className="text-xs">Cajas:</Label>
                              <Input type="number" min="1" value={item.cajas ?? ''} placeholder="—"
                                     onChange={(e) => updateCartItem(idx, 'cajas', parseInt(e.target.value, 10))}
                                     className="w-14 h-7 text-center" data-testid={`cajas-${idx}`} />
                              <span className="text-xs text-muted-foreground">x{item.unidades_por_caja}</span>
                            </>
                          )}
                          <Input value={item.observaciones || ''} onChange={(e) => updateCartItem(idx, 'observaciones', e.target.value)}
                                 placeholder="Referencia" className="h-7 text-xs flex-1 min-w-[100px]" data-testid={`referencia-${idx}`} />
                          {serialesActivo && item.controla_serial && (
                            <Button type="button" size="sm" className="h-7 text-xs" data-testid={`seriales-${idx}`}
                                    variant={(item.seriales || []).length === item.cantidad ? 'secondary' : 'destructive'}
                                    onClick={() => setSerialesIdx(idx)}>
                              <ScanLine className="h-3 w-3 mr-1" />Seriales {(item.seriales || []).length}/{item.cantidad}
                            </Button>
                          )}
                        </div>
                      )}
                      {serialesActivo && (item.seriales || []).length > 0 && (
                        <p className="text-[11px] font-mono text-muted-foreground mt-1 break-all" data-testid={`seriales-texto-${idx}`}>S/N {item.seriales.join(', ')}</p>
                      )}
                      {regimenTurismo && item.producto_id && item.apto_regimen === false && (
                        <p className="text-xs text-amber-600 mt-1">No está marcado como apto para régimen turismo</p>
                      )}
                    </div>
                  ))}
                </div>
              </ScrollArea>
            )}

            <Separator />

            {/* Totals */}
            <div className="space-y-2 text-sm">
              <div className="flex justify-between">
                <span>Subtotal</span>
                <span className="font-mono-data">{formatCurrency(subtotal)}</span>
              </div>
              {descuento > 0 && (
                <div className="flex justify-between text-green-600">
                  <span>Descuento ({descuentoPorcentaje}%)</span>
                  <span className="font-mono-data">-{formatCurrency(descuento)}</span>
                </div>
              )}
              {regimenTurismo ? (
                <div className="flex justify-between text-sky-700 dark:text-sky-400" data-testid="exenta-turismo">
                  <span>Exenta · régimen turismo</span>
                  <span className="font-mono-data">{formatCurrency(subtotalConDescuento)}</span>
                </div>
              ) : (
                <>
                  <div className="flex justify-between text-muted-foreground">
                    <span>IVA 10% (incluido)</span>
                    <span className="font-mono-data" data-testid="iva-10">{formatCurrency(iva10)}</span>
                  </div>
                  {iva5 > 0 && (
                    <div className="flex justify-between text-muted-foreground">
                      <span>IVA 5% (incluido)</span>
                      <span className="font-mono-data" data-testid="iva-5">{formatCurrency(iva5)}</span>
                    </div>
                  )}
                  {exentas > 0.5 && (
                    <div className="flex justify-between text-muted-foreground">
                      <span>Exentas</span>
                      <span className="font-mono-data">{formatCurrency(exentas)}</span>
                    </div>
                  )}
                </>
              )}
              <Separator />
              <div className="flex justify-between text-lg font-bold">
                <span>Total</span>
                <span className="font-mono-data text-primary">{formatCurrency(total)}</span>
              </div>
              {cart.length > 0 && costoTotal > 0 && (
                <div className={`flex justify-between items-center text-sm pt-1 border-t border-dashed ${
                  gananciaTotal >= 0 ? 'text-green-600 dark:text-green-400' : 'text-red-600 dark:text-red-400'
                }`}>
                  <span className="font-medium">
                    Ganancia estimada
                    {gananciaPct !== null && (
                      <span className="ml-1 text-xs opacity-75">({gananciaPct}%)</span>
                    )}
                  </span>
                  <span className="font-mono-data font-semibold">{formatCurrency(gananciaTotal)}</span>
                </div>
              )}
            </div>

            <Separator />

            {/* Payment Options */}
            <div className="space-y-3">
              <div>
                <Label>Tipo de Pago</Label>
                <Select value={crearPendiente ? 'PENDIENTE' : tipoPago} onValueChange={(val) => { if (val === 'PENDIENTE') { setCrearPendiente(true); } else { setCrearPendiente(false); setTipoPago(val); } }}>
                  <SelectTrigger data-testid="tipo-pago-select">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {!isEditMode && (
                      <SelectItem value="PENDIENTE" className="text-yellow-600 dark:text-yellow-400 font-semibold bg-yellow-50 dark:bg-yellow-950/40 focus:bg-yellow-100 dark:focus:bg-yellow-900/50">
                        ⏳ Pendiente — Solo Presupuesto
                      </SelectItem>
                    )}
                    <SelectItem value="EFECTIVO">Efectivo</SelectItem>
                    <SelectItem value="TARJETA">Tarjeta</SelectItem>
                    <SelectItem value="TRANSFERENCIA">Transferencia</SelectItem>
                    <SelectItem 
                      value="CHEQUE" 
                      disabled={selectedCliente && !selectedCliente.acepta_cheque}
                    >
                      Cheque {selectedCliente && !selectedCliente.acepta_cheque && '(No habilitado)'}
                    </SelectItem>
                    <SelectItem 
                      value="CREDITO"
                      disabled={selectedCliente && Number(selectedCliente.limite_credito) <= 0}
                    >
                      Crédito {selectedCliente && Number(selectedCliente.limite_credito) <= 0 && '(No habilitado)'}
                    </SelectItem>
                  </SelectContent>
                </Select>
                {tipoPago === 'CHEQUE' && selectedCliente && !selectedCliente.acepta_cheque && (
                  <p className="text-xs text-destructive mt-1">
                    Este cliente no tiene habilitado el pago con cheque
                  </p>
                )}
              </div>



              {tipoPago === 'CREDITO' && (
                <div className="grid grid-cols-2 gap-2 p-3 bg-secondary rounded-lg" data-testid="credito-nota">
                  <div>
                    <Label className="text-xs">Días de crédito</Label>
                    <Input type="number" min="0" max="365" value={diasCredito} onChange={(e) => setDiasCredito(e.target.value)}
                           className="h-8" data-testid="dias-credito" />
                  </div>
                  <div>
                    <Label className="text-xs">Vence el</Label>
                    <p className="h-8 flex items-center font-mono-data text-sm" data-testid="fecha-vto">
                      {fechaVencimiento || 'sin plazo'}
                    </p>
                  </div>
                </div>
              )}

              {/* Delivery Option */}
              {deliveryActivo && (
              <div className="flex items-center space-x-2">
                <Checkbox
                  id="esDelivery"
                  checked={esDelivery}
                  onCheckedChange={setEsDelivery}
                />
                <Label htmlFor="esDelivery" className="flex items-center gap-2">
                  <Truck className="h-4 w-4" />
                  Es Delivery
                </Label>
              </div>
              )}

              {deliveryActivo && esDelivery && (
                <div className="p-3 bg-secondary rounded-lg">
                  <p className="text-sm text-muted-foreground">
                    ℹ️ La asignación de vehículo y responsable se realiza desde el módulo <strong>Delivery</strong>
                  </p>
                </div>
              )}
            </div>

            {/* Submit Button(s) */}
            {isEditMode ? (
              <div className="flex flex-col gap-2">
                {/* Guardar sin confirmar — sigue pendiente */}
                <Button
                  variant="outline"
                  className="w-full border-yellow-500 text-yellow-700 dark:text-yellow-400 hover:bg-yellow-50 dark:hover:bg-yellow-950/40"
                  size="lg"
                  disabled={!selectedCliente || cart.length === 0 || submitting}
                  onClick={handleGuardarPendiente}
                >
                  {submitting ? (
                    <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Guardando...</>
                  ) : (
                    <><Save className="mr-2 h-4 w-4" />Guardar Pendiente</>
                  )}
                </Button>
                {/* Confirmar — valida stock y crédito */}
                <Button
                  className="w-full"
                  size="lg"
                  disabled={!selectedCliente || cart.length === 0 || submitting}
                  onClick={handleConfirmarVentaClick}
                  data-testid="confirmar-venta-btn"
                >
                  {submitting ? (
                    <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Procesando...</>
                  ) : (
                    <><Check className="mr-2 h-4 w-4" />Confirmar Venta</>
                  )}
                </Button>
                <p className="text-xs text-muted-foreground text-center">
                  "Guardar Pendiente" mantiene la venta abierta para seguir editando
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                <Button
                  className="w-full"
                  size="lg"
                  disabled={!selectedCliente || cart.length === 0 || submitting}
                  onClick={handleConfirmarVentaClick}
                  data-testid="confirmar-venta-btn"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      Procesando...
                    </>
                  ) : (
                    <>
                      <Check className="mr-2 h-4 w-4" />
                      Confirmar Venta
                    </>
                  )}
                </Button>
                <div className="grid grid-cols-2 gap-2">
                  {hasPermission('presupuestos.crear') && (
                    <Button variant="outline" disabled={!selectedCliente || cart.length === 0 || submitting}
                            onClick={handleGuardarPresupuesto} data-testid="guardar-presupuesto-btn">
                      <FileSpreadsheet className="mr-2 h-4 w-4" />Presupuesto
                    </Button>
                  )}
                  <Button variant="ghost" className={hasPermission('presupuestos.crear') ? '' : 'col-span-2'}
                          disabled={submitting || (!selectedCliente && cart.length === 0)}
                          onClick={limpiarNota} data-testid="limpiar-nota-btn">
                    <Eraser className="mr-2 h-4 w-4" />Limpiar
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
      
      {/* Cash Payment Modal */}
      <Dialog open={cashModalOpen} onOpenChange={setCashModalOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <CreditCard className="h-5 w-5" />
              Pago en Efectivo
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-6">
            {/* Total to Pay */}
            <div className="p-4 bg-primary/10 rounded-lg border-2 border-primary/20">
              <p className="text-sm text-muted-foreground mb-1">Total a Pagar</p>
              <p className="text-3xl font-bold font-mono-data text-primary">
                {formatCurrency(total)}
              </p>
            </div>

            {/* Amount Paid Input */}
            <div className="space-y-2">
              <Label htmlFor="montoPagado">Monto que Paga el Cliente</Label>
              <Input
                id="montoPagado"
                type="number"
                placeholder="Ej: 200000"
                value={montoPagado}
                onChange={(e) => setMontoPagado(e.target.value)}
                className="text-lg font-mono-data text-right"
                autoFocus
              />
            </div>

            {/* Change Display */}
            {montoPagado && parseFloat(montoPagado) >= total && (
              <div className="p-4 bg-green-50 dark:bg-green-900/20 rounded-lg border-2 border-green-500/30">
                <p className="text-sm text-muted-foreground mb-1">Vuelto</p>
                <p className="text-3xl font-bold font-mono-data text-green-600 dark:text-green-400">
                  {formatCurrency(vuelto)}
                </p>
              </div>
            )}

            {/* Warning if insufficient */}
            {montoPagado && parseFloat(montoPagado) < total && (
              <div className="p-3 bg-red-50 dark:bg-red-900/20 rounded-lg border border-red-300 dark:border-red-800">
                <p className="text-sm text-red-600 dark:text-red-400">
                  ⚠️ El monto es insuficiente. Falta: {formatCurrency(total - parseFloat(montoPagado))}
                </p>
              </div>
            )}

            {/* Action Buttons */}
            <div className="flex gap-3">
              <Button
                variant="outline"
                onClick={() => setCashModalOpen(false)}
                className="flex-1"
              >
                Cancelar
              </Button>
              <Button
                onClick={handleSubmit}
                disabled={!montoPagado || parseFloat(montoPagado) < total || submitting}
                className="flex-1"
              >
                {submitting ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Procesando...
                  </>
                ) : (
                  <>
                    <Check className="mr-2 h-4 w-4" />
                    Aceptar Venta
                  </>
                )}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Print Modal */}
      <SerialesDialog
        item={serialesIdx !== null ? cart[serialesIdx] : null}
        empresaId={empresa?.id}
        onClose={() => setSerialesIdx(null)}
        onSave={(lista) => { const n = [...cart]; n[serialesIdx] = { ...n[serialesIdx], seriales: lista }; setCart(n); setSerialesIdx(null); }}
      />
      <PrintModal 
        open={printModalOpen} 
        onOpenChange={setPrintModalOpen}
        ventaId={lastVentaId}
        ventaEstado={lastVentaEstado}
      />
    </div>
  );
};

export default Ventas;
