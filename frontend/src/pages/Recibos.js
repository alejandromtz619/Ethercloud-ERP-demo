// Cobranzas y recibos (módulo recibos). Sobre los créditos que el ERP ya registra (CreditoCliente / PagoCredito)
// se agrega el documento: recibo numerado, un cobro que se reparte entre varias facturas, forma de pago, su
// impresión y su anulación. También muestra las cuentas por cobrar con lo vencido.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Badge } from '../components/ui/badge';
import { Checkbox } from '../components/ui/checkbox';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '../components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { HandCoins, Search, Printer, Eye, Loader2, AlertTriangle, Ban } from 'lucide-react';
import { Textarea } from '../components/ui/textarea';
import { toast } from 'sonner';
import { cn } from '../lib/utils';
import { DOC_CSS, imprimirElemento, gs, fCorta } from '../lib/documentos';

const FORMAS = { EFECTIVO: 'Efectivo', TRANSFERENCIA: 'Transferencia', CHEQUE: 'Cheque', TARJETA: 'Tarjeta' };

/** Documento del recibo (vista en pantalla e impresión) */
export function ReciboDocumento({ id, onClose }) {
  const { api } = useApp();
  const [r, setR] = useState(null);
  const ref = useRef(null);
  useEffect(() => { setR(null); if (id) api(`/recibos/${id}`).then(setR).catch((e) => toast.error(e.message)); }, [id, api]);
  if (!id) return null;
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-3xl max-h-[92vh] overflow-y-auto">
        <DialogDescription className="hidden">Recibo de dinero</DialogDescription>
        <DialogHeader><DialogTitle>Recibo N.º {r?.numero || ''} {r?.anulado && <Badge variant="destructive" className="ml-2">Anulado</Badge>}</DialogTitle></DialogHeader>
        {!r ? <Loader2 className="h-6 w-6 animate-spin mx-auto" /> : (
          <>
            <style>{DOC_CSS}</style>
            <div className="rounded-md border bg-white overflow-x-auto">
              <div ref={ref} className="doc" data-testid="recibo-doc">
                <div className="cab">
                  <div><div className="emp">{r.empresa.nombre}</div><div className="muted">RUC {r.empresa.ruc}</div><div className="muted">{[r.empresa.direccion, r.empresa.telefono].filter(Boolean).join(' · ')}</div></div>
                  <div className="tit"><div className="t">Recibo de dinero</div><div className="n">N.º {r.numero}</div><div className="muted">{fCorta(r.fecha)}</div></div>
                </div>
                {r.anulado && <div className="caja" style={{ borderColor: '#b91c1c', color: '#b91c1c' }}><b>ANULADO</b> el {fCorta(r.anulado_en)}: {r.motivo_anulacion}</div>}
                <div className="caja">
                  Recibí de <b>{r.cliente.nombre}</b> {r.cliente.ruc ? <>(RUC/CI {r.cliente.ruc})</> : null} la suma de
                  <b> guaraníes {r.total_letras}</b> <span className="mono">({gs(r.total)})</span>, en concepto de pago de las facturas que se detallan.
                </div>
                <table>
                  <thead><tr><th>Factura</th><th>Nota</th><th>Fecha</th><th>Vencimiento</th><th className="r">Importe aplicado</th><th className="r">Saldo</th></tr></thead>
                  <tbody>
                    {r.aplicaciones.map((a, i) => (
                      <tr key={i}><td className="mono">{a.factura || a.descripcion || '—'}</td><td className="mono">{a.nota ?? '—'}</td><td>{fCorta(a.fecha_venta)}</td><td>{fCorta(a.vencimiento)}</td><td className="r mono">{gs(a.monto)}</td><td className="r mono">{gs(a.saldo)}</td></tr>
                    ))}
                  </tbody>
                </table>
                <div className="grid">
                  <div>Forma de pago: <b>{FORMAS[r.forma_pago] || r.forma_pago}</b>{r.referencia ? <> · {r.referencia}</> : null}</div>
                  <div className="r tot">Total {gs(r.total)}</div>
                  <div className="muted">Cobrado por {r.usuario_nombre || '—'}</div>
                  <div className="r muted">Saldo total del cliente después del pago: {gs(r.saldo_cliente)}</div>
                </div>
                <div className="firmas"><div>Firma y aclaración</div><div>{r.empresa.nombre}</div></div>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={onClose}>Cerrar</Button>
              <Button onClick={() => imprimirElemento(ref.current, `Recibo ${r.numero}`)} data-testid="recibo-imprimir"><Printer className="h-4 w-4 mr-2" />Imprimir</Button>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

/** Cobro: elegir facturas pendientes del cliente y repartir el monto */
function Cobrar({ cuenta, onClose, onEmitido }) {
  const { api, empresa } = useApp();
  const [monto, setMonto] = useState('');
  const [aplic, setAplic] = useState({});
  const [forma, setForma] = useState('EFECTIVO');
  const [referencia, setReferencia] = useState('');
  const [guardando, setGuardando] = useState(false);
  useEffect(() => { setMonto(''); setAplic({}); setForma('EFECTIVO'); setReferencia(''); }, [cuenta]);
  if (!cuenta) return null;
  const creditos = cuenta.creditos; // ya vienen de la más vieja a la más nueva
  const repartir = (total) => {
    let resto = Number(total) || 0; const a = {};
    for (const c of creditos) { if (resto <= 0) break; const m = Math.min(resto, c.monto_pendiente); a[c.id] = m; resto -= m; }
    setAplic(a);
  };
  const totalAplicado = Object.values(aplic).reduce((s, x) => s + (Number(x) || 0), 0);
  const emitir = async () => {
    const aplicaciones = Object.entries(aplic).filter(([, m]) => Number(m) > 0).map(([id, m]) => ({ credito_id: Number(id), monto: Number(m) }));
    if (!aplicaciones.length) return toast.error('Indicá cuánto se cobra');
    if (['TRANSFERENCIA', 'CHEQUE'].includes(forma) && !referencia.trim()) return toast.error('Cargá la referencia (N.º de transferencia o banco y N.º de cheque)');
    setGuardando(true);
    try {
      const r = await api('/recibos', { method: 'POST', body: JSON.stringify({ empresa_id: empresa.id, cliente_id: cuenta.cliente_id, forma_pago: forma, referencia: referencia.trim() || null, aplicaciones }) });
      toast.success(`Recibo N.º ${r.numero} emitido por ${gs(r.total)}`);
      onEmitido(r);
    } catch (e) { toast.error(e.message); } finally { setGuardando(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-3xl max-h-[92vh] overflow-y-auto">
        <DialogDescription className="hidden">Registrar un cobro</DialogDescription>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><HandCoins className="h-5 w-5" />Cobro · {cuenta.cliente_nombre}</DialogTitle></DialogHeader>
        <div className="flex flex-wrap items-end gap-3">
          <div><Label>Monto que entrega el cliente</Label><Input type="number" value={monto} onChange={(e) => { setMonto(e.target.value); repartir(e.target.value); }} className="w-48 font-mono-data" placeholder={String(Math.round(cuenta.saldo))} autoFocus data-testid="cobro-monto" /></div>
          <Button variant="outline" onClick={() => { setMonto(String(Math.round(cuenta.saldo))); repartir(cuenta.saldo); }}>Todo ({gs(cuenta.saldo)})</Button>
          <div><Label>Forma de pago</Label>
            <Select value={forma} onValueChange={setForma}><SelectTrigger className="w-44"><SelectValue /></SelectTrigger>
              <SelectContent>{Object.entries(FORMAS).map(([k, v]) => <SelectItem key={k} value={k}>{v}</SelectItem>)}</SelectContent></Select>
          </div>
          {forma !== 'EFECTIVO' && <div className="flex-1 min-w-[180px]"><Label>Referencia</Label><Input value={referencia} onChange={(e) => setReferencia(e.target.value)} placeholder={forma === 'CHEQUE' ? 'Banco y N.º de cheque' : 'N.º de operación'} data-testid="cobro-referencia" /></div>}
        </div>
        <p className="text-xs text-muted-foreground">El monto se aplica primero a las facturas más viejas. Se puede ajustar a mano en cada una.</p>
        <Table>
          <TableHeader><TableRow className="table-compact"><TableHead className="w-8" /><TableHead>Factura / nota</TableHead><TableHead>Vence</TableHead><TableHead className="text-right">Pendiente</TableHead><TableHead className="w-40 text-right">Aplicar</TableHead></TableRow></TableHeader>
          <TableBody>
            {creditos.map((c) => (
              <TableRow key={c.id}>
                <TableCell><Checkbox data-testid={`aplicar-${c.id}`} checked={Number(aplic[c.id]) > 0} onCheckedChange={(v) => setAplic({ ...aplic, [c.id]: v ? c.monto_pendiente : 0 })} /></TableCell>
                <TableCell><p className="font-mono text-sm">{c.factura || c.descripcion || '—'}</p><p className="text-xs text-muted-foreground">{c.nota ? `Nota ${c.nota} · ` : ''}{fCorta(c.fecha_venta)}</p></TableCell>
                <TableCell>{fCorta(c.fecha_vencimiento)} {c.dias_atraso > 0 && <Badge variant="destructive" className="ml-1">{c.dias_atraso} d atraso</Badge>}</TableCell>
                <TableCell className="text-right font-mono-data">{gs(c.monto_pendiente)}</TableCell>
                <TableCell className="text-right"><Input type="number" value={aplic[c.id] ?? ''} onChange={(e) => setAplic({ ...aplic, [c.id]: Math.min(Number(e.target.value) || 0, c.monto_pendiente) })} className="h-8 w-36 ml-auto text-right font-mono-data" data-testid={`aplicar-monto-${c.id}`} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <div className="flex items-center justify-between">
          <p className="text-sm">Total del recibo: <span className="text-xl font-bold font-mono-data" data-testid="cobro-total">{gs(totalAplicado)}</span>
            {Number(monto) > totalAplicado + 0.5 && <span className="ml-2 text-amber-600 text-sm">Sobran {gs(Number(monto) - totalAplicado)} (vuelto)</span>}</p>
          <div className="flex gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button>
            <Button onClick={emitir} disabled={guardando || totalAplicado <= 0} data-testid="cobro-emitir">{guardando && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Emitir recibo</Button></div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

/** Anular un recibo: sus pagos se deshacen y las facturas vuelven a quedar pendientes */
function Anular({ recibo, onClose, onAnulado }) {
  const { api } = useApp();
  const [motivo, setMotivo] = useState('');
  const [guardando, setGuardando] = useState(false);
  useEffect(() => { setMotivo(''); }, [recibo]);
  if (!recibo) return null;
  const anular = async () => {
    if (motivo.trim().length < 3) return toast.error('Indicá el motivo');
    setGuardando(true);
    try {
      const r = await api(`/recibos/${recibo.id}/anular`, { method: 'POST', body: JSON.stringify({ motivo: motivo.trim() }) });
      toast.success(r.message); onAnulado();
    } catch (e) { toast.error(e.message); } finally { setGuardando(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-md">
        <DialogDescription className="hidden">Anular recibo</DialogDescription>
        <DialogHeader><DialogTitle>Anular el recibo N.º {recibo.numero}</DialogTitle></DialogHeader>
        <p className="text-sm text-muted-foreground">{recibo.cliente_nombre} · {gs(recibo.total)}. Las facturas que cubría vuelven a quedar pendientes por lo que se había aplicado. El número no se vuelve a usar.</p>
        <div><Label>Motivo</Label><Textarea rows={2} value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Ej.: cheque rechazado, error de carga" maxLength={500} data-testid="anular-motivo" /></div>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button>
          <Button variant="destructive" onClick={anular} disabled={guardando} data-testid="anular-confirmar">{guardando && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Anular</Button></div>
      </DialogContent>
    </Dialog>
  );
}

const Recibos = () => {
  const { api, empresa, hasPermission } = useApp();
  const [anular, setAnular] = useState(null);
  const [params] = useSearchParams();
  const [tab, setTab] = useState('cuentas');
  const [cuentas, setCuentas] = useState([]);
  const [recibos, setRecibos] = useState([]);
  const [q, setQ] = useState('');
  const [cargando, setCargando] = useState(true);
  const [cobrar, setCobrar] = useState(null);
  const [ver, setVer] = useState(null);

  const cargar = useCallback(async () => {
    if (!empresa?.id) return;
    try {
      const [c, r] = await Promise.all([api(`/cobranzas/cuentas?empresa_id=${empresa.id}`), api(`/recibos?empresa_id=${empresa.id}`)]);
      setCuentas(c); setRecibos(r);
    } catch (e) { toast.error(e.message); } finally { setCargando(false); }
  }, [api, empresa?.id]);
  useEffect(() => { cargar(); }, [cargar]);
  useEffect(() => { // ?cliente=ID abre el cobro directo (desde Clientes o el dashboard)
    const id = Number(params.get('cliente'));
    if (id && cuentas.length) { const c = cuentas.find((x) => x.cliente_id === id); if (c) setCobrar(c); }
  }, [params, cuentas]);

  const t = q.trim().toLowerCase();
  const cuentasF = cuentas.filter((c) => !t || c.cliente_nombre.toLowerCase().includes(t) || (c.ruc || '').includes(t) || String(c.cliente_numero ?? '').includes(t));
  const recibosF = recibos.filter((r) => !t || r.cliente_nombre.toLowerCase().includes(t) || String(r.numero).includes(t));
  const mesActual = new Date().toISOString().slice(0, 7);
  const delMes = recibos.filter((r) => !r.anulado && String(r.fecha).slice(0, 7) === mesActual);
  const res = useMemo(() => ({
    saldo: cuentas.reduce((s, c) => s + c.saldo, 0), vencido: cuentas.reduce((s, c) => s + c.vencido, 0),
    semana: cuentas.reduce((s, c) => s + c.vence_7_dias, 0),
    mes: delMes.reduce((s, r) => s + r.total, 0),
  }), [cuentas, delMes]);

  return (
    <div className="space-y-6" data-testid="recibos-page">
      <div>
        <h1 className="text-2xl font-bold">Recibos y cuentas por cobrar</h1>
        <p className="text-muted-foreground">Cobros de ventas a crédito: un recibo numerado puede cubrir varias facturas</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[['Por cobrar', gs(res.saldo), `${cuentas.length} clientes`], ['Vencido', gs(res.vencido), 'Facturas fuera de plazo', res.vencido > 0], ['Vence en 7 días', gs(res.semana), 'Para avisar al cliente'], ['Cobrado este mes', gs(res.mes), `${delMes.length} recibos`]].map(([tt, v, s, alerta]) => (
          <Card key={tt}><CardContent className="p-4"><p className="text-sm text-muted-foreground">{tt}</p><p className={cn('text-xl font-bold font-mono-data mt-1', alerta && 'text-red-600')} data-testid={`resumen-${tt.split(' ')[0].toLowerCase()}`}>{v}</p><p className="text-xs text-muted-foreground mt-1">{s}</p></CardContent></Card>
        ))}
      </div>
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle className="flex items-center gap-2"><HandCoins className="h-5 w-5" />Cobranzas</CardTitle>
            <div className="relative"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Cliente, RUC o N.º de recibo" className="pl-9 w-72" /></div>
          </div>
        </CardHeader>
        <CardContent>
          <Tabs value={tab} onValueChange={setTab}>
            <TabsList className="mb-3"><TabsTrigger value="cuentas">Cuentas por cobrar</TabsTrigger><TabsTrigger value="recibos" data-testid="tab-recibos">Recibos emitidos</TabsTrigger></TabsList>
            {cargando ? <Loader2 className="h-6 w-6 animate-spin mx-auto my-8" /> : (
              <>
                <TabsContent value="cuentas">
                  <Table>
                    <TableHeader><TableRow className="table-compact"><TableHead>Cliente</TableHead><TableHead className="text-right">Facturas</TableHead><TableHead>Próximo vencimiento</TableHead><TableHead className="text-right">Vencido</TableHead><TableHead className="text-right">Saldo</TableHead><TableHead className="w-28" /></TableRow></TableHeader>
                    <TableBody>
                      {cuentasF.map((c) => (
                        <TableRow key={c.cliente_id} data-testid={`cuenta-${c.cliente_id}`}>
                          <TableCell><p className="font-medium">{c.cliente_nombre}</p><p className="text-xs text-muted-foreground">{c.cliente_numero ? `N.º ${c.cliente_numero} · ` : ''}RUC/CI {c.ruc || '—'} · {c.dias_credito} días de crédito</p></TableCell>
                          <TableCell className="text-right">{c.creditos.length}</TableCell>
                          <TableCell>{fCorta(c.proximo_vencimiento)}{c.max_atraso > 0 && <Badge variant="destructive" className="ml-2 gap-1"><AlertTriangle className="h-3 w-3" />{c.max_atraso} d atraso</Badge>}</TableCell>
                          <TableCell className={cn('text-right font-mono-data', c.vencido > 0 && 'text-red-600 font-semibold')}>{c.vencido > 0 ? gs(c.vencido) : '—'}</TableCell>
                          <TableCell className="text-right font-mono-data font-semibold">{gs(c.saldo)}</TableCell>
                          <TableCell>{hasPermission('recibos.crear') && <Button size="sm" onClick={() => setCobrar(c)} data-testid={`cobrar-${c.cliente_id}`}>Cobrar</Button>}</TableCell>
                        </TableRow>
                      ))}
                      {!cuentasF.length && <TableRow><TableCell colSpan={6} className="text-center text-muted-foreground py-8">No hay cuentas pendientes</TableCell></TableRow>}
                    </TableBody>
                  </Table>
                </TabsContent>
                <TabsContent value="recibos">
                  <Table>
                    <TableHeader><TableRow className="table-compact"><TableHead>N.º</TableHead><TableHead>Fecha</TableHead><TableHead>Cliente</TableHead><TableHead>Forma</TableHead><TableHead className="text-right">Facturas</TableHead><TableHead className="text-right">Total</TableHead><TableHead className="w-24" /></TableRow></TableHeader>
                    <TableBody>
                      {!recibosF.length && <TableRow><TableCell colSpan={7} className="text-center text-muted-foreground py-8">No hay recibos</TableCell></TableRow>}
                      {recibosF.map((r) => (
                        <TableRow key={r.id} className={r.anulado ? 'opacity-60' : ''} data-testid={`recibo-row-${r.numero}`}>
                          <TableCell className="font-mono text-sm">{r.numero}{r.anulado && <Badge variant="destructive" className="ml-2">Anulado</Badge>}</TableCell><TableCell>{fCorta(r.fecha)}</TableCell><TableCell>{r.cliente_nombre}</TableCell>
                          <TableCell><Badge variant="outline">{FORMAS[r.forma_pago] || r.forma_pago}</Badge></TableCell>
                          <TableCell className="text-right">{r.aplicaciones.length}</TableCell><TableCell className="text-right font-mono-data">{gs(r.total)}</TableCell>
                          <TableCell className="whitespace-nowrap">
                            <Button variant="ghost" size="icon" onClick={() => setVer(r.id)} title="Ver e imprimir" data-testid={`recibo-ver-${r.numero}`}><Eye className="h-4 w-4" /></Button>
                            {!r.anulado && hasPermission('recibos.anular') && <Button variant="ghost" size="icon" onClick={() => setAnular(r)} title="Anular" data-testid={`recibo-anular-${r.numero}`}><Ban className="h-4 w-4 text-destructive" /></Button>}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TabsContent>
              </>
            )}
          </Tabs>
        </CardContent>
      </Card>
      <Cobrar cuenta={cobrar} onClose={() => setCobrar(null)} onEmitido={(r) => { setCobrar(null); cargar(); setVer(r.id); }} />
      <ReciboDocumento id={ver} onClose={() => setVer(null)} />
      <Anular recibo={anular} onClose={() => setAnular(null)} onAnulado={() => { setAnular(null); cargar(); }} />
    </div>
  );
};

export default Recibos;
