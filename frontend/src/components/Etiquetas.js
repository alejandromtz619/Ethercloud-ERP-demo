// Etiquetas con código de barras para impresora de stickers (térmica: Zebra, Xprinter, TSC…).
// Mismo mecanismo que las etiquetas de Laboratorio del ERP (JsBarcode), generalizado a productos:
// varios productos, cantidad por producto, tamaño de etiqueta y precio opcional.
// Imprime desde un iframe oculto (no abre ventanas nuevas) con una etiqueta por página, que es como
// trabajan los drivers de las impresoras de etiquetas.
import React, { useEffect, useMemo, useRef, useState } from 'react';
import JsBarcode from 'jsbarcode';
import { useApp } from '../context/AppContext';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { Checkbox } from './ui/checkbox';
import { ScrollArea } from './ui/scroll-area';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog';
import { Tag, Printer, Trash2, Search, Plus } from 'lucide-react';
import { toast } from 'sonner';

export const TAMANOS = {
  '50x25': { w: 50, h: 25, nombre: '50 × 25 mm (la más común)', barra: 22, letra: 8 },
  '40x30': { w: 40, h: 30, nombre: '40 × 30 mm', barra: 28, letra: 8 },
  '58x40': { w: 58, h: 40, nombre: '58 × 40 mm (rollo ancho)', barra: 46, letra: 10 },
};

/** EAN-13 válido → EAN13 (lo leen todos los lectores); cualquier otro código → CODE128 */
export function formatoCodigo(codigo) {
  const c = String(codigo || '');
  if (/^\d{13}$/.test(c)) {
    const d = c.split('').map(Number);
    const suma = d.slice(0, 12).reduce((s, x, i) => s + x * (i % 2 ? 3 : 1), 0);
    if ((10 - (suma % 10)) % 10 === d[12]) return 'EAN13';
  }
  return 'CODE128';
}

function svgCodigo(codigo, alto) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  try {
    JsBarcode(svg, codigo, { format: formatoCodigo(codigo), height: alto, width: 1.6, fontSize: 10, margin: 0, textMargin: 0, displayValue: true, font: 'monospace', background: '#ffffff' });
  } catch (e) {
    JsBarcode(svg, codigo, { format: 'CODE128', height: alto, width: 1.4, fontSize: 11, margin: 0, displayValue: true, font: 'monospace' });
  }
  return svg.outerHTML;
}
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const precioTxt = (n) => 'Gs. ' + Math.round(Number(n) || 0).toLocaleString('es-PY');

/** HTML de una etiqueta (se usa igual en la vista previa y en la impresión) */
function htmlEtiqueta(p, t, op) {
  return `<div class="et" style="width:${t.w}mm;height:${t.h}mm">`
    + (op.empresa ? `<div class="emp">${esc(op.empresa)}</div>` : '')
    + (op.nombre ? `<div class="nom" style="font-size:${t.letra}px">${esc(p.nombre)}</div>` : '')
    + `<div class="bar">${svgCodigo(p.codigo_barra, t.barra)}</div>`
    + (op.precio ? `<div class="pre">${precioTxt(p.precio_venta)}</div>` : '')
    + '</div>';
}
const CSS_ETIQUETA = `.et{box-sizing:border-box;padding:1.2mm 1.5mm;display:flex;flex-direction:column;align-items:center;justify-content:center;overflow:hidden;font-family:Arial,Helvetica,sans-serif;color:#000;background:#fff}
.et .emp{font-size:7px;font-weight:700;letter-spacing:.08em;text-transform:uppercase}
.et .nom{font-weight:600;line-height:1.1;text-align:center;max-height:2.3em;overflow:hidden}
.et .bar{width:100%;display:flex;justify-content:center}.et .bar svg{max-width:100%;height:auto}
.et .pre{font-weight:800;font-size:12px;line-height:1;margin-top:1px}`;

function imprimir(filas, t, op) {
  const html = filas.flatMap(({ p, cantidad }) => Array.from({ length: cantidad }, () => htmlEtiqueta(p, t, op))).join('');
  const doc = `<!doctype html><html><head><meta charset="utf-8"><title>Etiquetas</title><style>
@page{size:${t.w}mm ${t.h}mm;margin:0}html,body{margin:0;padding:0}
${CSS_ETIQUETA}.et{page-break-after:always;break-after:page}</style></head><body>${html}</body></html>`;
  const f = document.createElement('iframe');
  f.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0';
  document.body.appendChild(f);
  f.contentDocument.open(); f.contentDocument.write(doc); f.contentDocument.close();
  setTimeout(() => {
    try { f.contentWindow.focus(); f.contentWindow.print(); } catch (e) { toast.error('El navegador no permitió imprimir desde acá'); }
    setTimeout(() => f.remove(), 2000);
  }, 250);
}

/**
 * Diálogo de etiquetas. `inicial`: [{ producto, cantidad }] (p. ej. los renglones de una compra).
 * También deja buscar y sumar productos.
 */
export default function EtiquetasDialog({ open, onClose, inicial = [], titulo = 'Etiquetas con código de barras' }) {
  const { api, empresa } = useApp();
  const [filas, setFilas] = useState([]);
  const [tam, setTam] = useState('50x25');
  const [op, setOp] = useState({ nombre: true, precio: true, empresa: true });
  const [buscar, setBuscar] = useState('');
  const [resultados, setResultados] = useState([]);
  const previa = useRef(null);

  useEffect(() => {
    if (!open) return;
    setFilas(inicial.filter((x) => x.producto?.codigo_barra).map((x) => ({ p: x.producto, cantidad: Math.max(1, Number(x.cantidad) || 1) })));
    setBuscar(''); setResultados([]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  useEffect(() => {
    if (!open || buscar.trim().length < 2) { setResultados([]); return undefined; }
    const t = setTimeout(() => api(`/productos/buscar?empresa_id=${empresa?.id}&limit=8&q=${encodeURIComponent(buscar.trim())}`).then((r) => setResultados(r.items)).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [buscar, open, api, empresa?.id]);

  const t = TAMANOS[tam];
  const opciones = { ...op, empresa: op.empresa ? (empresa?.nombre || '') : '' };
  const total = filas.reduce((s, f) => s + f.cantidad, 0);
  const muestra = useMemo(() => (filas.length ? filas.slice(0, 6).map((f) => htmlEtiqueta(f.p, t, opciones)).join('') : ''),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [filas, tam, op.nombre, op.precio, op.empresa, empresa?.nombre]);

  const agregar = (p) => {
    if (!p.codigo_barra) { toast.error(`${p.nombre} no tiene código de barras: generalo desde Productos`); return; }
    setFilas((l) => (l.some((f) => f.p.id === p.id) ? l : [...l, { p, cantidad: 1 }]));
    setBuscar(''); setResultados([]);
  };

  if (!open) return null;
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-4xl max-h-[92vh] overflow-y-auto">
        <DialogDescription className="hidden">Imprimir etiquetas con código de barras</DialogDescription>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><Tag className="h-5 w-5" />{titulo}</DialogTitle></DialogHeader>
        <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
          <div className="space-y-3">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input value={buscar} onChange={(e) => setBuscar(e.target.value)} placeholder="Sumar producto: nombre o código" className="pl-9" data-testid="etiquetas-buscar" />
              {resultados.length > 0 && (
                <div className="absolute z-20 mt-1 w-full rounded-md border bg-popover shadow-md">
                  {resultados.map((p) => (
                    <button key={p.id} type="button" onClick={() => agregar(p)} className="flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-secondary">
                      <span>{p.nombre}</span><span className="font-mono text-xs text-muted-foreground">{p.codigo_barra || 'sin código'}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
            <ScrollArea className="h-64 rounded-md border">
              <div className="divide-y">
                {filas.map((f, i) => (
                  <div key={f.p.id} className="flex items-center gap-2 px-3 py-2" data-testid={`etiqueta-fila-${i}`}>
                    <div className="flex-1 min-w-0"><p className="text-sm font-medium truncate">{f.p.nombre}</p><p className="font-mono text-xs text-muted-foreground">{f.p.codigo_barra} · {formatoCodigo(f.p.codigo_barra)}</p></div>
                    <Input type="number" min="1" value={f.cantidad} onChange={(e) => setFilas((l) => l.map((x, k) => (k === i ? { ...x, cantidad: Math.max(1, parseInt(e.target.value) || 1) } : x)))} className="h-8 w-20" />
                    <Button variant="ghost" size="icon" onClick={() => setFilas((l) => l.filter((_, k) => k !== i))}><Trash2 className="h-4 w-4 text-destructive" /></Button>
                  </div>
                ))}
                {!filas.length && <p className="p-4 text-sm text-muted-foreground flex items-center gap-2"><Plus className="h-4 w-4" />Buscá productos para sumar etiquetas.</p>}
              </div>
            </ScrollArea>
          </div>
          <div className="space-y-3">
            <div>
              <Label>Tamaño de la etiqueta</Label>
              <Select value={tam} onValueChange={setTam}>
                <SelectTrigger data-testid="etiquetas-tamano"><SelectValue /></SelectTrigger>
                <SelectContent>{Object.entries(TAMANOS).map(([k, v]) => <SelectItem key={k} value={k}>{v.nombre}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            {[['nombre', 'Nombre del producto'], ['precio', 'Precio de venta'], ['empresa', 'Nombre de la tienda']].map(([k, txt]) => (
              <label key={k} className="flex items-center gap-2 text-sm"><Checkbox checked={op[k]} onCheckedChange={(v) => setOp({ ...op, [k]: !!v })} />{txt}</label>
            ))}
            <div>
              <p className="text-xs text-muted-foreground mb-1">Vista previa</p>
              <style>{CSS_ETIQUETA + '.previa .et{border:1px dashed #bbb;border-radius:2px;margin:0 6px 6px 0;zoom:1.25}'}</style>
              <div ref={previa} className="previa flex flex-wrap rounded-md bg-muted/40 p-2 min-h-[80px]" data-testid="etiquetas-previa" dangerouslySetInnerHTML={{ __html: muestra }} />
            </div>
          </div>
        </div>
        <div className="flex items-center justify-between gap-2">
          <p className="text-sm text-muted-foreground">{total} etiqueta{total === 1 ? '' : 's'} · una por página, para impresora de stickers</p>
          <div className="flex gap-2">
            <Button variant="outline" onClick={onClose}>Cerrar</Button>
            <Button onClick={() => imprimir(filas, t, opciones)} disabled={!total} data-testid="etiquetas-imprimir"><Printer className="h-4 w-4 mr-2" />Imprimir</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
