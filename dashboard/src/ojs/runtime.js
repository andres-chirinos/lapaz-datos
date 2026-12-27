/**
 * Runtime compartido de Observable JS + Plot + Inputs + D3 para el explorador editorial.
 * Todos los activos se empaquetan localmente (100% offline-first).
 */

import { Runtime } from '@observablehq/runtime';
import { Inspector } from '@observablehq/inspector';
import { Library } from '@observablehq/stdlib';
import * as Plot from '@observablehq/plot';
import * as Inputs from '@observablehq/inputs';
import * as d3 from 'd3';

export { Runtime, Inspector, Library, Plot, Inputs, d3 };

export const PALETTE = Object.freeze({
  navy: '#1D4E6E',
  navySoft: '#EBF2F6',
  navyMid: '#4A7B9D',
  terracotta: '#B84A39',
  terracottaSoft: '#F9ECEA',
  ochre: '#C27D2C',
  ochreSoft: '#FBF4EA',
  slate: '#5A626A',
  slateLight: '#848C94',
  border: '#E4E2DC',
  borderStrong: '#CBC8BF',
  surface: '#FFFFFF',
  paper: '#FAFAF8',
  series: ['#1D4E6E', '#B84A39', '#C27D2C', '#5A626A', '#4A7B9D', '#8C6239'],
});

export const PLOT_STYLE = Object.freeze({
  background: 'transparent',
  color: '#16181A',
  fontFamily: "'Inter', system-ui, -apple-system, sans-serif",
  fontSize: '12px',
  overflow: 'visible',
});

export function getBasePath() {
  const raw = document.body?.dataset?.base || '/';
  return raw.endsWith('/') ? raw : `${raw}/`;
}

export function resolveDataUrl(relPath) {
  const clean = String(relPath ?? '').replace(/^\/+/, '');
  return new URL(clean, new URL(getBasePath(), window.location.origin)).toString();
}

export async function fetchJson(relPath) {
  const res = await fetch(resolveDataUrl(relPath));
  if (!res.ok) {
    throw new Error(`No se pudo cargar ${relPath} (${res.status})`);
  }
  return res.json();
}

export function truncateLabel(text, maxLen = 28) {
  const s = String(text ?? '').trim();
  if (s.length <= maxLen) return s;
  return `${s.slice(0, Math.max(4, maxLen - 1)).trimEnd()}…`;
}

/**
 * Crea un módulo reactivo de Observable Runtime con un generador `width`
 * conectado vía ResizeObserver al contenedor raíz.
 */
export function createOjsRuntime(mountRoot) {
  const stdlib = new Library();
  const runtime = new Runtime(stdlib);
  const main = runtime.module();

  const widthGenerator = stdlib.Generators.observe((notify) => {
    const measure = () => {
      const rectWidth = mountRoot?.getBoundingClientRect?.().width || 600;
      notify(Math.max(260, Math.floor(rectWidth)));
    };
    measure();
    const ro = new ResizeObserver(() => measure());
    if (mountRoot) ro.observe(mountRoot);
    return () => ro.disconnect();
  });

  main.define('width', [], () => widthGenerator);
  return { runtime, main, stdlib };
}

/**
 * Monta un gráfico Observable Plot responsivo al ancho del contenedor y garantiza
 * estilo limpio sin desbordamientos horizontales.
 */
export function mountReactivePlot(container, renderFn) {
  if (!container) return () => {};
  let rafId = 0;

  const draw = () => {
    const rawW = container.getBoundingClientRect().width;
    const width = Math.max(260, Math.floor(rawW || 560));
    const node = renderFn(width);
    container.replaceChildren();
    if (node) {
      if (node.tagName?.toLowerCase() === 'svg') {
        node.style.maxWidth = '100%';
        node.style.height = 'auto';
      } else {
        const svg = node.querySelector?.('svg');
        if (svg) {
          svg.style.maxWidth = '100%';
          svg.style.height = 'auto';
        }
      }
      container.appendChild(node);
    }
  };

  draw();

  const ro = new ResizeObserver(() => {
    if (rafId) cancelAnimationFrame(rafId);
    rafId = requestAnimationFrame(draw);
  });
  ro.observe(container);

  return () => {
    if (rafId) cancelAnimationFrame(rafId);
    ro.disconnect();
  };
}
