import React, { useState, useEffect, useRef } from 'react';
import { useApp } from '../context/AppContext';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Badge } from '../components/ui/badge';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../components/ui/select';
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from '../components/ui/popover';
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
} from '../components/ui/command';
import { cn } from '../lib/utils';
import ClienteCombobox, { nombreCliente } from '../components/ClienteCombobox';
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
} from '../components/ui/dialog';
import { 
  History, Search, Filter, Printer, FileText, Receipt, Eye, 
  Loader2, Calendar, DollarSign, User, XCircle, Edit, FileSpreadsheet, Check, ChevronsUpDown, X, FileMinus, ClipboardList
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import PrintModal from '../components/PrintModal';
import { EstadoFE } from '../components/FacturaElectronica';
import { useModulos } from '../lib/modulos';
import { DatePickerInput } from '../components/ui/date-picker-input';

const formatCurrency = (val) => {
  return new Intl.NumberFormat('es-PY', {
    style: 'currency',
    currency: 'PYG',
    minimumFractionDigits: 0,
    maximumFractionDigits: 0
  }).format(val || 0);
};

// "YYYY-MM-DD" -> "dd/MM/yyyy" (sin conversión de zona horaria)
const formatFechaISO = (iso) => {
  if (!iso) return '';
  const [y, m, d] = iso.split('-');
  return `${d}/${m}/${y}`;
};

const HistorialVentas = () => {
  const { api, empresa, API_URL, token, userPermisos, hasPermission } = useApp();
  const [ventas, setVentas] = useState([]);
  // Factura electrónica de cada venta de la lista (sólo con el módulo fe)
  const modulos = useModulos();
  const navigate = useNavigate();
  const [facturasFE, setFacturasFE] = useState({});
  const [versionFE, setVersionFE] = useState(0);
  // Cliente elegido en el filtro (se busca en el servidor, ya no se descarga la lista)
  const [clienteFiltro, setClienteFiltro] = useState(null);
const [usuarios, setUsuarios] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedVenta, setSelectedVenta] = useState(null);
  const [detailDialogOpen, setDetailDialogOpen] = useState(false);
  
  // Print modal state
  const [printModalOpen, setPrintModalOpen] = useState(false);
  const [printVentaId, setPrintVentaId] = useState(null);
  const [printVentaEstado, setPrintVentaEstado] = useState(null);
  
  // Filters
  const [filters, setFilters] = useState({
    fecha_desde: '',
    fecha_hasta: '',
    cliente_id: '',
    usuario_id: '',
    estado: '',
    monto_min: '',
    monto_max: '',
  });
  const [showFilters, setShowFilters] = useState(false);
  const [limit, setLimit] = useState(100);
const [usuarioSearch, setUsuarioSearch] = useState('');
const [usuarioPopoverOpen, setUsuarioPopoverOpen] = useState(false);

  const fetchVentasWithLimit = async (newLimit) => {
    setLimit(newLimit);
    if (!empresa?.id) return;
    setLoading(true);
    try {
      let endpoint = `/ventas?empresa_id=${empresa.id}`;
      if (filters.fecha_desde) endpoint += `&fecha_desde=${filters.fecha_desde}`;
      if (filters.fecha_hasta) endpoint += `&fecha_hasta=${filters.fecha_hasta}`;
      if (filters.cliente_id && filters.cliente_id !== 'all') endpoint += `&cliente_id=${filters.cliente_id}`;
      if (filters.usuario_id && filters.usuario_id !== 'all') endpoint += `&usuario_id=${filters.usuario_id}`;
      if (filters.estado && filters.estado !== 'all') endpoint += `&estado=${filters.estado}`;
      if (filters.monto_min) endpoint += `&monto_min=${filters.monto_min}`;
      if (filters.monto_max) endpoint += `&monto_max=${filters.monto_max}`;
      endpoint += `&limit=${newLimit}`;
      const data = await api(endpoint);
      setVentas(data);
    } catch (e) {
      toast.error('Error al cargar ventas');
    } finally {
      setLoading(false);
    }
  };

  const fetchVentas = async () => {
    if (!empresa?.id) return;
    setLoading(true);
    try {
      let endpoint = `/ventas?empresa_id=${empresa.id}`;
      
      if (filters.fecha_desde) endpoint += `&fecha_desde=${filters.fecha_desde}`;
      if (filters.fecha_hasta) endpoint += `&fecha_hasta=${filters.fecha_hasta}`;
      if (filters.cliente_id && filters.cliente_id !== 'all') endpoint += `&cliente_id=${filters.cliente_id}`;
      if (filters.usuario_id && filters.usuario_id !== 'all') endpoint += `&usuario_id=${filters.usuario_id}`;
      if (filters.estado && filters.estado !== 'all') endpoint += `&estado=${filters.estado}`;
      if (filters.monto_min) endpoint += `&monto_min=${filters.monto_min}`;
      if (filters.monto_max) endpoint += `&monto_max=${filters.monto_max}`;
      endpoint += `&limit=${limit}`;
      
      const data = await api(endpoint);
      setVentas(data);
    } catch (e) {
      toast.error('Error al cargar ventas');
    } finally {
      setLoading(false);
    }
  };

  const fetchData = async () => {
    if (!empresa?.id) return;
    try {
      const usuariosData = await api(`/usuarios?empresa_id=${empresa.id}`);
      setUsuarios(usuariosData);
    } catch (e) {
      console.error('Error fetching data:', e);
    }
  };

  useEffect(() => {
    fetchData();
    fetchVentas();
  }, [empresa?.id]);

  const handleFilter = () => {
    fetchVentas();
  };

  const handleClearFilters = () => {
    setFilters({
      fecha_desde: '',
      fecha_hasta: '',
      cliente_id: '',
      usuario_id: '',
      estado: '',
      monto_min: '',
      monto_max: '',
    });
    setClienteFiltro(null);
    setUsuarioSearch('');
setTimeout(fetchVentas, 100);
  };

  const handleViewDetail = async (venta) => {
    setDetailDialogOpen(true);
    setSelectedVenta(venta); // Show modal with current data first
    
    // Fetch fresh data from backend with product/materia names
    try {
      const freshData = await api(`/ventas/${venta.id}`);
      setSelectedVenta(freshData);
    } catch (e) {
      console.error('Error fetching venta detail:', e);
    }
  };

  const handlePrint = (ventaId, ventaEstado) => {
    setPrintVentaId(ventaId);
    setPrintVentaEstado(ventaEstado);
    setPrintModalOpen(true);
  };

  const handleAnular = async (ventaId) => {
    if (!window.confirm('¿Está seguro de anular esta venta?')) return;
    try {
      const anulada = await api(`/ventas/${ventaId}/anular`, { method: 'POST' });
      toast.success('Venta anulada');
      // Qué pasó con la factura electrónica: cancelada en SIFEN o nota de crédito
      if (anulada?.aviso_fiscal) toast.info(anulada.aviso_fiscal, { duration: 10000 });
      setVersionFE((v) => v + 1);
      fetchVentas();
    } catch (e) {
      toast.error(e.message || 'Error al anular venta');
    }
  };

  const buildHistorialUrl = (base) => {
    let url = `${API_URL}/reportes/${base}?empresa_id=${empresa.id}`;
    if (filters.fecha_desde) url += `&fecha_desde=${filters.fecha_desde}`;
    if (filters.fecha_hasta) url += `&fecha_hasta=${filters.fecha_hasta}`;
    if (filters.cliente_id && filters.cliente_id !== 'all') url += `&cliente_id=${filters.cliente_id}`;
    if (filters.usuario_id && filters.usuario_id !== 'all') url += `&usuario_id=${filters.usuario_id}`;
    if (filters.estado && filters.estado !== 'all') url += `&estado=${filters.estado}`;
    if (filters.monto_min) url += `&monto_min=${filters.monto_min}`;
    if (filters.monto_max) url += `&monto_max=${filters.monto_max}`;
    return url;
  };

  const handleDescargarPDF = async () => {
    if (!empresa?.id) { toast.error('No se ha seleccionado una empresa'); return; }
    if (ventas.length === 0) { toast.error('No hay ventas para exportar'); return; }
    try {
      const url = buildHistorialUrl('historial-ventas');
      const response = await fetch(url, { headers: { 'Authorization': `Bearer ${token}` } });
      if (!response.ok) throw new Error('Error al generar PDF');
      const blob = await response.blob();
      const downloadUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = downloadUrl;
      link.download = `historial-ventas-${new Date().toISOString().split('T')[0]}.pdf`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(downloadUrl);
      toast.success('PDF descargado exitosamente');
    } catch (e) {
      console.error('Error downloading PDF:', e);
      toast.error('Error al descargar PDF');
    }
  };

  const handleDescargarExcel = async () => {
    if (!empresa?.id) { toast.error('No se ha seleccionado una empresa'); return; }
    if (ventas.length === 0) { toast.error('No hay ventas para exportar'); return; }
    try {
      const url = buildHistorialUrl('historial-ventas/excel');
      const response = await fetch(url, { headers: { 'Authorization': `Bearer ${token}` } });
      if (!response.ok) throw new Error('Error al generar Excel');
      const blob = await response.blob();
      const downloadUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = downloadUrl;
      link.download = `historial-ventas-${new Date().toISOString().split('T')[0]}.xlsx`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(downloadUrl);
      toast.success('Excel descargado exitosamente');
    } catch (e) {
      console.error('Error downloading Excel:', e);
      toast.error('Error al descargar Excel');
    }
  };

  useEffect(() => {
    if (!modulos.fe || ventas.length === 0) return;
    const ids = ventas.filter((v) => v.estado === 'CONFIRMADA').slice(0, 200).map((v) => v.id).join(',');
    if (ids) api(`/fiscal/ventas/estados?ids=${ids}`).then(setFacturasFE).catch(() => {});
  }, [api, modulos.fe, ventas, versionFE]);

  const getEstadoBadge = (estado) => {
    switch (estado) {
      case 'CONFIRMADA':
        return <Badge className="bg-green-500 text-white hover:bg-green-600">Confirmada</Badge>;
      case 'PENDIENTE':
        return <Badge className="bg-yellow-500 text-white hover:bg-yellow-600">Pendiente</Badge>;
      case 'ANULADA':
        return <Badge variant="destructive">Anulada</Badge>;
      case 'BORRADOR':
        return <Badge variant="outline">Borrador</Badge>;
      default:
        return <Badge>{estado}</Badge>;
    }
  };

  if (loading && ventas.length === 0) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  return (
    <div className="space-y-6" data-testid="historial-ventas-page">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Historial de Ventas</h1>
          <p className="text-muted-foreground">Consulta y reimpresión de documentos</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button 
            variant="outline" 
            onClick={() => setShowFilters(!showFilters)}
            data-testid="toggle-filters-btn"
          >
            <Filter className="mr-2 h-4 w-4" />
            {showFilters ? 'Ocultar Filtros' : 'Mostrar Filtros'}
          </Button>
          <div className="flex items-center gap-2">
            <span className="text-sm text-muted-foreground whitespace-nowrap">Boletas a cargar:</span>
            <div className="flex rounded-md border border-input overflow-hidden">
              {[{label: '100', value: 100}, {label: '200', value: 200}, {label: 'Todo', value: 0}].map(opt => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => fetchVentasWithLimit(opt.value)}
                  className={`px-3 py-1.5 text-sm font-medium transition-colors ${
                    limit === opt.value
                      ? 'bg-primary text-primary-foreground'
                      : 'bg-background text-foreground hover:bg-muted'
                  } border-r border-input last:border-r-0`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
          {userPermisos.includes('reportes.exportar') && (
          <Button 
            variant="outline"
            onClick={handleDescargarExcel}
            disabled={ventas.length === 0}
          >
            <FileSpreadsheet className="mr-2 h-4 w-4" />
            Excel
          </Button>
          )}
          <Button 
            onClick={handleDescargarPDF}
            disabled={ventas.length === 0}
          >
            <FileText className="mr-2 h-4 w-4" />
            PDF
          </Button>
        </div>
      </div>

      {/* Filters Panel */}
      {showFilters && (
        <Card>
          <CardContent className="pt-6">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              <div>
                <Label>Fecha Desde</Label>
                <DatePickerInput
                  value={filters.fecha_desde}
                  onChange={(val) => setFilters({...filters, fecha_desde: val})}
                />
              </div>
              <div>
                <Label>Fecha Hasta</Label>
                <DatePickerInput
                  value={filters.fecha_hasta}
                  onChange={(val) => setFilters({...filters, fecha_hasta: val})}
                />
              </div>
              <div>
                <Label>Cliente</Label>
                {filters.cliente_id && filters.cliente_id !== 'all' ? (
                  <div className="flex items-center gap-2 border rounded-md px-3 py-2 bg-muted/30 h-10">
                    <span className="text-sm flex-1 truncate">
                      {clienteFiltro ? nombreCliente(clienteFiltro) : filters.cliente_id}
                    </span>
                    <button
                      type="button"
                      className="text-muted-foreground hover:text-foreground"
                      onClick={() => { setFilters({...filters, cliente_id: ''}); setClienteFiltro(null); }}
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ) : (
                  <ClienteCombobox
                    value={null}
                    onChange={(c) => {
                      setClienteFiltro(c);
                      setFilters({ ...filters, cliente_id: c.id.toString() });
                    }}
                    placeholder="Todos los clientes"
                    className="h-10"
                    contentClassName="w-[280px]"
                    align="start"
                  />
                )}
              </div>
              <div>
                <Label>Vendedor</Label>
                {filters.usuario_id && filters.usuario_id !== 'all' ? (
                  <div className="flex items-center gap-2 border rounded-md px-3 py-2 bg-muted/30 h-10">
                    <span className="text-sm flex-1 truncate">
                      {(() => { const u = usuarios.find(x => x.id.toString() === filters.usuario_id); return u ? `${u.nombre} ${u.apellido || ''}`.trim() : filters.usuario_id; })()}
                    </span>
                    <button
                      type="button"
                      className="text-muted-foreground hover:text-foreground"
                      onClick={() => { setFilters({...filters, usuario_id: ''}); setUsuarioSearch(''); }}
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ) : (
                  <Popover open={usuarioPopoverOpen} onOpenChange={setUsuarioPopoverOpen}>
                    <PopoverTrigger asChild>
                      <Button variant="outline" role="combobox" className="w-full justify-between h-10 font-normal">
                        <span className="text-muted-foreground">Todos los vendedores</span>
                        <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
                      </Button>
                    </PopoverTrigger>
                    <PopoverContent className="w-[280px] p-0" align="start">
                      <Command>
                        <CommandInput
                          placeholder="Buscar vendedor..."
                          value={usuarioSearch}
                          onValueChange={setUsuarioSearch}
                        />
                        <CommandEmpty>No se encontraron vendedores</CommandEmpty>
                        <CommandGroup className="max-h-60 overflow-auto">
                          {usuarios
                            .filter(u => {
                              const q = usuarioSearch.toLowerCase();
                              return !q || `${u.nombre} ${u.apellido || ''}`.toLowerCase().includes(q);
                            })
                            .slice(0, 60)
                            .map((u) => (
                              <CommandItem
                                key={u.id}
                                value={`${u.nombre} ${u.apellido || ''}`}
                                onSelect={() => {
                                  setFilters({...filters, usuario_id: u.id.toString()});
                                  setUsuarioPopoverOpen(false);
                                  setUsuarioSearch('');
                                }}
                              >
                                <Check className={cn('mr-2 h-4 w-4', filters.usuario_id === u.id.toString() ? 'opacity-100' : 'opacity-0')} />
                                {u.nombre} {u.apellido || ''}
                              </CommandItem>
                            ))}
                        </CommandGroup>
                      </Command>
                    </PopoverContent>
                  </Popover>
                )}
              </div>
              <div>
                <Label>Estado</Label>
                <Select 
                  value={filters.estado || 'all'} 
                  onValueChange={(v) => setFilters({...filters, estado: v})}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Todos" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Todos</SelectItem>
                    <SelectItem value="CONFIRMADA">Confirmadas</SelectItem>
                    <SelectItem value="PENDIENTE">Pendientes</SelectItem>
                    <SelectItem value="ANULADA">Anuladas</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>Monto Mínimo</Label>
                <Input
                  type="number"
                  placeholder="0"
                  value={filters.monto_min}
                  onChange={(e) => setFilters({...filters, monto_min: e.target.value})}
                />
              </div>
              <div>
                <Label>Monto Máximo</Label>
                <Input
                  type="number"
                  placeholder="0"
                  value={filters.monto_max}
                  onChange={(e) => setFilters({...filters, monto_max: e.target.value})}
                />
              </div>
            </div>
            <div className="flex gap-2 mt-4">
              <Button onClick={handleFilter}>
                <Search className="mr-2 h-4 w-4" />
                Buscar
              </Button>
              <Button variant="outline" onClick={handleClearFilters}>
                Limpiar
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Sales Table */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <History className="h-5 w-5" />
            Ventas ({ventas.length}{limit > 0 ? ` — últimos ${limit}` : ''})
          </CardTitle>
        </CardHeader>
        <CardContent>
          {ventas.length === 0 ? (
            <div className="text-center py-12">
              <History className="h-12 w-12 text-muted-foreground mx-auto mb-4" />
              <p className="text-muted-foreground">No hay ventas registradas</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className="table-compact">
                    <TableHead>N.º</TableHead>
                    <TableHead>Fecha</TableHead>
                    <TableHead>Cliente</TableHead>
                    <TableHead>Tipo Pago</TableHead>
                    <TableHead className="text-right">Total</TableHead>
                    <TableHead className="text-right">Costo</TableHead>
                    <TableHead className="text-right">Ganancia</TableHead>
                    <TableHead>Estado</TableHead>
                    <TableHead className="w-32">Acciones</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {ventas.map((venta) => {
                    const mostrarCostos = venta.estado === 'CONFIRMADA';
                    const ganancia = mostrarCostos ? (venta.ganancia ?? null) : null;
                    const costoTotal = mostrarCostos ? (venta.costo_total ?? null) : null;
                    const gananciaPct = costoTotal > 0 && ganancia !== null
                      ? Math.round((ganancia / costoTotal) * 100)
                      : null;
                    return (
                    <TableRow key={venta.id}>
                      <TableCell className="font-mono text-sm" title={`Venta #${venta.id}`}>
                        {venta.numero_nota ?? venta.id}
                        {venta.numero_factura && (
                          <span className="block text-[11px] text-muted-foreground" title="Factura">F {venta.numero_factura}</span>
                        )}
                        {venta.regimen_turismo && <Badge variant="outline" className="text-[10px] px-1 py-0 mt-0.5">Turismo</Badge>}
                      </TableCell>
                      <TableCell>
                        {new Date(venta.creado_en).toLocaleDateString('es-PY')}
                        <span className="text-xs text-muted-foreground block">
                          {new Date(venta.creado_en).toLocaleTimeString('es-PY', { 
                            hour: '2-digit', 
                            minute: '2-digit'
                          })}
                        </span>
                        {(venta.fecha_impresion_boleta || venta.fecha_impresion_factura) && (
                          <Badge
                            className="badge-info mt-1 text-[10px] px-1.5 py-0 font-normal"
                            title={[
                              venta.fecha_impresion_boleta && `Boleta se imprime con fecha ${formatFechaISO(venta.fecha_impresion_boleta)}`,
                              venta.fecha_impresion_factura && `Factura se imprime con fecha ${formatFechaISO(venta.fecha_impresion_factura)}`,
                              'La fecha real de la venta no fue modificada.'
                            ].filter(Boolean).join('\n')}
                          >
                            Fecha impr. editada
                          </Badge>
                        )}
                      </TableCell>
                      <TableCell>
                        <span className="font-medium">{venta.cliente_nombre}</span>
                        {venta.vendedor_nombre && (
                          <span className="text-xs text-muted-foreground block">Vend.: {venta.vendedor_nombre}</span>
                        )}
                        {venta.cliente_ruc && (
                          <span className="text-xs text-muted-foreground block">
                            RUC: {venta.cliente_ruc}
                          </span>
                        )}
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline">{venta.tipo_pago || 'EFECTIVO'}</Badge>
                      </TableCell>
                      <TableCell className="text-right font-mono-data font-medium">
                        {formatCurrency(venta.total)}
                      </TableCell>
                      <TableCell className="text-right font-mono-data text-muted-foreground">
                        {costoTotal > 0 ? formatCurrency(costoTotal) : <span className="text-xs">—</span>}
                      </TableCell>
                      <TableCell className="text-right font-mono-data">
                        {ganancia !== null && costoTotal > 0 ? (
                          <span className={ganancia >= 0 ? 'text-green-600 dark:text-green-400 font-medium' : 'text-red-600 dark:text-red-400 font-medium'}>
                            {formatCurrency(ganancia)}
                            {gananciaPct !== null && (
                              <span className="ml-1 text-xs opacity-70">({gananciaPct}%)</span>
                            )}
                          </span>
                        ) : <span className="text-xs text-muted-foreground">—</span>}
                      </TableCell>
                      <TableCell>
                        {getEstadoBadge(venta.estado)}
                        {facturasFE[venta.id] && (
                          <span className="ml-1" title={`Factura electrónica ${facturasFE[venta.id].numero}`}>
                            <EstadoFE documento={facturasFE[venta.id]} />
                          </span>
                        )}
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-1">
                          {venta.estado === 'PENDIENTE' && (
                            <Button 
                              variant="ghost" 
                              size="icon" 
                              onClick={() => window.location.href = `/ventas?edit=${venta.id}`}
                              title="Editar venta pendiente"
                            >
                              <Edit className="h-4 w-4 text-yellow-600" />
                            </Button>
                          )}
                          <Button 
                            variant="ghost" 
                            size="icon" 
                            onClick={() => handleViewDetail(venta)}
                            title="Ver detalle"
                          >
                            <Eye className="h-4 w-4" />
                          </Button>
                          <Button 
                            variant="ghost" 
                            size="icon" 
                            onClick={() => handlePrint(venta.id, venta.estado)}
                            title="Imprimir"
                            disabled={venta.estado === 'ANULADA'}
                          >
                            <Printer className="h-4 w-4" />
                          </Button>
                          {venta.estado === 'CONFIRMADA' && modulos?.recibos === true && hasPermission('notas_credito.crear') && (
                            <Button variant="ghost" size="icon" title="Nota de crédito" onClick={() => navigate(`/notas-credito?venta=${venta.id}`)}
                                    data-testid={`nc-desde-${venta.id}`}>
                              <FileMinus className="h-4 w-4" />
                            </Button>
                          )}
                          {venta.estado === 'CONFIRMADA' && modulos?.remisiones === true && hasPermission('remisiones.crear') && (
                            <Button variant="ghost" size="icon" title="Nota de remisión" onClick={() => navigate(`/remisiones?venta=${venta.id}`)}
                                    data-testid={`rem-desde-${venta.id}`}>
                              <ClipboardList className="h-4 w-4" />
                            </Button>
                          )}
                          {venta.estado !== 'ANULADA' && userPermisos.includes('ventas.anular') && (
                            <Button 
                              variant="ghost" 
                              size="icon" 
                              onClick={() => handleAnular(venta.id)}
                              title="Anular"
                            >
                              <XCircle className="h-4 w-4 text-destructive" />
                            </Button>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          )}
          {limit > 0 && ventas.length >= limit && (
            <div className="flex justify-center pt-4 pb-2">
              <Button
                variant="outline"
                onClick={() => fetchVentasWithLimit(limit + 100)}
                disabled={loading}
              >
                {loading ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
                Cargar 100 más
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Detail Dialog */}
      <Dialog open={detailDialogOpen} onOpenChange={setDetailDialogOpen}>
        <DialogContent className="max-w-2xl">
          <DialogDescription className="hidden">Detalles de la venta</DialogDescription>
          <DialogHeader>
            <DialogTitle>
              {selectedVenta?.numero_nota ? `Nota de pedido N.º ${selectedVenta.numero_nota}` : `Detalle de Venta #${selectedVenta?.id}`}
            </DialogTitle>
          </DialogHeader>
          {selectedVenta && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label className="text-muted-foreground">Cliente</Label>
                  <p className="font-medium">{selectedVenta.cliente_nombre}</p>
                </div>
                <div>
                  <Label className="text-muted-foreground">Fecha</Label>
                  <p className="font-medium">
                    {new Date(selectedVenta.creado_en).toLocaleString('es-PY', { timeZone: 'America/Asuncion' })}
                  </p>
                </div>
                <div>
                  <Label className="text-muted-foreground">Tipo de Pago</Label>
                  <p className="font-medium">{selectedVenta.tipo_pago || 'EFECTIVO'}</p>
                </div>
                <div>
                  <Label className="text-muted-foreground">Estado</Label>
                  <p>{getEstadoBadge(selectedVenta.estado)}</p>
                </div>
                {selectedVenta.vendedor_nombre && (
                  <div>
                    <Label className="text-muted-foreground">Vendedor/a</Label>
                    <p className="font-medium">{selectedVenta.vendedor_nombre}</p>
                  </div>
                )}
                {selectedVenta.numero_factura && (
                  <div>
                    <Label className="text-muted-foreground">Factura</Label>
                    <p className="font-medium font-mono">{selectedVenta.numero_factura}
                      {selectedVenta.timbrado && <span className="text-xs text-muted-foreground"> · timbrado {selectedVenta.timbrado}</span>}
                    </p>
                  </div>
                )}
                {selectedVenta.tipo_pago === 'CREDITO' && selectedVenta.dias_credito > 0 && (
                  <div>
                    <Label className="text-muted-foreground">Plazo</Label>
                    <p className="font-medium">{selectedVenta.dias_credito} días</p>
                  </div>
                )}
                {selectedVenta.regimen_turismo && (
                  <div>
                    <Label className="text-muted-foreground">Régimen turismo</Label>
                    <p className="font-medium">Pasaporte {selectedVenta.pasaporte}{selectedVenta.pais ? ` (${selectedVenta.pais})` : ''}</p>
                  </div>
                )}
              </div>
              
              <div>
                <Label className="text-muted-foreground mb-2 block">Items</Label>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Cantidad</TableHead>
                      <TableHead>Descripción</TableHead>
                      <TableHead className="text-right">Precio Unit.</TableHead>
                      <TableHead className="text-right">Total</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {selectedVenta.items?.map((item, idx) => (
                      <TableRow key={idx}>
                        <TableCell>{item.cantidad}</TableCell>
                        <TableCell>
                          {item.producto_nombre || item.materia_nombre || item.descripcion || `Producto #${item.producto_id || item.materia_laboratorio_id}`}
                          {item.seriales?.length > 0 && <span className="block text-[11px] font-mono text-muted-foreground break-all">S/N {item.seriales.join(', ')}</span>}
                        </TableCell>
                        <TableCell className="text-right font-mono-data">
                          {formatCurrency(item.precio_unitario)}
                        </TableCell>
                        <TableCell className="text-right font-mono-data">
                          {formatCurrency(item.total)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>

              <div className="flex justify-between items-center pt-4 border-t">
                <div className="space-y-1">
                  <p className="text-sm text-muted-foreground">
                    Descuento: {formatCurrency(selectedVenta.descuento || 0)}
                  </p>
                  <p className="text-sm text-muted-foreground">
                    IVA incluido: {formatCurrency(selectedVenta.iva || 0)}
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-sm text-muted-foreground">Total</p>
                  <p className="text-2xl font-bold font-mono-data">
                    {formatCurrency(selectedVenta.total)}
                  </p>
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-4">
                <Button variant="outline" onClick={() => setDetailDialogOpen(false)}>
                  Cerrar
                </Button>
                <Button onClick={() => {
                  setDetailDialogOpen(false);
                  handlePrint(selectedVenta.id, selectedVenta.estado);
                }}>
                  <Printer className="mr-2 h-4 w-4" />
                  Imprimir
                </Button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Print Modal */}
      <PrintModal 
        open={printModalOpen} 
        onOpenChange={(abierto) => { setPrintModalOpen(abierto); if (!abierto) setVersionFE((v) => v + 1); }}
        ventaId={printVentaId}
        ventaEstado={printVentaEstado}
        onPrintComplete={fetchVentas}
      />
    </div>
  );
};

export default HistorialVentas;
