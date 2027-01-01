/** Status monitor dialog and dual-mode manual refresh dialog (GitHub Pages + dynamic server). */
import { ADMIN_TOKEN_KEY, GH_TOKEN_KEY, STATIC_MODE } from './constants.js';
import { loadDailyDigest } from './daily.js';
import { load, loadHeaderAndCounts } from './render.js';
import {
  api,
  getAdminToken,
  getGhToken,
  getLocalToken,
  loadStaticStore,
  saveLocalToken,
  setSessionAdminToken,
  setSessionGhToken,
  state,
} from './store.js';
import { el, escapeText, formatShortTime, safeUrl } from './utils.js';

let refreshBusy = false;
let activeRefreshPollTimer = 0;

export function updateRefreshDialogMeta() {
  const meta = el('refresh-dialog-meta');
  if (!meta) return;
  const s = state.statusData;
  if (!s) { meta.textContent = '—'; return; }
  const parts = [`最近采集 ${formatShortTime(s.last_success_at)}`];
  if (s.static_mode && s.exported_at && s.exported_at !== s.last_success_at) {
    parts.push(`快照发布 ${formatShortTime(s.exported_at)}`);
  }
  parts.push(s.static_mode ? '每日 07:37 / 19:37 自动' : `每日 ${s.schedule_time || '07:37'} 自动`);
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

function clearRefreshTimer() {
  if (activeRefreshPollTimer) {
    clearTimeout(activeRefreshPollTimer);
    activeRefreshPollTimer = 0;
  }
}

async function reloadAllData() {
  state.offset = 0;
  if (STATIC_MODE) {
    await loadStaticStore(true);
  }
  const headerOk = await loadHeaderAndCounts(updateRefreshDialogMeta, { force: false });
  const dailyOk = await loadDailyDigest(state.dailySelectedDate || null, { force: false });
  const listOk = state.view === 'all' ? await load(false, { force: false }) : true;
  return headerOk && dailyOk && listOk;
}

async function reloadSnapshotOnly(showNotice = true) {
  setRefreshBusy(true);
  try {
    const ok = await reloadAllData();
    if (!ok) {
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

async function waitForFreshSnapshot(prevExportedAt, prevLastSuccessAt, attempt = 0) {
  try {
    const ok = await reloadAllData();
    if (ok) {
      const curExported = state.statusData?.exported_at || '';
      const curSuccess = state.statusData?.last_success_at || '';
      if ((curExported && curExported !== prevExportedAt) || (curSuccess && curSuccess !== prevLastSuccessAt)) {
        setRefreshBusy(false);
        const todayNote = state.dailyData?.today_count > 0 ? `，今日共 +${state.dailyData.today_count} 条` : '';
        setRefreshFeedback('ok', `采集与部署已完成！最近采集 ${formatShortTime(curSuccess)}，总量 ${state.statusData?.total || 0} 条${todayNote}。`);
        return;
      }
    }
  } catch {
    // Pages CDN may lag briefly after deploy; retry a few times.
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
    // Transient network error while polling; keep retrying.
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
    setRefreshFeedback('warn', '请先粘贴本机 Fine-grained PAT，或直接点击“前往 Actions 手动运行”。');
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
      await reloadAllData();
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
    // Transient polling error; keep trying.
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
    if (r.status === 202 || r.status === 409) {
      setRefreshFeedback('info', r.status === 409 ? '已有采集任务在运行中，正在等待完成…' : '后台正在采集全部数据源，完成后将自动更新…');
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

function buildTokenDetails({ detailsId, inputId, title, placeholder, hintText, storageKey, hasToken, savedOnDisk, setSessionToken, getToken, onSubmitRun }) {
  const details = document.createElement('details');
  details.className = 'refresh-details';
  details.id = detailsId;
  if (!STATIC_MODE && !hasToken) details.open = true;

  const summary = document.createElement('summary');
  summary.textContent = title;
  if (hasToken) {
    const badge = document.createElement('span');
    badge.className = 'refresh-badge';
    badge.textContent = savedOnDisk ? '已保存' : '仅本次';
    summary.append(badge);
  }

  const form = document.createElement('form');
  form.className = 'refresh-token-form';
  if (hintText) {
    const hint = document.createElement('p');
    hint.className = 'refresh-hint';
    hint.textContent = hintText;
    form.append(hint);
  }

  const inp = document.createElement('input');
  inp.type = 'password';
  inp.id = inputId;
  inp.className = 'refresh-token-input';
  inp.placeholder = placeholder;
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
  saveRunBtn.dataset.refreshAction = 'save';
  saveRunBtn.disabled = refreshBusy;
  saveRunBtn.textContent = '保存并立即采集';
  formActions.append(saveRunBtn);

  if (hasToken) {
    const clearBtn = document.createElement('button');
    clearBtn.type = 'button';
    clearBtn.className = 'refresh-action danger';
    clearBtn.textContent = '清除本机令牌';
    clearBtn.addEventListener('click', () => {
      setSessionToken('');
      saveLocalToken(storageKey, '', false);
      setRefreshFeedback('ok', '已清除本机保存的令牌。');
      renderRefreshDialog();
    });
    formActions.append(clearBtn);
  }

  form.addEventListener('submit', async e => {
    e.preventDefault();
    const val = inp.value.trim();
    if (!val && !hasToken) {
      setRefreshFeedback('warn', '请先输入令牌。');
      inp.focus();
      return;
    }
    const effective = val || getToken();
    if (val) {
      setSessionToken(chk.checked ? '' : val);
      saveLocalToken(storageKey, val, chk.checked);
      inp.value = '';
    }
    renderRefreshDialog();
    await onSubmitRun(effective);
  });

  form.append(inp, chkLabel, formActions);
  details.append(summary, form);
  return details;
}

export function renderRefreshDialog() {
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
      body.append(buildTokenDetails({
        detailsId: 'gh-token-details',
        inputId: 'gh-token-input',
        title: '配置本机令牌（在页面内一键触发）',
        placeholder: hasToken ? '已绑定令牌（输入新令牌可覆盖）' : 'github_pat_...',
        hintText: `创建一个仅授权 ${repo} 且权限仅为 Actions: Read and write 的 Fine-grained PAT。令牌仅保存在本机浏览器，只发往 api.github.com，不会上传到仓库。`,
        storageKey: GH_TOKEN_KEY,
        hasToken,
        savedOnDisk,
        setSessionToken: setSessionGhToken,
        getToken: getGhToken,
        onSubmitRun: triggerGithubWorkflow,
      }));
    } else {
      const note = document.createElement('p');
      note.className = 'refresh-hint';
      note.textContent = '当前快照未包含仓库信息（GITHUB_REPOSITORY），仅支持重新拉取本地静态 JSON 文件。';
      body.append(note);
    }
    return;
  }

  const hasToken = Boolean(getAdminToken());
  const savedOnDisk = Boolean(getLocalToken(ADMIN_TOKEN_KEY));

  const intro = document.createElement('p');
  intro.textContent = '当前为本地/服务器动态模式，将调用后端 POST /api/refresh 执行全部数据源增量采集，完成后自动更新每日新增与全部列表。';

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

  body.replaceChildren(
    intro,
    actions,
    buildTokenDetails({
      detailsId: 'admin-token-details',
      inputId: 'admin-token-input',
      title: '管理员令牌（RADAR_ADMIN_TOKEN）',
      placeholder: hasToken ? '已填写令牌（输入新令牌可覆盖）' : '输入 RADAR_ADMIN_TOKEN',
      hintText: '',
      storageKey: ADMIN_TOKEN_KEY,
      hasToken,
      savedOnDisk,
      setSessionToken: setSessionAdminToken,
      getToken: getAdminToken,
      onSubmitRun: triggerServerRefresh,
    }),
  );
}

export function openRefreshDialog() {
  const statusDlg = el('status-dialog');
  if (statusDlg && statusDlg.open) statusDlg.close();
  renderRefreshDialog();
  const dlg = el('refresh-dialog');
  if (dlg && !dlg.open) dlg.showModal();
}

export async function showStatus() {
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
