/**
 * Buscador global offline (<dialog closedby="any"> + ⌘K / Ctrl+K).
 * Normaliza acentos del español (NFD) y navega respetando BASE_PATH.
 */

import { bindDialogInvoker, bindDialogLightDismiss, escapeHtml, normalizeText } from '../lib/ui.js';
import { resolveDataUrl } from '../ojs/runtime.js';

function initSearchDialog() {
  const dialog = document.getElementById('search-dialog');
  const openBtn = document.getElementById('nav-search-btn');
  const input = document.getElementById('search-dialog-input');
  const statusEl = document.getElementById('search-dialog-status');
  const resultsEl = document.getElementById('search-dialog-results');

  if (!dialog || !input || !resultsEl) return;

  bindDialogLightDismiss(dialog);
  bindDialogInvoker(openBtn, dialog);

  let indexPromise = null;
  let indexItems = [];
  let activeIdx = -1;

  const loadIndex = async () => {
    if (indexPromise) return indexPromise;
    indexPromise = fetch(resolveDataUrl('data/search-index.json'))
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((items) => {
        indexItems = items.map((item) => ({
          ...item,
          haystack: normalizeText(`${item.titulo} ${item.subtitulo} ${item.tipo} ${item.ambito} ${item.keywords || ''}`),
          normTitle: normalizeText(item.titulo),
        }));
        return indexItems;
      });
    return indexPromise;
  };

  const renderResults = (query) => {
    const normQ = normalizeText(query);
    let matches;
    if (!normQ) {
      matches = indexItems.slice(0, 10);
    } else {
      const tokens = normQ.split(/\s+/).filter(Boolean);
      matches = indexItems
        .filter((item) => tokens.every((t) => item.haystack.includes(t)))
        .sort((a, b) => {
          const aExact = a.normTitle.startsWith(normQ) ? 0 : 1;
          const bExact = b.normTitle.startsWith(normQ) ? 0 : 1;
          return aExact - bExact;
        })
        .slice(0, 18);
    }

    activeIdx = matches.length > 0 ? 0 : -1;

    if (statusEl) {
      if (!normQ) {
        statusEl.textContent = `${indexItems.length} elementos disponibles en el explorador. Escriba para filtrar.`;
      } else if (matches.length === 0) {
        statusEl.textContent = `Sin resultados para "${query.trim()}". Pruebe con Sur, aire, población o catastral.`;
      } else {
        statusEl.textContent = `${matches.length} resultado${matches.length === 1 ? '' : 's'} para "${query.trim()}".`;
      }
    }

    if (matches.length === 0) {
      resultsEl.innerHTML = '';
      return;
    }

    resultsEl.innerHTML = matches
      .map((item, idx) => {
        const href = resolveDataUrl(item.ruta || '');
        const activeClass = idx === 0 ? ' is-active' : '';
        return `<li>
          <a class="search-result-link${activeClass}" href="${escapeHtml(href)}" data-result-idx="${idx}">
            <span class="search-result-top">
              <span class="search-result-title">${escapeHtml(item.titulo)}</span>
              <span class="scope-badge">${escapeHtml(item.tipo)} · ${escapeHtml(item.ambito)}</span>
            </span>
            <span class="search-result-sub">${escapeHtml(item.subtitulo)}</span>
          </a>
        </li>`;
      })
      .join('');
  };

  const highlightActive = () => {
    const links = [...resultsEl.querySelectorAll('.search-result-link')];
    for (let i = 0; i < links.length; i += 1) {
      links[i].classList.toggle('is-active', i === activeIdx);
    }
    if (activeIdx >= 0 && links[activeIdx]) {
      links[activeIdx].scrollIntoView({ block: 'nearest' });
    }
  };

  const ensureLoadedAndRender = async () => {
    try {
      await loadIndex();
      renderResults(input.value);
    } catch {
      if (statusEl) statusEl.textContent = 'No se pudo cargar el índice de búsqueda.';
    }
  };

  const openSearch = () => {
    if (!dialog.open) {
      dialog.showModal();
    }
    input.focus();
    input.select();
    ensureLoadedAndRender();
  };

  // Cargar al abrir vía command="show-modal" nativo
  if (openBtn) {
    openBtn.addEventListener('click', () => {
      ensureLoadedAndRender();
      requestAnimationFrame(() => input.focus());
    });
  }

  // Atajo global Ctrl+K / ⌘K
  document.addEventListener('keydown', (ev) => {
    if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'k') {
      ev.preventDefault();
      openSearch();
    }
  });

  input.addEventListener('input', () => {
    renderResults(input.value);
  });

  input.addEventListener('keydown', (ev) => {
    const links = [...resultsEl.querySelectorAll('.search-result-link')];
    if (links.length === 0) return;
    if (ev.key === 'ArrowDown') {
      ev.preventDefault();
      activeIdx = (activeIdx + 1) % links.length;
      highlightActive();
    } else if (ev.key === 'ArrowUp') {
      ev.preventDefault();
      activeIdx = (activeIdx - 1 + links.length) % links.length;
      highlightActive();
    } else if (ev.key === 'Enter' && activeIdx >= 0 && links[activeIdx]) {
      ev.preventDefault();
      const targetHref = links[activeIdx].getAttribute('href');
      dialog.close();
      if (targetHref) window.location.assign(targetHref);
    }
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initSearchDialog, { once: true });
} else {
  initSearchDialog();
}
