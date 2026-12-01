// Compras (módulo compras): la factura del proveedor como documento.
// Al grabarla, cada renglón hace la misma entrada de stock que POST /stock/entrada (costo promedio ponderado,
// precio de venta) y, si es a crédito, queda UNA deuda con el proveedor por la factura entera (se paga en
// Proveedores). Los gastos (flete, despacho) los reparte el servidor entre los renglones: suben el costo, no la deuda.
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useApp } from '../context/AppContext';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Badge } from '../components/ui/badge';
import { Textarea } from '../components/ui/textarea';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '../components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { DatePickerInput } from '../components/ui/date-picker-input';
import { Truck, Plus, Barcode, Trash2, Loader2, Search, Eye, PackagePlus, FileDown, X, Tag, ScanLine } from 'lucide-react';
import { toast } from 'sonner';
import { cn } from '../lib/utils';
import EtiquetasDialog from '../components/Etiquetas';
import { useModulos } from '../lib/modulos';

const gs = (n) => 'Gs. ' + Math.round(Number(n) || 0).toLocaleString('es-PY');
const hoyIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const fCorta = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('/') : '—');
const CABECERA_VACIA = () => ({
  proveedor_id: '', almacen_id: '', factura_proveedor: '', timbrado: '', fecha: hoyIso(), condicion: 'CONTADO',
  dias_credito: '30', gasto_concepto: 'Flete y despacho', gasto_monto: '', observaciones: '',
});
// Seriales pegados o escaneados: uno por línea (también separados por espacios, comas o punto y coma)
const listaSeriales = (texto) => (texto || '').split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean);

/** Reparte los gastos entre los renglones según su valor (igual que el servidor, compras.prorratear) */
const costosFinales = (lineas, gastos) => {
  const valores = lineas.map((x) => x.cantidad * x.costo_unitario);
  const total = valores.reduce((s, v) => s + v, 0);
  const pesos = total > 0 ? valores : lineas.map((x) => x.cantidad);
  const base = total > 0 ? total : pesos.reduce((s, v) => s + v, 0);
  return lineas.map((x, i) => (gastos > 0 && base > 0 ? Math.round(x.costo_unitario + (gastos * pesos[i]) / base / x.cantidad) : x.costo_unitario));
};

/** Alta rápida de un producto que llega por primera vez */
function AltaRapida({ codigo, proveedorId, onClose, onCreado }) {
  const { api, empresa, etiquetas } = useApp();
  const serialesActivo = useModulos()?.seriales === true;
  const [categorias, setCategorias] = useState([]);
  const [f, setF] = useState({});
  const [guardando, setGuardando] = useState(false);
  useEffect(() => {
    if (!codigo) return;
    setF({ nombre: '', codigo_barra: codigo, codigo_proveedor: '', categoria_id: '', precio_costo: '', precio_venta: '', tasa_iva: '10', unidades_por_caja: '1', controla_serial: false });
    api(`/categorias?empresa_id=${empresa.id}`).then(setCategorias).catch(() => {});
  }, [codigo, api, empresa?.id]);
  if (!codigo) return null;
  const guardar = async () => {
    if (!f.nombre.trim() || !f.precio_venta) { toast.error('Descripción y precio de venta son obligatorios'); return; }
    setGuardando(true);
    try {
      const p = await api('/productos', {
        method: 'POST',
        body: JSON.stringify({
          empresa_id: empresa.id, nombre: f.nombre.trim(), codigo_barra: f.codigo_barra.trim() || null,
          codigo_proveedor: f.codigo_proveedor.trim() || null, proveedor_id: proveedorId ? Number(proveedorId) : null,
          categoria_id: f.categoria_id ? Number(f.categoria_id) : null, precio_costo: Number(f.precio_costo) || 0,
          precio_venta: Number(f.precio_venta), tasa_iva: Number(f.tasa_iva), unidades_por_caja: Math.max(1, parseInt(f.unidades_por_caja, 10) || 1),
          controla_serial: serialesActivo && !!f.controla_serial,
        }),
      });
      toast.success(`Producto ${p.nombre} creado`);
      onCreado({ ...p, codigo_proveedor: f.codigo_proveedor.trim() || null });
    } catch (e) { toast.error(e.message); } finally { setGuardando(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-md">
        <DialogDescription className="hidden">Alta rápida de producto</DialogDescription>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><PackagePlus className="h-5 w-5" />Producto nuevo</DialogTitle></DialogHeader>
        <p className="text-sm text-muted-foreground">El código <span className="font-mono">{codigo}</span> no existe. Si es el del proveedor, pasalo al segundo campo.</p>
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2"><Label>Descripción *</Label><Input value={f.nombre || ''} onChange={(e) => setF({ ...f, nombre: e.target.value })} autoFocus data-testid="alta-nombre" /></div>
          <div><Label>Código de barras</Label><Input value={f.codigo_barra || ''} onChange={(e) => setF({ ...f, codigo_barra: e.target.value })} className="font-mono" /></div>
          <div><Label>Código del proveedor</Label><Input value={f.codigo_proveedor || ''} onChange={(e) => setF({ ...f, codigo_proveedor: e.target.value })} className="font-mono" /></div>
          <div className="col-span-2"><Label>{etiquetas?.categoria || 'Categoría'}</Label>
            <Select value={f.categoria_id || ''} onValueChange={(v) => setF({ ...f, categoria_id: v })}>
              <SelectTrigger><SelectValue placeholder="Elegir" /></SelectTrigger>
              <SelectContent>{categorias.map((c) => <SelectItem key={c.id} value={String(c.id)}>{c.nombre}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          <div><Label>Costo</Label><Input type="number" value={f.precio_costo || ''} onChange={(e) => setF({ ...f, precio_costo: e.target.value })} /></div>
          <div><Label>Venta *</Label><Input type="number" value={f.precio_venta || ''} onChange={(e) => setF({ ...f, precio_venta: e.target.value })} data-testid="alta-venta" /></div>
          <div><Label>IVA</Label>
            <Select value={f.tasa_iva || '10'} onValueChange={(v) => setF({ ...f, tasa_iva: v })}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent><SelectItem value="10">10 %</SelectItem><SelectItem value="5">5 %</SelectItem><SelectItem value="0">Exento</SelectItem></SelectContent>
            </Select>
          </div>
          <div><Label>Unidades por caja</Label><Input type="number" min="1" value={f.unidades_por_caja || ''} onChange={(e) => setF({ ...f, unidades_por_caja: e.target.value })} /></div>
          {serialesActivo && (
            <label className="col-span-2 flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.controla_serial} onChange={(e) => setF({ ...f, controla_serial: e.target.checked })} data-testid="alta-serial" />Controla número de serie (uno por unidad)</label>
          )}
        </div>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button><Button onClick={guardar} disabled={guardando} data-testid="alta-guardar">{guardando && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Crear y agregar</Button></div>
      </DialogContent>
    </Dialog>
  );
}

/** Formulario de compra nueva */
function NuevaCompra({ open, onClose, onGrabada }) {
  const { api, empresa, hasPermission } = useApp();
  const serialesActivo = useModulos()?.seriales === true;
  const [proveedores, setProveedores] = useState([]);
  const [almacenes, setAlmacenes] = useState([]);
  const [cab, setCab] = useState(CABECERA_VACIA);
  const [lineas, setLineas] = useState([]);
  const [codigo, setCodigo] = useState('');
  const [altaCodigo, setAltaCodigo] = useState(null);
  const [grabando, setGrabando] = useState(false);

  useEffect(() => {
    if (!open || !empresa?.id) return;
    setCab(CABECERA_VACIA()); setLineas([]); setCodigo('');
    api(`/proveedores?empresa_id=${empresa.id}`).then(setProveedores).catch(() => {});
    api(`/almacenes?empresa_id=${empresa.id}`).then((l) => {
      setAlmacenes(l);
      const tienda = l.find((a) => a.nombre === 'Tienda') || l[0];
      if (tienda) setCab((c) => ({ ...c, almacen_id: String(tienda.id) }));
    }).catch(() => {});
  }, [open, api, empresa?.id]);

  const agregar = (p) => {
    if (p.es_servicio) { toast.error(`${p.nombre} es un servicio: no lleva stock`); return; }
    setLineas((l) => {
      const pc = p.unidades_por_caja || 1;
      const i = l.findIndex((x) => x.producto_id === p.id);
      if (i >= 0) {
        const n = [...l]; const cantidad = n[i].cantidad + pc;
        n[i] = { ...n[i], cantidad, cajas: pc > 1 && cantidad % pc === 0 ? cantidad / pc : null }; return n;
      }
      return [...l, {
        producto_id: p.id, nombre: p.nombre, codigo: p.codigo_barra || p.codigo_interno, codigo_proveedor: p.codigo_proveedor || '',
        unidades_por_caja: pc, cantidad: pc, cajas: pc > 1 ? 1 : null, costo_unitario: Number(p.precio_costo) || 0,
        costo_anterior: Number(p.precio_costo) || 0, precio_venta: Number(p.precio_venta) || 0, stock: p.stock_total ?? null,
        controla_serial: !!p.controla_serial, seriales: '',
      }];
    });
  };
  const buscar = async () => {
    const c = codigo.trim(); if (!c) return;
    const qs = new URLSearchParams({ empresa_id: empresa.id, codigo: c });
    if (cab.proveedor_id) qs.set('proveedor_id', cab.proveedor_id);
    try { agregar(await api(`/compras/producto?${qs}`)); setCodigo(''); } catch (e) {
      if (e.message !== 'Producto no encontrado') toast.error(e.message);
      else if (hasPermission('productos.crear')) setAltaCodigo(c);
      else toast.error(`El código ${c} no existe. Pedí que den de alta el producto.`);
    }
  };
  const cambiar = (i, k, v) => setLineas((l) => {
    const n = [...l]; const x = { ...n[i], [k]: v };
    if (k === 'cajas') x.cantidad = Math.max(1, Number(v) || 1) * x.unidades_por_caja;
    if (k === 'cantidad') x.cajas = x.unidades_por_caja > 1 && v % x.unidades_por_caja === 0 ? v / x.unidades_por_caja : null;
    n[i] = x; return n;
  });

  const totalFactura = lineas.reduce((s, x) => s + x.cantidad * x.costo_unitario, 0);
  const gastos = Number(cab.gasto_monto) || 0;
  const finales = costosFinales(lineas, gastos);

  const grabar = async () => {
    if (!cab.proveedor_id) return toast.error('Elegí el proveedor');
    if (!cab.factura_proveedor.trim()) return toast.error('Cargá el número de factura del proveedor');
    if (!lineas.length) return toast.error('Agregá al menos un producto');
    const sinSerial = serialesActivo ? lineas.find((x) => x.controla_serial && listaSeriales(x.seriales).length !== x.cantidad) : null;
    if (sinSerial) return toast.error(`${sinSerial.nombre}: cargá ${sinSerial.cantidad} seriales (uno por unidad)`);
    setGrabando(true);
    try {
      const c = await api('/compras', {
        method: 'POST',
        body: JSON.stringify({
          empresa_id: empresa.id, proveedor_id: Number(cab.proveedor_id), almacen_id: cab.almacen_id ? Number(cab.almacen_id) : null,
          factura_proveedor: cab.factura_proveedor.trim(), timbrado: cab.timbrado.trim() || null, fecha: cab.fecha,
          condicion: cab.condicion, dias_credito: cab.condicion === 'CREDITO' ? Math.max(0, parseInt(cab.dias_credito, 10) || 0) : null,
          gastos: gastos > 0 ? [{ concepto: cab.gasto_concepto.trim() || 'Gastos de la compra', monto: gastos }] : [],
          observaciones: cab.observaciones.trim() || null,
          items: lineas.map((x) => ({
            producto_id: x.producto_id, cantidad: x.cantidad, cajas: x.cajas || null, costo_unitario: x.costo_unitario,
            precio_venta: Number(x.precio_venta) || null, codigo_proveedor: x.codigo_proveedor.trim() || null,
            seriales: serialesActivo && x.controla_serial ? listaSeriales(x.seriales) : [],
          })),
        }),
      });
      toast.success(`Compra N.º ${c.numero} grabada: stock actualizado${c.deuda ? ' y deuda con el proveedor registrada' : ''}`);
      onGrabada(c);
    } catch (e) { toast.error(e.message); } finally { setGrabando(false); }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-6xl max-h-[92vh] overflow-y-auto">
        <DialogDescription className="hidden">Registrar una compra</DialogDescription>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><Truck className="h-5 w-5" />Nueva compra</DialogTitle></DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6" data-testid="compra-cabecera">
          <div className="lg:col-span-2"><Label>Proveedor *</Label>
            <Select value={cab.proveedor_id} onValueChange={(v) => setCab({ ...cab, proveedor_id: v })}>
              <SelectTrigger data-testid="compra-proveedor"><SelectValue placeholder="Elegir proveedor" /></SelectTrigger>
              <SelectContent>{proveedores.map((p) => <SelectItem key={p.id} value={String(p.id)}>{p.nombre}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          <div><Label>N.º factura *</Label><Input value={cab.factura_proveedor} onChange={(e) => setCab({ ...cab, factura_proveedor: e.target.value })} placeholder="001-001-0001234" className="font-mono" data-testid="compra-factura" /></div>
          <div><Label>Timbrado</Label><Input value={cab.timbrado} onChange={(e) => setCab({ ...cab, timbrado: e.target.value })} className="font-mono" maxLength={20} data-testid="compra-timbrado" /></div>
          <div><Label>Fecha de la factura</Label><DatePickerInput value={cab.fecha} onChange={(v) => setCab({ ...cab, fecha: v })} /></div>
          <div><Label>Condición</Label>
            <Select value={cab.condicion} onValueChange={(v) => setCab({ ...cab, condicion: v })}>
              <SelectTrigger data-testid="compra-condicion"><SelectValue /></SelectTrigger>
              <SelectContent><SelectItem value="CONTADO">Contado</SelectItem><SelectItem value="CREDITO">Crédito</SelectItem></SelectContent>
            </Select>
            {cab.condicion === 'CREDITO' && (
              <div className="flex items-center gap-2 mt-1"><Input type="number" min="0" max="365" value={cab.dias_credito} onChange={(e) => setCab({ ...cab, dias_credito: e.target.value })} className="h-8 w-20" data-testid="compra-dias" /><span className="text-xs text-muted-foreground">días</span></div>
            )}
          </div>
          {almacenes.length > 1 && (
            <div className="lg:col-span-2"><Label>Entra al almacén</Label>
              <Select value={cab.almacen_id} onValueChange={(v) => setCab({ ...cab, almacen_id: v })}>
                <SelectTrigger data-testid="compra-almacen"><SelectValue /></SelectTrigger>
                <SelectContent>{almacenes.map((a) => <SelectItem key={a.id} value={String(a.id)}>{a.nombre}</SelectItem>)}</SelectContent>
              </Select>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 mt-2">
          <div className="relative flex-1 min-w-[260px]">
            <Barcode className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
            <Input value={codigo} onChange={(e) => setCodigo(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); buscar(); } }}
              placeholder="Escanear código de barras, interno o del proveedor y Enter" className="pl-9 font-mono" autoFocus data-testid="compra-codigo" />
          </div>
          <Button variant="outline" onClick={buscar}><Plus className="h-4 w-4 mr-1" />Agregar</Button>
          {hasPermission('productos.crear') && <span className="text-xs text-muted-foreground">Si el código no existe, se da de alta el producto ahí mismo.</span>}
        </div>

        <div className="rounded-md border overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow className="table-compact">
                <TableHead>Producto</TableHead>
                <TableHead className="w-28">Cód. proveedor</TableHead>
                <TableHead className="w-24">Cajas</TableHead>
                <TableHead className="w-24">Cantidad</TableHead>
                <TableHead className="w-32">Costo factura</TableHead>
                {gastos > 0 && <TableHead className="w-28 text-right">Costo final</TableHead>}
                <TableHead className="w-36">Precio venta</TableHead>
                <TableHead className="w-28 text-right">Subtotal</TableHead>
                <TableHead className="w-10" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {lineas.map((x, i) => {
                const cf = finales[i]; const margen = cf > 0 ? Math.round(((Number(x.precio_venta) - cf) / cf) * 100) : null;
                const sube = x.costo_anterior > 0 && x.costo_unitario > x.costo_anterior * 1.001;
                const nSeriales = listaSeriales(x.seriales).length;
                return (
                  <React.Fragment key={x.producto_id}>
                  <TableRow data-testid={`compra-linea-${i}`}>
                    <TableCell>
                      <p className="font-medium text-sm">{x.nombre}</p>
                      <p className="text-xs text-muted-foreground font-mono">{x.codigo || '—'}{x.stock != null ? ` · stock ${x.stock}` : ''}</p>
                    </TableCell>
                    <TableCell><Input value={x.codigo_proveedor} onChange={(e) => cambiar(i, 'codigo_proveedor', e.target.value)} className="h-8 w-28 font-mono text-xs" maxLength={100} /></TableCell>
                    <TableCell>{x.unidades_por_caja > 1 ? <div className="flex items-center gap-1"><Input type="number" min="1" value={x.cajas ?? ''} onChange={(e) => cambiar(i, 'cajas', e.target.value)} className="h-8 w-16" data-testid={`compra-cajas-${i}`} /><span className="text-xs text-muted-foreground">x{x.unidades_por_caja}</span></div> : <span className="text-xs text-muted-foreground">—</span>}</TableCell>
                    <TableCell><Input type="number" min="1" value={x.cantidad} onChange={(e) => cambiar(i, 'cantidad', Math.max(1, parseInt(e.target.value, 10) || 1))} className="h-8 w-20" data-testid={`compra-cant-${i}`} /></TableCell>
                    <TableCell>
                      <Input type="number" min="0" value={x.costo_unitario} onChange={(e) => cambiar(i, 'costo_unitario', Math.max(0, Number(e.target.value) || 0))} className="h-8 w-28" data-testid={`compra-costo-${i}`} />
                      {sube && <p className="text-[11px] text-amber-600 mt-0.5">Antes {gs(x.costo_anterior)}</p>}
                    </TableCell>
                    {gastos > 0 && <TableCell className="text-right font-mono-data text-sm" data-testid={`compra-final-${i}`}>{gs(cf)}</TableCell>}
                    <TableCell>
                      <Input type="number" min="0" value={x.precio_venta} onChange={(e) => cambiar(i, 'precio_venta', e.target.value)} className="h-8 w-32" data-testid={`compra-venta-${i}`} />
                      <p className={cn('text-[11px] mt-0.5', margen !== null && margen < 15 ? 'text-red-600' : 'text-muted-foreground')}>Margen {margen === null ? '—' : `${margen}%`}</p>
                    </TableCell>
                    <TableCell className="text-right font-mono-data whitespace-nowrap">{gs(x.cantidad * x.costo_unitario)}</TableCell>
                    <TableCell><Button variant="ghost" size="icon" onClick={() => setLineas((l) => l.filter((_, k) => k !== i))} title="Quitar"><Trash2 className="h-4 w-4 text-destructive" /></Button></TableCell>
                  </TableRow>
                  {serialesActivo && x.controla_serial && (
                    <TableRow className="bg-muted/30">
                      <TableCell colSpan={gastos > 0 ? 9 : 8}>
                        <div className="flex items-start gap-2">
                          <ScanLine className="h-4 w-4 mt-2 text-muted-foreground shrink-0" />
                          <Textarea rows={2} value={x.seriales} onChange={(e) => cambiar(i, 'seriales', e.target.value)} className="font-mono text-xs"
                            placeholder={`Escaneá los ${x.cantidad} seriales (uno por línea)`} data-testid={`compra-seriales-${i}`} />
                          <Badge variant={nSeriales === x.cantidad ? 'secondary' : 'destructive'} className="shrink-0 mt-1">{nSeriales}/{x.cantidad}</Badge>
                        </div>
                      </TableCell>
                    </TableRow>
                  )}
                  </React.Fragment>
                );
              })}
              {!lineas.length && <TableRow><TableCell colSpan={9} className="text-center text-muted-foreground py-8">Escaneá los productos de la factura del proveedor</TableCell></TableRow>}
            </TableBody>
          </Table>
        </div>

        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap gap-3 items-end">
            <div className="w-48"><Label>Gastos a prorratear</Label><Input value={cab.gasto_concepto} onChange={(e) => setCab({ ...cab, gasto_concepto: e.target.value })} maxLength={100} /></div>
            <div className="w-36"><Label>Monto</Label><Input type="number" min="0" value={cab.gasto_monto} onChange={(e) => setCab({ ...cab, gasto_monto: e.target.value })} placeholder="0" data-testid="compra-gastos" /></div>
            <p className="text-xs text-muted-foreground max-w-xs pb-2">Se reparten entre los renglones según su valor: suben el costo, no la deuda con el proveedor.</p>
            <div className="w-full sm:w-72"><Label>Observaciones</Label><Textarea rows={1} value={cab.observaciones} onChange={(e) => setCab({ ...cab, observaciones: e.target.value })} maxLength={1000} /></div>
          </div>
          <div className="text-right space-y-1">
            <p className="text-sm text-muted-foreground">Total de la factura</p>
            <p className="text-2xl font-bold font-mono-data" data-testid="compra-total">{gs(totalFactura)}</p>
            {gastos > 0 && <p className="text-xs text-muted-foreground">Costo total con gastos: {gs(totalFactura + gastos)}</p>}
          </div>
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>Cancelar</Button>
          <Button onClick={grabar} disabled={grabando} data-testid="compra-grabar">{grabando && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Grabar compra</Button>
        </div>
        <AltaRapida codigo={altaCodigo} proveedorId={cab.proveedor_id} onClose={() => setAltaCodigo(null)}
          onCreado={(p) => { agregar(p); setAltaCodigo(null); setCodigo(''); }} />
      </DialogContent>
    </Dialog>
  );
}

/** Detalle de una compra ya grabada */
function DetalleCompra({ id, onClose, onEtiquetas }) {
  const { api } = useApp();
  const [c, setC] = useState(null);
  useEffect(() => { setC(null); if (id) api(`/compras/${id}`).then(setC).catch((e) => toast.error(e.message)); }, [id, api]);
  if (!id) return null;
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto" data-testid="compra-detalle">
        <DialogDescription className="hidden">Detalle de la compra</DialogDescription>
        <DialogHeader><DialogTitle>Compra N.º {c?.numero ?? '…'}</DialogTitle></DialogHeader>
        {!c ? <Loader2 className="h-6 w-6 animate-spin mx-auto" /> : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
              <div><p className="text-muted-foreground text-xs">Proveedor</p><p className="font-medium">{c.proveedor_nombre}</p><p className="text-xs text-muted-foreground">Almacén {c.almacen_nombre}</p></div>
              <div><p className="text-muted-foreground text-xs">Factura</p><p className="font-mono">{c.factura_proveedor}</p><p className="text-xs text-muted-foreground">Timbrado {c.timbrado || '—'}</p></div>
              <div><p className="text-muted-foreground text-xs">Fecha</p><p>{fCorta(c.fecha)}</p></div>
              <div><p className="text-muted-foreground text-xs">Condición</p><p>{c.condicion === 'CREDITO' ? `Crédito ${c.dias_credito} días · vence ${fCorta(c.vencimiento)}` : 'Contado'}</p>{c.deuda && <Badge variant={c.deuda.pagado ? 'secondary' : 'destructive'} className="mt-1">{c.deuda.pagado ? 'Pagada' : 'Pendiente de pago'}</Badge>}</div>
            </div>
            <Table>
              <TableHeader><TableRow className="table-compact"><TableHead>Producto</TableHead><TableHead className="text-right">Cant.</TableHead><TableHead className="text-right">Costo factura</TableHead>{c.total_gastos > 0 && <TableHead className="text-right">Costo final</TableHead>}<TableHead className="text-right">Venta</TableHead><TableHead className="text-right">Subtotal</TableHead></TableRow></TableHeader>
              <TableBody>
                {c.items.map((x) => (
                  <TableRow key={x.id}>
                    <TableCell><p className="text-sm font-medium">{x.producto_nombre}</p><p className="text-xs font-mono text-muted-foreground">{x.codigo || '—'}</p>{x.seriales?.length > 0 && <p className="text-[11px] font-mono text-muted-foreground break-all">S/N {x.seriales.join(', ')}</p>}</TableCell>
                    <TableCell className="text-right">{x.cantidad}{x.cajas ? <span className="block text-xs text-muted-foreground">{x.cajas} cj</span> : null}</TableCell>
                    <TableCell className="text-right font-mono-data">{gs(x.costo_factura)}</TableCell>
                    {c.total_gastos > 0 && <TableCell className="text-right font-mono-data">{gs(x.costo_unitario)}</TableCell>}
                    <TableCell className="text-right font-mono-data">{x.precio_venta != null ? gs(x.precio_venta) : '—'}</TableCell>
                    <TableCell className="text-right font-mono-data">{gs(x.subtotal)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <div className="flex flex-wrap justify-between gap-4">
              <div className="text-sm space-y-1">
                {c.gastos.map((g, i) => <p key={i} className="text-muted-foreground">{g.concepto}: <span className="font-mono-data">{gs(g.monto)}</span> (prorrateado en el costo)</p>)}
                {c.observaciones && <p className="text-muted-foreground">{c.observaciones}</p>}
              </div>
              <div className="text-right"><p className="text-sm text-muted-foreground">Total de la factura</p><p className="text-xl font-bold font-mono-data">{gs(c.total)}</p><p className="text-xs text-muted-foreground mt-1">Registrada por {c.usuario_nombre || '—'} · {fCorta(c.creado_en)}</p></div>
            </div>
            <div className="flex justify-end"><Button variant="outline" onClick={() => onEtiquetas(c)} data-testid="compra-etiquetas"><Tag className="h-4 w-4 mr-2" />Etiquetas de esta compra</Button></div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

const FILTROS_VACIOS = { proveedor_id: 'todos', desde: '', hasta: '', q: '' };

const Compras = () => {
  const { api, empresa, hasPermission, etiquetas: nombres } = useApp();
  const [tab, setTab] = useState('facturas');
  const [proveedores, setProveedores] = useState([]);
  const [filtros, setFiltros] = useState(FILTROS_VACIOS);
  const [compras, setCompras] = useState([]);
  const [renglones, setRenglones] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [nueva, setNueva] = useState(false);
  const [detalle, setDetalle] = useState(null);
  const [etiquetas, setEtiquetas] = useState(null);
  const etiquetasDe = async (c) => {
    const prods = await Promise.all(c.items.map((x) => api(`/productos/${x.producto_id}`).catch(() => null)));
    setEtiquetas(c.items.map((x, i) => ({ producto: prods[i], cantidad: x.cantidad })).filter((x) => x.producto));
  };

  const cargar = useCallback(async () => {
    if (!empresa?.id) return;
    const qs = new URLSearchParams({ empresa_id: empresa.id });
    if (filtros.proveedor_id !== 'todos') qs.set('proveedor_id', filtros.proveedor_id);
    if (filtros.desde) qs.set('desde', filtros.desde);
    if (filtros.hasta) qs.set('hasta', filtros.hasta);
    if (filtros.q.trim()) qs.set('q', filtros.q.trim());
    try {
      const [c, r] = await Promise.all([api(`/compras?${qs}`), api(`/compras/renglones?${qs}`)]);
      setCompras(c); setRenglones(r);
    } catch (e) { toast.error(e.message); } finally { setCargando(false); }
  }, [api, empresa?.id, filtros]);
  useEffect(() => { if (empresa?.id) api(`/proveedores?empresa_id=${empresa.id}`).then(setProveedores).catch(() => {}); }, [api, empresa?.id]);
  useEffect(() => { const t = setTimeout(cargar, 250); return () => clearTimeout(t); }, [cargar]);

  const resumen = useMemo(() => ({
    total: compras.reduce((s, c) => s + c.total, 0),
    credito: compras.filter((c) => c.deuda && !c.deuda.pagado).reduce((s, c) => s + c.total, 0),
    unidades: renglones.reduce((s, r) => s + r.cantidad, 0),
  }), [compras, renglones]);

  const exportar = () => {
    const filas = [['Fecha', 'Bar code', 'Cantidad', 'Cod. proveedor', 'Cod. interno', nombres?.categoria || 'Categoría', 'Marca', 'Descripción', 'Costo factura Gs', 'Costo final Gs', 'Venta Gs', 'Proveedor', 'Factura', 'Compra N.º']]
      .concat(renglones.map((r) => [fCorta(r.fecha), r.codigo_barra || '', r.cantidad, r.codigo_proveedor || '', r.codigo_interno || '', r.sector || '', r.marca || '', r.descripcion, r.costo_factura, r.costo_unitario, r.precio_venta ?? '', r.proveedor_nombre, r.factura_proveedor, r.compra_numero]));
    const csv = filas.map((f) => f.map((x) => `"${String(x).replace(/"/g, '""')}"`).join(';')).join('\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv' })); a.download = 'compras.csv'; a.click();
  };

  const hayFiltros = filtros.proveedor_id !== 'todos' || filtros.desde || filtros.hasta || filtros.q;

  return (
    <div className="space-y-6" data-testid="compras-page">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Compras</h1>
          <p className="text-muted-foreground">Facturas de proveedores: suman stock, actualizan costos y registran lo que se debe</p>
        </div>
        {hasPermission('compras.crear') && <Button onClick={() => setNueva(true)} data-testid="nueva-compra-btn"><Plus className="mr-2 h-4 w-4" />Nueva compra</Button>}
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        {[['Compras en el período', gs(resumen.total), `${compras.length} facturas`, 'resumen-total'],
          ['A crédito, sin pagar', gs(resumen.credito), 'Se pagan desde Proveedores', 'resumen-credito'],
          ['Unidades recibidas', resumen.unidades.toLocaleString('es-PY'), `${renglones.length} renglones`, 'resumen-unidades']].map(([t, v, s, id]) => (
          <Card key={t}><CardContent className="p-4"><p className="text-sm text-muted-foreground">{t}</p><p className="text-xl font-bold font-mono-data mt-1" data-testid={id}>{v}</p><p className="text-xs text-muted-foreground mt-1">{s}</p></CardContent></Card>
        ))}
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3">
            <CardTitle className="flex items-center gap-2"><Truck className="h-5 w-5" />Registro de compras</CardTitle>
            <div className="flex flex-wrap items-center gap-2">
              <Select value={filtros.proveedor_id} onValueChange={(v) => setFiltros({ ...filtros, proveedor_id: v })}>
                <SelectTrigger className="h-8 w-56"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="todos">Todos los proveedores</SelectItem>{proveedores.map((p) => <SelectItem key={p.id} value={String(p.id)}>{p.nombre}</SelectItem>)}</SelectContent>
              </Select>
              <div className="w-40"><DatePickerInput value={filtros.desde} onChange={(v) => setFiltros({ ...filtros, desde: v })} placeholder="Desde" /></div>
              <div className="w-40"><DatePickerInput value={filtros.hasta} onChange={(v) => setFiltros({ ...filtros, hasta: v })} placeholder="Hasta" /></div>
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input value={filtros.q} onChange={(e) => setFiltros({ ...filtros, q: e.target.value })} placeholder="Factura, código o producto" className="pl-9 h-8 w-64" maxLength={100} data-testid="compras-buscar" />
              </div>
              {hayFiltros && (
                <button onClick={() => setFiltros(FILTROS_VACIOS)} className="text-xs text-muted-foreground hover:text-destructive flex items-center gap-1"><X className="h-3 w-3" />Limpiar filtros</button>
              )}
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <Tabs value={tab} onValueChange={setTab}>
            <div className="flex items-center justify-between gap-2 mb-3">
              <TabsList>
                <TabsTrigger value="facturas">Por factura</TabsTrigger>
                <TabsTrigger value="renglones" data-testid="tab-renglones">Por producto</TabsTrigger>
              </TabsList>
              {tab === 'renglones' && <Button variant="outline" size="sm" onClick={exportar} disabled={!renglones.length} data-testid="compras-exportar"><FileDown className="h-4 w-4 mr-1" />Exportar CSV</Button>}
            </div>
            {cargando ? <Loader2 className="h-6 w-6 animate-spin mx-auto my-8" /> : (
              <>
                <TabsContent value="facturas">
                  <Table>
                    <TableHeader><TableRow className="table-compact">
                      <TableHead>N.º</TableHead><TableHead>Fecha</TableHead><TableHead>Proveedor</TableHead><TableHead>Factura</TableHead><TableHead>Condición</TableHead><TableHead className="text-right">Renglones</TableHead><TableHead className="text-right">Total</TableHead><TableHead className="w-12" />
                    </TableRow></TableHeader>
                    <TableBody>
                      {compras.map((c) => (
                        <TableRow key={c.id} data-testid={`compra-row-${c.id}`}>
                          <TableCell className="font-mono font-bold">{c.numero}</TableCell>
                          <TableCell>{fCorta(c.fecha)}</TableCell>
                          <TableCell>{c.proveedor_nombre}</TableCell>
                          <TableCell className="font-mono text-sm">{c.factura_proveedor}</TableCell>
                          <TableCell>
                            {c.condicion === 'CREDITO'
                              ? <Badge variant={c.deuda?.pagado ? 'secondary' : 'destructive'}>{c.deuda?.pagado ? 'Crédito · pagada' : `Crédito · vence ${fCorta(c.vencimiento)}`}</Badge>
                              : <Badge variant="outline">Contado</Badge>}
                          </TableCell>
                          <TableCell className="text-right">{c.items.length}</TableCell>
                          <TableCell className="text-right font-mono-data">{gs(c.total)}</TableCell>
                          <TableCell><Button variant="ghost" size="icon" onClick={() => setDetalle(c.id)} title="Ver detalle" data-testid={`compra-ver-${c.id}`}><Eye className="h-4 w-4" /></Button></TableCell>
                        </TableRow>
                      ))}
                      {!compras.length && <TableRow><TableCell colSpan={8} className="text-center text-muted-foreground py-8">{hayFiltros ? 'No hay compras con estos filtros' : 'Todavía no hay compras cargadas'}</TableCell></TableRow>}
                    </TableBody>
                  </Table>
                </TabsContent>
                <TabsContent value="renglones">
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader><TableRow className="table-compact">
                        <TableHead>Fecha</TableHead><TableHead>Bar code</TableHead><TableHead className="text-right">Cantidad</TableHead><TableHead>Cod. proveedor</TableHead><TableHead>{nombres?.categoria || 'Categoría'}</TableHead><TableHead>Marca</TableHead><TableHead>Descripción</TableHead><TableHead className="text-right">Costo</TableHead><TableHead className="text-right">Venta</TableHead><TableHead>Proveedor</TableHead>
                      </TableRow></TableHeader>
                      <TableBody>
                        {renglones.map((r, i) => (
                          <TableRow key={i}>
                            <TableCell>{fCorta(r.fecha)}</TableCell>
                            <TableCell className="font-mono text-sm">{r.codigo_barra || r.codigo_interno || '—'}</TableCell>
                            <TableCell className="text-right">{r.cantidad}</TableCell>
                            <TableCell className="font-mono text-xs">{r.codigo_proveedor || '—'}</TableCell>
                            <TableCell className="text-sm">{r.sector || '—'}</TableCell>
                            <TableCell className="text-sm">{r.marca || '—'}</TableCell>
                            <TableCell className="text-sm">{r.descripcion}</TableCell>
                            <TableCell className="text-right font-mono-data text-sm">{gs(r.costo_unitario)}</TableCell>
                            <TableCell className="text-right font-mono-data text-sm">{r.precio_venta != null ? gs(r.precio_venta) : '—'}</TableCell>
                            <TableCell className="text-sm">{r.proveedor_nombre}</TableCell>
                          </TableRow>
                        ))}
                        {!renglones.length && <TableRow><TableCell colSpan={10} className="text-center text-muted-foreground py-8">Sin renglones</TableCell></TableRow>}
                      </TableBody>
                    </Table>
                  </div>
                </TabsContent>
              </>
            )}
          </Tabs>
        </CardContent>
      </Card>

      <NuevaCompra open={nueva} onClose={() => setNueva(false)} onGrabada={(c) => {
        setNueva(false); cargar();
        toast('¿Imprimir las etiquetas de lo que llegó?', { action: { label: 'Etiquetas', onClick: () => etiquetasDe(c) }, duration: 8000 });
      }} />
      <DetalleCompra id={detalle} onClose={() => setDetalle(null)} onEtiquetas={(c) => { setDetalle(null); etiquetasDe(c); }} />
      <EtiquetasDialog open={!!etiquetas} inicial={etiquetas || []} onClose={() => setEtiquetas(null)} titulo="Etiquetas de la compra" />
    </div>
  );
};

export default Compras;
