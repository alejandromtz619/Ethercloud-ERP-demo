// Notas de remisión (módulo remisiones): documento numerado para el traslado de mercadería, desde una venta
// (precarga lo que queda por remitir, con sus seriales) o suelta. El vehículo sale de Flota. No mueve stock.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Badge } from '../components/ui/badge';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '../components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { DatePickerInput } from '../components/ui/date-picker-input';
import { ClipboardList, Search, Printer, Eye, Loader2, Plus, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { DOC_CSS, imprimirElemento, fCorta } from '../lib/documentos';

const MOTIVOS = ['Venta', 'Traslado entre locales', 'Consignación', 'Devolución al proveedor', 'Exhibición / feria', 'Reparación / garantía'];
const hoy = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

export function RemisionDocumento({ id, onClose }) {
  const { api } = useApp();
  const [r, setR] = useState(null);
  const ref = useRef(null);
  useEffect(() => { setR(null); if (id) api(`/remisiones/${id}`).then(setR).catch((e) => toast.error(e.message)); }, [id, api]);
  if (!id) return null;
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-3xl max-h-[92vh] overflow-y-auto">
        <DialogDescription className="hidden">Nota de remisión</DialogDescription>
        <DialogHeader><DialogTitle>Nota de remisión {r?.numero || ''}</DialogTitle></DialogHeader>
        {!r ? <Loader2 className="h-6 w-6 animate-spin mx-auto" /> : (
          <>
            <style>{DOC_CSS}</style>
            <div className="rounded-md border bg-white overflow-x-auto">
              <div ref={ref} className="doc" data-testid="remision-doc">
                <div className="cab">
                  <div><div className="emp">{r.empresa.nombre}</div><div className="muted">RUC {r.empresa.ruc}</div><div className="muted">{r.empresa.direccion}</div></div>
                  <div className="tit"><div className="t">Nota de remisión</div><div className="n">N.º {r.numero}</div>{r.timbrado && <div className="muted">Timbrado {r.timbrado}</div>}</div>
                </div>
                <div className="grid">
                  <div>Destinatario: <b>{r.destinatario}</b></div><div>RUC/CI: {r.destinatario_doc || '—'}</div>
                  <div>Motivo del traslado: <b>{r.motivo}</b></div><div>Comprobante de venta: <span className="mono">{r.factura || (r.nota ? `nota ${r.nota}` : '—')}</span></div>
                  <div>Inicio del traslado: {fCorta(r.fecha_inicio)}</div><div>Fin estimado: {fCorta(r.fecha_fin)}</div>
                  <div>Punto de partida: {r.partida}</div><div>Punto de llegada: {r.llegada}</div>
                </div>
                <div className="caja grid">
                  <div>Transportista: <b>{r.transportista}</b> (RUC {r.transportista_ruc || '—'})</div><div>Vehículo: {r.vehiculo || '—'}</div>
                  <div>Conductor: {r.chofer} · CI {r.chofer_ci || '—'}</div><div />
                </div>
                <table>
                  <thead><tr><th>Cant.</th><th>Código</th><th>Descripción</th></tr></thead>
                  <tbody>{r.items.map((x, i) => <tr key={i}><td>{x.cantidad}</td><td className="mono">{x.codigo}</td><td>{x.descripcion}{x.seriales?.length ? <div className="muted mono">S/N {x.seriales.join(', ')}</div> : null}</td></tr>)}</tbody>
                </table>
                <div className="firmas"><div>Firma del conductor</div><div>Recibí conforme</div></div>
              </div>
            </div>
            <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cerrar</Button><Button onClick={() => imprimirElemento(ref.current, `Remisión ${r.numero}`)} data-testid="rem-imprimir"><Printer className="h-4 w-4 mr-2" />Imprimir</Button></div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

function NuevaRemision({ open, ventaInicial, onClose, onEmitida }) {
  const { api, empresa } = useApp();
  const vacia = () => ({ venta_id: null, destinatario: '', destinatario_doc: '', motivo: 'Venta', fecha_inicio: hoy(), fecha_fin: hoy(), partida: empresa?.direccion || '', llegada: '', transportista: empresa?.nombre || '', transportista_ruc: empresa?.ruc || '', vehiculo_id: '', chofer: '', chofer_ci: '' });
  const [f, setF] = useState(vacia());
  const [items, setItems] = useState([]);
  const [vehiculos, setVehiculos] = useState([]);
  const [buscarV, setBuscarV] = useState('');
  const [ventas, setVentas] = useState([]);
  const [buscarP, setBuscarP] = useState('');
  const [prods, setProds] = useState([]);
  const [guardando, setGuardando] = useState(false);

  const desdeVenta = useCallback(async (id) => {
    try {
      const v = await api(`/remisiones/desde-venta/${id}`);
      setF((x) => ({ ...x, venta_id: v.venta_id, motivo: 'Venta', destinatario: v.destinatario, destinatario_doc: v.destinatario_doc || '', llegada: v.llegada || '' }));
      setItems(v.items);
      if (!v.items.length) toast.warning('Esa venta ya está remitida completa (o sólo tiene servicios)');
    } catch (e) { toast.error(e.message); }
    setBuscarV(''); setVentas([]);
  }, [api]);
  useEffect(() => { if (!open) return; setF(vacia()); setItems([]); api(`/vehiculos?empresa_id=${empresa.id}`).then(setVehiculos).catch(() => {}); if (ventaInicial) desdeVenta(ventaInicial); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [open, ventaInicial]);
  useEffect(() => { if (buscarV.trim().length < 2) { setVentas([]); return undefined; } const t = setTimeout(() => api(`/ventas?empresa_id=${empresa.id}&estado=CONFIRMADA&limit=8&q=${encodeURIComponent(buscarV.trim())}`).then(setVentas).catch(() => {}), 250); return () => clearTimeout(t); }, [buscarV, api, empresa?.id]);
  useEffect(() => { if (buscarP.trim().length < 2) { setProds([]); return undefined; } const t = setTimeout(() => api(`/productos/buscar?empresa_id=${empresa.id}&limit=8&q=${encodeURIComponent(buscarP.trim())}`).then((r) => setProds(r.items)).catch(() => {}), 250); return () => clearTimeout(t); }, [buscarP, api, empresa?.id]);

  if (!open) return null;
  const emitir = async () => {
    if (!f.destinatario.trim() || !f.llegada.trim() || !f.chofer.trim()) return toast.error('Completá destinatario, punto de llegada y conductor');
    if (!items.length) return toast.error('Agregá la mercadería que se traslada');
    setGuardando(true);
    try {
      const r = await api('/remisiones', { method: 'POST', body: JSON.stringify({ ...f, empresa_id: empresa.id, vehiculo_id: f.vehiculo_id ? Number(f.vehiculo_id) : null, items }) });
      toast.success(`Nota de remisión ${r.numero} emitida`); onEmitida(r);
    } catch (e) { toast.error(e.message); } finally { setGuardando(false); }
  };
  const campo = (k, label, props = {}) => <div><Label>{label}</Label><Input value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} {...props} /></div>;
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-4xl max-h-[92vh] overflow-y-auto">
        <DialogDescription className="hidden">Emitir nota de remisión</DialogDescription>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><ClipboardList className="h-5 w-5" />Nueva nota de remisión</DialogTitle></DialogHeader>
        {!f.venta_id && (
          <div className="relative">
            <Label>Desde una venta (opcional)</Label>
            <div className="relative"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" /><Input value={buscarV} onChange={(e) => setBuscarV(e.target.value)} placeholder="N.º de nota, factura o cliente" className="pl-9" data-testid="rem-buscar-venta" /></div>
            {ventas.length > 0 && <div className="absolute z-20 mt-1 w-full rounded-md border bg-popover shadow-md">{ventas.map((v) => <button key={v.id} type="button" onClick={() => desdeVenta(v.id)} className="block w-full px-3 py-2 text-left text-sm hover:bg-secondary" data-testid={`rem-venta-${v.id}`}>{v.cliente_nombre} · <span className="font-mono">Nota {v.numero_nota} · {v.numero_factura || 'sin factura'}</span></button>)}</div>}
          </div>
        )}
        {f.venta_id && <p className="text-sm rounded-md bg-secondary px-3 py-2">Desde la venta de <b>{f.destinatario}</b> (los productos ya están cargados)</p>}
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {campo('destinatario', 'Destinatario *', { 'data-testid': 'rem-destinatario' })}{campo('destinatario_doc', 'RUC / CI')}
          <div><Label>Motivo del traslado</Label><Select value={f.motivo} onValueChange={(v) => setF({ ...f, motivo: v })}><SelectTrigger><SelectValue /></SelectTrigger><SelectContent>{MOTIVOS.map((m) => <SelectItem key={m} value={m}>{m}</SelectItem>)}</SelectContent></Select></div>
          <div><Label>Inicio del traslado</Label><DatePickerInput value={f.fecha_inicio} onChange={(v) => setF({ ...f, fecha_inicio: v })} /></div>
          <div><Label>Fin estimado</Label><DatePickerInput value={f.fecha_fin} onChange={(v) => setF({ ...f, fecha_fin: v })} /></div>
          <div />
          {campo('partida', 'Punto de partida')}{campo('llegada', 'Punto de llegada *', { 'data-testid': 'rem-llegada' })}
          <div><Label>Vehículo (Flota)</Label><Select value={f.vehiculo_id} onValueChange={(v) => setF({ ...f, vehiculo_id: v })}><SelectTrigger data-testid="rem-vehiculo"><SelectValue placeholder="Elegir" /></SelectTrigger><SelectContent>{vehiculos.map((v) => <SelectItem key={v.id} value={String(v.id)}>{v.tipo} · {v.chapa}</SelectItem>)}</SelectContent></Select></div>
          {campo('transportista', 'Transportista')}{campo('transportista_ruc', 'RUC del transportista')}{campo('chofer', 'Conductor *', { 'data-testid': 'rem-chofer' })}{campo('chofer_ci', 'CI del conductor')}
        </div>
        <div className="space-y-2">
          <div className="relative max-w-md"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" /><Input value={buscarP} onChange={(e) => setBuscarP(e.target.value)} placeholder="Agregar producto" className="pl-9" />
            {prods.length > 0 && <div className="absolute z-20 mt-1 w-full rounded-md border bg-popover shadow-md">{prods.map((p) => <button key={p.id} type="button" onClick={() => { setItems((l) => [...l, { producto_id: p.id, codigo: p.codigo_barra, descripcion: p.nombre, cantidad: 1, seriales: [] }]); setBuscarP(''); }} className="block w-full px-3 py-2 text-left text-sm hover:bg-secondary">{p.nombre} <span className="font-mono text-xs text-muted-foreground">{p.codigo_barra}</span></button>)}</div>}
          </div>
          <Table>
            <TableHeader><TableRow className="table-compact"><TableHead>Mercadería</TableHead><TableHead className="w-28">Cantidad</TableHead><TableHead className="w-12" /></TableRow></TableHeader>
            <TableBody>
              {items.map((x, i) => (
                <TableRow key={i}><TableCell><p className="text-sm">{x.descripcion}</p>{x.seriales?.length > 0 && <p className="text-xs font-mono text-muted-foreground">S/N {x.seriales.join(', ')}</p>}</TableCell>
                  <TableCell><Input type="number" min="1" value={x.cantidad} data-testid={`rem-cant-${i}`} onChange={(e) => setItems((l) => l.map((y, k) => (k === i ? { ...y, cantidad: Math.max(1, parseInt(e.target.value) || 1) } : y)))} className="h-8 w-20" /></TableCell>
                  <TableCell><Button variant="ghost" size="icon" onClick={() => setItems((l) => l.filter((_, k) => k !== i))}><Trash2 className="h-4 w-4 text-destructive" /></Button></TableCell></TableRow>
              ))}
              {!items.length && <TableRow><TableCell colSpan={3} className="text-center text-muted-foreground py-6">Elegí una venta o agregá productos</TableCell></TableRow>}
            </TableBody>
          </Table>
        </div>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button><Button onClick={emitir} disabled={guardando} data-testid="rem-emitir">{guardando && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Emitir remisión</Button></div>
      </DialogContent>
    </Dialog>
  );
}

const Remisiones = () => {
  const { api, empresa, hasPermission } = useApp();
  const [params, setParams] = useSearchParams();
  const [lista, setLista] = useState([]);
  const [q, setQ] = useState('');
  const [cargando, setCargando] = useState(true);
  const [nueva, setNueva] = useState(false);
  const [ventaInicial, setVentaInicial] = useState(null);
  const [ver, setVer] = useState(null);
  const cargar = useCallback(() => {
    if (!empresa?.id) return;
    api(`/remisiones?empresa_id=${empresa.id}`).then(setLista).catch((e) => toast.error(e.message)).finally(() => setCargando(false));
  }, [api, empresa?.id]);
  useEffect(() => { cargar(); }, [cargar]);
  useEffect(() => { const v = Number(params.get('venta')); if (v) { setVentaInicial(v); setNueva(true); setParams({}, { replace: true }); } }, [params, setParams]);
  const t = q.trim().toLowerCase();
  const filtradas = lista.filter((r) => !t || r.destinatario.toLowerCase().includes(t) || r.numero.includes(t));
  return (
    <div className="space-y-6" data-testid="remisiones-page">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div><h1 className="text-2xl font-bold">Notas de remisión</h1><p className="text-muted-foreground">Documento legal para trasladar mercadería: desde una venta o suelta</p></div>
        {hasPermission('remisiones.crear') && <Button onClick={() => { setVentaInicial(null); setNueva(true); }} data-testid="nueva-remision-btn"><Plus className="mr-2 h-4 w-4" />Nueva remisión</Button>}
      </div>
      <Card>
        <CardHeader><div className="flex flex-wrap items-center justify-between gap-3"><CardTitle className="flex items-center gap-2"><ClipboardList className="h-5 w-5" />Emitidas</CardTitle>
          <div className="relative"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Destinatario o N.º" className="pl-9 w-64" /></div></div></CardHeader>
        <CardContent>
          {cargando ? <Loader2 className="h-6 w-6 animate-spin mx-auto my-8" /> : (
            <Table>
              <TableHeader><TableRow className="table-compact"><TableHead>N.º</TableHead><TableHead>Inicio</TableHead><TableHead>Destinatario</TableHead><TableHead>Motivo</TableHead><TableHead>Llegada</TableHead><TableHead>Conductor</TableHead><TableHead className="text-right">Ítems</TableHead><TableHead className="w-12" /></TableRow></TableHeader>
              <TableBody>
                {filtradas.map((r) => (
                  <TableRow key={r.id} data-testid={`rem-row-${r.id}`}>
                    <TableCell className="font-mono text-sm">{r.numero}</TableCell><TableCell>{fCorta(r.fecha_inicio)}</TableCell><TableCell>{r.destinatario}</TableCell>
                    <TableCell><Badge variant="outline">{r.motivo}</Badge></TableCell><TableCell className="text-sm">{r.llegada}</TableCell><TableCell className="text-sm">{r.chofer}</TableCell>
                    <TableCell className="text-right">{r.items.length}</TableCell>
                    <TableCell><Button variant="ghost" size="icon" onClick={() => setVer(r.id)} title="Ver e imprimir" data-testid={`rem-ver-${r.id}`}><Eye className="h-4 w-4" /></Button></TableCell>
                  </TableRow>
                ))}
                {!filtradas.length && <TableRow><TableCell colSpan={8} className="text-center text-muted-foreground py-8">Sin remisiones</TableCell></TableRow>}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <NuevaRemision open={nueva} ventaInicial={ventaInicial} onClose={() => setNueva(false)} onEmitida={(r) => { setNueva(false); cargar(); setVer(r.id); }} />
      <RemisionDocumento id={ver} onClose={() => setVer(null)} />
    </div>
  );
};

export default Remisiones;
