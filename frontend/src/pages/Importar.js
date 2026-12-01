// Importar desde Excel (módulo importar): productos con su stock, clientes y saldos de clientes, desde la planilla
// que el comercio ya usa. El archivo lo lee el servidor (POST /importar/leer), que propone qué columna va a cada
// campo; acá se revisa el mapeo, se corre un SIMULACRO (no graba nada) y recién después se importa en una sola
// transacción. Las filas con errores no se importan.
import React, { useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Label } from '../components/ui/label';
import { Tabs, TabsList, TabsTrigger } from '../components/ui/tabs';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { FileSpreadsheet, Upload, Download, CheckCircle2, AlertTriangle, XCircle, Loader2, ArrowRight, FlaskConical } from 'lucide-react';
import { toast } from 'sonner';
import { cn } from '../lib/utils';

const TIPOS = {
  productos: { titulo: 'Productos', ayuda: 'Productos con su stock, costo y precio. Se crean solas las categorías, marcas y proveedores que falten.', destino: '/productos' },
  clientes: { titulo: 'Clientes', ayuda: 'Clientes con su N.º, RUC o cédula, días y límite de crédito. Se actualizan por N.º, RUC o cédula.', destino: '/clientes' },
  saldos: { titulo: 'Saldos de clientes', ayuda: 'Lo que cada cliente debe hoy (una fila por factura pendiente). Importá antes los clientes.', destino: '/clientes' },
};
// Plantillas (CSV: Excel las abre) con los títulos que el sistema reconoce solo
const PLANTILLAS = {
  productos: [['Cod. Barra', 'Cod. Proveedor', 'Cod. Interno', 'Sector', 'Stock', 'Marca', 'Descripción', 'Costo Gs', 'Venta Gs', 'IVA', 'Régimen', 'Proveedor'],
    ['7790000000017', 'PRV-01', 'BK2601', 'Bicicletas', '14', 'Velox', 'Bicicleta MTB rodado 26', '780.000', '1.150.000', '10', 'SI', 'Importadora Andina']],
  clientes: [['N°', 'Nombre / Razón social', 'RUC', 'CI', 'Teléfono', 'Email', 'Dirección', 'Días crédito', 'Límite'],
    ['1001', 'Comercial Ejemplo S.A.', '80012345-6', '', '0981 000 000', '', 'Asunción', '30', '5.000.000']],
  saldos: [['N° cliente', 'RUC', 'Factura', 'Fecha', 'Vencimiento', 'Saldo'],
    ['1001', '', '001-001-0000100', '01/11/2026', '01/12/2026', '1.500.000']],
};
const EST = {
  NUEVO: ['Nuevo', 'secondary', CheckCircle2, 'text-green-600'],
  ACTUALIZA: ['Actualiza', 'outline', ArrowRight, 'text-sky-600'],
  ERROR: ['No se importa', 'destructive', XCircle, ''],
};
const gs = (n) => Math.round(Number(n) || 0).toLocaleString('es-PY');

const Importar = () => {
  const { api, empresa, token, API_URL } = useApp();
  const navigate = useNavigate();
  const fileRef = useRef(null);
  const [tipo, setTipo] = useState('productos');
  const [archivo, setArchivo] = useState(null);
  const [lectura, setLectura] = useState(null);
  const [mapeo, setMapeo] = useState({});
  const [stockModo, setStockModo] = useState('reemplazar');
  const [leyendo, setLeyendo] = useState(false);
  const [trabajando, setTrabajando] = useState('');
  const [simulacro, setSimulacro] = useState(null);
  const [resultado, setResultado] = useState(null);
  const [filtro, setFiltro] = useState('todas');

  const reiniciar = () => { setArchivo(null); setLectura(null); setMapeo({}); setSimulacro(null); setResultado(null); };

  const leer = async (f, hoja = null, t = tipo) => {
    if (!f) return;
    setLeyendo(true); setSimulacro(null); setResultado(null);
    const datos = new FormData();
    datos.append('archivo', f);
    const qs = new URLSearchParams({ tipo: t });
    if (hoja) qs.set('hoja', hoja);
    try {
      const res = await fetch(`${API_URL}/importar/leer?${qs}`, { method: 'POST', body: datos, headers: { Authorization: `Bearer ${token}` } });
      const cuerpo = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof cuerpo.detail === 'string' ? cuerpo.detail : `Error ${res.status}`);
      setArchivo(f); setLectura(cuerpo); setMapeo(cuerpo.mapeo);
    } catch (e) { toast.error(e.message); } finally { setLeyendo(false); }
  };

  const filas = useMemo(() => {
    if (!lectura) return [];
    return lectura.filas.map((fila, i) => {
      const f = { _fila: lectura.fila_titulos + 1 + i };
      Object.entries(mapeo).forEach(([k, j]) => { f[k] = j !== null && j !== undefined && j < fila.length ? fila[j] : ''; });
      return f;
    });
  }, [lectura, mapeo]);
  const faltan = (lectura?.campos || []).filter((c) => c.obligatorio && (mapeo[c.k] === null || mapeo[c.k] === undefined));

  const correr = async (simular) => {
    if (faltan.length) return toast.error(`Elegí la columna de: ${faltan.map((c) => c.t).join(', ')}`);
    setTrabajando(simular ? 'simular' : 'importar');
    try {
      const r = await api(`/importar/${tipo}`, {
        method: 'POST',
        body: JSON.stringify({ empresa_id: empresa.id, filas, simular, ...(tipo === 'productos' ? { stock: stockModo } : {}) }),
      });
      if (simular) { setSimulacro({ ...r, mapeo: JSON.stringify(mapeo), stockModo }); setFiltro(r.resumen.errores ? 'errores' : 'todas'); }
      else { setResultado(r); setSimulacro(null); toast.success(`Importación lista: ${r.resumen.nuevos} nuevos, ${r.resumen.actualizados} actualizados`); }
    } catch (e) { toast.error(e.message); } finally { setTrabajando(''); }
  };
  // el simulacro vale mientras no cambie el mapeo ni las opciones
  const simulacroVigente = simulacro && simulacro.mapeo === JSON.stringify(mapeo) && simulacro.stockModo === stockModo;
  const aImportar = simulacro ? simulacro.resumen.nuevos + simulacro.resumen.actualizados : 0;

  const plantilla = () => {
    const csv = PLANTILLAS[tipo].map((f) => f.map((x) => `"${String(x).replace(/"/g, '""')}"`).join(';')).join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv' }));
    a.download = `plantilla-${tipo}.csv`; a.click();
  };

  const filasVistas = (simulacro?.filas || []).filter((f) => filtro === 'todas' || (filtro === 'errores' ? f.accion === 'ERROR' : f.avisos.length));
  const resumen = simulacro?.resumen;

  return (
    <div className="space-y-6" data-testid="importar-page">
      <div>
        <h1 className="text-2xl font-bold">Importar desde Excel</h1>
        <p className="text-muted-foreground">Trae los datos de la planilla actual tal como está: primero un simulacro, después se cargan</p>
      </div>

      <Tabs value={tipo} onValueChange={(t) => { setTipo(t); reiniciar(); }}>
        <TabsList>
          {Object.entries(TIPOS).map(([k, t]) => <TabsTrigger key={k} value={k} data-testid={`importar-tipo-${k}`}>{t.titulo}</TabsTrigger>)}
        </TabsList>
      </Tabs>

      <Card>
        <CardHeader><CardTitle className="flex items-center gap-2"><FileSpreadsheet className="h-5 w-5" />1. Archivo</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-muted-foreground">{TIPOS[tipo].ayuda}</p>
          <div className="flex flex-wrap items-center gap-3">
            <input ref={fileRef} type="file" accept=".xlsx,.xlsm,.csv" className="hidden" data-testid="importar-archivo"
              onChange={(e) => { leer(e.target.files?.[0]); e.target.value = ''; }} />
            <Button onClick={() => fileRef.current?.click()} disabled={leyendo}>
              {leyendo ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Upload className="h-4 w-4 mr-2" />}Elegir archivo (.xlsx o .csv)
            </Button>
            <Button variant="ghost" onClick={plantilla}><Download className="h-4 w-4 mr-2" />Descargar plantilla</Button>
            {archivo && <Badge variant="outline" className="ml-auto">{archivo.name}</Badge>}
          </div>
        </CardContent>
      </Card>

      {lectura && (
        <Card>
          <CardHeader>
            <CardTitle>2. Hoja y columnas</CardTitle>
            <p className="text-sm text-muted-foreground">
              Títulos en la fila {lectura.fila_titulos} · {lectura.total.toLocaleString('es-PY')} filas con datos
              {lectura.recortado && <span className="text-amber-600"> (se toman las primeras {lectura.filas.length.toLocaleString('es-PY')})</span>}.
              Revisá que cada campo tenga su columna.
            </p>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap gap-4">
              <div className="w-64"><Label>Hoja</Label>
                <Select value={lectura.hoja} onValueChange={(h) => leer(archivo, h)}>
                  <SelectTrigger data-testid="importar-hoja"><SelectValue /></SelectTrigger>
                  <SelectContent>{lectura.hojas.map((n) => <SelectItem key={n} value={n}>{n}</SelectItem>)}</SelectContent>
                </Select>
              </div>
              {tipo === 'productos' && (
                <div className="w-80"><Label>Stock de los productos</Label>
                  <Select value={stockModo} onValueChange={setStockModo}>
                    <SelectTrigger data-testid="importar-stock"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="reemplazar">Reemplazar por el del Excel (carga inicial)</SelectItem>
                      <SelectItem value="sumar">Sumar al actual</SelectItem>
                      <SelectItem value="no">No tocar el stock</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" data-testid="importar-mapeo">
              {lectura.campos.map((c) => {
                const v = mapeo[c.k] === null || mapeo[c.k] === undefined ? 'ninguna' : String(mapeo[c.k]);
                return (
                  <div key={c.k}>
                    <Label className="text-xs">{c.t}{c.obligatorio ? ' *' : ''}</Label>
                    <Select value={v} onValueChange={(x) => setMapeo({ ...mapeo, [c.k]: x === 'ninguna' ? null : Number(x) })}>
                      <SelectTrigger className={cn('h-8', v === 'ninguna' ? (c.obligatorio ? 'border-destructive' : 'text-muted-foreground') : 'border-green-500/60')} data-testid={`importar-campo-${c.k}`}><SelectValue /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="ninguna">— no importar —</SelectItem>
                        {lectura.titulos.map((t, i) => <SelectItem key={i} value={String(i)}>{t || `Columna ${i + 1}`}</SelectItem>)}
                      </SelectContent>
                    </Select>
                  </div>
                );
              })}
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={() => correr(true)} disabled={!!trabajando || !filas.length} data-testid="importar-simular">
                {trabajando === 'simular' ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <FlaskConical className="h-4 w-4 mr-2" />}3. Simulacro
              </Button>
              <span className="text-xs text-muted-foreground">Corre la importación completa y la deshace: muestra qué pasaría con cada fila sin grabar nada.</span>
            </div>
          </CardContent>
        </Card>
      )}

      {simulacro && (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <CardTitle>Resultado del simulacro</CardTitle>
              <div className="flex flex-wrap gap-2 text-sm" data-testid="importar-resumen">
                <Badge variant="secondary">{resumen.nuevos} nuevos</Badge>
                <Badge variant="outline">{resumen.actualizados} actualizan</Badge>
                <Badge variant="destructive">{resumen.errores} con errores</Badge>
                <Badge variant="outline" className="border-amber-400 text-amber-700">{resumen.con_avisos} con avisos</Badge>
              </div>
            </div>
            {tipo === 'productos' && (
              <p className="text-xs text-muted-foreground">
                {resumen.unidades?.toLocaleString('es-PY')} unidades en stock{resumen.almacen ? ` (almacén ${resumen.almacen})` : ''} · {resumen.codigos_generados} códigos generados
                {resumen.categorias_nuevas?.length ? ` · categorías nuevas: ${resumen.categorias_nuevas.join(', ')}` : ''}
                {resumen.marcas_nuevas?.length ? ` · marcas nuevas: ${resumen.marcas_nuevas.join(', ')}` : ''}
                {resumen.proveedores_nuevos?.length ? ` · ${resumen.proveedores_nuevos.length} proveedores nuevos` : ''}
              </p>
            )}
            {tipo === 'saldos' && <p className="text-xs text-muted-foreground">Total a cobrar que se carga: Gs. {gs(resumen.total)}</p>}
          </CardHeader>
          <CardContent>
            <div className="flex gap-2 mb-2">
              {[['todas', 'Todas'], ['errores', 'Con errores'], ['avisos', 'Con avisos']].map(([k, t]) => (
                <Button key={k} size="sm" variant={filtro === k ? 'default' : 'outline'} onClick={() => setFiltro(k)}>{t}</Button>
              ))}
            </div>
            <div className="max-h-[420px] overflow-auto rounded-md border">
              <Table>
                <TableHeader><TableRow className="table-compact"><TableHead className="w-16">Fila</TableHead><TableHead className="w-36">Resultado</TableHead><TableHead>Qué</TableHead><TableHead>Observaciones</TableHead></TableRow></TableHeader>
                <TableBody>
                  {filasVistas.slice(0, 1000).map((f) => {
                    const [txt, variante, Icon, color] = EST[f.accion];
                    return (
                      <TableRow key={f.fila} className={f.accion === 'ERROR' ? 'bg-red-50/60 dark:bg-red-950/20' : ''} data-testid={`importar-fila-${f.fila}`}>
                        <TableCell className="text-muted-foreground">{f.fila}</TableCell>
                        <TableCell><Badge variant={variante} className="gap-1"><Icon className={cn('h-3 w-3', color)} />{txt}</Badge></TableCell>
                        <TableCell className="text-sm">{f.descripcion}</TableCell>
                        <TableCell className="text-xs">
                          {f.errores.map((e) => <p key={e} className="text-red-600">{e}</p>)}
                          {f.avisos.map((a) => <p key={a} className="text-amber-600 flex items-center gap-1"><AlertTriangle className="h-3 w-3 shrink-0" />{a}</p>)}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                  {!filasVistas.length && <TableRow><TableCell colSpan={4} className="text-center text-muted-foreground py-6">Nada para mostrar con este filtro</TableCell></TableRow>}
                </TableBody>
              </Table>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 mt-4">
              <p className="text-sm text-muted-foreground">Las filas con errores no se importan: corregilas en el Excel y volvé a subirlo, o cargalas a mano.</p>
              <Button onClick={() => correr(false)} disabled={!!trabajando || !simulacroVigente || !aImportar} data-testid="importar-confirmar">
                {trabajando === 'importar' && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}4. Importar {aImportar} fila{aImportar === 1 ? '' : 's'}
              </Button>
            </div>
            {!simulacroVigente && <p className="text-xs text-amber-600 mt-2 text-right">Cambiaste el mapeo o las opciones: corré el simulacro de nuevo.</p>}
          </CardContent>
        </Card>
      )}

      {resultado && (
        <Card className="border-green-500/50" data-testid="importar-resultado">
          <CardContent className="p-4 flex flex-wrap items-center gap-4">
            <CheckCircle2 className="h-8 w-8 text-green-600" />
            <div className="flex-1">
              <p className="font-semibold">Importación terminada</p>
              <p className="text-sm text-muted-foreground">
                {resultado.resumen.nuevos} nuevos · {resultado.resumen.actualizados} actualizados · {resultado.resumen.errores} filas no importadas
                {tipo === 'productos' && ` · ${resultado.resumen.unidades.toLocaleString('es-PY')} unidades en stock`}
                {tipo === 'saldos' && ` · Gs. ${gs(resultado.resumen.total)} a cobrar`}
              </p>
            </div>
            <Button variant="outline" onClick={() => navigate(TIPOS[tipo].destino)}>Ver {TIPOS[tipo].titulo.toLowerCase()}</Button>
          </CardContent>
        </Card>
      )}
    </div>
  );
};

export default Importar;
