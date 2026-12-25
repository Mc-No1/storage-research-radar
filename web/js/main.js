/** Application entrypoint: bootstraps modular views, filters, keyboard shortcuts, and dialogs. */
import { THEME_KEY } from './constants.js';
import {
  loadDailyDigest,
  renderDailyTeaser,
  renderDailyView,
  setDailyHandlers,
  updateViewSwitchUI,
} from './daily.js';
import { openRefreshDialog, showStatus, updateRefreshDialogMeta } from './dialogs.js';
import {
  applyTheme,
  load,
  loadHeaderAndCounts,
  renderNavigation,
  resetAllFilters,
  setActiveReloader,
  setViewSwitchFn,
} from './render.js';
import { getSavedDailyGroup, getSavedView, saveView, state } from './store.js';
import { el } from './utils.js';

function syncViewContainers() {
  const isDaily = state.view === 'daily' && !state.bookmarks;
  const dailyWrap = el('daily-view');
  const allWrap = el('all-view');
  if (dailyWrap) dailyWrap.hidden = !isDaily;
  if (allWrap) allWrap.hidden = isDaily;
  updateViewSwitchUI();
  renderDailyTeaser();
}

function reloadCurrentView() {
  syncViewContainers();
  if (state.view === 'daily' && !state.bookmarks) {
    renderDailyView();
    return;
  }
  load(false);
}

async function switchView(nextView) {
  const normalized = nextView === 'all' ? 'all' : 'daily';
  state.view = normalized;
  state.bookmarks = false;
  state.expandedId = null;
  state.offset = 0;
  saveView(normalized);
  renderNavigation();
  syncViewContainers();
  if (normalized === 'daily') {
    if (!state.dailyData || (!state.dailyItems.length && state.dailySelectedDate !== 'all')) {
      await loadDailyDigest(state.dailySelectedDate || null);
    } else {
      renderDailyView();
    }
  } else {
    await load(false);
  }
}

function setMobileFilter(open) {
  state.mobileFilterOpen = open;
  el('topbar-actions').classList.toggle('is-open', open);
  el('mobile-filter-toggle').setAttribute('aria-expanded', String(open));
}

function bindEvents() {
  let qTimer = 0;
  el('q').addEventListener('input', e => {
    clearTimeout(qTimer);
    qTimer = setTimeout(() => {
      state.q = e.target.value;
      state.expandedId = null;
      state.offset = 0;
      state.items = [];
      renderNavigation();
      reloadCurrentView();
    }, 260);
  });

  document.addEventListener('keydown', e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      el('q').focus();
    } else if (e.key === 'Escape' && state.mobileFilterOpen) {
      setMobileFilter(false);
      el('mobile-filter-toggle').focus();
    }
  });

  el('mobile-filter-toggle').addEventListener('click', () => setMobileFilter(!state.mobileFilterOpen));
  el('kind').addEventListener('change', e => {
    state.kind = e.target.value; state.category = ''; state.bookmarks = false; state.expandedId = null; state.offset = 0; state.items = [];
    renderNavigation(); reloadCurrentView();
  });
  el('category').addEventListener('change', e => {
    state.category = e.target.value; state.bookmarks = false; state.expandedId = null; state.offset = 0; state.items = [];
    renderNavigation(); reloadCurrentView();
  });
  el('region').addEventListener('change', e => {
    state.region = e.target.value; state.bookmarks = false; state.expandedId = null; state.offset = 0; state.items = [];
    renderNavigation(); reloadCurrentView();
  });
  el('sort').addEventListener('change', e => {
    state.sort = e.target.value; state.expandedId = null; state.offset = 0; state.items = [];
    reloadCurrentView();
  });
  el('bookmarks-btn').addEventListener('click', () => {
    state.bookmarks = !state.bookmarks; state.expandedId = null; state.offset = 0; state.items = [];
    renderNavigation(); reloadCurrentView();
  });
  el('reset-btn').addEventListener('click', resetAllFilters);
  el('li-tree-toggle').addEventListener('click', () => { state.liExpanded = !state.liExpanded; renderNavigation(); });
  el('more-btn').addEventListener('click', () => { state.offset += state.limit; load(true); });

  for (const id of ['view-daily-btn', 'sidebar-daily-btn']) {
    const btn = el(id);
    if (btn) btn.addEventListener('click', () => switchView('daily'));
  }
  const allBtn = el('view-all-btn');
  if (allBtn) allBtn.addEventListener('click', () => switchView('all'));

  el('status-btn').addEventListener('click', showStatus);
  const mobileStatusBtn = el('mobile-status-btn');
  if (mobileStatusBtn) mobileStatusBtn.addEventListener('click', showStatus);
  el('close-dialog').addEventListener('click', () => el('status-dialog').close());
  el('close-refresh-dialog').addEventListener('click', () => el('refresh-dialog').close());
  el('refresh-btn').addEventListener('click', openRefreshDialog);
  const mobileRefreshBtn = el('mobile-refresh-btn');
  if (mobileRefreshBtn) mobileRefreshBtn.addEventListener('click', openRefreshDialog);
  const dialogRefreshBtn = el('dialog-refresh-btn');
  if (dialogRefreshBtn) dialogRefreshBtn.addEventListener('click', openRefreshDialog);
  for (const dlg of [el('status-dialog'), el('refresh-dialog')]) {
    if (!dlg) continue;
    dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
  }
  el('theme-btn').addEventListener('click', () => {
    const cur = document.documentElement.getAttribute('data-theme') || 'light';
    applyTheme(cur === 'dark' ? 'light' : 'dark');
  });
}

// Wire DAG callbacks cleanly with zero circular imports
setActiveReloader(reloadCurrentView);
setViewSwitchFn(switchView);
setDailyHandlers({ switchView });

try { applyTheme(localStorage.getItem(THEME_KEY) || 'light'); } catch { applyTheme('light'); }
state.view = getSavedView();
state.dailyGroupMode = getSavedDailyGroup();
bindEvents();

(async () => {
  await loadHeaderAndCounts(updateRefreshDialogMeta);
  syncViewContainers();
  if (state.view === 'daily') {
    await loadDailyDigest(null);
  } else {
    // Load lightweight daily summary in background for badge & teaser strip
    loadDailyDigest(null);
    await load(false);
  }
})();
