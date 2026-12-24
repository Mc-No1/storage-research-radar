/** Core rendering: theme, navigation, share strip, item rows, inline detail drawers, and full archive loader. */
import {
  ICON_BOOKMARK,
  ICON_BOOKMARK_FILL,
  ICON_CLOSE,
  ICON_KIND,
  ICON_MOON,
  ICON_SUN,
  KIND_SHORT,
  SEG_COLOR,
  TECH_SHORT,
  THEME_KEY,
} from './constants.js';
import { api, getBookmarks, isItemNew, saveBookmarks, state } from './store.js';
import { cleanSummary, dedupeCapacity, displaySummary, el, escapeText, formatDate, formatShortTime, safeUrl } from './utils.js';

let activeReloader = () => load(false);
let viewSwitchFn = null;

export function setActiveReloader(fn) {
  if (typeof fn === 'function') activeReloader = fn;
}

export function setViewSwitchFn(fn) {
  if (typeof fn === 'function') viewSwitchFn = fn;
}

export const categoryName = id => state.categories.find(c => c.id === id)?.name || id || '综合储能';
export const categoryShort = id => TECH_SHORT[id] || categoryName(id);
export const kindLabel = id => state.kinds.find(k => k.id === id)?.name || id || '全部资讯';
export const kindShort = id => KIND_SHORT[id] || kindLabel(id);

export function applyTheme(theme) {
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

export function resetAllFilters() {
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
  activeReloader();
}

export function countForKind(kindId) {
  if (!state.category) {
    return kindId ? (state.kinds.find(k => k.id === kindId)?.count ?? 0) : (state.statusData?.total ?? 0);
  }
  const map = state.byKindByTech[state.category] || {};
  if (!kindId) return Object.values(map).reduce((a, b) => a + b, 0);
  return map[kindId] || 0;
}

export function countForTech(techId) {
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
    activeReloader();
  });
  return b;
}

export function renderShareStrip() {
  const strip = el('share-strip');
  const track = el('share-track');
  if (!strip || !track) return;
  const allCount = countForKind('');
  const denom = Math.max(1, allCount);

  const items = [
    { id: '', label: '全部', short: '全部', n: allCount, showPct: false, swatch: '' },
    ...state.kinds.map(k => ({
      id: k.id,
      label: k.name,
      short: KIND_SHORT[k.id] || k.name,
      n: countForKind(k.id),
      showPct: true,
      swatch: SEG_COLOR[k.id] || 'var(--ink-3)',
    })),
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
      activeReloader();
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

export function renderNavigation() {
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
  else if (state.view === 'daily') {
    if (state.kind && state.category) el('page-title').textContent = `每日新增 · ${kindShort(state.kind)} · ${categoryShort(state.category)}`;
    else if (state.kind) el('page-title').textContent = `每日新增 · ${kindShort(state.kind)}`;
    else if (state.category) el('page-title').textContent = `每日新增 · ${categoryShort(state.category)}`;
    else el('page-title').textContent = '每日新增';
  } else if (state.kind && state.category) el('page-title').textContent = `${kindShort(state.kind)} · ${categoryShort(state.category)}`;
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
      activeReloader();
    });
    af.append(btn);
  }
}

export function renderHealthBanner() {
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

export function rowMarkup(item, { showNewBadge = true } = {}) {
  const saved = getBookmarks().includes(item.id);
  const isOpen = state.expandedId === item.id;
  const isFresh = showNewBadge && isItemNew(item);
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
  if (isFresh) flags.push('<span class="meta-flag new" title="上次查看后或最新批次新增">新</span>');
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

  const shortSum = displaySummary(item, 160);
  const fullSum = displaySummary(item, 900);
  const origSum = item.summary_zh && item.summary && item.summary.trim() !== item.summary_zh.trim()
    ? cleanSummary(item.summary, 900)
    : '';
  const detailId = `detail-${escapeText(item.id)}`;
  const allTechNames = tags.filter(Boolean).map(t => categoryName(t)).join('、') || '综合储能';
  const dateStatusLabel = dateUnverified ? '未核实' : (item.published_precision === 'day' ? '已核验（日）' : item.published_precision === 'month' ? '已核验（月）' : '已核验（年）');

  const extraFacts = [];
  if (item.doc_number) extraFacts.push(`<div><dt>发文字号</dt><dd>${escapeText(item.doc_number)}</dd></div>`);
  if (cap) extraFacts.push(`<div><dt>涉及规模</dt><dd>${escapeText(cap)}</dd></div>`);
  if (item.solid_state_status === 'unverified') extraFacts.push(`<div><dt>固态确认状态</dt><dd>待核验（原文未明确全固态）</dd></div>`);
  if (item.fetched_at) extraFacts.push(`<div><dt>收录时间</dt><dd>${escapeText(formatShortTime(item.fetched_at))}</dd></div>`);

  return `<article class="row${isOpen ? ' is-open' : ''}${isFresh ? ' is-new' : ''}">
    <div class="row-main">
      <div class="row-head-mobile">
        <div class="row-date${dateUnverified ? ' unverified' : ''}">${isFresh ? '<span class="new-dot" aria-label="新增"></span>' : ''}${escapeText(dateText)}</div>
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
      ${origSum ? `<details class="detail-orig"><summary>查看英文原摘要（上方为自动译文）</summary><p>${escapeText(origSum)}</p></details>` : ''}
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

export function bindRowEvents(container, rerender, focusId = null) {
  for (const btn of container.querySelectorAll('[data-expand]')) {
    btn.addEventListener('click', () => {
      const id = btn.dataset.expand;
      state.expandedId = state.expandedId === id ? null : id;
      rerender(id);
    });
  }
  for (const btn of container.querySelectorAll('[data-collapse]')) {
    btn.addEventListener('click', () => {
      const id = btn.dataset.collapse;
      state.expandedId = null;
      rerender(id);
    });
  }
  for (const btn of container.querySelectorAll('[data-save]')) {
    btn.addEventListener('click', () => {
      const id = btn.dataset.save;
      let ids = getBookmarks();
      ids = ids.includes(id) ? ids.filter(x => x !== id) : [...ids, id];
      saveBookmarks(ids);
      if (state.bookmarks) {
        state.offset = 0;
        activeReloader();
      } else {
        rerender();
      }
    });
  }
  if (focusId) {
    const target = container.querySelector(`[data-expand="${CSS.escape(focusId)}"]`);
    if (target) target.focus();
  }
}

export function renderCards(focusId = null) {
  const container = el('cards');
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
    container.replaceChildren(empty);
  } else {
    container.innerHTML = items.map(it => rowMarkup(it)).join('');
  }
  el('more-btn').hidden = state.view !== 'all' || state.bookmarks || state.items.length >= state.total;
  bindRowEvents(container, renderCards, focusId);
}

export async function load(append = false) {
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

export function updateMetaTimestamps(onMetaUpdated = null) {
  const s = state.statusData;
  if (!s) return;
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
  if (typeof onMetaUpdated === 'function') onMetaUpdated();
}

export async function loadHeaderAndCounts(onMetaUpdated = null) {
  try {
    const [s, c] = await Promise.all([api('/api/status'), api('/api/categories')]);
    state.statusData = s;
    state.categories = c.categories || [];
    state.kinds = c.kinds || [];
    state.byTechByKind = c.by_tech_by_kind || {};
    state.byKindByTech = c.by_kind_by_tech || {};
    state.policyStatuses = c.policy_statuses || {};
    state.projectStages = c.project_stages || {};
    updateMetaTimestamps(onMetaUpdated);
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

export function switchToAllArchive() {
  if (viewSwitchFn) viewSwitchFn('all');
}
