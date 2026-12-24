'use strict';

const BOOKMARK_KEY = 'storage_radar_bookmarks_v2';
const LEGACY_BOOKMARK_KEY = 'storage_radar_bookmarks_v1';
const THEME_KEY = 'storage_radar_theme_v1';
const GH_TOKEN_KEY = 'storage_radar_gh_token_v1';
const ADMIN_TOKEN_KEY = 'storage_radar_admin_token_v1';
const STATIC_MODE = document.querySelector('meta[name="radar-mode"]')?.content === 'static';
let staticStore = null;
let staticStorePromise = null;
let sessionGhToken = '';
let sessionAdminToken = '';
let refreshBusy = false;
let activeRefreshPollTimer = 0;

const KIND_SHORT = { '研究论文': '科研', '市场报告': '报告', '政策文件': '政策', '产业动态': '产业' };
const SEG_COLOR = { '研究论文': 'var(--seg-1)', '市场报告': 'var(--seg-2)', '政策文件': 'var(--seg-3)', '产业动态': 'var(--seg-4)' };
const TECH_SHORT = {
  'li-all-solid': '全固态锂电',
  'li-other': '非全固态锂电',
  'other-solid': '其他固态电池',
  'flow': '液流电池',
  'solar-storage': '光储协同',
  'physical': '物理储能',
  'electrochemical': '其他电化学',
  'hydrogen': '氢储能',
  'long-duration': '长时与电网',
  'general': '综合储能',
};

const ICON_KIND = {
  '': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
  '研究论文': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M9 3h6M10 3v6l-4.5 7.8A2 2 0 0 0 7.2 20h9.6a2 2 0 0 0 1.7-3.2L14 9V3"/></svg>',
  '市场报告': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/></svg>',
  '政策文件': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h5"/></svg>',
  '产业动态': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 21h18M5 21V7l8-4v18M19 21V11l-6-4"/></svg>',
};

const ICON_BOOKMARK = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>';
const ICON_BOOKMARK_FILL = '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>';
const ICON_CLOSE = '<svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
const ICON_MOON = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>';
const ICON_SUN = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="12" cy="12" r="4.5"/><path d="M12 2.5v2.2M12 19.3v2.2M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.9 19.1l1.6-1.6M17.5 6.5l1.6-1.6"/></svg>';

const state = {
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
  liExpanded: true,
  expandedId: null,
  mobileFilterOpen: false,
};

const el = id => document.getElementById(id);
const escapeText = s => String(s ?? '').replace(/[&<>"']/g, c => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
));
const safeUrl = u => {
  try {
    const p = new URL(String(u || ''));
    return p.protocol === 'http:' || p.protocol === 'https:' ? p.href : '#';
  } catch {
    return '#';
  }
};
const cleanSummary = (s, maxLen = 160) => {
  const txt = String(s || '').replace(/^\s*(?:Abstract|ABSTRACT|摘要)[:：\s]+/, '').trim();
  return txt.length > maxLen ? txt.slice(0, maxLen).trimEnd() + '…' : txt;
};
const dedupeCapacity = info => {
  if (!info) return '';
  const seen = new Set();
  return String(info).split('/').map(x => x.trim()).filter(x => {
    if (!x) return false;
    const key = x.replace(/\s+/g, '').toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).join(' / ');
};

function applyTheme(theme) {
  const next = theme === 'dark' ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', next);
  try { localStorage.setItem(THEME_KEY, next); } catch {}
  const btn = el('theme-btn');
  if (btn) {
    btn.innerHTML = next === 'dark' ? ICON_SUN : ICON_MOON;
    btn.title = next === 'dark' ? '切换浅色主题' : '切换深色主题';
    btn.setAttribute('aria-label', btn.title);
  }
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', next === 'dark' ? '#111211' : '#f8f8f6');
}

function getBookmarks() {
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
const saveBookmarks = ids => localStorage.setItem(BOOKMARK_KEY, JSON.stringify(ids));

function formatDate(value, precision, quality) {
  if (!value || quality !== 'verified') return '日期未核实';
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  if (/^\d{4}-\d{2}$/.test(value) || precision === 'month') return value.slice(0, 7);
  if (/^\d{4}$/.test(value) || precision === 'year') return value.slice(0, 4);
  return value;
}

function formatShortTime(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('zh-CN', {
      timeZone: 'Asia/Shanghai', hour12: false,
      month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

async function loadStaticStore(force = false) {
  if (!force && staticStore) return staticStore;
  if (!force && staticStorePromise) return staticStorePromise;
  const bust = force ? `?t=${Date.now()}` : '';
  const opts = force ? { cache: 'no-store' } : undefined;
  const req = Promise.all([
    fetch('./data/status.json' + bust, opts),
    fetch('./data/categories.json' + bust, opts),
    fetch('./data/items.json' + bust, opts),
  ]).then(async ([sr, cr, ir]) => {
    for (const [label, r] of [['status.json', sr], ['categories.json', cr], ['items.json', ir]]) {
      if (!r.ok) throw new Error(`${label} HTTP ${r.status}`);
    }
    const [status, categories, itemsPayload] = await Promise.all([sr.json(), cr.json(), ir.json()]);
    staticStore = {
      status,
      categories,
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

function queryStaticItems(store, search) {
  const params = new URLSearchParams(search || '');
  const allItems = store.items || [];
  const kind = (params.get('kind') || '').trim();
  const tech = (params.get('tech') || params.get('category') || '').trim();
  const region = (params.get('region') || '').trim();
  const pstatus = (params.get('policy_status') || '').trim();
  const pstage = (params.get('project_stage') || '').trim();
  const dfrom = (params.get('date_from') || '').trim();
  const dto = (params.get('date_to') || '').trim();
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
    if (q) {
      const hay = [it.title, it.summary, it.source, it.doc_number, it.doi].map(x => String(x || '').toLowerCase());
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

async function api(url, { force = false } = {}) {
  if (STATIC_MODE) {
    const store = await loadStaticStore(force);
    const [path, qs = ''] = String(url).split('?');
    if (path === '/api/status') return store.status;
    if (path === '/api/categories') return store.categories;
    if (path === '/api/items') return queryStaticItems(store, qs);
    throw new Error(`静态模式不支持接口: ${path}`);
  }
  const r = await fetch(url);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

const categoryName = id => state.categories.find(c => c.id === id)?.name || id || '综合储能';
const categoryShort = id => TECH_SHORT[id] || categoryName(id);
const kindLabel = id => state.kinds.find(k => k.id === id)?.name || id || '全部资讯';
const kindShort = id => KIND_SHORT[id] || kindLabel(id);

function resetAllFilters() {
  state.kind = '';
  state.category = '';
  state.region = '';
  state.q = '';
  state.bookmarks = false;
  state.expandedId = null;
  state.offset = 0;
  state.items = [];
  el('q').value = '';
  el('region').value = '';
  renderNavigation();
  load(false);
}

// Live bidirectional cross-filter counts (never resets the orthogonal axis)
function countForKind(kindId) {
  if (!state.category) {
    return kindId ? (state.kinds.find(k => k.id === kindId)?.count ?? 0) : (state.statusData?.total ?? 0);
  }
  const map = state.byKindByTech[state.category] || {};
  if (!kindId) return Object.values(map).reduce((a, b) => a + b, 0);
  return map[kindId] || 0;
}

function countForTech(techId) {
  if (!state.kind) {
    return techId ? (state.categories.find(c => c.id === techId)?.count ?? 0) : (state.statusData?.total ?? 0);
  }
  const map = state.byTechByKind[state.kind] || {};
  if (!techId) return state.kinds.find(k => k.id === state.kind)?.count ?? 0;
  return map[techId] || 0;
}

function makeNavBtn(label, value, type, count, iconSvg = '', fullTitle = '') {
  const active = !state.bookmarks && state[type] === value;
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'nav-button' + (active ? ' active' : '') + (count === 0 && value ? ' is-zero' : '');
  if (fullTitle) b.title = fullTitle;
  const left = document.createElement('span');
  left.className = 'nav-left';
  if (iconSvg) left.innerHTML = iconSvg;
  const txt = document.createElement('span');
  txt.textContent = label;
  left.append(txt);
  b.append(left);
  if (typeof count === 'number') {
    const c = document.createElement('span');
    c.className = 'nav-count';
    c.textContent = String(count);
    b.append(c);
  }
  b.addEventListener('click', () => {
    state.bookmarks = false;
    state.expandedId = null;
    state.offset = 0;
    state.items = [];
    if (type === 'kind') state.kind = value;
    else state.category = value;
    renderNavigation();
    load(false);
  });
  return b;
}

function renderShareStrip() {
  const strip = el('share-strip');
  const track = el('share-track');
  const allCount = countForKind('');
  const denom = Math.max(1, allCount);

  const items = [
    { id: '', label: '全部', short: '全部', n: allCount, showPct: false, swatch: '' },
    ...state.kinds.map(k => ({ id: k.id, label: k.name, short: KIND_SHORT[k.id] || k.name, n: countForKind(k.id), showPct: true, swatch: SEG_COLOR[k.id] || 'var(--ink-3)' })),
  ];

  strip.replaceChildren(...items.map(it => {
    const active = !state.bookmarks && state.kind === it.id;
    const pct = Math.round((it.n / denom) * 100);
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `share-item${active ? ' active' : ''}${it.id && it.n === 0 ? ' is-zero' : ''}`;
    btn.setAttribute('aria-pressed', String(active));
    btn.innerHTML = `${it.swatch ? `<span class="share-swatch" style="background:${it.swatch}"></span>` : ''}<span class="lbl-full">${escapeText(it.label)}</span><span class="lbl-short">${escapeText(it.short)}</span><span class="share-count">${it.n.toLocaleString('zh-CN')}</span>${it.showPct ? `<span class="share-pct">${pct}%</span>` : ''}`;
    btn.addEventListener('click', () => {
      state.bookmarks = false;
      state.expandedId = null;
      state.kind = it.id && active ? '' : it.id;
      state.offset = 0;
      state.items = [];
      renderNavigation();
      load(false);
    });
    return btn;
  }));

  track.replaceChildren(...state.kinds.map(k => {
    const n = countForKind(k.id);
    const seg = document.createElement('span');
    seg.className = 'share-seg' + (state.kind && state.kind !== k.id ? ' dim' : '');
    seg.style.width = `${allCount > 0 ? (n / denom) * 100 : 0}%`;
    seg.style.background = SEG_COLOR[k.id] || 'var(--ink-3)';
    return seg;
  }));
}

function renderNavigation() {
  el('kind-nav').replaceChildren(
    makeNavBtn('全部资讯', '', 'kind', countForKind(''), ICON_KIND[''], '全部资讯'),
    ...state.kinds.map(k => makeNavBtn(k.name, k.id, 'kind', countForKind(k.id), ICON_KIND[k.id] || '', k.name))
  );
  el('tech-all-nav').replaceChildren(
    makeNavBtn('全部技术', '', 'category', countForTech(''), '', '全部技术路线')
  );
  el('lithium-nav').replaceChildren(
    ...state.categories.filter(c => c.group === 'li-battery').map(c => makeNavBtn(categoryShort(c.id), c.id, 'category', countForTech(c.id), '', c.name))
  );
  el('lithium-nav').classList.toggle('collapsed', !state.liExpanded);
  el('li-tree-arrow').classList.toggle('collapsed', !state.liExpanded);
  el('li-tree-toggle').setAttribute('aria-expanded', String(state.liExpanded));
  el('other-nav').replaceChildren(
    ...state.categories.filter(c => c.group !== 'li-battery').map(c => makeNavBtn(categoryShort(c.id), c.id, 'category', countForTech(c.id), '', c.name))
  );
  renderShareStrip();

  el('kind').value = state.kind;
  el('category').value = state.category;
  el('region').value = state.region;
  el('sort').value = state.sort;
  el('bookmarks-btn').classList.toggle('active', state.bookmarks);
  el('bookmarks-btn').setAttribute('aria-pressed', String(state.bookmarks));
  el('bookmarks-btn').innerHTML = state.bookmarks ? ICON_BOOKMARK_FILL : ICON_BOOKMARK;

  const hasFilter = Boolean(state.kind || state.category || state.region || state.q || state.bookmarks);
  el('reset-btn').hidden = !hasFilter;

  if (state.bookmarks) el('page-title').textContent = '我的收藏';
  else if (state.kind && state.category) el('page-title').textContent = `${kindShort(state.kind)} · ${categoryShort(state.category)}`;
  else if (state.kind) el('page-title').textContent = kindLabel(state.kind);
  else if (state.category) el('page-title').textContent = categoryName(state.category);
  else el('page-title').textContent = '全部资讯';

  const af = el('active-filters');
  af.replaceChildren();
  const chips = [
    ['kind', state.kind, kindShort(state.kind)],
    ['category', state.category, categoryShort(state.category)],
    ['region', state.region, state.region],
    ['q', state.q, state.q],
  ];
  for (const [k, v, label] of chips) {
    if (!v) continue;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'chip';
    btn.setAttribute('aria-label', `移除筛选：${label}`);
    btn.innerHTML = `${escapeText(label)} ${ICON_CLOSE}`;
    btn.addEventListener('click', () => {
      state[k] = '';
      if (k === 'q') el('q').value = '';
      state.expandedId = null;
      state.offset = 0;
      state.items = [];
      renderNavigation();
      load(false);
    });
    af.append(btn);
  }
}

function renderHealthBanner() {
  const banner = el('health-banner');
  const s = state.statusData;
  if (!s || !Array.isArray(s.sources) || !s.sources.length) { banner.hidden = true; return; }
  const relevant = state.kind ? s.sources.filter(x => x.kind === state.kind) : s.sources;
  const failed = relevant.filter(x => !x.ok);
  const okCount = relevant.length - failed.length;
  if (failed.length && okCount === 0) {
    banner.className = 'health-banner error';
    banner.textContent = `${failed.length} 个来源暂不可用，历史数据已保留。`;
    banner.hidden = false;
  } else if (failed.length) {
    banner.className = 'health-banner';
    banner.textContent = `部分来源受限：${failed.map(x => x.source_id || x.name).join('、')}，历史数据已保留。`;
    banner.hidden = false;
  } else {
    banner.hidden = true;
  }
}

function rowMarkup(item) {
  const saved = getBookmarks().includes(item.id);
  const isOpen = state.expandedId === item.id;
  const tags = Array.isArray(item.tech_tags) && item.tech_tags.length ? item.tech_tags : [item.primary_category || item.category];
  const primaryTag = tags[0];
  const dateText = formatDate(item.published_at, item.published_precision, item.date_quality);
  const dateUnverified = !item.published_at || item.date_quality !== 'verified';
  const srcText = escapeText(item.source || item.publisher || '未知来源');
  const cap = dedupeCapacity(item.capacity_info);

  const metaParts = [`<span class="meta-kind">${escapeText(kindShort(item.kind))}</span>`];
  if (primaryTag && primaryTag !== 'general') metaParts.push(`<span>${escapeText(categoryShort(primaryTag))}</span>`);
  metaParts.push(`<span>${srcText}</span>`);
  if (cap) metaParts.push(`<span>${escapeText(cap)}</span>`);
  if (item.doc_number) metaParts.push(`<span>${escapeText(item.doc_number)}</span>`);

  const flags = [];
  if (item.solid_state_status === 'unverified') flags.push('<span class="meta-flag">全固态未确认</span>');
  if (item.is_preprint) flags.push('<span class="meta-flag">预印本</span>');
  if (item.kind === '政策文件' && item.policy_status && item.policy_status !== 'unknown') {
    const cls = item.policy_status === 'consultation' ? '' : ' ok';
    flags.push(`<span class="meta-flag${cls}">${escapeText(state.policyStatuses[item.policy_status] || item.policy_status)}</span>`);
  }
  if (item.kind === '产业动态' && item.project_stage && item.project_stage !== 'unknown') {
    metaParts.push(`<span class="meta-stage">${escapeText(state.projectStages[item.project_stage] || item.project_stage)}</span>`);
  }
  if (item.attachment_url) flags.push(`<a class="meta-flag ok" href="${escapeText(safeUrl(item.attachment_url))}" target="_blank" rel="noopener noreferrer">PDF</a>`);

  const shortSum = cleanSummary(item.summary, 160);
  const fullSum = cleanSummary(item.summary, 900);
  const detailId = `detail-${escapeText(item.id)}`;
  const allTechNames = tags.filter(Boolean).map(t => categoryName(t)).join('、') || '综合储能';
  const dateStatusLabel = dateUnverified ? '未核实' : (item.published_precision === 'day' ? '已核验（日）' : item.published_precision === 'month' ? '已核验（月）' : '已核验（年）');

  const extraFacts = [];
  if (item.doc_number) extraFacts.push(`<div><dt>发文字号</dt><dd>${escapeText(item.doc_number)}</dd></div>`);
  if (cap) extraFacts.push(`<div><dt>涉及规模</dt><dd>${escapeText(cap)}</dd></div>`);
  if (item.solid_state_status === 'unverified') extraFacts.push(`<div><dt>固态确认状态</dt><dd>待核验（原文未明确全固态）</dd></div>`);
  if (item.fetched_at) extraFacts.push(`<div><dt>收录时间</dt><dd>${escapeText(formatShortTime(item.fetched_at))}</dd></div>`);

  return `<article class="row${isOpen ? ' is-open' : ''}">
    <div class="row-main">
      <div class="row-head-mobile">
        <div class="row-date${dateUnverified ? ' unverified' : ''}">${escapeText(dateText)}</div>
        <div class="row-actions">
          <button type="button" class="row-toggle" data-expand="${escapeText(item.id)}" aria-expanded="${isOpen}" aria-controls="${detailId}">${isOpen ? '收起' : '详情'}</button>
          <button type="button" class="save-btn${saved ? ' on' : ''}" data-save="${escapeText(item.id)}" aria-pressed="${saved}" aria-label="${saved ? '取消收藏' : '收藏'}" title="${saved ? '取消收藏' : '收藏'}">${saved ? ICON_BOOKMARK_FILL : ICON_BOOKMARK}</button>
        </div>
      </div>
      <div class="row-body">
        <h3 class="row-title"><a href="${escapeText(safeUrl(item.url))}" target="_blank" rel="noopener noreferrer">${escapeText(item.title)}</a></h3>
        <div class="row-meta">${metaParts.join('<span class="meta-sep">·</span>')}${flags.join('')}</div>
        ${shortSum && !isOpen ? `<p class="row-summary">${escapeText(shortSum)}</p>` : ''}
      </div>
    </div>
    ${isOpen ? `<div class="row-detail" id="${detailId}">
      ${fullSum ? `<p class="detail-summary">${escapeText(fullSum)}</p>` : ''}
      <dl class="detail-facts">
        <div><dt>发布日期与核验</dt><dd>${escapeText(dateText)} · ${escapeText(dateStatusLabel)}</dd></div>
        <div><dt>原始来源</dt><dd>${srcText}</dd></div>
        <div><dt>技术分类</dt><dd>${escapeText(allTechNames)}</dd></div>
        ${extraFacts.join('')}
      </dl>
      <div class="detail-actions">
        <a class="detail-link" href="${escapeText(safeUrl(item.url))}" target="_blank" rel="noopener noreferrer">阅读原文</a>
        ${item.attachment_url ? `<a class="detail-link secondary" href="${escapeText(safeUrl(item.attachment_url))}" target="_blank" rel="noopener noreferrer">查看 PDF 附件</a>` : ''}
        <button type="button" class="detail-collapse" data-collapse="${escapeText(item.id)}">收起详情</button>
      </div>
    </div>` : ''}
  </article>`;
}

function renderCards(focusId = null) {
  const items = state.bookmarks ? state.items.filter(x => getBookmarks().includes(x.id)) : state.items;
  if (state.bookmarks) {
    el('results-count').textContent = `${state.total} 条收藏`;
  } else if (state.kind && state.category) {
    el('results-count').textContent = `${state.total} 条（${kindShort(state.kind)}共 ${state.kindTotal} 条）`;
  } else {
    el('results-count').textContent = `${state.total} 条情报`;
  }

  if (!items.length) {
    const empty = document.createElement('div');
    empty.className = 'empty';
    if (state.bookmarks) {
      empty.innerHTML = '<strong>暂无收藏</strong>点击列表右侧书签图标即可本地保存。';
    } else if (state.kind && state.category && state.kindTotal > 0) {
      empty.innerHTML = `<strong>${escapeText(kindShort(state.kind))} · ${escapeText(categoryShort(state.category))} 暂无匹配</strong>${escapeText(kindLabel(state.kind))}板块共有 ${state.kindTotal} 条记录。`;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'empty-action';
      btn.textContent = `显示全部${kindShort(state.kind)}（${state.kindTotal}）`;
      btn.addEventListener('click', () => { state.category = ''; state.offset = 0; renderNavigation(); load(false); });
      empty.append(document.createElement('br'), btn);
    } else {
      const kindFailed = (state.statusData?.sources || []).some(x => (!state.kind || x.kind === state.kind) && !x.ok);
      empty.innerHTML = kindFailed
        ? '<strong>暂无数据（部分来源受限）</strong>点击左下角来源状态查看详情。'
        : '<strong>无匹配结果</strong>尝试调整关键词或清除筛选条件。';
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'empty-action';
      btn.textContent = '清除全部筛选';
      btn.addEventListener('click', resetAllFilters);
      empty.append(document.createElement('br'), btn);
    }
    el('cards').replaceChildren(empty);
  } else {
    el('cards').innerHTML = items.map(rowMarkup).join('');
  }
  el('more-btn').hidden = state.bookmarks || state.items.length >= state.total;

  for (const btn of document.querySelectorAll('[data-expand]')) {
    btn.addEventListener('click', () => {
      const id = btn.dataset.expand;
      state.expandedId = state.expandedId === id ? null : id;
      renderCards(id);
    });
  }
  for (const btn of document.querySelectorAll('[data-collapse]')) {
    btn.addEventListener('click', () => {
      const id = btn.dataset.collapse;
      state.expandedId = null;
      renderCards(id);
    });
  }
  for (const btn of document.querySelectorAll('[data-save]')) {
    btn.addEventListener('click', () => {
      const id = btn.dataset.save;
      let ids = getBookmarks();
      ids = ids.includes(id) ? ids.filter(x => x !== id) : [...ids, id];
      saveBookmarks(ids);
      if (state.bookmarks) { state.offset = 0; load(false); }
      else renderCards();
    });
  }
  if (focusId) {
    const target = document.querySelector(`[data-expand="${CSS.escape(focusId)}"]`);
    if (target) target.focus();
  }
}

async function load(append = false) {
  if (!append) el('cards').innerHTML = '<div class="empty">加载中…</div>';
  try {
    const qs = new URLSearchParams({
      limit: state.bookmarks ? '100' : String(state.limit),
      offset: String(state.offset),
      sort: state.sort,
    });
    if (state.bookmarks) qs.set('ids', getBookmarks().join(','));
    else {
      if (state.kind) qs.set('kind', state.kind);
      if (state.category) qs.set('tech', state.category);
      if (state.region) qs.set('region', state.region);
      if (state.q.trim()) qs.set('q', state.q.trim());
    }
    const d = await api('/api/items?' + qs.toString());
    state.total = d.total;
    state.kindTotal = d.kind_total ?? d.total;
    state.items = append ? state.items.concat(d.items) : d.items;
    if (state.expandedId && !state.items.some(x => x.id === state.expandedId)) state.expandedId = null;
    renderHealthBanner();
    renderCards();
    return true;
  } catch (e) {
    el('cards').innerHTML = `<div class="empty"><strong>读取失败</strong>${escapeText(e.message)}</div>`;
    return false;
  }
}

async function loadHeaderAndCounts() {
  try {
    const [s, c] = await Promise.all([api('/api/status'), api('/api/categories')]);
    state.statusData = s;
    state.categories = c.categories || [];
    state.kinds = c.kinds || [];
    state.byTechByKind = c.by_tech_by_kind || {};
    state.byKindByTech = c.by_kind_by_tech || {};
    state.policyStatuses = c.policy_statuses || {};
    state.projectStages = c.project_stages || {};
    el('total-count').textContent = (s.total || 0).toLocaleString('zh-CN');
    const okSources = (s.sources || []).filter(x => x.ok).length;
    const totalSources = (s.sources || []).length;
    el('source-count').textContent = `${okSources}/${totalSources} 来源正常`;
    const dot = document.querySelector('.health-dot');
    if (dot) dot.classList.toggle('warn', okSources < totalSources);
    el('verified-date-count').textContent = (s.verified_dates || 0).toLocaleString('zh-CN');
    const collectedAt = s.last_success_at || s.exported_at;
    el('last-success').textContent = s.static_mode
      ? `最近采集 ${formatShortTime(collectedAt)}`
      : `最近更新 ${formatShortTime(s.last_success_at)}`;
    const schedNote = document.querySelector('.health-copy small');
    if (schedNote) {
      schedNote.textContent = s.static_mode
        ? `Pages 快照 · ${s.schedule_time || '08:00'} 更新`
        : `每日 ${s.schedule_time || '08:00'} 更新`;
    }
    const snapshotNote = s.static_mode && s.exported_at && s.exported_at !== s.last_success_at
      ? ` · 快照发布 ${formatShortTime(s.exported_at)}`
      : '';
    el('last-attempt').textContent = `最近尝试 ${formatShortTime(s.last_run?.ended_at || s.last_run?.started_at)} · 上次成功 ${formatShortTime(s.last_success_at)}${snapshotNote}`;
    updateRefreshDialogMeta();
    el('kind').replaceChildren(new Option('全部板块', ''), ...state.kinds.map(k => new Option(k.name, k.id)));
    el('category').replaceChildren(new Option('全部技术', ''), ...state.categories.map(x => new Option(`${x.parent} / ${x.name}`, x.id)));
    renderNavigation();
    renderHealthBanner();
    return true;
  } catch {
    el('last-success').textContent = '状态不可用';
    return false;
  }
}

function getLocalToken(key) {
  try { return (localStorage.getItem(key) || '').trim(); } catch { return ''; }
}
function saveLocalToken(key, val, remember) {
  try {
    if (remember && val) localStorage.setItem(key, val);
    else localStorage.removeItem(key);
  } catch {}
}
function getGhToken() { return sessionGhToken || getLocalToken(GH_TOKEN_KEY); }
function getAdminToken() { return sessionAdminToken || getLocalToken(ADMIN_TOKEN_KEY); }

function updateRefreshDialogMeta() {
  const meta = el('refresh-dialog-meta');
  if (!meta) return;
  const s = state.statusData;
  if (!s) { meta.textContent = '—'; return; }
  const parts = [`最近采集 ${formatShortTime(s.last_success_at)}`];
  if (s.static_mode && s.exported_at && s.exported_at !== s.last_success_at) {
    parts.push(`快照发布 ${formatShortTime(s.exported_at)}`);
  }
  parts.push(`每日 ${s.schedule_time || '08:00'} 自动`);
  meta.textContent = parts.join(' · ');
}

function setRefreshBusy(busy) {
  refreshBusy = Boolean(busy);
  for (const icon of document.querySelectorAll('.refresh-icon')) {
    icon.classList.toggle('is-spinning', refreshBusy);
  }
  const mBtn = el('mobile-refresh-btn');
  if (mBtn) {
    mBtn.classList.toggle('is-busy', refreshBusy);
    mBtn.textContent = refreshBusy ? '刷新中' : '刷新';
  }
  for (const b of document.querySelectorAll('[data-refresh-action]')) {
    b.disabled = refreshBusy;
  }
}

function setRefreshFeedback(kind, message, linkUrl = '', linkText = '') {
  const box = el('refresh-feedback');
  if (!box) return;
  if (!message) {
    box.hidden = true;
    box.className = 'refresh-feedback';
    box.replaceChildren();
    return;
  }
  box.hidden = false;
  box.className = `refresh-feedback${kind ? ' ' + kind : ''}`;
  const span = document.createElement('span');
  span.textContent = message;
  box.replaceChildren(span);
  if (linkUrl && linkText) {
    const a = document.createElement('a');
    a.href = safeUrl(linkUrl);
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    a.textContent = linkText;
    box.append(a);
  }
}

async function reloadSnapshotOnly(showNotice = true) {
  setRefreshBusy(true);
  try {
    state.offset = 0;
    if (STATIC_MODE) {
      await loadStaticStore(true);
    }
    const headerOk = await loadHeaderAndCounts();
    const listOk = await load(false);
    if (!headerOk || !listOk) {
      if (showNotice) setRefreshFeedback('error', '重新拉取失败，请检查网络或稍后再试。');
      return;
    }
    if (showNotice) {
      setRefreshFeedback('ok', `已重新拉取当前数据，最近采集 ${formatShortTime(state.statusData?.last_success_at)}。`);
    }
  } catch (e) {
    if (showNotice) setRefreshFeedback('error', `拉取失败：${e.message}（已保留当前显示内容）`);
  } finally {
    setRefreshBusy(false);
  }
}

function clearRefreshTimer() {
  if (activeRefreshPollTimer) {
    clearTimeout(activeRefreshPollTimer);
    activeRefreshPollTimer = 0;
  }
}

async function waitForFreshSnapshot(prevExportedAt, prevLastSuccessAt, attempt = 0) {
  try {
    await loadStaticStore(true);
    const headerOk = await loadHeaderAndCounts();
    const listOk = await load(false);
    if (headerOk && listOk) {
      const curExported = state.statusData?.exported_at || '';
      const curSuccess = state.statusData?.last_success_at || '';
      if ((curExported && curExported !== prevExportedAt) || (curSuccess && curSuccess !== prevLastSuccessAt)) {
        setRefreshBusy(false);
        setRefreshFeedback('ok', `采集与部署已完成！最近采集 ${formatShortTime(curSuccess)}，共 ${state.statusData?.total || 0} 条。`);
        return;
      }
    }
  } catch {
    // Pages CDN may transiently return stale or error status immediately after deployment; keep retrying briefly.
  }
  if (attempt >= 8) {
    setRefreshBusy(false);
    setRefreshFeedback('warn', 'GitHub Actions 已完成，但 Pages CDN 可能仍在同步，请稍后点“重新拉取快照”。');
    return;
  }
  setRefreshFeedback('info', `部署已完成，正在等待新快照生效（${attempt + 1}/8）…`);
  activeRefreshPollTimer = setTimeout(() => {
    waitForFreshSnapshot(prevExportedAt, prevLastSuccessAt, attempt + 1);
  }, 5000);
}

async function pollGithubWorkflow(repo, wf, token, triggeredAtMs, prevExportedAt, prevLastSuccessAt, attempt = 0) {
  if (attempt > 60) {
    setRefreshBusy(false);
    setRefreshFeedback('warn', '等待超时，任务可能仍在运行，请前往 Actions 页面查看进度。', state.statusData?.actions_workflow_url || '', '查看 Actions');
    return;
  }
  try {
    const r = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(wf)}/runs?event=workflow_dispatch&per_page=5`,
      { headers: { Accept: 'application/vnd.github+json', Authorization: `Bearer ${token}` } },
    );
    if (r.status === 401 || r.status === 403) {
      setRefreshBusy(false);
      setRefreshFeedback('warn', '已触发采集，但无法读取运行状态（需要本仓库 Actions: Read 权限）。', state.statusData?.actions_workflow_url || '', '查看 Actions');
      return;
    }
    if (r.ok) {
      const data = await r.json();
      const runs = Array.isArray(data?.workflow_runs) ? data.workflow_runs : [];
      const run = runs.find(x => Date.parse(x.created_at || '') >= triggeredAtMs);
      if (run) {
        if (run.status === 'completed') {
          if (run.conclusion === 'success') {
            setRefreshFeedback('info', '采集与部署任务成功，正在拉取最新快照…', run.html_url || '', '查看日志');
            activeRefreshPollTimer = setTimeout(() => {
              waitForFreshSnapshot(prevExportedAt, prevLastSuccessAt, 0);
            }, 3000);
            return;
          }
          setRefreshBusy(false);
          setRefreshFeedback('error', `刷新任务结束（${run.conclusion || 'failed'}），历史数据已保留。`, run.html_url || '', '查看日志');
          return;
        }
        const label = run.status === 'queued' ? '任务排队中…' : '正在采集数据源并重新部署 GitHub Pages…';
        setRefreshFeedback('info', label, run.html_url || '', '查看实时进度');
      } else {
        setRefreshFeedback('info', '已提交采集请求，等待 GitHub Actions 创建任务…');
      }
    }
  } catch {
    // Transient network error while polling; keep retrying until timeout.
  }
  activeRefreshPollTimer = setTimeout(() => {
    pollGithubWorkflow(repo, wf, token, triggeredAtMs, prevExportedAt, prevLastSuccessAt, attempt + 1);
  }, 8000);
}

async function triggerGithubWorkflow(tokenOverride = '') {
  const s = state.statusData || {};
  const repo = (s.github_repo || '').trim();
  const ref = (s.github_ref || 'main').trim();
  const wf = (s.workflow_file || 'daily.yml').trim();
  const token = (tokenOverride || getGhToken()).trim();
  if (!repo) {
    setRefreshFeedback('warn', '当前静态导出未配置仓库地址（GITHUB_REPOSITORY），无法触发 GitHub Actions。');
    return;
  }
  if (!token) {
    const det = el('gh-token-details');
    if (det) det.open = true;
    const inp = el('gh-token-input');
    if (inp) inp.focus();
    setRefreshFeedback('warn', '请先粘贴本机 Fine-grained PAT，或直接点击“前往 Actions 页面运行”。');
    return;
  }
  clearRefreshTimer();
  setRefreshBusy(true);
  setRefreshFeedback('info', '正在向 GitHub Actions 发送采集指令…');
  const prevExportedAt = s.exported_at || '';
  const prevLastSuccessAt = s.last_success_at || '';
  const triggeredAtMs = Date.now() - 10_000;
  try {
    const r = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(wf)}/dispatches`,
      {
        method: 'POST',
        headers: {
          Accept: 'application/vnd.github+json',
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ ref }),
      },
    );
    if (r.status === 204 || r.ok) {
      setRefreshFeedback('info', '已触发采集工作流（通常需要 2–3 分钟），正在跟踪进度…', s.actions_workflow_url || '', '查看 Actions');
      activeRefreshPollTimer = setTimeout(() => {
        pollGithubWorkflow(repo, wf, token, triggeredAtMs, prevExportedAt, prevLastSuccessAt, 0);
      }, 4000);
      return;
    }
    setRefreshBusy(false);
    if (r.status === 401 || r.status === 403) {
      setRefreshFeedback('error', '令牌无效或缺少权限（需要本仓库 Actions: Read and write）。');
    } else if (r.status === 404) {
      setRefreshFeedback('error', '未找到工作流或令牌无权访问该仓库。');
    } else if (r.status === 422) {
      setRefreshFeedback('error', `工作流参数或分支（${ref}）无效。`);
    } else {
      setRefreshFeedback('error', `触发失败（HTTP ${r.status}）。`);
    }
  } catch (e) {
    setRefreshBusy(false);
    setRefreshFeedback('error', `网络请求失败：${e.message}`);
  }
}

async function pollServerRefresh(attempt = 0) {
  if (attempt > 120) {
    setRefreshBusy(false);
    setRefreshFeedback('warn', '采集仍在后台运行，请稍后重新打开查看结果。');
    return;
  }
  try {
    const s = await api('/api/status');
    state.statusData = s;
    if (!s.refresh_running) {
      state.offset = 0;
      await loadHeaderAndCounts();
      await load(false);
      setRefreshBusy(false);
      const lr = s.last_run;
      if (lr) {
        setRefreshFeedback(
          lr.failed > 0 ? 'warn' : 'ok',
          `刷新完成：${lr.succeeded ?? 0}/${lr.attempted ?? 0} 来源正常，新增 ${lr.inserted_total ?? 0} 条。`,
        );
      } else {
        setRefreshFeedback('ok', '刷新完成。');
      }
      return;
    }
  } catch {
    // Keep polling transiently
  }
  activeRefreshPollTimer = setTimeout(() => pollServerRefresh(attempt + 1), 3000);
}

async function triggerServerRefresh(tokenOverride = '') {
  const token = (tokenOverride || getAdminToken()).trim();
  if (!token) {
    const det = el('admin-token-details');
    if (det) det.open = true;
    const inp = el('admin-token-input');
    if (inp) inp.focus();
    setRefreshFeedback('warn', '请先输入管理员令牌（RADAR_ADMIN_TOKEN）。');
    return;
  }
  clearRefreshTimer();
  setRefreshBusy(true);
  setRefreshFeedback('info', '正在触发后端增量采集…');
  try {
    const r = await fetch('/api/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Admin-Token': token },
      body: JSON.stringify({ batch: 'daily' }),
    });
    if (r.status === 202) {
      setRefreshFeedback('info', '后台正在采集全部数据源，完成后将自动刷新列表…');
      activeRefreshPollTimer = setTimeout(() => pollServerRefresh(0), 2500);
      return;
    }
    if (r.status === 409) {
      setRefreshFeedback('info', '已有采集任务在运行中，正在等待其完成…');
      activeRefreshPollTimer = setTimeout(() => pollServerRefresh(0), 2500);
      return;
    }
    setRefreshBusy(false);
    if (r.status === 403) {
      setRefreshFeedback('error', '管理员令牌无效，或服务端未配置 RADAR_ADMIN_TOKEN。');
    } else if (r.status === 429) {
      setRefreshFeedback('warn', '请求过于频繁，请稍后再试。');
    } else {
      setRefreshFeedback('error', `触发失败（HTTP ${r.status}）。`);
    }
  } catch (e) {
    setRefreshBusy(false);
    setRefreshFeedback('error', `请求失败：${e.message}`);
  }
}

function renderRefreshDialog() {
  updateRefreshDialogMeta();
  const body = el('refresh-dialog-body');
  if (!body) return;
  const s = state.statusData || {};

  if (STATIC_MODE) {
    const repo = (s.github_repo || '').trim();
    const wfUrl = safeUrl(s.actions_workflow_url || '');
    const hasToken = Boolean(getGhToken());
    const savedOnDisk = Boolean(getLocalToken(GH_TOKEN_KEY));

    const intro = document.createElement('p');
    intro.textContent = 'GitHub Pages 为纯静态托管，页面本身无法直接抓取外部站点；需触发 GitHub Actions 执行真实采集并重新部署（约 2–3 分钟）。';

    const actions = document.createElement('div');
    actions.className = 'refresh-actions';

    if (repo && hasToken) {
      const triggerBtn = document.createElement('button');
      triggerBtn.type = 'button';
      triggerBtn.className = 'refresh-action primary';
      triggerBtn.dataset.refreshAction = 'gh-dispatch';
      triggerBtn.disabled = refreshBusy;
      triggerBtn.textContent = refreshBusy ? '正在刷新…' : '立即触发采集';
      triggerBtn.addEventListener('click', () => triggerGithubWorkflow());
      actions.append(triggerBtn);
    }

    if (repo && wfUrl !== '#') {
      const link = document.createElement('a');
      link.className = hasToken ? 'refresh-action' : 'refresh-action primary';
      link.href = wfUrl;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = '前往 Actions 手动运行';
      actions.append(link);
    }

    const reloadBtn = document.createElement('button');
    reloadBtn.type = 'button';
    reloadBtn.className = 'refresh-action';
    reloadBtn.dataset.refreshAction = 'reload';
    reloadBtn.disabled = refreshBusy;
    reloadBtn.textContent = '重新拉取当前快照';
    reloadBtn.addEventListener('click', () => reloadSnapshotOnly(true));
    actions.append(reloadBtn);

    body.replaceChildren(intro, actions);

    if (repo) {
      const details = document.createElement('details');
      details.className = 'refresh-details';
      details.id = 'gh-token-details';
      const summary = document.createElement('summary');
      summary.textContent = '配置本机令牌（在页面内一键触发）';
      if (hasToken) {
        const badge = document.createElement('span');
        badge.className = 'refresh-badge';
        badge.textContent = savedOnDisk ? '已保存' : '仅本次';
        summary.append(badge);
      }

      const form = document.createElement('form');
      form.className = 'refresh-token-form';
      const hint = document.createElement('p');
      hint.className = 'refresh-hint';
      hint.textContent = `创建一个仅授权 ${repo} 且权限仅为 Actions: Read and write 的 Fine-grained PAT。令牌仅保存在本机浏览器，只发往 api.github.com，不会上传到仓库。`;

      const inp = document.createElement('input');
      inp.type = 'password';
      inp.id = 'gh-token-input';
      inp.className = 'refresh-token-input';
      inp.placeholder = hasToken ? '已绑定令牌（输入新令牌可覆盖）' : 'github_pat_...';
      inp.autocomplete = 'off';

      const chkLabel = document.createElement('label');
      chkLabel.className = 'refresh-check';
      const chk = document.createElement('input');
      chk.type = 'checkbox';
      chk.checked = true;
      const chkTxt = document.createElement('span');
      chkTxt.textContent = '记住在本机浏览器（下次一键刷新）';
      chkLabel.append(chk, chkTxt);

      const formActions = document.createElement('div');
      formActions.className = 'refresh-actions';
      const saveRunBtn = document.createElement('button');
      saveRunBtn.type = 'submit';
      saveRunBtn.className = 'refresh-action primary';
      saveRunBtn.dataset.refreshAction = 'gh-save';
      saveRunBtn.disabled = refreshBusy;
      saveRunBtn.textContent = '保存并立即采集';
      formActions.append(saveRunBtn);

      if (hasToken) {
        const clearBtn = document.createElement('button');
        clearBtn.type = 'button';
        clearBtn.className = 'refresh-action danger';
        clearBtn.textContent = '清除本机令牌';
        clearBtn.addEventListener('click', () => {
          sessionGhToken = '';
          saveLocalToken(GH_TOKEN_KEY, '', false);
          setRefreshFeedback('ok', '已清除本机保存的 GitHub 令牌。');
          renderRefreshDialog();
        });
        formActions.append(clearBtn);
      }

      form.addEventListener('submit', async e => {
        e.preventDefault();
        const val = inp.value.trim();
        if (!val && !hasToken) {
          setRefreshFeedback('warn', '请先输入 Fine-grained PAT。');
          inp.focus();
          return;
        }
        const effective = val || getGhToken();
        if (val) {
          sessionGhToken = chk.checked ? '' : val;
          saveLocalToken(GH_TOKEN_KEY, val, chk.checked);
          inp.value = '';
        }
        renderRefreshDialog();
        await triggerGithubWorkflow(effective);
      });

      form.append(hint, inp, chkLabel, formActions);
      details.append(summary, form);
      body.append(details);
    } else {
      const note = document.createElement('p');
      note.className = 'refresh-hint';
      note.textContent = '当前快照未包含仓库信息（GITHUB_REPOSITORY），仅支持重新拉取本地静态 JSON 文件。';
      body.append(note);
    }
    return;
  }

  // Dynamic server mode
  const hasToken = Boolean(getAdminToken());
  const savedOnDisk = Boolean(getLocalToken(ADMIN_TOKEN_KEY));

  const intro = document.createElement('p');
  intro.textContent = '当前为本地/服务器动态模式，将调用后端 POST /api/refresh 执行全部数据源增量采集，完成后自动更新列表。';

  const actions = document.createElement('div');
  actions.className = 'refresh-actions';

  if (hasToken) {
    const triggerBtn = document.createElement('button');
    triggerBtn.type = 'button';
    triggerBtn.className = 'refresh-action primary';
    triggerBtn.dataset.refreshAction = 'srv-refresh';
    triggerBtn.disabled = refreshBusy;
    triggerBtn.textContent = refreshBusy ? '正在采集…' : '立即执行采集';
    triggerBtn.addEventListener('click', () => triggerServerRefresh());
    actions.append(triggerBtn);
  }

  const reloadBtn = document.createElement('button');
  reloadBtn.type = 'button';
  reloadBtn.className = 'refresh-action';
  reloadBtn.dataset.refreshAction = 'reload';
  reloadBtn.disabled = refreshBusy;
  reloadBtn.textContent = '仅重新加载页面数据';
  reloadBtn.addEventListener('click', () => reloadSnapshotOnly(true));
  actions.append(reloadBtn);

  const details = document.createElement('details');
  details.className = 'refresh-details';
  details.id = 'admin-token-details';
  details.open = !hasToken;
  const summary = document.createElement('summary');
  summary.textContent = '管理员令牌（RADAR_ADMIN_TOKEN）';
  if (hasToken) {
    const badge = document.createElement('span');
    badge.className = 'refresh-badge';
    badge.textContent = savedOnDisk ? '已保存' : '仅本次';
    summary.append(badge);
  }

  const form = document.createElement('form');
  form.className = 'refresh-token-form';
  const inp = document.createElement('input');
  inp.type = 'password';
  inp.id = 'admin-token-input';
  inp.className = 'refresh-token-input';
  inp.placeholder = hasToken ? '已填写令牌（输入新令牌可覆盖）' : '输入 RADAR_ADMIN_TOKEN';
  inp.autocomplete = 'off';

  const chkLabel = document.createElement('label');
  chkLabel.className = 'refresh-check';
  const chk = document.createElement('input');
  chk.type = 'checkbox';
  chk.checked = true;
  const chkTxt = document.createElement('span');
  chkTxt.textContent = '记住在本机浏览器';
  chkLabel.append(chk, chkTxt);

  const formActions = document.createElement('div');
  formActions.className = 'refresh-actions';
  const saveRunBtn = document.createElement('button');
  saveRunBtn.type = 'submit';
  saveRunBtn.className = 'refresh-action primary';
  saveRunBtn.dataset.refreshAction = 'srv-save';
  saveRunBtn.disabled = refreshBusy;
  saveRunBtn.textContent = '保存并开始采集';
  formActions.append(saveRunBtn);

  if (hasToken) {
    const clearBtn = document.createElement('button');
    clearBtn.type = 'button';
    clearBtn.className = 'refresh-action danger';
    clearBtn.textContent = '清除本机令牌';
    clearBtn.addEventListener('click', () => {
      sessionAdminToken = '';
      saveLocalToken(ADMIN_TOKEN_KEY, '', false);
      setRefreshFeedback('ok', '已清除本机保存的管理员令牌。');
      renderRefreshDialog();
    });
    formActions.append(clearBtn);
  }

  form.addEventListener('submit', async e => {
    e.preventDefault();
    const val = inp.value.trim();
    if (!val && !hasToken) {
      setRefreshFeedback('warn', '请输入 RADAR_ADMIN_TOKEN。');
      inp.focus();
      return;
    }
    const effective = val || getAdminToken();
    if (val) {
      sessionAdminToken = chk.checked ? '' : val;
      saveLocalToken(ADMIN_TOKEN_KEY, val, chk.checked);
      inp.value = '';
    }
    renderRefreshDialog();
    await triggerServerRefresh(effective);
  });

  form.append(inp, chkLabel, formActions);
  details.append(summary, form);
  body.replaceChildren(intro, actions, details);
}

function openRefreshDialog() {
  const statusDlg = el('status-dialog');
  if (statusDlg && statusDlg.open) statusDlg.close();
  renderRefreshDialog();
  const dlg = el('refresh-dialog');
  if (dlg && !dlg.open) dlg.showModal();
}

async function showStatus() {
  const diag = el('status-dialog');
  el('status-content').textContent = '读取中…';
  diag.showModal();
  try {
    const s = await api('/api/status');
    const srcs = s.sources || [];
    const okN = srcs.filter(x => x.ok).length;
    const failN = srcs.length - okN;
    el('status-summary').innerHTML = `
      <div class="stat-box"><strong>${s.total}</strong><span>去重总条目</span></div>
      <div class="stat-box"><strong>${okN}</strong><span>正常来源</span></div>
      <div class="stat-box"><strong>${failN}</strong><span>异常来源</span></div>
      <div class="stat-box"><strong>${escapeText(s.schedule_time || '08:00')}</strong><span>每日更新</span></div>`;
    el('status-content').innerHTML = srcs.map(x => {
      const cls = !x.ok ? 'fail' : (x.status_code === 'success_zero_new' ? 'zero' : 'ok');
      const label = !x.ok ? (x.status_code || '失败') : (x.status_code === 'success_zero_new' ? '无新增' : `+${x.inserted || 0}`);
      return `<div class="source">
        <div>
          <b>${escapeText(x.name)}</b>
          <small>${escapeText(x.kind || '')} · 候选 ${x.candidates ?? 0} · 去重 ${x.deduped ?? 0} · ${x.duration_ms ?? 0}ms · ${escapeText(formatShortTime(x.checked_at))}</small>
          ${x.error ? `<small class="err">${escapeText(x.error)}</small>` : ''}
        </div>
        <span class="status-label ${cls}">${escapeText(label)}</span>
      </div>`;
    }).join('') || '<p>暂无采集记录。</p>';
  } catch (e) {
    el('status-content').textContent = e.message;
  }
}

function setMobileFilter(open) {
  state.mobileFilterOpen = open;
  el('topbar-actions').classList.toggle('is-open', open);
  el('mobile-filter-toggle').setAttribute('aria-expanded', String(open));
}

let qTimer = 0;
el('q').addEventListener('input', e => {
  clearTimeout(qTimer);
  qTimer = setTimeout(() => { state.q = e.target.value; state.expandedId = null; state.offset = 0; state.items = []; renderNavigation(); load(false); }, 280);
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
  state.kind = e.target.value; state.bookmarks = false; state.expandedId = null; state.offset = 0; state.items = []; renderNavigation(); load(false);
});
el('category').addEventListener('change', e => {
  state.category = e.target.value; state.bookmarks = false; state.expandedId = null; state.offset = 0; state.items = []; renderNavigation(); load(false);
});
el('region').addEventListener('change', e => {
  state.region = e.target.value; state.bookmarks = false; state.expandedId = null; state.offset = 0; state.items = []; renderNavigation(); load(false);
});
el('sort').addEventListener('change', e => {
  state.sort = e.target.value; state.expandedId = null; state.offset = 0; state.items = []; load(false);
});
el('bookmarks-btn').addEventListener('click', () => {
  state.bookmarks = !state.bookmarks; state.expandedId = null; state.offset = 0; state.items = []; renderNavigation(); load(false);
});
el('reset-btn').addEventListener('click', resetAllFilters);
el('li-tree-toggle').addEventListener('click', () => { state.liExpanded = !state.liExpanded; renderNavigation(); });
el('more-btn').addEventListener('click', () => { state.offset += state.limit; load(true); });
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

try { applyTheme(localStorage.getItem(THEME_KEY) || 'light'); } catch { applyTheme('light'); }
(async () => {
  await loadHeaderAndCounts();
  await load(false);
})();
