'use strict';

const BOOKMARK_KEY = 'storage_radar_bookmarks_v2';
const LEGACY_BOOKMARK_KEY = 'storage_radar_bookmarks_v1';
const THEME_KEY = 'storage_radar_theme_v1';
const STATIC_MODE = document.querySelector('meta[name="radar-mode"]')?.content === 'static';
let staticStore = null;
let staticStorePromise = null;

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
  staticStorePromise = Promise.all([
    fetch('./data/status.json' + bust),
    fetch('./data/categories.json' + bust),
    fetch('./data/items.json' + bust),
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
  }).catch(err => {
    staticStorePromise = null;
    throw err;
  });
  return staticStorePromise;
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
  } catch (e) {
    el('cards').innerHTML = `<div class="empty"><strong>读取失败</strong>${escapeText(e.message)}</div>`;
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
    el('last-success').textContent = s.static_mode
      ? `静态快照 · 更新于 ${formatShortTime(s.exported_at || s.last_success_at)}`
      : `最近更新 ${formatShortTime(s.last_success_at)}`;
    const schedNote = document.querySelector('.health-copy small');
    if (schedNote) {
      schedNote.textContent = s.static_mode
        ? `Pages 快照 · ${s.schedule_time || '08:00'} 更新`
        : `每日 ${s.schedule_time || '08:00'} 更新`;
    }
    el('last-attempt').textContent = `最近尝试 ${formatShortTime(s.last_run?.ended_at || s.last_run?.started_at)} · 上次成功 ${formatShortTime(s.last_success_at)}`;
    el('kind').replaceChildren(new Option('全部板块', ''), ...state.kinds.map(k => new Option(k.name, k.id)));
    el('category').replaceChildren(new Option('全部技术', ''), ...state.categories.map(x => new Option(`${x.parent} / ${x.name}`, x.id)));
    renderNavigation();
    renderHealthBanner();
  } catch {
    el('last-success').textContent = '状态不可用';
  }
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
el('refresh-btn').addEventListener('click', async () => {
  state.offset = 0;
  if (STATIC_MODE) { staticStore = null; staticStorePromise = null; }
  await loadHeaderAndCounts();
  await load(false);
});
el('theme-btn').addEventListener('click', () => {
  const cur = document.documentElement.getAttribute('data-theme') || 'light';
  applyTheme(cur === 'dark' ? 'light' : 'dark');
});

try { applyTheme(localStorage.getItem(THEME_KEY) || 'light'); } catch { applyTheme('light'); }
(async () => {
  await loadHeaderAndCounts();
  await load(false);
})();
