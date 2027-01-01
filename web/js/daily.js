/** Human-friendly "每日新增" view module: date timeline, brief header, grouped reading, copy digest, and seen tracking. */
import { EVENT_TYPE_LABELS, ICON_CHECK, ICON_CHEVRON, ICON_COPY, KIND_ORDER, KIND_SHORT, REGION_LABELS, SEG_COLOR } from './constants.js';
import {
  api,
  countUnseenForItems,
  getMaxFetchedAt,
  saveDailyGroup,
  saveLastSeenAt,
  state,
} from './store.js';
import {
  bindRowEvents,
  categoryShort,
  kindLabel,
  kindShort,
  renderNavigation,
  resetAllFilters,
  rowMarkup,
  switchToAllArchive,
} from './render.js';
import {
  copyTextToClipboard,
  dedupeCapacity,
  displaySummary,
  el,
  escapeText,
  formatClockTime,
  formatDate,
  relativeDayLabel,
  safeUrl,
  shortMonthDay,
} from './utils.js';

const GROUP_INITIAL_LIMIT = 15;
const TIME_INITIAL_LIMIT = 30;
let onViewSwitch = null;

export function setDailyHandlers({ switchView } = {}) {
  if (typeof switchView === 'function') onViewSwitch = switchView;
}

function getFilteredDailyItems(items) {
  const q = state.q.trim().toLowerCase();
  const impSet = state.importance
    ? new Set(state.importance.split(',').map(x => x.trim().toUpperCase()).filter(Boolean))
    : null;
  const filtered = (items || []).filter(it => {
    if (state.kind && it.kind !== state.kind) return false;
    if (state.category) {
      const tags = Array.isArray(it.tech_tags) ? it.tech_tags : [it.primary_category];
      if (!tags.includes(state.category)) return false;
    }
    if (state.region && it.region !== state.region) return false;
    if (impSet && !impSet.has(String(it.importance_level || 'P2').toUpperCase())) return false;
    if (state.eventType && it.event_type !== state.eventType) return false;
    if (state.journalTier && it.journal_tier !== state.journalTier) return false;
    if (q) {
      const ents = Array.isArray(it.entities) ? it.entities.join(' ') : '';
      const hay = [it.title, it.summary, it.summary_zh, it.source, it.doc_number, it.doi, ents, it.price_info].map(x => String(x || '').toLowerCase());
      if (!hay.some(x => x.includes(q))) return false;
    }
    return true;
  });
  filtered.sort((a, b) => {
    if (state.sort === 'importance') {
      return (Number(b.importance_score) || 0) - (Number(a.importance_score) || 0)
        || String(b.published_at || '').localeCompare(String(a.published_at || ''))
        || String(b.fetched_at || '').localeCompare(String(a.fetched_at || ''));
    }
    if (state.sort === 'fetched') {
      return String(b.fetched_at || '').localeCompare(String(a.fetched_at || ''))
        || String(b.published_at || '').localeCompare(String(a.published_at || ''));
    }
    const av = a.date_quality === 'verified' && a.published_at ? 0 : 1;
    const bv = b.date_quality === 'verified' && b.published_at ? 0 : 1;
    if (av !== bv) return av - bv;
    return String(b.published_at || '').localeCompare(String(a.published_at || ''))
      || String(b.fetched_at || '').localeCompare(String(a.fetched_at || ''));
  });
  return filtered;
}

function briefItemBadges(it) {
  const rawTags = Array.isArray(it.tech_tags) && it.tech_tags.length
    ? it.tech_tags
    : [it.primary_category || it.category];
  const tagLabels = [...new Set(rawTags.filter(t => t && t !== 'general').map(t => categoryShort(t)))];
  if (it.solid_state_status === 'unverified') tagLabels.push('全固态未确认');
  const ents = Array.isArray(it.entities) ? it.entities.slice(0, 2) : [];
  const bits = [];
  if (tagLabels.length) bits.push(tagLabels.slice(0, 2).join('/'));
  if (ents.length) bits.push(ents.join('·'));
  if (it.price_info) bits.push(it.price_info);
  else {
    const cap = dedupeCapacity(it.capacity_info);
    if (cap) bits.push(cap);
  }
  return bits.length ? ` [${bits.join(' | ')}]` : '';
}

export function buildMarkdownBrief(dayMeta, items) {
  const todayKey = state.dailyData?.today_date || '';
  const rel = dayMeta ? relativeDayLabel(dayMeta.date, todayKey) : { label: '', weekday: '' };
  const p0n = items.filter(x => x.importance_level === 'P0').length;
  const p1n = items.filter(x => x.importance_level === 'P1').length;
  const sigNote = (p0n || p1n) ? `（重磅 ${p0n} · 重点 ${p1n}）` : '';
  const heading = dayMeta
    ? `【储能研究雷达 · ${dayMeta.date} ${rel.label} ${rel.weekday} 新增 ${items.length} 条${sigNote}】`
    : `【储能研究雷达 · 新增情报 ${items.length} 条${sigNote}】`;
  const lines = [heading];
  if (state.kind || state.category || state.region || state.importance || state.eventType || state.journalTier || state.q.trim()) {
    const f = [
      state.kind ? kindLabel(state.kind) : '',
      state.category ? categoryShort(state.category) : '',
      state.region ? (REGION_LABELS[state.region] || state.region) : '',
      state.importance ? '仅看重点(P0/P1)' : '',
      state.eventType ? (EVENT_TYPE_LABELS[state.eventType] || state.eventType) : '',
      state.journalTier === 'top' ? '顶刊突破' : '',
      state.q.trim() ? `关键词:${state.q.trim()}` : '',
    ].filter(Boolean).join(' / ');
    lines.push(`筛选：${f}`);
  }
  lines.push('');

  const topSignals = items
    .filter(x => x.importance_level === 'P0' || x.importance_level === 'P1')
    .sort((a, b) => (Number(b.importance_score) || 0) - (Number(a.importance_score) || 0)
      || String(b.published_at || '').localeCompare(String(a.published_at || '')))
    .slice(0, 5);
  if (topSignals.length) {
    lines.push('## 一、今日核心信号（Top 5）');
    topSignals.forEach((it, idx) => {
      const lvl = it.importance_level === 'P0' ? '重磅' : '重点';
      const dt = formatDate(it.published_at, it.published_precision, it.date_quality);
      const src = it.source || it.publisher || '';
      const meta = `${src}${dt && dt !== '日期未核实' ? ` · ${dt}` : ''}`;
      lines.push(`${idx + 1}. 【${lvl}·${kindShort(it.kind)}】${it.title}${briefItemBadges(it)}${meta ? `（${meta}）` : ''}`);
      const reasons = Array.isArray(it.importance_reasons) && it.importance_reasons.length ? it.importance_reasons.slice(0, 3).join(' / ') : '';
      const briefSum = displaySummary(it, 130);
      const subBits = [reasons, briefSum && briefSum !== String(it.title || '').trim() ? briefSum : ''].filter(Boolean);
      if (subBits.length) lines.push(`   ${subBits.join('｜')}`);
      if (it.url) lines.push(`   ${it.url}`);
    });
    lines.push('');
  }

  const execOrder = ['政策文件', '产业动态', '市场报告', '研究论文'];
  for (const kindId of execOrder) {
    const group = items.filter(it => it.kind === kindId);
    if (!group.length) continue;
    lines.push(`## ${kindLabel(kindId)}（${group.length}）`);
    for (const it of group.slice(0, 30)) {
      const dt = formatDate(it.published_at, it.published_precision, it.date_quality);
      const src = it.source || it.publisher || '';
      const meta = `${src}${dt && dt !== '日期未核实' ? ` · ${dt}` : ''}`;
      const prefix = it.importance_level === 'P0' ? '[重磅] ' : '';
      lines.push(`- ${prefix}${it.title}${briefItemBadges(it)}${meta ? `（${meta}）` : ''}`);
      const briefSum = displaySummary(it, 140);
      if (briefSum && briefSum !== String(it.title || '').trim()) {
        lines.push(`  摘要：${briefSum}`);
      }
      if (it.url) lines.push(`  ${it.url}`);
    }
    if (group.length > 30) lines.push(`- …其余 ${group.length - 30} 条请见页面`);
    lines.push('');
  }
  return lines.join('\n').trim();
}

export function updateViewSwitchUI() {
  const dailyBtn = el('view-daily-btn');
  const allBtn = el('view-all-btn');
  const dailyBadge = el('view-daily-badge');
  const allBadge = el('view-all-badge');
  if (dailyBtn) {
    const active = state.view === 'daily' && !state.bookmarks;
    dailyBtn.classList.toggle('active', active);
    dailyBtn.setAttribute('aria-pressed', String(active));
  }
  if (allBtn) {
    const active = state.view === 'all' && !state.bookmarks;
    allBtn.classList.toggle('active', active);
    allBtn.setAttribute('aria-pressed', String(active));
  }
  if (dailyBadge) {
    const d = state.dailyData;
    if (d?.today_count > 0) dailyBadge.textContent = `+${d.today_count}`;
    else if (d?.days?.[0]?.total > 0) dailyBadge.textContent = `+${d.days[0].total}`;
    else dailyBadge.textContent = '0';
  }
  if (allBadge) {
    const total = state.statusData?.total;
    allBadge.textContent = typeof total === 'number' ? total.toLocaleString('zh-CN') : '—';
  }
  const sbDaily = el('sidebar-daily-btn');
  if (sbDaily) {
    const active = state.view === 'daily' && !state.bookmarks;
    sbDaily.classList.toggle('active', active);
    const cnt = sbDaily.querySelector('.nav-count');
    if (cnt) {
      const d = state.dailyData;
      cnt.textContent = d?.today_count > 0 ? `今日 +${d.today_count}` : (d?.days?.[0] ? `+${d.days[0].total}` : '0');
    }
  }
}

export function renderDailyTeaser() {
  const teaser = el('daily-teaser');
  if (!teaser) return;
  const d = state.dailyData;
  if (state.view !== 'all' || state.bookmarks || !d || !Array.isArray(d.days) || !d.days.length) {
    teaser.hidden = true;
    return;
  }
  const isToday = d.today_count > 0;
  const refDay = isToday ? d.days.find(x => x.date === d.today_date) : d.days[0];
  if (!refDay || !refDay.total) {
    teaser.hidden = true;
    return;
  }
  const parts = KIND_ORDER
    .map(k => ({ k, n: refDay.by_kind?.[k] || 0 }))
    .filter(x => x.n > 0)
    .map(x => `${KIND_SHORT[x.k]} ${x.n}`);
  const title = isToday ? `今日新增 +${refDay.total}` : `最近新增（${shortMonthDay(refDay.date)}）+${refDay.total}`;
  teaser.hidden = false;
  teaser.replaceChildren();
  const info = document.createElement('span');
  info.className = 'daily-teaser-copy';
  const strong = document.createElement('strong');
  strong.textContent = title;
  const meta = document.createElement('span');
  meta.textContent = parts.join(' · ');
  info.append(strong, meta);

  const cta = document.createElement('button');
  cta.type = 'button';
  cta.className = 'daily-teaser-btn';
  cta.textContent = '查看每日简报 →';
  cta.addEventListener('click', () => {
    state.dailySelectedDate = refDay.date;
    if (onViewSwitch) onViewSwitch('daily');
  });
  teaser.append(info, cta);
}

export async function loadDailyDigest(dateOverride = null, { force = false } = {}) {
  const targetDate = dateOverride !== null ? dateOverride : state.dailySelectedDate;
  state.dailyLoading = true;
  if (state.view === 'daily') renderDailyView();
  try {
    if (targetDate === 'all') {
      const meta = await api('/api/daily?include_items=0&days=60', { force });
      state.dailyData = meta;
      // Default: expand only the newest day so older backfill doesn't bury fresh additions
      if (meta.days?.length && !Object.keys(state.dailyExpandedDays).length) {
        state.dailyExpandedDays[meta.days[0].date] = true;
      }
      // Ensure expanded days have their items fetched
      const expandedKeys = (meta.days || []).map(x => x.date).filter(dk => state.dailyExpandedDays[dk]);
      await Promise.all(expandedKeys.map(async dk => {
        if (force || !state.dailyAllItemsByDate[dk]) {
          const dayResp = await api(`/api/daily?date=${encodeURIComponent(dk)}`, { force });
          state.dailyAllItemsByDate[dk] = dayResp.items || [];
        }
      }));
    } else {
      const q = targetDate ? `?date=${encodeURIComponent(targetDate)}&days=60` : '?days=60';
      const data = await api('/api/daily' + q, { force });
      state.dailyData = data;
      const resolved = data.selected_date || data.latest_date || data.days?.[0]?.date || '';
      state.dailySelectedDate = resolved;
      state.dailyItems = data.items || [];
      if (resolved) state.dailyAllItemsByDate[resolved] = state.dailyItems;
    }
    updateViewSwitchUI();
    renderDailyTeaser();
    if (state.view === 'daily') renderDailyView();
    return true;
  } catch (e) {
    renderTopSignals([], []);
    const container = el('daily-content');
    if (container && state.view === 'daily') {
      const box = document.createElement('div');
      box.className = 'empty';
      box.innerHTML = `<strong>读取每日新增失败</strong>${escapeText(e.message || '网络异常')}`;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'empty-action';
      btn.textContent = '重新加载';
      btn.addEventListener('click', () => loadDailyDigest(targetDate || null, { force: true }));
      box.append(document.createElement('br'), btn);
      container.replaceChildren(box);
    }
    return false;
  } finally {
    state.dailyLoading = false;
  }
}

async function selectDailyDate(dateKey) {
  state.dailySelectedDate = dateKey;
  state.dailyKindLimits = {};
  state.expandedId = null;
  if (dateKey === 'all') {
    const first = state.dailyData?.days?.[0]?.date;
    if (first && !Object.keys(state.dailyExpandedDays).length) state.dailyExpandedDays[first] = true;
    await loadDailyDigest('all');
  } else {
    await loadDailyDigest(dateKey);
  }
}

function renderDateStrip() {
  const strip = el('daily-date-strip');
  if (!strip) return;
  const d = state.dailyData;
  const days = d?.days || [];
  const todayKey = d?.today_date || '';
  if (!days.length) {
    strip.replaceChildren();
    return;
  }

  const makeChip = (dateKey, labelTop, countNum, subText = '') => {
    const active = state.dailySelectedDate === dateKey;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `date-chip${active ? ' active' : ''}`;
    btn.setAttribute('aria-pressed', String(active));
    const lbl = document.createElement('span');
    lbl.className = 'date-chip-label';
    lbl.textContent = labelTop;
    btn.append(lbl);
    if (subText) {
      const sub = document.createElement('span');
      sub.className = 'date-chip-sub';
      sub.textContent = subText;
      btn.append(sub);
    }
    if (typeof countNum === 'number') {
      const cnt = document.createElement('span');
      cnt.className = 'date-chip-count';
      cnt.textContent = `+${countNum}`;
      btn.append(cnt);
    }
    btn.addEventListener('click', () => selectDailyDate(dateKey));
    return btn;
  };

  const chips = [];
  if (d.today_count === 0 && todayKey) {
    const emptyToday = document.createElement('span');
    emptyToday.className = 'date-chip is-empty';
    emptyToday.textContent = `今天 ${shortMonthDay(todayKey)} · 暂未新增`;
    chips.push(emptyToday);
  }
  for (const day of days.slice(0, 14)) {
    const rel = relativeDayLabel(day.date, todayKey);
    const labelTop = rel.label === '今天' || rel.label === '昨天' || rel.label === '前天'
      ? rel.label
      : rel.label;
    const subText = rel.label === '今天' || rel.label === '昨天' || rel.label === '前天'
      ? shortMonthDay(day.date)
      : rel.weekday;
    chips.push(makeChip(day.date, labelTop, day.total, subText));
  }
  if (days.length > 1) {
    chips.push(makeChip('all', '按天浏览', null, `${days.length} 天`));
  }
  strip.replaceChildren(...chips);
}

function renderDailyBriefHeader(dayMeta, filteredItems, rawItems) {
  const brief = el('daily-brief');
  if (!brief) return;
  const d = state.dailyData;
  if (!dayMeta && state.dailySelectedDate !== 'all') {
    brief.hidden = true;
    return;
  }
  brief.hidden = false;
  brief.replaceChildren();

  const top = document.createElement('div');
  top.className = 'daily-brief-top';

  const headingWrap = document.createElement('div');
  headingWrap.className = 'daily-brief-title';

  if (state.dailySelectedDate === 'all') {
    const h = document.createElement('h2');
    h.textContent = '每日收录时间轴';
    const meta = document.createElement('p');
    meta.className = 'daily-brief-meta';
    meta.textContent = `共 ${d?.days?.length || 0} 个收录日期 · 最新一天默认展开，点击其他日期即可展开查阅`;
    headingWrap.append(h, meta);
  } else {
    const rel = relativeDayLabel(dayMeta.date, d?.today_date || '');
    const h = document.createElement('h2');
    h.textContent = `${dayMeta.date} · ${rel.label} ${rel.weekday}`;
    const totalBadge = document.createElement('span');
    totalBadge.className = 'daily-total-pill';
    totalBadge.textContent = `+${dayMeta.total} 条`;
    h.append(' ', totalBadge);

    const metaParts = [];
    if (d?.today_count === 0 && dayMeta.date === d?.latest_date) {
      metaParts.push('今日暂未采集，已自动展示最近更新');
    }
    if (dayMeta.latest_fetched_at) {
      metaParts.push(`收录于 ${formatClockTime(dayMeta.latest_fetched_at)}`);
    }
    if (dayMeta.last_run && dayMeta.last_run.attempted) {
      metaParts.push(`来源 ${dayMeta.last_run.succeeded}/${dayMeta.last_run.attempted} 正常`);
    }
    const unseen = countUnseenForItems(rawItems);
    if (unseen > 0) metaParts.push(`含 ${unseen} 条未读`);

    const meta = document.createElement('p');
    meta.className = 'daily-brief-meta';
    meta.textContent = metaParts.join(' · ') || '按收录时间（北京时间）汇总';
    headingWrap.append(h, meta);
  }

  const actions = document.createElement('div');
  actions.className = 'daily-brief-actions';

  if (state.dailySelectedDate !== 'all') {
    const unseen = countUnseenForItems(rawItems);
    if (unseen > 0) {
      const readBtn = document.createElement('button');
      readBtn.type = 'button';
      readBtn.className = 'brief-btn';
      readBtn.innerHTML = `${ICON_CHECK}<span>标记已读</span>`;
      readBtn.addEventListener('click', () => {
        saveLastSeenAt(getMaxFetchedAt(rawItems));
        renderDailyView();
      });
      actions.append(readBtn);
    }

    const modeToggle = document.createElement('div');
    modeToggle.className = 'seg-mini';
    modeToggle.setAttribute('role', 'group');
    modeToggle.setAttribute('aria-label', '分组方式');
    for (const [m, lbl] of [['kind', '按板块'], ['time', '按时间']]) {
      const b = document.createElement('button');
      b.type = 'button';
      const active = state.dailyGroupMode === m;
      b.className = active ? 'active' : '';
      b.setAttribute('aria-pressed', String(active));
      b.textContent = lbl;
      b.addEventListener('click', () => {
        state.dailyGroupMode = m;
        saveDailyGroup(m);
        renderDailyView();
      });
      modeToggle.append(b);
    }
    actions.append(modeToggle);

    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'brief-btn accent';
    copyBtn.innerHTML = `${ICON_COPY}<span>复制简报</span>`;
    copyBtn.addEventListener('click', async () => {
      try {
        await copyTextToClipboard(buildMarkdownBrief(dayMeta, filteredItems));
        copyBtn.innerHTML = `${ICON_CHECK}<span>已复制</span>`;
        setTimeout(() => { copyBtn.innerHTML = `${ICON_COPY}<span>复制简报</span>`; }, 1800);
      } catch {
        copyBtn.textContent = '复制失败';
      }
    });
    actions.append(copyBtn);
  }

  top.append(headingWrap, actions);
  brief.append(top);

  // Quick kind breakdown pills & executive signal filters for the selected single day
  if (state.dailySelectedDate !== 'all' && dayMeta) {
    const kindRow = document.createElement('div');
    kindRow.className = 'daily-kind-pills';
    const allPill = document.createElement('button');
    allPill.type = 'button';
    allPill.className = `daily-kind-pill${!state.kind ? ' active' : ''}`;
    allPill.textContent = `全部 ${dayMeta.total}`;
    allPill.addEventListener('click', () => {
      state.kind = '';
      renderNavigation();
      renderDailyView();
    });
    kindRow.append(allPill);

    for (const kId of KIND_ORDER) {
      const n = dayMeta.by_kind?.[kId] || 0;
      const pill = document.createElement('button');
      pill.type = 'button';
      pill.className = `daily-kind-pill${state.kind === kId ? ' active' : ''}${n === 0 ? ' is-zero' : ''}`;
      pill.innerHTML = `<span class="share-swatch" style="background:${SEG_COLOR[kId] || 'var(--ink-3)'}"></span><span>${escapeText(KIND_SHORT[kId])}</span><strong>+${n}</strong>`;
      pill.addEventListener('click', () => {
        state.kind = state.kind === kId ? '' : kId;
        renderNavigation();
        renderDailyView();
      });
      kindRow.append(pill);
    }
    brief.append(kindRow);

    const p0p1Count = rawItems.filter(x => x.importance_level === 'P0' || x.importance_level === 'P1').length;
    const tenderCount = rawItems.filter(x => x.event_type === 'bidding_price').length;
    const dealCount = rawItems.filter(x => x.event_type === 'order_contract').length;
    const safetyCount = rawItems.filter(x => x.event_type === 'safety_incident').length;
    const capitalCount = rawItems.filter(x => x.event_type === 'capital_earnings').length;
    const consultCount = rawItems.filter(x => x.event_type === 'consultation').length;
    const topJournalCount = rawItems.filter(x => x.journal_tier === 'top').length;

    const signalDefs = [
      { key: 'importance', val: 'P0,P1', label: '仅看重点 (P0/P1)', count: p0p1Count },
      { key: 'eventType', val: 'consultation', label: '征求意见', count: consultCount },
      { key: 'eventType', val: 'bidding_price', label: '招中标/报价', count: tenderCount },
      { key: 'eventType', val: 'order_contract', label: '大单/签约', count: dealCount },
      { key: 'eventType', val: 'safety_incident', label: '安全警示', count: safetyCount },
      { key: 'eventType', val: 'capital_earnings', label: '资本/财报', count: capitalCount },
      { key: 'journalTier', val: 'top', label: '顶刊突破', count: topJournalCount },
    ];
    const sigRow = document.createElement('div');
    sigRow.className = 'daily-signal-pills';
    sigRow.setAttribute('aria-label', '高价值信号快捷筛选');
    for (const def of signalDefs) {
      const active = state[def.key] === def.val;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `signal-pill${active ? ' active' : ''}${def.count === 0 ? ' is-zero' : ''}`;
      btn.setAttribute('aria-pressed', String(active));
      btn.innerHTML = `<span>${escapeText(def.label)}</span><strong>${def.count}</strong>`;
      btn.addEventListener('click', () => {
        state[def.key] = active ? '' : def.val;
        renderNavigation();
        renderDailyView();
      });
      sigRow.append(btn);
    }
    brief.append(sigRow);
  }
}

function renderTopSignals(filteredItems, rawItems) {
  const box = el('daily-top-signals');
  if (!box) return;
  if (state.dailySelectedDate === 'all' || !rawItems.length) {
    box.hidden = true;
    box.replaceChildren();
    return;
  }
  const sourcePool = filteredItems.length ? filteredItems : rawItems;
  const topList = sourcePool
    .filter(x => x.importance_level === 'P0' || x.importance_level === 'P1')
    .sort((a, b) => (Number(b.importance_score) || 0) - (Number(a.importance_score) || 0)
      || String(b.published_at || '').localeCompare(String(a.published_at || '')))
    .slice(0, 5);
  if (!topList.length) {
    box.hidden = true;
    box.replaceChildren();
    return;
  }
  const p0Total = sourcePool.filter(x => x.importance_level === 'P0').length;
  const p1Total = sourcePool.filter(x => x.importance_level === 'P1').length;

  box.hidden = false;
  box.innerHTML = `
    <div class="top-signals-head">
      <div class="top-signals-title">
        <strong>今日必读重点</strong>
        <span class="top-signals-sub">按权威度、政策状态、报价/规模与安全影响自动排序 · 重磅 ${p0Total} · 重点 ${p1Total}</span>
      </div>
      <button type="button" class="top-signals-filter" id="top-signals-only-btn">
        ${state.importance === 'P0,P1' ? '显示当日全部' : '仅看重点列表'}
      </button>
    </div>
    <ol class="top-signals-list">
      ${topList.map((it, i) => {
        const isP0 = it.importance_level === 'P0';
        const reg = it.region && it.region !== 'INTL' ? (REGION_LABELS[it.region] || it.region) : '';
        const reasons = Array.isArray(it.importance_reasons) ? it.importance_reasons.slice(0, 3) : [];
        const sum = displaySummary(it, 120);
        const showSum = sum && sum !== String(it.title || '').trim();
        const metaBits = [
          kindShort(it.kind),
          reg,
          it.source || it.publisher || '',
          it.price_info || dedupeCapacity(it.capacity_info) || '',
        ].filter(Boolean);
        return `<li class="top-signal-item">
          <span class="top-signal-rank">${i + 1}</span>
          <div class="top-signal-body">
            <div class="top-signal-line">
              <span class="meta-flag ${isP0 ? 'p0' : 'ok'}">${isP0 ? '重磅' : '重点'}</span>
              <a class="top-signal-link" href="${escapeText(safeUrl(it.url))}" target="_blank" rel="noopener noreferrer">${escapeText(it.title)}</a>
            </div>
            <div class="top-signal-meta">
              <span>${escapeText(metaBits.join(' · '))}</span>
              ${reasons.map(r => `<span class="signal-reason">${escapeText(r)}</span>`).join('')}
            </div>
            ${showSum ? `<p class="top-signal-summary">${escapeText(sum)}</p>` : ''}
          </div>
        </li>`;
      }).join('')}
    </ol>`;

  const onlyBtn = el('top-signals-only-btn');
  if (onlyBtn) {
    onlyBtn.addEventListener('click', () => {
      state.importance = state.importance === 'P0,P1' ? '' : 'P0,P1';
      renderNavigation();
      renderDailyView();
    });
  }
}

function renderGroupedItems(container, items, groupPrefix, rerender) {
  const sections = [];
  for (const kindId of KIND_ORDER) {
    const group = items.filter(it => it.kind === kindId);
    if (!group.length) continue;
    const key = `${groupPrefix}:${kindId}`;
    const collapsed = Boolean(state.dailyCollapsedKinds[key]);
    const limit = state.dailyKindLimits[key] || GROUP_INITIAL_LIMIT;
    const visible = group.slice(0, limit);
    const remain = group.length - visible.length;

    const sec = document.createElement('section');
    sec.className = 'daily-section';

    const hdr = document.createElement('button');
    hdr.type = 'button';
    hdr.className = 'daily-section-head';
    hdr.setAttribute('aria-expanded', String(!collapsed));
    hdr.innerHTML = `<span class="daily-section-left"><span class="share-swatch" style="background:${SEG_COLOR[kindId] || 'var(--ink-3)'}"></span><strong>${escapeText(kindLabel(kindId))}</strong><span class="daily-section-count">${group.length} 条</span></span><span class="chevron${collapsed ? ' collapsed' : ''}" aria-hidden="true">${ICON_CHEVRON}</span>`;
    hdr.addEventListener('click', () => {
      state.dailyCollapsedKinds[key] = !collapsed;
      rerender();
    });
    sec.append(hdr);

    if (!collapsed) {
      const list = document.createElement('div');
      list.className = 'ledger daily-ledger';
      list.innerHTML = visible.map(it => rowMarkup(it)).join('');
      sec.append(list);

      if (remain > 0) {
        const more = document.createElement('button');
        more.type = 'button';
        more.className = 'daily-more-inline';
        more.textContent = `展开其余 ${remain} 条${kindShort(kindId)}`;
        more.addEventListener('click', () => {
          state.dailyKindLimits[key] = limit + 30;
          rerender();
        });
        sec.append(more);
      }
    }
    sections.push(sec);
  }
  container.replaceChildren(...sections);
}

function renderEmptyFiltered(container, rawCount) {
  const empty = document.createElement('div');
  empty.className = 'empty';
  empty.innerHTML = `<strong>当日无匹配结果</strong>该日共收录 ${rawCount} 条，当前筛选条件暂无匹配。`;
  const actions = document.createElement('div');
  actions.className = 'empty-actions-row';
  const clearBtn = document.createElement('button');
  clearBtn.type = 'button';
  clearBtn.className = 'empty-action';
  clearBtn.textContent = `清除筛选看当日全部（${rawCount}）`;
  clearBtn.addEventListener('click', resetAllFilters);

  const archiveBtn = document.createElement('button');
  archiveBtn.type = 'button';
  archiveBtn.className = 'empty-action secondary';
  archiveBtn.textContent = '在全部情报中查看此筛选';
  archiveBtn.addEventListener('click', switchToAllArchive);
  actions.append(clearBtn, archiveBtn);
  empty.append(actions);
  container.replaceChildren(empty);
}

export function renderDailyView(focusId = null) {
  const container = el('daily-content');
  if (!container) return;
  updateViewSwitchUI();
  renderDateStrip();

  if (state.dailyLoading && !state.dailyData) {
    renderTopSignals([], []);
    container.innerHTML = '<div class="empty">正在汇总每日新增情报…</div>';
    return;
  }
  const d = state.dailyData;
  const days = d?.days || [];
  if (!days.length) {
    renderTopSignals([], []);
    el('results-count').textContent = '0 条新增';
    container.innerHTML = '<div class="empty"><strong>暂无收录记录</strong>点击右上角“手动刷新”执行一次数据采集。</div>';
    return;
  }

  // Multi-day accordion timeline mode
  if (state.dailySelectedDate === 'all') {
    renderDailyBriefHeader(null, [], []);
    renderTopSignals([], []);
    el('results-count').textContent = `${days.length} 个收录日期`;
    const wraps = [];
    for (const dayMeta of days) {
      const expanded = Boolean(state.dailyExpandedDays[dayMeta.date]);
      const rel = relativeDayLabel(dayMeta.date, d.today_date || '');
      const card = document.createElement('section');
      card.className = `day-accordion${expanded ? ' is-open' : ''}`;

      const hdr = document.createElement('button');
      hdr.type = 'button';
      hdr.className = 'day-accordion-head';
      hdr.setAttribute('aria-expanded', String(expanded));
      const kindSummary = KIND_ORDER
        .map(k => ({ k, n: dayMeta.by_kind?.[k] || 0 }))
        .filter(x => x.n > 0)
        .map(x => `${KIND_SHORT[x.k]} ${x.n}`)
        .join(' · ');
      hdr.innerHTML = `
        <span class="day-acc-left">
          <strong class="day-acc-date">${escapeText(dayMeta.date)}</strong>
          <span class="day-acc-rel">${escapeText(rel.label)} ${escapeText(rel.weekday)}</span>
          <span class="daily-total-pill">+${dayMeta.total}</span>
        </span>
        <span class="day-acc-right">
          <span class="day-acc-kinds">${escapeText(kindSummary)}</span>
          <span class="chevron${expanded ? '' : ' collapsed'}" aria-hidden="true">${ICON_CHEVRON}</span>
        </span>`;
      hdr.addEventListener('click', async () => {
        state.dailyExpandedDays[dayMeta.date] = !expanded;
        if (!expanded && !state.dailyAllItemsByDate[dayMeta.date]) {
          hdr.disabled = true;
          try {
            const resp = await api(`/api/daily?date=${encodeURIComponent(dayMeta.date)}`);
            state.dailyAllItemsByDate[dayMeta.date] = resp.items || [];
          } catch {
            state.dailyExpandedDays[dayMeta.date] = false;
            delete state.dailyAllItemsByDate[dayMeta.date];
            el('results-count').textContent = '历史日期加载失败，请重试';
          } finally {
            hdr.disabled = false;
          }
        }
        renderDailyView();
      });
      card.append(hdr);

      if (expanded) {
        const inner = document.createElement('div');
        inner.className = 'day-accordion-body';
        const raw = state.dailyAllItemsByDate[dayMeta.date];
        if (!raw) {
          inner.innerHTML = '<div class="empty">加载中…</div>';
        } else {
          const filtered = getFilteredDailyItems(raw);
          if (!filtered.length) {
            inner.innerHTML = '<div class="empty">当前筛选下该日无新增条目。</div>';
          } else {
            renderGroupedItems(inner, filtered, dayMeta.date, renderDailyView);
            bindRowEvents(inner, renderDailyView, focusId);
          }
        }
        card.append(inner);
      }
      wraps.push(card);
    }
    container.replaceChildren(...wraps);
    return;
  }

  // Single-day brief mode
  const dayMeta = days.find(x => x.date === state.dailySelectedDate) || days[0];
  const rawItems = state.dailyAllItemsByDate[dayMeta.date] || [];
  const filtered = getFilteredDailyItems(rawItems);
  renderDailyBriefHeader(dayMeta, filtered, rawItems);
  renderTopSignals(filtered, rawItems);
  const foldedCount = Math.max(0, (dayMeta.total || 0) - rawItems.length);
  if (filtered.length === rawItems.length) {
    el('results-count').textContent = foldedCount > 0
      ? `当日新增 ${dayMeta.total} 条（已合并 ${foldedCount} 篇关联报道）`
      : `当日新增 ${dayMeta.total} 条`;
  } else {
    el('results-count').textContent = `匹配 ${filtered.length} / ${rawItems.length} 条`;
  }

  if (state.dailyLoading && !rawItems.length) {
    container.innerHTML = '<div class="empty">正在读取当日新增条目…</div>';
    return;
  }
  if (!filtered.length) {
    renderEmptyFiltered(container, rawItems.length);
    return;
  }

  if (state.dailyGroupMode === 'kind') {
    renderGroupedItems(container, filtered, dayMeta.date, renderDailyView);
    bindRowEvents(container, renderDailyView, focusId);
  } else {
    const tKey = `${dayMeta.date}:time`;
    const limit = state.dailyKindLimits[tKey] || TIME_INITIAL_LIMIT;
    const visible = filtered.slice(0, limit);
    const remain = filtered.length - visible.length;
    const ledger = document.createElement('div');
    ledger.className = 'ledger';
    ledger.innerHTML = visible.map(it => rowMarkup(it)).join('');
    container.replaceChildren(ledger);
    if (remain > 0) {
      const more = document.createElement('button');
      more.type = 'button';
      more.className = 'more-btn';
      more.textContent = `展开其余 ${remain} 条`;
      more.addEventListener('click', () => {
        state.dailyKindLimits[tKey] = limit + 40;
        renderDailyView();
      });
      container.append(more);
    }
    bindRowEvents(container, renderDailyView, focusId);
  }
}
