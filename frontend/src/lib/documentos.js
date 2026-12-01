// Documentos imprimibles nuevos (recibo, nota de crédito, remisión): mismo estilo y misma forma de imprimir.
// Se imprime desde un iframe oculto (no abre ventanas: funciona también dentro de una página publicada).
import { toast } from 'sonner';

export const DOC_CSS = `
.doc{font-family:Arial,Helvetica,sans-serif;color:#111;background:#fff;font-size:12px;line-height:1.35;padding:18px 22px;max-width:760px;margin:0 auto}
.doc .cab{display:flex;justify-content:space-between;gap:16px;border-bottom:2px solid #111;padding-bottom:8px;margin-bottom:10px}
.doc .emp{font-size:16px;font-weight:800;letter-spacing:.02em}
.doc .tit{text-align:right}.doc .tit .t{font-size:15px;font-weight:800;text-transform:uppercase}
.doc .tit .n{font-family:'Courier New',monospace;font-size:14px;font-weight:700}
.doc .muted{color:#555}.doc .mono{font-family:'Courier New',monospace}
.doc .grid{display:grid;grid-template-columns:1fr 1fr;gap:4px 16px;margin:8px 0}
.doc table{width:100%;border-collapse:collapse;margin:10px 0}
.doc th{text-align:left;border-bottom:1px solid #111;padding:4px 6px;font-size:11px;text-transform:uppercase}
.doc td{border-bottom:1px solid #ddd;padding:4px 6px;vertical-align:top}
.doc .r{text-align:right}.doc .tot{font-size:15px;font-weight:800}
.doc .caja{border:1px solid #111;border-radius:4px;padding:8px 10px;margin:8px 0}
.doc .firmas{display:flex;justify-content:space-around;margin-top:46px;text-align:center}
.doc .firmas div{border-top:1px solid #111;padding-top:4px;min-width:200px}
`;

/** Imprime un elemento del DOM (su HTML) con los estilos de documento. tamaño: 'A5' | 'A4' */
export function imprimirElemento(el, titulo = 'Documento', tamano = 'A5') {
  if (!el) return;
  const f = document.createElement('iframe');
  f.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0';
  document.body.appendChild(f);
  const d = f.contentDocument;
  d.open();
  d.write(`<!doctype html><html><head><meta charset="utf-8"><title>${titulo}</title><style>@page{size:${tamano};margin:10mm}body{margin:0}${DOC_CSS}</style></head><body>${el.outerHTML}</body></html>`);
  d.close();
  setTimeout(() => {
    try { f.contentWindow.focus(); f.contentWindow.print(); } catch (e) { toast.error('El navegador no permitió imprimir desde acá'); }
    setTimeout(() => f.remove(), 2000);
  }, 250);
}

export const gs = (n) => 'Gs. ' + Math.round(Number(n) || 0).toLocaleString('es-PY');
export const fCorta = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('/') : '—');
