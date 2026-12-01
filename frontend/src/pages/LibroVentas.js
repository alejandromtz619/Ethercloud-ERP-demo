// Libro de ventas: las facturas del período con las columnas que pide el contador (gravadas 10 % y 5 % con IVA
// incluido, IVA, exentas). Las notas de crédito restan. Filtro de régimen turismo. Exporta a Excel (lo arma el
// servidor). Abajo, el cuadre con el cierre del B.I.: facturado + ventas sin factura = ventas del período.
import React, { useCallback, useEffect, useState } from 'react';
import { useApp } from '../context/AppContext';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { DatePickerInput } from '../components/ui/date-picker-input';
import { BookOpen, FileDown, Loader2, Plane } from 'lucide-react';
import { toast } from 'sonner';
import { gs, fCorta } from '../lib/documentos';

const n = (x) => Math.round(Number(x) || 0).toLocaleString('es-PY');
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const primerDiaMes = () => { const d = new Date(); d.setDate(1); return iso(d); };
const hoy = () => iso(new Date());
const COLS = ['gravada_10', 'iva_10', 'gravada_5', 'iva_5', 'exenta', 'total'];

const LibroVentas = () => {
  const { api, empresa, token, API_URL } = useApp();
  const [desde, setDesde] = useState(primerDiaMes());
  const [hasta, setHasta] = useState(hoy());
  const [regimen, setRegimen] = useState('todos');
  const [d, setD] = useState(null);
  const [cargando, setCargando] = useState(true);
  const [exportando, setExportando] = useState(false);

  const qs = useCallback(() => new URLSearchParams({ empresa_id: empresa?.id, desde, hasta, regimen }), [empresa?.id, desde, hasta, regimen]);
  const cargar = useCallback(async () => {
    if (!empresa?.id || !desde || !hasta) return;
    setCargando(true);
    try { setD(await api(`/libro-ventas?${qs()}`)); } catch (e) { toast.error(e.message); } finally { setCargando(false); }
  }, [api, empresa?.id, desde, hasta, qs]);
  useEffect(() => { cargar(); }, [cargar]);

  const exportar = async () => {
    setExportando(true);
    try {
      const res = await fetch(`${API_URL}/libro-ventas/excel?${qs()}`, { headers: { Authorization: `Bearer ${token}` } });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `Error ${res.status}`);
      const a = document.createElement('a');
      a.href = URL.createObjectURL(await res.blob());
      a.download = `libro-ventas-${desde}-${hasta}.xlsx`;
      a.click();
    } catch (e) { toast.error(e.message); } finally { setExportando(false); }
  };

  return (
    <div className="space-y-6" data-testid="libro-ventas-page">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div><h1 className="text-2xl font-bold">Libro de ventas</h1><p className="text-muted-foreground">Facturas y notas de crédito del período, con la liquidación del IVA</p></div>
        <Button variant="outline" onClick={exportar} disabled={!d?.filas?.length || exportando} data-testid="libro-exportar">
          {exportando ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <FileDown className="mr-2 h-4 w-4" />}Exportar a Excel
        </Button>
      </div>
      {d && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
          {[['Facturado (neto de NC)', gs(d.totales.total), `${d.totales.facturas} facturas · ${d.totales.ncs} NC`, 'libro-total'],
            ['IVA 10%', gs(d.totales.iva_10), `Gravado ${gs(d.totales.gravada_10)}`, 'libro-iva10'],
            ['IVA 5%', gs(d.totales.iva_5), `Gravado ${gs(d.totales.gravada_5)}`, 'libro-iva5'],
            ['Exentas', gs(d.totales.exenta), 'Incluye régimen turismo', 'libro-exenta'],
            ['Régimen turismo', gs(d.totales.turismo), `${d.totales.turismo_cant} ventas a turistas`, 'libro-turismo']].map(([t, v, s, id]) => (
            <Card key={t}><CardContent className="p-4"><p className="text-sm text-muted-foreground">{t}</p><p className="text-xl font-bold font-mono-data mt-1" data-testid={id}>{v}</p><p className="text-xs text-muted-foreground mt-1">{s}</p></CardContent></Card>
          ))}
        </div>
      )}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle className="flex items-center gap-2"><BookOpen className="h-5 w-5" />Comprobantes</CardTitle>
            <div className="flex flex-wrap gap-2">
              <div className="w-40"><DatePickerInput value={desde} onChange={setDesde} /></div>
              <div className="w-40"><DatePickerInput value={hasta} onChange={setHasta} /></div>
              <Select value={regimen} onValueChange={setRegimen}>
                <SelectTrigger className="w-48" data-testid="libro-regimen"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="todos">Todas las ventas</SelectItem><SelectItem value="turismo">Sólo régimen turismo</SelectItem><SelectItem value="normal">Sin régimen turismo</SelectItem></SelectContent>
              </Select>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {cargando || !d ? <Loader2 className="h-6 w-6 animate-spin mx-auto my-8" /> : (
            <>
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader><TableRow className="table-compact">
                    <TableHead>Fecha</TableHead><TableHead>Comprobante</TableHead><TableHead>Cliente</TableHead><TableHead>Condición</TableHead>
                    <TableHead className="text-right">Grav. 10%</TableHead><TableHead className="text-right">IVA 10%</TableHead><TableHead className="text-right">Grav. 5%</TableHead><TableHead className="text-right">IVA 5%</TableHead><TableHead className="text-right">Exenta</TableHead><TableHead className="text-right">Total</TableHead>
                  </TableRow></TableHeader>
                  <TableBody>
                    {d.filas.map((f, i) => (
                      <TableRow key={i} className={f.tipo === 'NC' ? 'bg-red-50/60 dark:bg-red-950/20' : ''} data-testid={`libro-fila-${f.numero}`}>
                        <TableCell className="whitespace-nowrap">{fCorta(f.fecha)}</TableCell>
                        <TableCell><span className="font-mono text-sm">{f.numero}</span>{f.tipo === 'NC' && <Badge variant="destructive" className="ml-1">NC</Badge>}</TableCell>
                        <TableCell><p className="text-sm">{f.cliente}</p><p className="text-xs text-muted-foreground">{f.documento}{f.regimen_turismo && <span className="ml-1 inline-flex items-center gap-0.5 text-sky-700 dark:text-sky-400"><Plane className="h-3 w-3" />turismo</span>}</p></TableCell>
                        <TableCell className="text-sm">{f.condicion}</TableCell>
                        {COLS.map((k) => <TableCell key={k} className={`text-right font-mono-data text-sm ${k === 'total' ? 'font-semibold' : ''}`}>{f[k] ? n(f[k]) : '—'}</TableCell>)}
                      </TableRow>
                    ))}
                    {!d.filas.length && <TableRow><TableCell colSpan={10} className="text-center text-muted-foreground py-8">Sin comprobantes en el período</TableCell></TableRow>}
                  </TableBody>
                  {d.filas.length > 0 && (
                    <TableFooter><TableRow>
                      <TableCell colSpan={4} className="font-semibold">Totales del período</TableCell>
                      {COLS.map((k) => <TableCell key={k} className="text-right font-mono-data font-semibold">{n(d.totales[k])}</TableCell>)}
                    </TableRow></TableFooter>
                  )}
                </Table>
              </div>
              <p className="text-xs text-muted-foreground mt-3" data-testid="libro-cuadre">
                Cuadre con el cierre del B.I.: facturado {gs(d.cuadre.facturado)} + ventas sin factura {gs(d.cuadre.sin_factura)} ({d.cuadre.sin_factura_cant}) = ventas del período {gs(d.cuadre.ventas_del_periodo)}.
                Las notas de crédito ({gs(d.totales.total_nc)}) se restan en el libro.
              </p>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
};

export default LibroVentas;
