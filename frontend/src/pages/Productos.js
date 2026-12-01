import React, { useState, useEffect, useRef } from 'react';
import { useApp } from '../context/AppContext';
import { useModulos } from '../lib/modulos';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Badge } from '../components/ui/badge';
import { Textarea } from '../components/ui/textarea';

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../components/ui/table';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '../components/ui/dialog';
import { Package, Plus, Minus, Loader2, Search, Edit, Trash2, Upload, Expand, X, Check, ChevronDown, AlertTriangle, Plane, ScanLine, Wrench, Boxes, Wand2, Tag } from 'lucide-react';
import { Checkbox } from '../components/ui/checkbox';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '../components/ui/dropdown-menu';
import EtiquetasDialog from '../components/Etiquetas';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import EntradaStockDialog from '../components/EntradaStockDialog';
import SalidaStockDialog from '../components/SalidaStockDialog';

const PRODUCTOS_POR_PAGINA = 100;

const gsFmt = (n) => 'Gs. ' + Math.round(Number(n) || 0).toLocaleString('es-PY');

/** Margen sobre el costo; si se escribe un %, calcula el precio de venta (redondeado a 500) */
function MargenProducto({ costo, venta, onVenta }) {
  const c = Number(costo) || 0; const v = Number(venta) || 0;
  const actual = c > 0 && v > 0 ? Math.round(((v - c) / c) * 100) : null;
  const [pct, setPct] = React.useState('');
  const aplicar = () => { const p = Number(pct); if (c > 0 && p >= 0) onVenta(Math.round((c * (1 + p / 100)) / 500) * 500); };
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm rounded-md bg-muted/50 px-3 py-2" data-testid="producto-margen">
      <span className="text-muted-foreground">Margen sobre el costo:</span>
      <span className="font-mono font-semibold">{actual === null ? '—' : `${actual}%`}</span>
      <span className="text-muted-foreground ml-auto">Calcular venta con</span>
      <Input type="number" value={pct} onChange={(e) => setPct(e.target.value)} placeholder="%" className="h-8 w-20" disabled={!c} />
      <Button type="button" size="sm" variant="outline" onClick={aplicar} disabled={!c || pct === ''}>Aplicar</Button>
    </div>
  );
}

function EtiquetasProducto({ p, modulos }) {
  const items = [];
  if (p.es_servicio) items.push([Wrench, 'Servicio']);
  if (p.controla_serial && modulos.seriales) items.push([ScanLine, 'Serial']);
  if (p.apto_regimen && !p.es_servicio && modulos.turismo) items.push([Plane, 'Régimen']);
  if (p.unidades_por_caja > 1) items.push([Boxes, `Caja x${p.unidades_por_caja}`]);
  if (!items.length) return null;
  return (
    <div className="flex flex-wrap gap-1 mt-1">
      {items.map(([Icon, t]) => (
        <span key={t} className="inline-flex items-center gap-1 rounded border px-1.5 py-0 text-[10px] text-muted-foreground"><Icon className="h-3 w-3" />{t}</span>
      ))}
    </div>
  );
}


/** Generador de código: EAN-13 interno (prefijo 20, uso dentro del comercio) o código por categoría (BI0007) */
function GeneradorCodigo({ categoriaId, onCodigo }) {
  const { api, empresa, etiquetas: et } = useApp();
  const generar = async (tipo) => {
    try {
      const qs = new URLSearchParams({ empresa_id: empresa.id, tipo });
      if (categoriaId) qs.set('categoria_id', categoriaId);
      const r = await api(`/productos/generar-codigo?${qs}`);
      onCodigo(r.codigo);
      toast.success(`Código generado: ${r.codigo}`);
    } catch (e) { toast.error(e.message); }
  };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="outline" size="sm" className="h-9 shrink-0" data-testid="generar-codigo"><Wand2 className="h-4 w-4 mr-1" />Generar</Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-72">
        <DropdownMenuItem onClick={() => generar('ean13')} data-testid="generar-ean13">
          <div><p className="font-medium">EAN-13 interno</p><p className="text-xs text-muted-foreground">13 dígitos (200…). Lo lee cualquier lector de barras.</p></div>
        </DropdownMenuItem>
        <DropdownMenuItem onClick={() => generar('sector')} data-testid="generar-sector">
          <div><p className="font-medium">Código por {et.categoriaMin}</p><p className="text-xs text-muted-foreground">Dos letras {et.dela} {et.categoriaMin} + número (BI0007). {categoriaId ? '' : `Elegí ${et.la} ${et.categoriaMin} primero.`}</p></div>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Stock valorizado al costo y a precio de venta (sin servicios) */
function StockValorizado() {
  const { api, empresa } = useApp();
  const [r, setR] = React.useState(null);
  React.useEffect(() => {
    if (empresa?.id) api(`/productos/resumen-stock?empresa_id=${empresa.id}`).then(setR).catch(() => {});
  }, [api, empresa?.id]);
  if (!r) return null;
  const tarjetas = [
    ['Stock valorizado al costo', gsFmt(r.valor_costo), `${r.unidades.toLocaleString('es-PY')} unidades en ${r.productos} productos`],
    ['Stock a precio de venta', gsFmt(r.valor_venta), `Ganancia potencial ${gsFmt(Number(r.valor_venta) - Number(r.valor_costo))}`],
    ['Margen promedio', `${Math.round(r.margen_promedio * 100)}%`, 'Ponderado por el stock'],
    ['Sin stock / bajo mínimo', `${r.sin_stock} / ${r.bajo_minimo}`, 'Productos a reponer'],
  ];
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" data-testid="stock-valorizado">
      {tarjetas.map(([t, v, s]) => (
        <Card key={t}><CardContent className="p-4">
          <p className="text-sm text-muted-foreground">{t}</p>
          <p className="text-xl font-bold font-mono-data mt-1">{v}</p>
          <p className="text-xs text-muted-foreground mt-1">{s}</p>
        </CardContent></Card>
      ))}
    </div>
  );
}
import { Popover, PopoverContent, PopoverTrigger } from '../components/ui/popover';
import { DatePickerInput } from '../components/ui/date-picker-input';
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '../components/ui/command';
import { toast } from 'sonner';
import { resolverImagenUrl } from '../lib/imagenes';

const Productos = () => {
  const { api, empresa, userPermisos, etiquetas: et } = useApp();
  // Unidades de medida de SIFEN, sólo con el módulo de factura electrónica
  const modulos = useModulos();
  const [unidades, setUnidades] = useState([]);
  useEffect(() => {
    if (modulos.fe) api('/fiscal/catalogos').then((c) => setUnidades(c.unidades_medida)).catch(() => {});
  }, [api, modulos.fe]);
  const isAdmin = userPermisos.includes('usuarios.gestionar');
  const preciosBloqueados = (id) => !!id && !userPermisos.includes('productos.modificar_precio');
  // Página actual del catálogo (GET /productos/buscar): filtros y paginación en el servidor
  const [productosPagina, setProductosPagina] = useState({ items: [], total: 0 });
  const [cargandoMas, setCargandoMas] = useState(false);
  const [filtros, setFiltros] = useState({ nombre: '', id: '', codigo: '', marca: '', categoria: '' });
  const [categorias, setCategorias] = useState([]);
  const [marcas, setMarcas] = useState([]);
  const [proveedores, setProveedores] = useState([]);
  const [loading, setLoading] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [imageDialogOpen, setImageDialogOpen] = useState(false);
  const [selectedImage, setSelectedImage] = useState(null);
  const [editingId, setEditingId] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [search, setSearch] = useState('');
  const [searchId, setSearchId] = useState('');
  const [searchCodigo, setSearchCodigo] = useState('');
  const [filterMarca, setFilterMarca] = useState('');
  const [filterCategoria, setFilterCategoria] = useState('');
  const [marcaOpen, setMarcaOpen] = useState(false);
  const [categoriaOpen, setCategoriaOpen] = useState(false);
  const [proveedorOpen, setProveedorOpen] = useState(false);
  const [codigoConflicto, setCodigoConflicto] = useState(null);
  const [checkingCodigo, setCheckingCodigo] = useState(false);
  const [conflictModalOpen, setConflictModalOpen] = useState(false);
  const [resolvingConflict, setResolvingConflict] = useState(false);
  const [entradaDialogOpen, setEntradaDialogOpen] = useState(false);
  const [salidaDialogOpen, setSalidaDialogOpen] = useState(false);
  const [selectedProductoId, setSelectedProductoId] = useState(null);
  const [etiquetas, setEtiquetas] = useState(null); // { inicial: [{producto, cantidad}] }

  const [formData, setFormData] = useState({
    nombre: '',
    descripcion: '',
    codigo_barra: '',
    precio_venta: '',
    precio_costo: '',
    fecha_vencimiento: '',
    categoria_id: '',
    marca_id: '',
    proveedor_id: '',
    imagen_url: '',
    tasa_iva: '10',
    unidad_medida: '77',
    codigo_interno: '',
    codigo_proveedor: '',
    unidades_por_caja: '1',
    apto_regimen: true,
    controla_serial: false,
    es_servicio: false
  });

  const cargarProductos = async (offset = 0) => {
    if (!empresa?.id) return;
    const params = new URLSearchParams({ empresa_id: empresa.id, limit: PRODUCTOS_POR_PAGINA, offset });
    if (filtros.nombre) params.set('nombre', filtros.nombre);
    if (filtros.codigo) params.set('codigo', filtros.codigo);
    if (filtros.marca) params.set('marca', filtros.marca);
    if (filtros.categoria) params.set('categoria', filtros.categoria);
    if (filtros.id) {
      if (!/^\d+$/.test(filtros.id)) {
        setProductosPagina({ items: [], total: 0 });
        return;
      }
      params.set('producto_id', filtros.id);
    }
    const data = await api(`/productos/buscar?${params}`);
    setProductosPagina(prev => (offset > 0 ? { ...data, items: [...prev.items, ...data.items] } : data));
  };

  const cargarMas = async () => {
    setCargandoMas(true);
    try {
      await cargarProductos(productosPagina.items.length);
    } catch (e) {
      toast.error('Error al cargar productos');
    } finally {
      setCargandoMas(false);
    }
  };

  const fetchData = async () => {
    if (!empresa?.id) return;
    try {
      const [, categoriasData, marcasData] = await Promise.all([
        cargarProductos(0),
        api(`/categorias?empresa_id=${empresa.id}`),
        api(`/marcas?empresa_id=${empresa.id}`)
      ]);
      // fetch proveedores separately (may be empty)
      let proveedoresData = [];
      try {
        proveedoresData = await api(`/proveedores?empresa_id=${empresa.id}`);
      } catch (err) {
        proveedoresData = [];
      }
      setProveedores(proveedoresData);
      setCategorias(categoriasData);
      setMarcas(marcasData);
    } catch (e) {
      toast.error('Error al cargar datos');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [empresa?.id]);

  // Filtros de texto aplicados con un pequeño retraso para no consultar en cada tecla
  useEffect(() => {
    const t = setTimeout(() => {
      setFiltros({
        nombre: search.trim(), id: searchId.trim(), codigo: searchCodigo.trim(),
        marca: filterMarca.trim(), categoria: filterCategoria.trim(),
      });
    }, 300);
    return () => clearTimeout(t);
  }, [search, searchId, searchCodigo, filterMarca, filterCategoria]);

  const filtrosIniciales = useRef(true);
  useEffect(() => {
    // La primera carga la hace fetchData junto con categorías y marcas
    if (filtrosIniciales.current) {
      filtrosIniciales.current = false;
      return;
    }
    cargarProductos(0).catch(() => toast.error('Error al cargar productos'));
  }, [filtros]);

  useEffect(() => {
    const value = formData.codigo_barra?.trim();
    if (!dialogOpen || !value) {
      setCodigoConflicto(null);
      setCheckingCodigo(false);
      return;
    }
    setCheckingCodigo(true);
    const timer = setTimeout(async () => {
      try {
        const qs = `codigo_barra=${encodeURIComponent(value)}${editingId ? `&exclude_id=${editingId}` : ''}`;
        const conflicto = await api(`/productos/verificar-codigo-barra?${qs}`);
        setCodigoConflicto(conflicto || null);
      } catch (err) {
        setCodigoConflicto(null);
      } finally {
        setCheckingCodigo(false);
      }
    }, 500);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [formData.codigo_barra, dialogOpen, editingId]);

  const formatDate = (iso) => {
    if (!iso) return '-';
    try {
      return new Date(iso).toLocaleDateString('es-PY', { year: 'numeric', month: '2-digit', day: '2-digit' });
    } catch (e) {
      return '-';
    }
  };

  const resetForm = () => {
    setFormData({
      nombre: '',
      descripcion: '',
      codigo_barra: '',
      precio_venta: '',
      precio_costo: '',
      fecha_vencimiento: '',
      categoria_id: '',
      marca_id: '',
      proveedor_id: '',
      imagen_url: '',
      tasa_iva: '10',
      unidad_medida: '77',
      codigo_interno: '',
      codigo_proveedor: '',
      unidades_por_caja: '1',
      apto_regimen: true,
      controla_serial: false,
      es_servicio: false
    });
    setEditingId(null);
    setCodigoConflicto(null);
    setConflictModalOpen(false);
  };

  const handleEdit = (producto) => {
    setFormData({
      nombre: producto.nombre,
      descripcion: producto.descripcion || '',
      codigo_barra: producto.codigo_barra || '',
      precio_venta: producto.precio_venta?.toString() || '',
      precio_costo: producto.precio_costo?.toString() || '',
      fecha_vencimiento: producto.fecha_vencimiento || '',
      categoria_id: producto.categoria_id?.toString() || '',
      marca_id: producto.marca_id?.toString() || '',
      proveedor_id: producto.proveedor_id?.toString() || '',
      imagen_url: producto.imagen_url || '',
      tasa_iva: (producto.tasa_iva ?? 10).toString(),
      unidad_medida: (producto.unidad_medida ?? 77).toString(),
      codigo_interno: producto.codigo_interno || '',
      codigo_proveedor: producto.codigo_proveedor || '',
      unidades_por_caja: (producto.unidades_por_caja ?? 1).toString(),
      apto_regimen: producto.apto_regimen ?? true,
      controla_serial: !!producto.controla_serial,
      es_servicio: !!producto.es_servicio
    });
    setEditingId(producto.id);
    setDialogOpen(true);
  };

  const doSave = async () => {
    setSubmitting(true);
    try {
      const payload = {
        ...formData,
        precio_venta: parseFloat(formData.precio_venta),
        precio_costo: formData.precio_costo ? parseFloat(formData.precio_costo) : 0,
        categoria_id: formData.categoria_id ? parseInt(formData.categoria_id) : null,
        marca_id: formData.marca_id ? parseInt(formData.marca_id) : null,
        proveedor_id: formData.proveedor_id ? parseInt(formData.proveedor_id) : null,
        fecha_vencimiento: formData.fecha_vencimiento || null,
        tasa_iva: parseInt(formData.tasa_iva, 10),
        unidad_medida: parseInt(formData.unidad_medida, 10) || 77,
        unidades_por_caja: parseInt(formData.unidades_por_caja, 10) || 1,
        codigo_interno: formData.codigo_interno?.trim() || formData.codigo_barra?.trim() || null,
        codigo_proveedor: formData.codigo_proveedor?.trim() || null
      };

      if (editingId) {
        await api(`/productos/${editingId}`, {
          method: 'PUT',
          body: JSON.stringify(payload)
        });
        toast.success('Producto actualizado');
      } else {
        await api('/productos', {
          method: 'POST',
          body: JSON.stringify({ ...payload, empresa_id: empresa.id })
        });
        toast.success('Producto creado');
      }

      setDialogOpen(false);
      resetForm();
      fetchData();
    } catch (e) {
      toast.error(e.message || 'Error al guardar');
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!formData.nombre || !formData.precio_venta) {
      toast.error('Complete nombre y precio');
      return;
    }

    const codigo = formData.codigo_barra?.trim();
    if (codigo) {
      try {
        const qs = `codigo_barra=${encodeURIComponent(codigo)}${editingId ? `&exclude_id=${editingId}` : ''}`;
        const conflicto = await api(`/productos/verificar-codigo-barra?${qs}`);
        if (conflicto) {
          setCodigoConflicto(conflicto);
          setConflictModalOpen(true);
          return;
        }
      } catch (err) {
        // si falla la verificación, dejamos que el backend valide al guardar
      }
    }

    await doSave();
  };

  const handleResolveConflict = async () => {
    if (!codigoConflicto) return;
    setResolvingConflict(true);
    try {
      await api(`/productos/${codigoConflicto.id}/limpiar-codigo-barra`, { method: 'PATCH' });
      toast.success('Código de barra liberado del producto anterior');
      setConflictModalOpen(false);
      setCodigoConflicto(null);
      await doSave();
    } catch (err) {
      toast.error(err.message || 'No se pudo liberar el código de barra');
    } finally {
      setResolvingConflict(false);
    }
  };

  const handleDelete = async (id) => {
    if (!window.confirm('⚠️ ADVERTENCIA: Al eliminar este producto se eliminará PERMANENTEMENTE todo el stock asociado en todos los almacenes y el historial de movimientos.\n\n¿Está seguro de continuar?')) return;
    try {
      await api(`/productos/${id}`, { method: 'DELETE' });
      toast.success('Producto y stock eliminados correctamente');
      fetchData();
    } catch (e) {
      toast.error('Error al eliminar producto');
    }
  };

  const formatCurrency = (value) => {
    return new Intl.NumberFormat('es-PY', {
      style: 'currency',
      currency: 'PYG',
      minimumFractionDigits: 0
    }).format(value);
  };

  const filteredProductos = productosPagina.items;

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  return (
    <div className="space-y-6" data-testid="productos-page">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Productos</h1>
          <p className="text-muted-foreground">Gestión del catálogo de productos</p>
        </div>
        <div className="flex gap-2">
        <Button variant="outline" onClick={() => setEtiquetas({ inicial: [] })} data-testid="etiquetas-btn">
          <Tag className="mr-2 h-4 w-4" />Etiquetas
        </Button>
        {userPermisos.includes('productos.crear') && (
          <Dialog open={dialogOpen} onOpenChange={(open) => { setDialogOpen(open); if (!open) resetForm(); }}>
            <DialogTrigger asChild>
              <Button data-testid="crear-producto-btn">
                <Plus className="mr-2 h-4 w-4" />
                Nuevo Producto
              </Button>
            </DialogTrigger>
          <DialogContent className="max-w-lg">
            <DialogDescription className="hidden">Formulario para crear o editar un producto</DialogDescription>
            <DialogHeader>
              <DialogTitle>{editingId ? 'Editar' : 'Nuevo'} Producto</DialogTitle>
            </DialogHeader>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div className="col-span-2">
                  <Label>Nombre *</Label>
                  <Input
                    value={formData.nombre}
                    onChange={(e) => setFormData({...formData, nombre: e.target.value})}
                    data-testid="producto-nombre"
                  />
                </div>
                <div className="col-span-2">
                  <Label>Descripción</Label>
                  <Textarea
                    value={formData.descripcion}
                    onChange={(e) => setFormData({...formData, descripcion: e.target.value})}
                  />
                </div>
                <div>
                  <Label className="flex items-center gap-1.5">
                    Código de Barra
                    {checkingCodigo && <Loader2 className="h-3 w-3 animate-spin text-muted-foreground" />}
                    {!checkingCodigo && codigoConflicto && (
                      <span title={`Ya existe en: ${codigoConflicto.nombre} (ID ${codigoConflicto.id})`}>
                        <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />
                      </span>
                    )}
                  </Label>
                  <div className="flex gap-1">
                  <Input
                    value={formData.codigo_barra}
                    onChange={(e) => setFormData({...formData, codigo_barra: e.target.value})}
                    className={`font-mono ${codigoConflicto ? 'border-amber-500 focus-visible:ring-amber-500' : ''}`}
                    data-testid="producto-codigo"
                  />
                  <GeneradorCodigo categoriaId={formData.categoria_id}
                    onCodigo={(c) => setFormData((f) => ({ ...f, codigo_barra: c, codigo_interno: f.codigo_interno || c }))} />
                  </div>
                  {codigoConflicto && (
                    <p className="text-xs text-amber-600 mt-1">
                      Ya usado por "{codigoConflicto.nombre}" (ID {codigoConflicto.id})
                    </p>
                  )}
                </div>
                <div>
                  <Label>Código interno</Label>
                  <Input value={formData.codigo_interno} placeholder="Igual al de barra"
                    onChange={(e) => setFormData({...formData, codigo_interno: e.target.value})}
                    className="font-mono" data-testid="producto-codigo-interno" />
                </div>
                <div>
                  <Label>Código del proveedor</Label>
                  <Input value={formData.codigo_proveedor} disabled={!formData.proveedor_id}
                    placeholder={formData.proveedor_id ? '' : 'Elegí el proveedor'}
                    onChange={(e) => setFormData({...formData, codigo_proveedor: e.target.value})}
                    className="font-mono" data-testid="producto-codigo-proveedor" />
                </div>
                <div>
                  <Label>Precio de Venta *</Label>
                  <Input
                    type="number"
                    value={formData.precio_venta}
                    disabled={preciosBloqueados(editingId)}
                    onChange={(e) => setFormData({...formData, precio_venta: e.target.value})}
                    data-testid="producto-precio"
                  />
                </div>
                <div>
                  <Label>Precio de Costo</Label>
                  <Input
                    type="number"
                    value={formData.precio_costo}
                    disabled={preciosBloqueados(editingId)}
                    onChange={(e) => setFormData({...formData, precio_costo: e.target.value})}
                  />
                </div>
                <div className="col-span-2 -mt-2">
                  <MargenProducto costo={formData.precio_costo} venta={formData.precio_venta}
                    onVenta={(v) => setFormData({...formData, precio_venta: String(v)})} />
                </div>
                <div>
                  <Label>IVA (incluido en el precio)</Label>
                  <Select value={formData.tasa_iva} onValueChange={(v) => setFormData({...formData, tasa_iva: v})}>
                    <SelectTrigger data-testid="producto-tasa-iva">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="10">10%</SelectItem>
                      <SelectItem value="5">5%</SelectItem>
                      <SelectItem value="0">Exento</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                {modulos.fe && (
                  <div>
                    <Label htmlFor="producto-unidad">Unidad de medida (factura electrónica)</Label>
                    <select id="producto-unidad" data-testid="producto-unidad" value={formData.unidad_medida}
                            onChange={(e) => setFormData({...formData, unidad_medida: e.target.value})}
                            className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-sm">
                      {(unidades.length ? unidades : [{ codigo: 77, sigla: 'UNI', nombre: 'Unidad' }]).map((u) => (
                        <option key={u.codigo} value={u.codigo}>{u.nombre} ({u.sigla})</option>
                      ))}
                    </select>
                  </div>
                )}
                <div>
                  <Label>{et.categoria}</Label>
                  <Popover open={categoriaOpen} onOpenChange={setCategoriaOpen}>
                    <PopoverTrigger asChild>
                      <button
                        type="button"
                        className="flex h-10 w-full items-center justify-between rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
                      >
                        <span className={formData.categoria_id ? '' : 'text-muted-foreground'}>
                          {formData.categoria_id
                            ? categorias.find(c => c.id.toString() === formData.categoria_id)?.nombre
                            : 'Seleccionar'}
                        </span>
                        <ChevronDown className="h-4 w-4 opacity-50" />
                      </button>
                    </PopoverTrigger>
                    <PopoverContent className="w-64 p-0" align="start">
                      <Command>
                        <CommandInput placeholder={`Buscar ${et.categoriaMin}...`} />
                        <CommandList>
                          <CommandEmpty>Sin resultados</CommandEmpty>
                          <CommandGroup>
                            <CommandItem
                              value="__none__"
                              onSelect={() => { setFormData({...formData, categoria_id: ''}); setCategoriaOpen(false); }}
                            >
                              <span className="text-muted-foreground italic">Sin {et.categoriaMin}</span>
                            </CommandItem>
                            {categorias.map(c => (
                              <CommandItem
                                key={c.id}
                                value={c.nombre}
                                onSelect={() => { setFormData({...formData, categoria_id: c.id.toString()}); setCategoriaOpen(false); }}
                              >
                                <Check className={`mr-2 h-4 w-4 ${formData.categoria_id === c.id.toString() ? 'opacity-100' : 'opacity-0'}`} />
                                {c.nombre}
                              </CommandItem>
                            ))}
                          </CommandGroup>
                        </CommandList>
                      </Command>
                    </PopoverContent>
                  </Popover>
                </div>
                <div>
                  <Label>Marca</Label>
                  <Popover open={marcaOpen} onOpenChange={setMarcaOpen}>
                    <PopoverTrigger asChild>
                      <button
                        type="button"
                        className="flex h-10 w-full items-center justify-between rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
                      >
                        <span className={formData.marca_id ? '' : 'text-muted-foreground'}>
                          {formData.marca_id
                            ? marcas.find(m => m.id.toString() === formData.marca_id)?.nombre
                            : 'Seleccionar'}
                        </span>
                        <ChevronDown className="h-4 w-4 opacity-50" />
                      </button>
                    </PopoverTrigger>
                    <PopoverContent className="w-64 p-0" align="start">
                      <Command>
                        <CommandInput placeholder="Buscar marca..." />
                        <CommandList>
                          <CommandEmpty>Sin resultados</CommandEmpty>
                          <CommandGroup>
                            <CommandItem
                              value="__none__"
                              onSelect={() => { setFormData({...formData, marca_id: ''}); setMarcaOpen(false); }}
                            >
                              <span className="text-muted-foreground italic">Sin marca</span>
                            </CommandItem>
                            {marcas.map(m => (
                              <CommandItem
                                key={m.id}
                                value={m.nombre}
                                onSelect={() => { setFormData({...formData, marca_id: m.id.toString()}); setMarcaOpen(false); }}
                              >
                                <Check className={`mr-2 h-4 w-4 ${formData.marca_id === m.id.toString() ? 'opacity-100' : 'opacity-0'}`} />
                                {m.nombre}
                              </CommandItem>
                            ))}
                          </CommandGroup>
                        </CommandList>
                      </Command>
                    </PopoverContent>
                  </Popover>
                </div>
                <div>
                  <Label>Proveedor</Label>
                  <Popover open={proveedorOpen} onOpenChange={setProveedorOpen}>
                    <PopoverTrigger asChild>
                      <button
                        type="button"
                        className="flex h-10 w-full items-center justify-between rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
                      >
                        <span className={formData.proveedor_id ? '' : 'text-muted-foreground'}>
                          {formData.proveedor_id
                            ? proveedores.find(p => p.id.toString() === formData.proveedor_id)?.nombre
                            : 'Seleccionar'}
                        </span>
                        <ChevronDown className="h-4 w-4 opacity-50" />
                      </button>
                    </PopoverTrigger>
                    <PopoverContent className="w-64 p-0" align="start">
                      <Command>
                        <CommandInput placeholder="Buscar proveedor..." />
                        <CommandList>
                          <CommandEmpty>Sin resultados</CommandEmpty>
                          <CommandGroup>
                            <CommandItem
                              value="__none__"
                              onSelect={() => { setFormData({...formData, proveedor_id: ''}); setProveedorOpen(false); }}
                            >
                              <span className="text-muted-foreground italic">Sin proveedor</span>
                            </CommandItem>
                            {proveedores.map(p => (
                              <CommandItem
                                key={p.id}
                                value={p.nombre}
                                onSelect={() => { setFormData({...formData, proveedor_id: p.id.toString()}); setProveedorOpen(false); }}
                              >
                                <Check className={`mr-2 h-4 w-4 ${formData.proveedor_id === p.id.toString() ? 'opacity-100' : 'opacity-0'}`} />
                                {p.nombre}
                              </CommandItem>
                            ))}
                          </CommandGroup>
                        </CommandList>
                      </Command>
                    </PopoverContent>
                  </Popover>
                </div>
                <div>
                  <Label>Fecha Vencimiento</Label>
                  <DatePickerInput
                    value={formData.fecha_vencimiento}
                    onChange={(val) => setFormData({...formData, fecha_vencimiento: val})}
                  />
                </div>
                <div>
                  <Label>Unidades por caja</Label>
                  <Input type="number" min="1" value={formData.unidades_por_caja}
                    onChange={(e) => setFormData({...formData, unidades_por_caja: e.target.value})} data-testid="producto-por-caja" />
                  <p className="text-xs text-muted-foreground mt-1">Para vender por caja en la nota de pedido</p>
                </div>
                <div className="col-span-2 grid gap-2 rounded-md border p-3" data-testid="producto-opciones">
                  {[
                    modulos.turismo && ['apto_regimen', 'Apto para régimen de turismo', 'Se puede vender sin IVA a turistas extranjeros'],
                    modulos.seriales && ['controla_serial', 'Controla número de serie', 'Pide el serial al comprar y al vender (garantías)'],
                    ['es_servicio', 'Es un servicio (sin stock)', 'Honorarios, armado, mano de obra…'],
                  ].filter(Boolean).map(([k, t, ayuda]) => (
                    <label key={k} className="flex items-start gap-2 text-sm cursor-pointer">
                      <Checkbox checked={!!formData[k]} className="mt-0.5" data-testid={`producto-${k}`}
                        onCheckedChange={(v) => setFormData({
                          ...formData, [k]: !!v,
                          // un servicio no lleva stock ni seriales
                          ...(k === 'es_servicio' && v ? { controla_serial: false } : {}),
                          ...(k === 'controla_serial' && v ? { es_servicio: false } : {}),
                        })} />
                      <span><span className="font-medium">{t}</span><span className="block text-xs text-muted-foreground">{ayuda}</span></span>
                    </label>
                  ))}
                </div>
                <div>
                  <Label>URL Imagen</Label>
                  <Input
                    value={formData.imagen_url}
                    onChange={(e) => setFormData({...formData, imagen_url: e.target.value})}
                    placeholder="https://..."
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <Button type="button" variant="outline" onClick={() => setDialogOpen(false)}>
                  Cancelar
                </Button>
                <Button type="submit" disabled={submitting} data-testid="guardar-producto-btn">
                  {submitting && <Loader2 className="h-4 w-4 animate-spin mr-2" />}
                  Guardar
                </Button>
              </div>
            </form>
          </DialogContent>
        </Dialog>
        )}
        </div>
      </div>

      {userPermisos.includes('productos.ver_costo') && <StockValorizado />}

      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2">
                <Package className="h-5 w-5" />
                Catálogo ({productosPagina.total.toLocaleString('es-PY')})
              </CardTitle>
              <div className="relative w-64">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input
                  placeholder="Buscar por nombre..."
                  className="pl-9"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  data-testid="buscar-producto"
                />
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted-foreground font-medium">Filtros:</span>
              <div className="relative">
                <Input
                  placeholder="ID..."
                  className="pl-3 pr-7 h-8 w-24 text-sm font-mono"
                  type="number"
                  value={searchId}
                  onChange={(e) => setSearchId(e.target.value)}
                />
                {searchId && (
                  <button
                    onClick={() => setSearchId('')}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
              <div className="relative">
                <Input
                  placeholder="Código (barra, interno, proveedor)..."
                  className="pl-3 pr-7 h-8 w-40 text-sm font-mono"
                  value={searchCodigo}
                  onChange={(e) => setSearchCodigo(e.target.value)}
                />
                {searchCodigo && (
                  <button
                    onClick={() => setSearchCodigo('')}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
              <div className="relative">
                <Input
                  placeholder="Marca..."
                  className="pl-3 pr-7 h-8 w-40 text-sm"
                  value={filterMarca}
                  onChange={(e) => setFilterMarca(e.target.value)}
                />
                {filterMarca && (
                  <button
                    onClick={() => setFilterMarca('')}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
              <div className="relative">
                <Input
                  placeholder={`${et.categoria}...`}
                  className="pl-3 pr-7 h-8 w-40 text-sm"
                  value={filterCategoria}
                  onChange={(e) => setFilterCategoria(e.target.value)}
                />
                {filterCategoria && (
                  <button
                    onClick={() => setFilterCategoria('')}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
              {(filterMarca || filterCategoria || searchId || searchCodigo) && (
                <button
                  onClick={() => { setFilterMarca(''); setFilterCategoria(''); setSearchId(''); setSearchCodigo(''); }}
                  className="text-xs text-muted-foreground hover:text-destructive flex items-center gap-1"
                >
                  <X className="h-3 w-3" /> Limpiar filtros
                </button>
              )}
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow className="table-compact">
                <TableHead className="w-16">ID</TableHead>
                <TableHead>Producto</TableHead>
                <TableHead>Código</TableHead>
                <TableHead>{et.categoria}</TableHead>
                <TableHead>Precio Costo</TableHead>
                <TableHead>Precio Venta</TableHead>
                <TableHead>Ganancia</TableHead>
                <TableHead>Proveedor</TableHead>
                <TableHead>Stock</TableHead>
                <TableHead className="w-40">Acciones</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filteredProductos.map((producto) => (
                <TableRow key={producto.id} data-testid={`producto-row-${producto.id}`}>
                  <TableCell className="font-mono text-sm font-bold">{producto.id}</TableCell>
                  <TableCell>
                    <div className="flex items-center gap-3">
                      {producto.imagen_url ? (
                        <div
                          className="relative w-10 h-10 cursor-pointer group"
                          onClick={() => {
                            setSelectedImage(resolverImagenUrl(producto.imagen_url));
                            setImageDialogOpen(true);
                          }}
                        >
                          <img
                            src={resolverImagenUrl(producto.imagen_url)}
                            alt=""
                            className="w-10 h-10 rounded object-cover"
                            loading="lazy"
                            decoding="async"
                            referrerPolicy="no-referrer"
                            onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }}
                          />
                          <div className="absolute inset-0 bg-black/50 opacity-0 group-hover:opacity-100 transition-opacity rounded flex items-center justify-center">
                            <Expand className="h-4 w-4 text-white" />
                          </div>
                        </div>
                      ) : (
                        <div className="w-10 h-10 rounded bg-muted flex items-center justify-center">
                          <Package className="h-5 w-5 text-muted-foreground" />
                        </div>
                      )}
                      <div>
                        <p className="font-medium">{producto.nombre}</p>
                        {producto.marca_nombre && (
                          <p className="text-xs text-muted-foreground">{producto.marca_nombre}</p>
                        )}
                        <EtiquetasProducto p={producto} modulos={modulos} />
                      </div>
                    </div>
                  </TableCell>
                  <TableCell className="font-mono text-sm">
                    <div>{producto.codigo_barra || '-'}</div>
                    {producto.codigo_proveedor && producto.codigo_proveedor !== producto.codigo_barra && (
                      <div className="text-xs text-muted-foreground" title="Código del proveedor">Prov. {producto.codigo_proveedor}</div>
                    )}
                  </TableCell>
                  <TableCell>{producto.categoria_nombre || '-'}</TableCell>
                  <TableCell className="font-mono-data">{formatCurrency(producto.precio_costo || 0)}</TableCell>
                  <TableCell className="font-mono-data">{formatCurrency(producto.precio_venta)}</TableCell>
                  <TableCell className="font-mono">
                    {(() => {
                      const costo = Number(producto.precio_costo || 0);
                      const venta = Number(producto.precio_venta || 0);
                      const gan = venta - costo;
                      const porc = costo > 0 ? Math.round((gan / costo) * 100) : null;
                      return (
                        <div className="flex flex-col">
                          <span>{formatCurrency(gan)}</span>
                          {porc !== null ? <span className="text-xs text-muted-foreground">{porc}%</span> : <span className="text-xs text-muted-foreground">-</span>}
                        </div>
                      );
                    })()}
                  </TableCell>
                  <TableCell>{producto.proveedor_nombre || '-'}</TableCell>
                  <TableCell>
                    {producto.es_servicio ? (
                      <Badge variant="outline">Servicio</Badge>
                    ) : (
                      <Badge variant={producto.stock_total > 0 ? "secondary" : "destructive"}>
                        {producto.stock_total}
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-1">
                      {userPermisos.includes('stock.entrada') && (
                        <Button
                          size="icon"
                          title="Agregar stock"
                          className="h-8 w-8 rounded-md bg-green-600 hover:bg-green-700 text-white shrink-0"
                          onClick={() => { setSelectedProductoId(producto.id); setEntradaDialogOpen(true); }}
                        >
                          <Plus className="h-5 w-5" strokeWidth={3} />
                        </Button>
                      )}
                      {userPermisos.includes('stock.salida') && (
                        <Button
                          size="icon"
                          title="Quitar stock"
                          className="h-8 w-8 rounded-md bg-red-600 hover:bg-red-700 text-white shrink-0"
                          onClick={() => { setSelectedProductoId(producto.id); setSalidaDialogOpen(true); }}
                        >
                          <Minus className="h-5 w-5" strokeWidth={3} />
                        </Button>
                      )}
                      {producto.codigo_barra && (
                        <Button variant="ghost" size="icon" title="Imprimir etiquetas" data-testid={`etiqueta-${producto.id}`}
                          onClick={() => setEtiquetas({ inicial: [{ producto, cantidad: Math.max(1, producto.stock_total || 1) }] })}>
                          <Tag className="h-4 w-4" />
                        </Button>
                      )}
                      {userPermisos.includes('productos.editar') && (
                        <Button variant="ghost" size="icon" onClick={() => handleEdit(producto)}>
                          <Edit className="h-4 w-4" />
                        </Button>
                      )}
                      {userPermisos.includes('productos.eliminar') && (
                        <Button variant="ghost" size="icon" onClick={() => handleDelete(producto.id)}>
                          <Trash2 className="h-4 w-4 text-destructive" />
                        </Button>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {filteredProductos.length > 0 && (
            <div className="flex items-center justify-between gap-3 pt-4 text-xs text-muted-foreground">
              <span>
                Mostrando {filteredProductos.length.toLocaleString('es-PY')} de {productosPagina.total.toLocaleString('es-PY')}
              </span>
              {filteredProductos.length < productosPagina.total && (
                <Button size="sm" variant="outline" onClick={cargarMas} disabled={cargandoMas} className="gap-1.5">
                  {cargandoMas && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Cargar más
                </Button>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Conflict Dialog */}
      <Dialog open={conflictModalOpen} onOpenChange={(open) => { setConflictModalOpen(open); if (!open) setCodigoConflicto(null); }}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <AlertTriangle className="h-5 w-5 text-amber-500" />
              Código de barra en conflicto
            </DialogTitle>
            <DialogDescription>
              El código <span className="font-mono">{formData.codigo_barra}</span> ya está asignado a otro producto.
            </DialogDescription>
          </DialogHeader>
          {codigoConflicto && (
            <div className="space-y-2 text-sm border rounded-md p-3 bg-muted/30">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Producto</span>
                <span className="font-medium text-right">{codigoConflicto.nombre}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">ID</span>
                <span className="font-mono">{codigoConflicto.id}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Fecha de creación</span>
                <span>{formatDate(codigoConflicto.creado_en)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Movimientos últimos 3 meses</span>
                <span>{codigoConflicto.tuvo_movimientos_3_meses ? 'Sí' : 'No'}</span>
              </div>
              <div className="flex justify-between items-center">
                <span className="text-muted-foreground">Estado</span>
                <Badge variant={codigoConflicto.activo ? 'secondary' : 'destructive'}>
                  {codigoConflicto.activo ? 'ACTIVO' : 'INACTIVO'}
                </Badge>
              </div>
            </div>
          )}
          {!isAdmin && (
            <p className="text-xs text-muted-foreground">
              No podés guardar con este código mientras esté en uso. Pedile a un administrador que lo libere, o cambiá el código.
            </p>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => { setConflictModalOpen(false); setCodigoConflicto(null); }}
            >
              Cancelar
            </Button>
            {isAdmin && (
              <Button
                type="button"
                variant="destructive"
                disabled={resolvingConflict}
                onClick={handleResolveConflict}
              >
                {resolvingConflict && <Loader2 className="h-4 w-4 animate-spin mr-2" />}
                Quitar código al otro producto y guardar
              </Button>
            )}
          </div>
        </DialogContent>
      </Dialog>

      {/* Image Preview Dialog */}
      <Dialog open={imageDialogOpen} onOpenChange={setImageDialogOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Imagen del Producto</DialogTitle>
          </DialogHeader>
          {selectedImage && (
            <img
              src={selectedImage}
              alt="Producto"
              className="w-full h-auto max-h-[70vh] object-contain rounded-lg"
            />
          )}
        </DialogContent>
      </Dialog>

      <EtiquetasDialog open={!!etiquetas} inicial={etiquetas?.inicial || []} onClose={() => setEtiquetas(null)} />
      <EntradaStockDialog
        open={entradaDialogOpen}
        onOpenChange={setEntradaDialogOpen}
        productoIdInicial={selectedProductoId}
        onSuccess={fetchData}
      />
      <SalidaStockDialog
        open={salidaDialogOpen}
        onOpenChange={setSalidaDialogOpen}
        productoIdInicial={selectedProductoId}
        onSuccess={fetchData}
      />
    </div>
  );
};

export default Productos;
