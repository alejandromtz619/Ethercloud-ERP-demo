// Notas de crédito (con el módulo recibos): sobre los productos de una venta confirmada, cantidades a devolver,
// precio (una diferencia de precio es una NC sin devolución), si vuelven al stock, seriales y motivo. Si la venta
// fue a crédito, descuenta de la deuda; si no, queda como reintegro. La NC electrónica (SIFEN) es aparte.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Badge } from '../components/ui/badge';
import { Checkbox } from '../components/ui/checkbox';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '../components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { FileMinus, Search, Printer, Eye, Loader2, Plus } from 'lucide-react';
import { toast } from 'sonner';
import { DOC_CSS, imprimirElemento, gs, fCorta } from '../lib/documentos';

export const MOTIVOS_NC = ['Devolución de mercadería', 'Producto con falla', 'Diferencia de precio', 'Descuento posterior a la venta'];

export function NCDocumento({ id, onClose }) {
  const { api } = useApp();
  const [n, setN] = useState(null);
  const ref = useRef(null);
  useEffect(() => { setN(null); if (id) api(`/notas-credito/${id}`).then(setN).catch((e) => toast.error(e.message)); }, [id, api]);
  if (!id) return null;
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-3xl max-h-[92vh] overflow-y-auto">
        <DialogDescription className="hidden">Nota de crédito</DialogDescription>
        <DialogHeader><DialogTitle>Nota de crédito {n?.numero || ''}</DialogTitle></DialogHeader>
        {!n ? <Loader2 className="h-6 w-6 animate-spin mx-auto" /> : (
          <>
            <style>{DOC_CSS}</style>
            <div className="rounded-md border bg-white overflow-x-auto">
              <div ref={ref} className="doc" data-testid="nc-doc">
                <div className="cab">
                  <div><div className="emp">{n.empresa.nombre}</div><div className="muted">RUC {n.empresa.ruc}</div><div className="muted">{n.empresa.direccion}</div></div>
                  <div className="tit"><div className="t">Nota de crédito</div><div className="n">N.º {n.numero}</div>{n.timbrado && <div className="muted">Timbrado {n.timbrado}</div>}<div className="muted">{fCorta(n.fecha)}</div></div>
                </div>
                <div className="grid">
                  <div>Cliente: <b>{n.cliente.nombre}</b></div><div>{String(n.cliente.documento).startsWith("Pasaporte") ? n.cliente.documento : `RUC/CI ${n.cliente.documento}`}</div>
                  <div>Factura que modifica: <span className="mono">{n.factura || '—'}</span>{n.nota ? ` (nota ${n.nota})` : ''}</div><div>Motivo: <b>{n.motivo}</b></div>
                </div>
                <table>
                  <thead><tr><th>Cant.</th><th>Descripción</th><th className="r">Precio</th><th className="r">Exentas</th><th className="r">5%</th><th className="r">10%</th></tr></thead>
                  <tbody>
                    {n.items.map((x, i) => (
                      <tr key={i}><td>{x.cantidad}</td><td>{x.descripcion}{x.seriales?.length ? <div className="muted mono">S/N {x.seriales.join(', ')}</div> : null}{!x.reingresa && <div className="muted">No reingresa al stock</div>}</td>
                        <td className="r mono">{gs(x.precio_unitario)}</td><td className="r mono">{x.tasa_iva === 0 ? gs(x.total) : ''}</td><td className="r mono">{x.tasa_iva === 5 ? gs(x.total) : ''}</td><td className="r mono">{x.tasa_iva === 10 ? gs(x.total) : ''}</td></tr>
                    ))}
                  </tbody>
                </table>
                <div className="muted">Son guaraníes {n.total_letras}.</div>
                <div className="grid">
                  <div className="muted">Liquidación del IVA: 5% {gs(n.iva_5)} · 10% {gs(n.iva_10)}</div>
                  <div className="r tot">Total {gs(n.total)}</div>
                  <div>{n.aplicacion}</div><div className="r muted">Emitida por {n.usuario_nombre || '—'}</div>
                </div>
                <div className="firmas"><div>Recibí conforme (cliente)</div><div>{n.empresa.nombre}</div></div>
              </div>
            </div>
            <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cerrar</Button><Button onClick={() => imprimirElemento(ref.current, `NC ${n.numero}`)} data-testid="nc-imprimir"><Printer className="h-4 w-4 mr-2" />Imprimir</Button></div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

function NuevaNC({ open, ventaInicial, onClose, onEmitida }) {
  const { api, empresa } = useApp();
  const [buscar, setBuscar] = useState('');
  const [ventas, setVentas] = useState([]);
  const [dev, setDev] = useState(null); // venta con sus renglones devolvibles
  const [lineas, setLineas] = useState({});
  const [motivo, setMotivo] = useState(MOTIVOS_NC[0]);
  const [guardando, setGuardando] = useState(false);

  const elegir = useCallback(async (ventaId) => {
    try {
      const d = await api(`/ventas/${ventaId}/devolvible`);
      setDev(d);
      setLineas(Object.fromEntries(d.items.map((x) => [x.venta_item_id, { cantidad: 0, precio: x.precio_unitario, reingresa: true, seriales: [] }])));
    } catch (e) { toast.error(e.message); }
  }, [api]);
  useEffect(() => { if (!open) return; setDev(null); setBuscar(''); setVentas([]); setMotivo(MOTIVOS_NC[0]); if (ventaInicial) elegir(ventaInicial); }, [open, ventaInicial, elegir]);
  useEffect(() => {
    if (!open || dev || buscar.trim().length < 2) { setVentas([]); return undefined; }
    const t = setTimeout(() => api(`/ventas?empresa_id=${empresa.id}&estado=CONFIRMADA&limit=10&q=${encodeURIComponent(buscar.trim())}`).then(setVentas).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [buscar, open, dev, api, empresa?.id]);

  if (!open) return null;
  const set = (id, k, v) => setLineas((l) => ({ ...l, [id]: { ...l[id], [k]: v } }));
  const items = dev ? dev.items.filter((x) => (lineas[x.venta_item_id]?.cantidad || 0) > 0) : [];
  const total = items.reduce((s, x) => s + lineas[x.venta_item_id].cantidad * lineas[x.venta_item_id].precio, 0);
  const emitir = async () => {
    if (!items.length) return toast.error('Indicá qué productos y cuántos');
    const falta = items.find((x) => x.controla_serial && lineas[x.venta_item_id].reingresa && lineas[x.venta_item_id].seriales.length !== lineas[x.venta_item_id].cantidad);
    if (falta) return toast.error(`${falta.producto_nombre}: marcá qué seriales se devuelven`);
    setGuardando(true);
    try {
      const n = await api('/notas-credito', { method: 'POST', body: JSON.stringify({ empresa_id: empresa.id, venta_id: dev.venta_id, motivo, items: items.map((x) => ({ venta_item_id: x.venta_item_id, cantidad: lineas[x.venta_item_id].cantidad, precio_unitario: lineas[x.venta_item_id].precio, reingresa: !x.es_servicio && lineas[x.venta_item_id].reingresa, seriales: lineas[x.venta_item_id].seriales })) }) });
      toast.success(`Nota de crédito ${n.numero} emitida por ${gs(n.total)}`);
      onEmitida(n);
    } catch (e) { toast.error(e.message); } finally { setGuardando(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-4xl max-h-[92vh] overflow-y-auto">
        <DialogDescription className="hidden">Emitir nota de crédito</DialogDescription>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><FileMinus className="h-5 w-5" />Nueva nota de crédito</DialogTitle></DialogHeader>
        {!dev ? (
          <div className="space-y-2">
            <Label>Venta a la que se aplica</Label>
            <div className="relative"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input value={buscar} onChange={(e) => setBuscar(e.target.value)} placeholder="N.º de nota, N.º de factura o cliente" className="pl-9" autoFocus data-testid="nc-buscar" /></div>
            <div className="divide-y rounded-md border">
              {ventas.map((v) => (
                <button key={v.id} type="button" onClick={() => elegir(v.id)} className="flex w-full items-center justify-between px-3 py-2 text-left hover:bg-secondary" data-testid={`nc-venta-${v.id}`}>
                  <span><span className="font-medium">{v.cliente_nombre}</span><span className="block text-xs text-muted-foreground font-mono">Nota {v.numero_nota} · {v.numero_factura || 'sin factura'} · {fCorta(v.creado_en)}</span></span>
                  <span className="font-mono-data text-sm">{gs(v.total)}</span>
                </button>
              ))}
              {!ventas.length && <p className="p-3 text-sm text-muted-foreground">Escribí al menos 2 caracteres.</p>}
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-secondary px-3 py-2 text-sm">
              <span><b>{dev.cliente_nombre}</b> · Nota {dev.nota} · Factura <span className="font-mono">{dev.factura || '—'}</span> · {fCorta(dev.fecha)} · {dev.tipo_pago}{dev.regimen_turismo ? ' · régimen turismo' : ''}</span>
              {!ventaInicial && <Button variant="ghost" size="sm" onClick={() => setDev(null)}>Cambiar venta</Button>}
            </div>
            <div className="flex flex-wrap items-end gap-3">
              <div className="w-72"><Label>Motivo</Label>
                <Select value={motivo} onValueChange={setMotivo}><SelectTrigger data-testid="nc-motivo"><SelectValue /></SelectTrigger>
                  <SelectContent>{MOTIVOS_NC.map((m) => <SelectItem key={m} value={m}>{m}</SelectItem>)}</SelectContent></Select>
              </div>
              <p className="text-xs text-muted-foreground flex-1">{dev.tipo_pago === 'CREDITO' && dev.pendiente > 0 ? `Se descuenta de la deuda de esta venta (pendiente ${gs(dev.pendiente)}).` : 'La venta ya está pagada: el importe queda como reintegro al cliente.'}</p>
            </div>
            <Table>
              <TableHeader><TableRow className="table-compact"><TableHead>Producto</TableHead><TableHead className="text-right">Vendido</TableHead><TableHead className="w-24">Devolver</TableHead><TableHead className="w-32">Precio</TableHead><TableHead className="w-28">Al stock</TableHead><TableHead className="text-right">Importe</TableHead></TableRow></TableHeader>
              <TableBody>
                {dev.items.map((x, i) => {
                  const l = lineas[x.venta_item_id] || {};
                  // lo que vuelve al stock no pasa de lo vendido menos lo ya devuelto; una diferencia de precio, de lo vendido
                  const maximo = l.reingresa && !x.es_servicio ? x.devolvible : x.cantidad;
                  return (
                    <React.Fragment key={x.venta_item_id}>
                      <TableRow>
                        <TableCell><p className="text-sm font-medium">{x.producto_nombre}</p>{x.ya_devuelto > 0 && <p className="text-xs text-amber-600">Ya devuelto: {x.ya_devuelto}</p>}{x.ya_acreditado > 0 && <p className="text-xs text-muted-foreground">Por acreditar: {gs(x.importe_disponible)}</p>}</TableCell>
                        <TableCell className="text-right">{x.cantidad}</TableCell>
                        <TableCell><Input type="number" min="0" max={maximo} value={l.cantidad} disabled={!x.importe_disponible} onChange={(e) => set(x.venta_item_id, 'cantidad', Math.min(maximo, Math.max(0, parseInt(e.target.value) || 0)))} className="h-8 w-20" data-testid={`nc-cant-${i}`} /></TableCell>
                        <TableCell><Input type="number" value={l.precio} onChange={(e) => set(x.venta_item_id, 'precio', Math.min(x.precio_unitario, Math.max(0, Number(e.target.value) || 0)))} className="h-8 w-28" data-testid={`nc-precio-${i}`} /></TableCell>
                        <TableCell>{x.es_servicio ? <span className="text-xs text-muted-foreground">Servicio</span> : <label className="flex items-center gap-2 text-sm"><Checkbox checked={l.reingresa} data-testid={`nc-reingresa-${i}`} onCheckedChange={(v) => setLineas((ls) => ({ ...ls, [x.venta_item_id]: { ...ls[x.venta_item_id], reingresa: !!v, cantidad: v ? Math.min(ls[x.venta_item_id].cantidad, x.devolvible) : ls[x.venta_item_id].cantidad } }))} />Reingresa</label>}</TableCell>
                        <TableCell className="text-right font-mono-data">{gs((l.cantidad || 0) * (l.precio || 0))}</TableCell>
                      </TableRow>
                      {x.controla_serial && l.cantidad > 0 && (
                        <TableRow className="bg-muted/30"><TableCell colSpan={6}>
                          <div className="flex flex-wrap items-center gap-3 text-sm"><span className="text-muted-foreground">{l.reingresa ? 'Seriales que vuelven al stock:' : 'Seriales devueltos (con falla, opcional):'}</span>
                            {!x.seriales_devolvibles.length && <span className="text-muted-foreground">ninguno disponible</span>}
                            {x.seriales_devolvibles.map((s) => (
                              <label key={s} className="flex items-center gap-1 font-mono"><Checkbox data-testid={`nc-serial-${s}`} checked={l.seriales.includes(s)} onCheckedChange={(v) => set(x.venta_item_id, 'seriales', v ? [...l.seriales, s].slice(0, l.cantidad) : l.seriales.filter((y) => y !== s))} />{s}</label>
                            ))}
                          </div>
                        </TableCell></TableRow>
                      )}
                    </React.Fragment>
                  );
                })}
              </TableBody>
            </Table>
            <div className="flex items-center justify-between">
              <p className="text-sm">Total de la nota de crédito: <span className="text-xl font-bold font-mono-data" data-testid="nc-total">{gs(total)}</span></p>
              <div className="flex gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button><Button onClick={emitir} disabled={guardando || !total} data-testid="nc-emitir">{guardando && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Emitir nota de crédito</Button></div>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

const NotasCredito = () => {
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
    api(`/notas-credito?empresa_id=${empresa.id}`).then(setLista).catch((e) => toast.error(e.message)).finally(() => setCargando(false));
  }, [api, empresa?.id]);
  useEffect(() => { cargar(); }, [cargar]);
  useEffect(() => { const v = Number(params.get('venta')); if (v) { setVentaInicial(v); setNueva(true); setParams({}, { replace: true }); } }, [params, setParams]);
  const t = q.trim().toLowerCase();
  const filtradas = lista.filter((n) => !t || n.cliente_nombre.toLowerCase().includes(t) || n.numero.includes(t) || (n.factura || '').includes(t));
  return (
    <div className="space-y-6" data-testid="nc-page">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div><h1 className="text-2xl font-bold">Notas de crédito</h1><p className="text-muted-foreground">Devoluciones y ajustes sobre una factura: por producto, con devolución al stock</p></div>
        {hasPermission('notas_credito.crear') && <Button onClick={() => { setVentaInicial(null); setNueva(true); }} data-testid="nueva-nc-btn"><Plus className="mr-2 h-4 w-4" />Nueva nota de crédito</Button>}
      </div>
      <Card>
        <CardHeader><div className="flex flex-wrap items-center justify-between gap-3"><CardTitle className="flex items-center gap-2"><FileMinus className="h-5 w-5" />Emitidas</CardTitle>
          <div className="relative"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Cliente, N.º de NC o factura" className="pl-9 w-72" /></div></div></CardHeader>
        <CardContent>
          {cargando ? <Loader2 className="h-6 w-6 animate-spin mx-auto my-8" /> : (
            <Table>
              <TableHeader><TableRow className="table-compact"><TableHead>N.º</TableHead><TableHead>Fecha</TableHead><TableHead>Cliente</TableHead><TableHead>Factura</TableHead><TableHead>Motivo</TableHead><TableHead>Aplicación</TableHead><TableHead className="text-right">Total</TableHead><TableHead className="w-12" /></TableRow></TableHeader>
              <TableBody>
                {filtradas.map((n) => (
                  <TableRow key={n.id} data-testid={`nc-row-${n.id}`}>
                    <TableCell className="font-mono text-sm">{n.numero}</TableCell><TableCell>{fCorta(n.fecha)}</TableCell><TableCell>{n.cliente_nombre}</TableCell>
                    <TableCell className="font-mono text-sm">{n.factura || '—'}</TableCell><TableCell className="text-sm">{n.motivo}</TableCell>
                    <TableCell><Badge variant={n.descontado_credito > 0 ? 'secondary' : 'outline'}>{n.descontado_credito > 0 ? 'Descontó de la deuda' : 'Reintegro'}</Badge></TableCell>
                    <TableCell className="text-right font-mono-data">{gs(n.total)}</TableCell>
                    <TableCell><Button variant="ghost" size="icon" onClick={() => setVer(n.id)} title="Ver e imprimir" data-testid={`nc-ver-${n.id}`}><Eye className="h-4 w-4" /></Button></TableCell>
                  </TableRow>
                ))}
                {!filtradas.length && <TableRow><TableCell colSpan={8} className="text-center text-muted-foreground py-8">Sin notas de crédito</TableCell></TableRow>}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <NuevaNC open={nueva} ventaInicial={ventaInicial} onClose={() => setNueva(false)} onEmitida={(n) => { setNueva(false); cargar(); setVer(n.id); }} />
      <NCDocumento id={ver} onClose={() => setVer(null)} />
    </div>
  );
};

export default NotasCredito;
