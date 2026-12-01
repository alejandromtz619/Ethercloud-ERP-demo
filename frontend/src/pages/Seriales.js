// Seriales (módulo seriales): cada unidad con número de serie. Entra con la compra o la entrada de stock, se elige
// al vender y queda trazada: de qué proveedor vino, a qué cliente se vendió y si sigue en garantía.
import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { useModulos } from '../lib/modulos';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Textarea } from '../components/ui/textarea';
import { Badge } from '../components/ui/badge';
import { Button } from '../components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '../components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import ProductoCombobox from '../components/ProductoCombobox';
import { ScanLine, Search, ShieldCheck, ShieldAlert, Loader2, Plus } from 'lucide-react';
import { toast } from 'sonner';

const fCorta = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('/') : '—');
const ESTADOS = { DISPONIBLE: ['En stock', 'secondary'], VENDIDO: ['Vendido', 'default'], DEVUELTO: ['Devuelto (NC)', 'outline'] };
const LIMITE = 300;
const listaSeriales = (texto) => (texto || '').split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean);

/** Seriales del stock que ya estaba (antes de usar el módulo, o importado): no mueve el stock */
function CargarSeriales({ open, onClose, onCargados }) {
  const { api, empresa } = useApp();
  const [producto, setProducto] = useState(null);
  const [texto, setTexto] = useState('');
  const [guardando, setGuardando] = useState(false);
  useEffect(() => { if (open) { setProducto(null); setTexto(''); } }, [open]);
  const guardar = async () => {
    if (!producto) return toast.error('Elegí el producto');
    const seriales = listaSeriales(texto);
    if (!seriales.length) return toast.error('Escaneá al menos un serial');
    setGuardando(true);
    try {
      const r = await api('/seriales', { method: 'POST', body: JSON.stringify({ empresa_id: empresa.id, producto_id: producto.id, seriales }) });
      toast.success(`${r.cargados} serial${r.cargados === 1 ? '' : 'es'} cargado${r.cargados === 1 ? '' : 's'}${r.sin_serial ? `; quedan ${r.sin_serial} unidades sin serial` : ''}`);
      onCargados();
    } catch (e) { toast.error(e.message); } finally { setGuardando(false); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-lg">
        <DialogDescription className="hidden">Cargar seriales del stock existente</DialogDescription>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><ScanLine className="h-5 w-5" />Seriales del stock que ya estaba</DialogTitle></DialogHeader>
        <p className="text-sm text-muted-foreground">Para las unidades que entraron antes de controlar seriales. Lo que llega con una compra se carga en la compra.</p>
        <div className="space-y-3">
          <div>
            <Label>Producto</Label>
            <ProductoCombobox value={producto} onChange={(p) => setProducto(p || null)} />
            {producto && !producto.controla_serial && <p className="text-xs text-destructive mt-1">Este producto no controla número de serie (se marca en Productos).</p>}
          </div>
          <div>
            <Label>Seriales ({listaSeriales(texto).length})</Label>
            <Textarea rows={6} value={texto} onChange={(e) => setTexto(e.target.value)} className="font-mono text-xs"
              placeholder="Uno por línea" data-testid="cargar-seriales-texto" />
          </div>
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>Cancelar</Button>
          <Button onClick={guardar} disabled={guardando} data-testid="cargar-seriales-guardar">{guardando && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Cargar</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

const Seriales = () => {
  const { api, empresa, hasPermission } = useApp();
  const modulos = useModulos();
  const navigate = useNavigate();
  const [q, setQ] = useState('');
  const [estado, setEstado] = useState('todos');
  const [lista, setLista] = useState([]);
  const [resumen, setResumen] = useState(null);
  const [cargando, setCargando] = useState(true);
  const [cargar, setCargar] = useState(false);
  const puedeCargar = hasPermission('stock.entrada') || hasPermission('stock.ajustar');

  const buscar = useCallback(async () => {
    if (!empresa?.id) return;
    const qs = new URLSearchParams({ empresa_id: empresa.id, detalle: 'true', limit: String(LIMITE) });
    if (q.trim()) qs.set('q', q.trim());
    if (estado !== 'todos') qs.set('estado', estado);
    try { setLista(await api(`/seriales?${qs}`)); } catch (e) { toast.error(e.message); } finally { setCargando(false); }
  }, [api, empresa?.id, q, estado]);
  const cargarResumen = useCallback(() => {
    if (empresa?.id) api(`/seriales/resumen?empresa_id=${empresa.id}`).then(setResumen).catch(() => {});
  }, [api, empresa?.id]);
  useEffect(() => { const t = setTimeout(buscar, 250); return () => clearTimeout(t); }, [buscar]);
  useEffect(cargarResumen, [cargarResumen]);

  return (
    <div className="space-y-6" data-testid="seriales-page">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Seriales</h1>
          <p className="text-muted-foreground">Cada unidad con número de serie: de qué compra vino, a quién se vendió y si sigue en garantía</p>
        </div>
        {puedeCargar && <Button variant="outline" onClick={() => setCargar(true)} data-testid="cargar-seriales-btn"><Plus className="h-4 w-4 mr-2" />Seriales del stock existente</Button>}
      </div>

      {resumen && (
        <div className="grid gap-4 sm:grid-cols-4">
          {[['En stock', resumen.disponibles, 'resumen-disponibles'], ['Vendidos', resumen.vendidos, 'resumen-vendidos'],
            ['En garantía', resumen.en_garantia, 'resumen-garantia', resumen.garantia_meses ? `${resumen.garantia_meses} meses desde la venta` : 'Sin garantía configurada'],
            ['Unidades sin serial', resumen.unidades_sin_serial, 'resumen-sin-serial', `${resumen.productos} productos controlan serial`]].map(([t, v, id, sub]) => (
            <Card key={t}><CardContent className="p-4">
              <p className="text-sm text-muted-foreground">{t}</p>
              <p className={`text-2xl font-bold font-mono-data mt-1 ${id === 'resumen-sin-serial' && v > 0 ? 'text-amber-600' : ''}`} data-testid={id}>{v}</p>
              {sub && <p className="text-xs text-muted-foreground mt-1">{sub}</p>}
            </CardContent></Card>
          ))}
        </div>
      )}

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle className="flex items-center gap-2"><ScanLine className="h-5 w-5" />Buscar serial</CardTitle>
            <div className="flex flex-wrap gap-2">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Serial, producto o cliente" className="pl-9 w-72 font-mono" maxLength={100} autoFocus data-testid="serial-buscar" />
              </div>
              <Select value={estado} onValueChange={setEstado}>
                <SelectTrigger className="w-40"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="todos">Todos</SelectItem><SelectItem value="DISPONIBLE">En stock</SelectItem>
                  <SelectItem value="VENDIDO">Vendidos</SelectItem><SelectItem value="DEVUELTO">Devueltos</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {cargando ? <Loader2 className="h-6 w-6 animate-spin mx-auto my-8" /> : (
            <Table>
              <TableHeader><TableRow className="table-compact">
                <TableHead>Serial</TableHead><TableHead>Producto</TableHead><TableHead>Estado</TableHead><TableHead>Entró por</TableHead><TableHead>Vendido a</TableHead><TableHead>Garantía</TableHead>
              </TableRow></TableHeader>
              <TableBody>
                {lista.map((s) => {
                  const [txt, variante] = ESTADOS[s.estado] || [s.estado, 'outline'];
                  return (
                    <TableRow key={s.id} data-testid={`serial-row-${s.serial}`}>
                      <TableCell className="font-mono font-semibold">{s.serial}</TableCell>
                      <TableCell className="text-sm">{s.producto_nombre}</TableCell>
                      <TableCell><Badge variant={variante}>{txt}</Badge></TableCell>
                      <TableCell className="text-sm">{s.compra
                        ? <><p>{s.compra.proveedor}</p><p className="text-xs text-muted-foreground font-mono">Compra {s.compra.numero} · Fact. {s.compra.factura} · {fCorta(s.compra.fecha)}</p></>
                        : <><p className="text-muted-foreground">Entrada de stock</p><p className="text-xs text-muted-foreground">{fCorta(s.creado_en)}</p></>}
                      </TableCell>
                      <TableCell className="text-sm">
                        {s.venta ? (
                          <button type="button" className="text-left hover:underline" onClick={() => navigate('/historial-ventas')}>
                            <p>{s.venta.cliente}</p>
                            <p className="text-xs text-muted-foreground font-mono">Nota {s.venta.nota ?? s.venta.id}{s.venta.factura ? ` · Fact. ${s.venta.factura}` : ''} · {fCorta(s.venta.fecha)}</p>
                          </button>
                        ) : <span className="text-muted-foreground">—</span>}
                      </TableCell>
                      <TableCell>
                        {s.garantia_hasta ? (
                          s.en_garantia
                            ? <span className="flex items-center gap-1 text-sm text-green-700 dark:text-green-400"><ShieldCheck className="h-4 w-4" />Hasta {fCorta(s.garantia_hasta)}</span>
                            : <span className="flex items-center gap-1 text-sm text-muted-foreground"><ShieldAlert className="h-4 w-4" />Venció {fCorta(s.garantia_hasta)}</span>
                        ) : <span className="text-muted-foreground text-sm">—</span>}
                      </TableCell>
                    </TableRow>
                  );
                })}
                {!lista.length && <TableRow><TableCell colSpan={6} className="text-center text-muted-foreground py-8">No se encontraron seriales</TableCell></TableRow>}
              </TableBody>
            </Table>
          )}
          {lista.length >= LIMITE && <p className="text-xs text-muted-foreground mt-2">Mostrando los primeros {LIMITE}: escribí para afinar la búsqueda.</p>}
          {modulos?.compras === true && (
            <div className="mt-3"><Button variant="link" className="px-0" onClick={() => navigate('/compras')}>Los seriales de la mercadería que llega se cargan en la compra →</Button></div>
          )}
        </CardContent>
      </Card>
      <CargarSeriales open={cargar} onClose={() => setCargar(false)} onCargados={() => { setCargar(false); buscar(); cargarResumen(); }} />
    </div>
  );
};

export default Seriales;
