/**
 * Utilidades de accesibilidad e interacción siguiendo Modern Web Guidance:
 *  - Diálogo nativo (<dialog closedby="any">) con fallback para Safari.
 *  - Tablas ordenables accesibles con Invoker Commands (command="--sort"),
 *    reordenamiento in-place (tbody.moveBefore), aria-sort exclusivo en el <th> activo
 *    y región de estado (role="status").
 *  - Pestañas accesibles con navegación por teclado (ArrowLeft/ArrowRight/Home/End).
 *  - Formateadores en español de Bolivia (es-BO) y normalización sin acentos (NFD).
 */

const INT_FMT = new Intl.NumberFormat('es-BO', { maximumFractionDigits: 0 });
const DEC1_FMT = new Intl.NumberFormat('es-BO', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const DEC2_FMT = new Intl.NumberFormat('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const TEXT_COLLATOR = new Intl.Collator('es-BO', { numeric: true, sensitivity: 'base' });

export function normalizeText(raw) {
  return String(raw ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

export function fmtInt(n) {
  if (n === null || n === undefined || !Number.isFinite(Number(n))) return 'Sin dato';
  return INT_FMT.format(Math.round(Number(n)));
}

export function fmtYear(y) {
  if (y === null || y === undefined || !Number.isFinite(Number(y))) return 'Sin dato';
  return String(Math.round(Number(y)));
}

export function fmtDec(n, digits = 1) {
  if (n === null || n === undefined || !Number.isFinite(Number(n))) return 'Sin dato';
  const num = Number(n);
  if (digits === 0) return INT_FMT.format(Math.round(num));
  if (digits === 2) return DEC2_FMT.format(num);
  return DEC1_FMT.format(num);
}

export function fmtNumberSmart(n) {
  if (n === null || n === undefined || !Number.isFinite(Number(n))) return 'Sin dato';
  const num = Number(n);
  if (Math.abs(num - Math.round(num)) < 1e-6) return INT_FMT.format(Math.round(num));
  if (Math.abs(num) >= 100) return DEC1_FMT.format(num);
  return DEC2_FMT.format(num);
}

export function fmtCompact(n) {
  if (n === null || n === undefined || !Number.isFinite(Number(n))) return '';
  const num = Number(n);
  const abs = Math.abs(num);
  if (abs >= 1_000_000) return `${DEC1_FMT.format(num / 1_000_000)} M`;
  if (abs >= 10_000) return `${INT_FMT.format(Math.round(num / 1_000))} mil`;
  return fmtNumberSmart(num);
}

export function fmtBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB';
  if (bytes >= 1_048_576) return `${DEC2_FMT.format(bytes / 1_048_576)} MB`;
  return `${DEC1_FMT.format(bytes / 1024)} KB`;
}

export function escapeHtml(raw) {
  return String(raw ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function renderScopeBadge(nivelTipo, nivelLabel) {
  const tone = String(nivelTipo || 'municipal').replace(/_/g, '-');
  const label = nivelLabel || 'Municipal';
  return `<span class="scope-badge scope-badge--${escapeHtml(tone)}">${escapeHtml(label)}</span>`;
}

/**
 * Configura cierre limpio y fallback light-dismiss (Safari) para <dialog closedby="any">.
 */
export function bindDialogLightDismiss(dialog) {
  if (!dialog) return;
  dialog.addEventListener('close', () => {
    dialog.returnValue = '';
  });

  if (!('closedBy' in HTMLDialogElement.prototype)) {
    let pressedOutside = false;
    const isOutside = (ev) => {
      const rect = dialog.getBoundingClientRect();
      return (
        ev.clientX < rect.left ||
        ev.clientX > rect.right ||
        ev.clientY < rect.top ||
        ev.clientY > rect.bottom
      );
    };
    dialog.addEventListener('pointerdown', (ev) => {
      pressedOutside = ev.target === dialog && isOutside(ev);
    });
    dialog.addEventListener('pointerup', (ev) => {
      if (pressedOutside && ev.target === dialog && isOutside(ev)) {
        dialog.close();
      }
      pressedOutside = false;
    });
  }
}

/**
 * Fallback del botón invocador (command="show-modal") estrictamente protegido por
 * detección de característica para evitar doble invocación en Chromium >= 135.
 */
export function bindDialogInvoker(button, dialog) {
  if (!button || !dialog) return;
  if (!('commandForElement' in HTMLButtonElement.prototype)) {
    button.addEventListener('click', () => {
      if (!dialog.open) dialog.showModal();
    });
  }
}

/**
 * Inicializa ordenamiento accesible en una tabla semántica siguiendo Modern Web Guidance:
 *  - Escucha el evento `command` (--sort) en `<table>`.
 *  - Agrega fallback `click` únicamente cuando el navegador carece de Invoker Commands.
 *  - Asigna `aria-sort` SOLO al `<th>` activo (nunca `aria-sort="none"`).
 *  - Reordena los nodos `<tr>` existentes con `tbody.moveBefore(row, null)` (`appendChild` fallback).
 *  - Anuncia un único mensaje en el contenedor `role="status"`.
 */
export function initSortableTable(table, statusEl) {
  if (!table || !table.tHead || !table.tBodies[0]) return;
  if (table.dataset.sortBound === 'true') return;
  table.dataset.sortBound = 'true';

  const sortBy = (button) => {
    const th = button.closest('th');
    const tbody = table.tBodies[0];
    if (!th || !tbody) return;

    const direction = th.getAttribute('aria-sort') === 'ascending' ? 'descending' : 'ascending';
    for (const header of table.tHead.rows[0].cells) {
      header.removeAttribute('aria-sort');
    }
    th.setAttribute('aria-sort', direction);

    const colIndex = th.cellIndex;
    const colType = th.dataset.type || 'text';
    const factor = direction === 'ascending' ? 1 : -1;

    const rows = [...tbody.rows];
    const keyed = rows.map((row) => {
      const cell = row.cells[colIndex];
      const raw = cell?.dataset?.value ?? cell?.textContent?.trim() ?? '';
      if (colType === 'number') {
        const num = raw === '' ? Number.NaN : Number(raw);
        return { row, num, raw };
      }
      return { row, raw };
    });

    keyed.sort((a, b) => {
      if (colType === 'number') {
        const aOk = Number.isFinite(a.num);
        const bOk = Number.isFinite(b.num);
        if (!aOk && !bOk) return 0;
        if (!aOk) return 1;
        if (!bOk) return -1;
        return factor * (a.num - b.num);
      }
      return factor * TEXT_COLLATOR.compare(a.raw, b.raw);
    });

    const ordered = keyed.map((k) => k.row);
    if (typeof tbody.moveBefore === 'function') {
      for (const row of ordered) tbody.moveBefore(row, null);
    } else {
      for (const row of ordered) tbody.appendChild(row);
    }

    if (statusEl) {
      const visibleCount = ordered.filter((r) => !r.hidden).length;
      const colLabel = button.querySelector('.th-label')?.textContent?.trim() || button.textContent.trim();
      const dirLabel = direction === 'ascending' ? 'ascendente' : 'descendente';
      statusEl.textContent = `Ordenado por ${colLabel}, ${dirLabel}, ${visibleCount} filas visibles.`;
    }
  };

  table.addEventListener('command', (event) => {
    if (event.command === '--sort' && event.source instanceof HTMLButtonElement) {
      sortBy(event.source);
    }
  });

  if (!('commandForElement' in HTMLButtonElement.prototype)) {
    table.addEventListener('click', (event) => {
      const btn = event.target?.closest?.('button[command="--sort"]');
      if (btn && table.tHead.contains(btn)) {
        sortBy(btn);
      }
    });
  }
}

/**
 * Inicializa barra de pestañas accesibles ([role="tablist"]).
 */
export function initTabBar(tabList, onChange) {
  if (!tabList) return;
  const tabs = [...tabList.querySelectorAll('[role="tab"]')];
  if (tabs.length === 0) return;

  const activate = (tab, moveFocus = false) => {
    for (const t of tabs) {
      const active = t === tab;
      t.setAttribute('aria-selected', active ? 'true' : 'false');
      t.tabIndex = active ? 0 : -1;
    }
    tab.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    if (moveFocus) tab.focus();
    onChange(tab);
  };

  for (const tab of tabs) {
    tab.addEventListener('click', () => activate(tab, false));
    tab.addEventListener('keydown', (ev) => {
      const idx = tabs.indexOf(tab);
      let nextIdx = -1;
      if (ev.key === 'ArrowRight') nextIdx = (idx + 1) % tabs.length;
      else if (ev.key === 'ArrowLeft') nextIdx = (idx - 1 + tabs.length) % tabs.length;
      else if (ev.key === 'Home') nextIdx = 0;
      else if (ev.key === 'End') nextIdx = tabs.length - 1;
      if (nextIdx >= 0) {
        ev.preventDefault();
        activate(tabs[nextIdx], true);
      }
    });
  }

  return { activateByValue: (attr, val) => {
    const target = tabs.find((t) => t.dataset[attr] === val);
    if (target) activate(target, false);
  } };
}
