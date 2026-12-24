/** Centralized frontend state, local persistence, static JSON store, and API client. */
import {
  ADMIN_TOKEN_KEY,
  BOOKMARK_KEY,
  DAILY_GROUP_KEY,
  GH_TOKEN_KEY,
  LAST_SEEN_KEY,
  LEGACY_BOOKMARK_KEY,
  STATIC_MODE,
  VIEW_KEY,
} from './constants.js';
import { shanghaiDateKey } from './utils.js';

let staticStore = null;
let staticStorePromise = null;
let sessionGhToken = '';
let sessionAdminToken = '';

export const state = {
  view: 'daily', // 'daily' | 'all'
  kind: '',
  category: '',
  region: '',
  sort: 'published',
  q: '',
  offset: 0,
  limit: 30,
  bookmarks: false,
  total: 0,
  kindTotal: 0,
  items: [],
  categories: [],
  kinds: [],
  byTechByKind: {},
  byKindByTech: {},
  policyStatuses: {},
  projectStages: {},
  statusData: null,
  dailyData: null,
  dailySelectedDate: '', // 'YYYY-MM-DD' | 'all'
  dailyItems: [],
  dailyGroupMode: 'kind', // 'kind' | 'time'
  dailyKindLimits: {},
  dailyCollapsedKinds: {},
  dailyExpandedDays: {},
  dailyAllItemsByDate: {},
  dailyLoading: false,
  liExpanded: true,
  expandedId: null,
  mobileFilterOpen: false,
};

export function getBookmarks() {
  try {
    const cur = JSON.parse(localStorage.getItem(BOOKMARK_KEY) || 'null');
    if (Array.isArray(cur)) return cur;
    const old = JSON.parse(localStorage.getItem(LEGACY_BOOKMARK_KEY) || '[]');
    if (Array.isArray(old) && old.length) {
      localStorage.setItem(BOOKMARK_KEY, JSON.stringify(old));
      return old;
    }
    return [];
  } catch {
    return [];
  }
}

export function saveBookmarks(ids) {
  try { localStorage.setItem(BOOKMARK_KEY, JSON.stringify(ids)); } catch {}
}

export function getLocalToken(key) {
  try { return (localStorage.getItem(key) || '').trim(); } catch { return ''; }
}

export function saveLocalToken(key, val, remember) {
  try {
    if (remember && val) localStorage.setItem(key, val);
    else localStorage.removeItem(key);
  } catch {}
}

export function setSessionGhToken(val) { sessionGhToken = val; }
export function setSessionAdminToken(val) { sessionAdminToken = val; }
export function getGhToken() { return sessionGhToken || getLocalToken(GH_TOKEN_KEY); }
export function getAdminToken() { return sessionAdminToken || getLocalToken(ADMIN_TOKEN_KEY); }

export function getSavedView() {
  try {
    const v = localStorage.getItem(VIEW_KEY);
    return v === 'all' || v === 'daily' ? v : 'daily';
  } catch {
    return 'daily';
  }
}

export function saveView(view) {
  try { localStorage.setItem(VIEW_KEY, view === 'all' ? 'all' : 'daily'); } catch {}
}

export function getSavedDailyGroup() {
  try {
    const v = localStorage.getItem(DAILY_GROUP_KEY);
    return v === 'time' || v === 'kind' ? v : 'kind';
  } catch {
    return 'kind';
  }
}

export function saveDailyGroup(mode) {
  try { localStorage.setItem(DAILY_GROUP_KEY, mode === 'time' ? 'time' : 'kind'); } catch {}
}

export function getLastSeenAt() {
  try { return (localStorage.getItem(LAST_SEEN_KEY) || '').trim(); } catch { return ''; }
}

export function saveLastSeenAt(iso) {
  try {
    if (iso) localStorage.setItem(LAST_SEEN_KEY, iso);
  } catch {}
}

/** Return true if an item should carry the subtle "新" marker for the current user. */
export function isItemNew(item) {
  if (!item?.fetched_at) return false;
  const lastSeen = getLastSeenAt();
  if (lastSeen) {
    return String(item.fetched_at) > lastSeen;
  }
  const latestDay = state.dailyData?.latest_date || '';
  if (!latestDay) return false;
  return shanghaiDateKey(item.fetched_at) === latestDay;
}

export function countUnseenForItems(items) {
  if (!Array.isArray(items) || !items.length) return 0;
  let n = 0;
  for (const it of items) {
    if (isItemNew(it)) n += 1;
  }
  return n;
}

export function getMaxFetchedAt(items) {
  let maxTs = state.statusData?.last_success_at || '';
  for (const it of (items || [])) {
    if (it?.fetched_at && String(it.fetched_at) > maxTs) {
      maxTs = String(it.fetched_at);
    }
  }
  return maxTs;
}

export async function loadStaticStore(force = false) {
  if (!force && staticStore) return staticStore;
  if (!force && staticStorePromise) return staticStorePromise;
  const bust = force ? `?t=${Date.now()}` : '';
  const opts = force ? { cache: 'no-store' } : undefined;
  const req = Promise.all([
    fetch('./data/status.json' + bust, opts),
    fetch('./data/categories.json' + bust, opts),
    fetch('./data/items.json' + bust, opts),
    fetch('./data/daily.json' + bust, opts).catch(() => null),
  ]).then(async ([sr, cr, ir, dr]) => {
    for (const [label, r] of [['status.json', sr], ['categories.json', cr], ['items.json', ir]]) {
      if (!r.ok) throw new Error(`${label} HTTP ${r.status}`);
    }
    const [status, categories, itemsPayload] = await Promise.all([sr.json(), cr.json(), ir.json()]);
    const daily = dr && dr.ok ? await dr.json() : null;
    staticStore = {
      status,
      categories,
      daily,
      items: Array.isArray(itemsPayload?.items) ? itemsPayload.items : [],
    };
    return staticStore;
  });
  if (!force) {
    staticStorePromise = req.catch(err => {
      staticStorePromise = null;
      throw err;
    });
    return staticStorePromise;
  }
  return req;
}

export function queryStaticItems(store, search) {
  const params = new URLSearchParams(search || '');
  const allItems = store.items || [];
  const kind = (params.get('kind') || '').trim();
  const tech = (params.get('tech') || params.get('category') || '').trim();
  const region = (params.get('region') || '').trim();
  const pstatus = (params.get('policy_status') || '').trim();
  const pstage = (params.get('project_stage') || '').trim();
  const dfrom = (params.get('date_from') || '').trim();
  const dto = (params.get('date_to') || '').trim();
  const fetchedDate = (params.get('fetched_date') || '').trim();
  const q = (params.get('q') || '').trim().slice(0, 120).toLowerCase();
  const sortMode = (params.get('sort') || 'published').trim();
  const limit = Math.max(1, Math.min(100, parseInt(params.get('limit') || '30', 10) || 30));
  const offset = Math.max(0, parseInt(params.get('offset') || '0', 10) || 0);
  const hasIds = params.has('ids');
  const idSet = hasIds
    ? new Set((params.get('ids') || '').split(',').map(x => x.trim()).filter(x => /^[0-9a-f-]{36}$/.test(x)).slice(0, 250))
    : null;
  if (hasIds && idSet.size === 0) {
    return { total: 0, kind_total: 0, items: [], limit, offset, sort: sortMode };
  }
  const filtered = allItems.filter(it => {
    if (idSet && !idSet.has(it.id)) return false;
    if (tech && !(Array.isArray(it.tech_tags) ? it.tech_tags.includes(tech) : it.primary_category === tech)) return false;
    if (kind && it.kind !== kind) return false;
    if (region && it.region !== region) return false;
    if (pstatus && it.policy_status !== pstatus) return false;
    if (pstage && it.project_stage !== pstage) return false;
    if (/^\d{4}-\d{2}-\d{2}$/.test(dfrom) && (it.published_at || '') < dfrom) return false;
    if (/^\d{4}-\d{2}-\d{2}$/.test(dto) && (it.published_at || '') > dto) return false;
    if (/^\d{4}-\d{2}-\d{2}$/.test(fetchedDate) && shanghaiDateKey(it.fetched_at) !== fetchedDate) return false;
    if (q) {
      const hay = [it.title, it.summary, it.summary_zh, it.source, it.doc_number, it.doi].map(x => String(x || '').toLowerCase());
      if (!hay.some(x => x.includes(q))) return false;
    }
    return true;
  });
  filtered.sort((a, b) => {
    if (sortMode === 'fetched') {
      return String(b.fetched_at || '').localeCompare(String(a.fetched_at || ''))
        || String(b.published_at || '').localeCompare(String(a.published_at || ''));
    }
    const av = a.date_quality === 'verified' && a.published_at ? 0 : 1;
    const bv = b.date_quality === 'verified' && b.published_at ? 0 : 1;
    if (av !== bv) return av - bv;
    return String(b.published_at || '').localeCompare(String(a.published_at || ''))
      || String(b.fetched_at || '').localeCompare(String(a.fetched_at || ''));
  });
  const kindTotal = kind ? allItems.filter(it => it.kind === kind).length : filtered.length;
  return {
    total: filtered.length,
    kind_total: kindTotal,
    items: filtered.slice(offset, offset + limit),
    limit,
    offset,
    sort: sortMode,
  };
}

function buildStaticDailyPayload(store, qs) {
  const params = new URLSearchParams(qs || '');
  const reqDate = (params.get('date') || '').trim();
  const incItems = params.get('include_items') !== '0';
  const base = store.daily || {
    timezone: 'Asia/Shanghai',
    today_date: shanghaiDateKey(new Date().toISOString()),
    latest_date: '',
    today_count: 0,
    yesterday_count: 0,
    days_total: 0,
    days: [],
  };
  const selectedDate = /^\d{4}-\d{2}-\d{2}$/.test(reqDate)
    ? reqDate
    : (base.latest_date || base.days?.[0]?.date || '');
  const payload = { ...base };
  if (incItems) {
    payload.selected_date = selectedDate;
    payload.items = selectedDate
      ? (store.items || []).filter(it => shanghaiDateKey(it.fetched_at) === selectedDate)
      : [];
  }
  return payload;
}

export async function api(url, { force = false } = {}) {
  if (STATIC_MODE) {
    const store = await loadStaticStore(force);
    const [path, qs = ''] = String(url).split('?');
    if (path === '/api/status') return store.status;
    if (path === '/api/categories') return store.categories;
    if (path === '/api/items') return queryStaticItems(store, qs);
    if (path === '/api/daily') return buildStaticDailyPayload(store, qs);
    throw new Error(`静态模式不支持接口: ${path}`);
  }
  const r = await fetch(url);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}
