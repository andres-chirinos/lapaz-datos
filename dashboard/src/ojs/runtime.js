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

const offlineResolver = async (name) => {
  throw new Error(`Carga externa bloqueada en modo offline: ${name}`);
};

function normalizePlotNode(node) {
  if (!node) {
    const empty = document.createElement('div');
    empty.hidden = true;
    return empty;
  }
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
  return node;
}

function observeContainerWidth(stdlib, container, minWidth = 260) {
  return stdlib.Generators.observe((notify) => {
    let lastWidth = null;
    let rafId = 0;

    const emit = (rawWidth) => {
      if (!Number.isFinite(rawWidth) || rawWidth <= 0) return;
      const clamped = Math.max(minWidth, Math.floor(rawWidth));
      if (clamped !== lastWidth) {
        lastWidth = clamped;
        notify(clamped);
      }
    };

    const initialWidth = container.getBoundingClientRect?.().width || container.clientWidth || 0;
    if (initialWidth > 0) {
      emit(initialWidth);
    }

    const ro = new ResizeObserver((entries) => {
      const entry = entries[entries.length - 1];
      const rawWidth = entry?.contentRect?.width ?? container.getBoundingClientRect().width;
      if (!Number.isFinite(rawWidth) || rawWidth <= 0) return;
      const clamped = Math.max(minWidth, Math.floor(rawWidth));
      if (clamped === lastWidth) return;
      if (lastWidth === null) {
        emit(rawWidth);
        return;
      }
      if (rafId) cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(() => {
        rafId = 0;
        emit(rawWidth);
      });
    });

    ro.observe(container);

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      ro.disconnect();
    };
  });
}

/**
 * Crea un Runtime genuino de Observable JS con Library en modo estrictamente offline.
 * Todos los generadores de ancho y gráficos se registran por contenedor vía defineResponsivePlotCell.
 */
export function createOjsRuntime() {
  const stdlib = new Library(offlineResolver);
  stdlib.Plot = () => Plot;
  stdlib.Inputs = () => Inputs;
  stdlib.d3 = () => d3;

  const runtime = new Runtime(stdlib);
  const main = runtime.module();
  const dispose = () => runtime.dispose();

  window.addEventListener('pagehide', dispose, { once: true });
  return { runtime, main, stdlib, dispose };
}

/**
 * Define una celda reactiva de gráfico Observable Plot respaldada por:
 * 1) un generador `Generators.observe` + `ResizeObserver` por contenedor (`${name}Width`), y
 * 2) un observador real `Inspector.into(container)()`.
 */
export function defineResponsivePlotCell(runtimeCtx, container, name, deps, renderFn, options = {}) {
  if (!container) return null;
  const { main, stdlib } = runtimeCtx;
  const minWidth = options.minWidth ?? 260;
  const widthCellName = `${name}Width`;

  container.replaceChildren();
  main.define(widthCellName, [], () => observeContainerWidth(stdlib, container, minWidth));

  const observer = Inspector.into(container)();
  return main.variable(observer).define(
    name,
    [widthCellName, ...deps],
    (width, ...depValues) => {
      const result = renderFn(width, ...depValues);
      if (result && typeof result.then === 'function') {
        return result.then(normalizePlotNode);
      }
      return normalizePlotNode(result);
    },
  );
}
