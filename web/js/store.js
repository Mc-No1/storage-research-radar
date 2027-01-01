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

let staticCore = null;
let staticCorePromise = null;
let staticItems = null;
let staticItemsPromise = null;
let sessionGhToken = '';
let sessionAdminToken = '';
const STATIC_TIMEOUT_MS = 15000;
const STATIC_ITEMS_TIMEOUT_MS = 25000;

export const state = {
  view: 'daily', // 'daily' | 'all'
  kind: '',
  category: '',
  region: '',
  importance: '', // '' | 'P0,P1' | 'P0'
  eventType: '',
  journalTier: '',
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
  expandedClusters: {},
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

function daysApart(d1, d2) {
  if (!d1 || !d2) return 0;
  const t1 = Date.parse(String(d1).slice(0, 10));
  const t2 = Date.parse(String(d2).slice(0, 10));
  if (Number.isNaN(t1) || Number.isNaN(t2)) return 999;
  return Math.abs(t1 - t2) / 86_400_000;
}

function quotedDocs(title) {
  const out = [];
  const re = /《([^》]{4,40})》/g;
  let m;
  while ((m = re.exec(String(title || ''))) !== null) out.push(m[1]);
  return out;
}

function titleTokenSet(title) {
  const s = String(title || '')
    .toLowerCase()
    .replace(/^(?:关于印发|关于|解读|图解|一图读懂|权威解读|政策解读|国家能源局|国家发展改革委|工信部|工业和信息化部|财政部)[:：\s]*/u, '')
    .replace(/[\s《》【】\[\]()（）"'`.,;:!?，。、：；！？\-–—_/]+/g, ' ');
  const stop = new Set(['the', 'and', 'for', 'with', 'from', 'that', 'this', 'new', 'energy', 'storage', 'battery', 'sec', 'form', 'files', '2025', '2026', '2027']);
  const tokens = new Set();
  for (const w of s.match(/[a-z0-9]{3,}/g) || []) {
    if (!stop.has(w)) tokens.add(w);
  }
  const zhChunks = s.match(/[\u4e00-\u9fff]{4,}/g) || [];
  for (const chunk of zhChunks) {
    for (let i = 0; i <= chunk.length - 4; i += 2) {
      tokens.add(chunk.slice(i, i + 4));
    }
  }
  return tokens;
}

function jaccardSim(a, b) {
  if (!a.size || !b.size) return 0;
  let inter = 0;
  for (const x of a) if (b.has(x)) inter += 1;
  return inter / (a.size + b.size - inter);
}

/** Lightweight client-side clustering mirroring radar/intelligence.py::cluster_items for static mode. */
export function clusterStaticItems(items) {
  if (!Array.isArray(items) || items.length < 2) return items || [];
  const tierRank = { S0: 3, S1: 2, S2: 1 };
  const ranked = items.map(it => ({ ...it, related_items: Array.isArray(it.related_items) ? [...it.related_items] : [] }));
  ranked.sort((a, b) => (
    (tierRank[b.credibility_tier] || 0) - (tierRank[a.credibility_tier] || 0)
    || (a.policy_status === 'interpretation' ? 0 : 1) - (b.policy_status === 'interpretation' ? 0 : 1)
    || (Number(b.importance_score) || 0) - (Number(a.importance_score) || 0)
    || String(b.summary_zh || b.summary || '').length - String(a.summary_zh || a.summary || '').length
  ));
  const kept = [];
  const sigs = [];
  const quotesByIdx = [];
  for (const it of ranked) {
    const docNo = String(it.doc_number || '').trim().toLowerCase();
    const quotes = quotedDocs(it.title);
    const toks = titleTokenSet(it.title);
    let matchedIdx = -1;
    for (let i = 0; i < kept.length; i++) {
      const k = kept[i];
      if (docNo && docNo.length >= 6 && docNo === String(k.doc_number || '').trim().toLowerCase()) {
        matchedIdx = i;
        break;
      }
      if (quotes.length && quotesByIdx[i].length && daysApart(it.published_at, k.published_at) <= 21) {
        if (quotes.some(q => quotesByIdx[i].includes(q))) {
          matchedIdx = i;
          break;
        }
      }
      if (it.kind === k.kind && daysApart(it.published_at, k.published_at) <= 5) {
        if (toks.size >= 3 && sigs[i].size >= 3 && jaccardSim(toks, sigs[i]) >= 0.45) {
          // Never fold distinct SEC filings or distinct monthly bulletins
          const sub = String(it.sub_kind || '');
          if (!sub.startsWith('sec-') && sub !== 'exchange-disclosure') {
            matchedIdx = i;
            break;
          }
        }
      }
    }
    if (matchedIdx >= 0) {
      kept[matchedIdx].related_items.push({
        id: it.id,
        title: it.title,
        url: it.url,
        source: it.source,
        published_at: it.published_at,
        kind: it.kind,
        policy_status: it.policy_status,
      });
    } else {
      kept.push(it);
      sigs.push(toks);
      quotesByIdx.push(quotes);
    }
  }
  return kept;
}

async function fetchJsonWithTimeout(url, opts = {}, { label = url, timeoutMs = STATIC_TIMEOUT_MS, retries = 1 } = {}) {
  let lastErr = null;
  for (let attempt = 0; attempt <= retries; attempt += 1) {
    const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : 0;
    try {
      const r = await fetch(url, ctrl ? { ...opts, signal: ctrl.signal } : opts);
      if (!r.ok) {
        const err = new Error(`${label} HTTP ${r.status}`);
        err.status = r.status;
        if (r.status >= 500 && attempt < retries) {
          lastErr = err;
          await new Promise(res => setTimeout(res, 400));
          continue;
        }
        throw err;
      }
      return await r.json();
    } catch (e) {
      if (e && e.name === 'AbortError') {
        lastErr = new Error(`${label} 请求超时，请检查网络后重试`);
      } else {
        lastErr = e;
      }
      if (e && e.status && e.status < 500) throw lastErr;
      if (attempt < retries) {
        await new Promise(res => setTimeout(res, 400));
        continue;
      }
      throw lastErr;
    } finally {
      if (timer) clearTimeout(timer);
    }
  }
  throw lastErr || new Error(`${label} 读取失败`);
}

export async function loadStaticCore(force = false) {
  if (!force && staticCore) return staticCore;
  if (!force && staticCorePromise) return staticCorePromise;
  const bust = force ? `?t=${Date.now()}` : '';
  const opts = force ? { cache: 'no-store' } : {};
  if (force) {
    staticItems = null;
    staticItemsPromise = null;
  }
  const req = Promise.all([
    fetchJsonWithTimeout('./data/status.json' + bust, opts, { label: 'status.json', timeoutMs: STATIC_TIMEOUT_MS }),
    fetchJsonWithTimeout('./data/categories.json' + bust, opts, { label: 'categories.json', timeoutMs: STATIC_TIMEOUT_MS }),
    fetchJsonWithTimeout('./data/daily.json' + bust, opts, { label: 'daily.json', timeoutMs: STATIC_TIMEOUT_MS }).catch(() => null),
    fetchJsonWithTimeout('./data/daily_latest.json' + bust, opts, { label: 'daily_latest.json', timeoutMs: STATIC_TIMEOUT_MS, retries: 0 }).catch(() => null),
  ]).then(([status, categories, daily, dailyLatest]) => {
    staticCore = { status, categories, daily, dailyLatest };
    return staticCore;
  });
  if (!force) {
    staticCorePromise = req.catch(err => {
      staticCorePromise = null;
      throw err;
    });
    return staticCorePromise;
  }
  return req;
}

export async function loadStaticItems(force = false) {
  if (!force && staticItems) return staticItems;
  if (!force && staticItemsPromise) return staticItemsPromise;
  const bust = force ? `?t=${Date.now()}` : '';
  const opts = force ? { cache: 'no-store' } : {};
  const req = fetchJsonWithTimeout('./data/items.json' + bust, opts, {
    label: 'items.json',
    timeoutMs: STATIC_ITEMS_TIMEOUT_MS,
    retries: 1,
  }).then(itemsPayload => {
    staticItems = Array.isArray(itemsPayload?.items) ? itemsPayload.items : [];
    return staticItems;
  });
  if (!force) {
    staticItemsPromise = req.catch(err => {
      staticItemsPromise = null;
      throw err;
    });
    return staticItemsPromise;
  }
  return req;
}

export async function loadStaticStore(force = false) {
  const core = await loadStaticCore(force);
  return { ...core, items: staticItems || [] };
}

export function queryStaticItems(store, search) {
  const params = new URLSearchParams(search || '');
  const allItems = store.items || [];
  const kind = (params.get('kind') || '').trim();
  const tech = (params.get('tech') || params.get('category') || '').trim();
  const region = (params.get('region') || '').trim();
  const importance = (params.get('importance') || '').trim();
  const impSet = importance ? new Set(importance.split(',').map(x => x.trim().toUpperCase()).filter(Boolean)) : null;
  const eventType = (params.get('event_type') || '').trim();
  const journalTier = (params.get('journal_tier') || '').trim();
  const entity = (params.get('entity') || '').trim();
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
    if (impSet && !impSet.has(String(it.importance_level || 'P2').toUpperCase())) return false;
    if (eventType && it.event_type !== eventType) return false;
    if (journalTier && it.journal_tier !== journalTier) return false;
    if (entity && !(Array.isArray(it.entities) && it.entities.includes(entity))) return false;
    if (pstatus && it.policy_status !== pstatus) return false;
    if (pstage && it.project_stage !== pstage) return false;
    if (/^\d{4}-\d{2}-\d{2}$/.test(dfrom) && (it.published_at || '') < dfrom) return false;
    if (/^\d{4}-\d{2}-\d{2}$/.test(dto) && (it.published_at || '') > dto) return false;
    if (/^\d{4}-\d{2}-\d{2}$/.test(fetchedDate) && shanghaiDateKey(it.fetched_at) !== fetchedDate) return false;
    if (q) {
      const ents = Array.isArray(it.entities) ? it.entities.join(' ') : '';
      const hay = [it.title, it.summary, it.summary_zh, it.source, it.doc_number, it.doi, ents, it.price_info].map(x => String(x || '').toLowerCase());
      if (!hay.some(x => x.includes(q))) return false;
    }
    return true;
  });
  filtered.sort((a, b) => {
    if (sortMode === 'importance') {
      return (Number(b.importance_score) || 0) - (Number(a.importance_score) || 0)
        || String(b.published_at || '').localeCompare(String(a.published_at || ''))
        || String(b.fetched_at || '').localeCompare(String(a.fetched_at || ''));
    }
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

function buildStaticDailyPayload(core, items, qs) {
  const params = new URLSearchParams(qs || '');
  const reqDate = (params.get('date') || '').trim();
  const incItems = params.get('include_items') !== '0';
  const base = core.daily || {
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
    const rawDayItems = selectedDate
      ? (items || []).filter(it => shanghaiDateKey(it.fetched_at) === selectedDate)
      : [];
    const clustered = clusterStaticItems(rawDayItems);
    payload.items = clustered;
    payload.top_signals = clustered
      .filter(it => it.importance_level === 'P0' || it.importance_level === 'P1')
      .sort((a, b) => (Number(b.importance_score) || 0) - (Number(a.importance_score) || 0)
        || String(b.published_at || '').localeCompare(String(a.published_at || '')))
      .slice(0, 5);
  }
  return payload;
}

export async function api(url, { force = false } = {}) {
  if (STATIC_MODE) {
    const core = await loadStaticCore(force);
    const [path, qs = ''] = String(url).split('?');
    if (path === '/api/status') return core.status;
    if (path === '/api/categories') return core.categories;
    if (path === '/api/daily') {
      const params = new URLSearchParams(qs);
      const incItems = params.get('include_items') !== '0';
      if (!incItems) return buildStaticDailyPayload(core, [], qs);
      const reqDate = (params.get('date') || '').trim();
      const targetDate = /^\d{4}-\d{2}-\d{2}$/.test(reqDate)
        ? reqDate
        : (core.daily?.latest_date || core.daily?.days?.[0]?.date || '');
      const latestPack = core.dailyLatest;
      if (latestPack && Array.isArray(latestPack.items) && targetDate && latestPack.date === targetDate) {
        return buildStaticDailyPayload(core, latestPack.items, qs);
      }
      const allItems = await loadStaticItems(force);
      return buildStaticDailyPayload(core, allItems, qs);
    }
    if (path === '/api/items') {
      const allItems = await loadStaticItems(force);
      return queryStaticItems({ ...core, items: allItems }, qs);
    }
    throw new Error(`静态模式不支持接口: ${path}`);
  }
  return fetchJsonWithTimeout(url, {}, { label: url, timeoutMs: STATIC_TIMEOUT_MS, retries: 1 });
}
