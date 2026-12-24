/** DOM, escaping, URL safety, text cleanup, clipboard, and Asia/Shanghai date helpers. */

const SHANGHAI_TZ = 'Asia/Shanghai';
const WEEKDAYS_ZH = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];

export const el = id => document.getElementById(id);

export const escapeText = s => String(s ?? '').replace(/[&<>"']/g, c => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
));

export const safeUrl = u => {
  try {
    const p = new URL(String(u || ''));
    return p.protocol === 'http:' || p.protocol === 'https:' ? p.href : '#';
  } catch {
    return '#';
  }
};

export const cleanSummary = (s, maxLen = 160) => {
  const txt = String(s || '').replace(/^\s*(?:Abstract|ABSTRACT|摘要)[:：\s]+/, '').trim();
  return txt.length > maxLen ? txt.slice(0, maxLen).trimEnd() + '…' : txt;
};

export const displaySummary = (item, maxLen = 160) => {
  const raw = String(item?.summary_zh || '').trim() || String(item?.summary || '');
  return cleanSummary(raw.replace(/\s+/g, ' '), maxLen);
};

export const dedupeCapacity = info => {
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

export function formatDate(value, precision, quality) {
  if (!value || quality !== 'verified') return '日期未核实';
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  if (/^\d{4}-\d{2}$/.test(value) || precision === 'month') return value.slice(0, 7);
  if (/^\d{4}$/.test(value) || precision === 'year') return value.slice(0, 4);
  return value;
}

export function formatShortTime(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('zh-CN', {
      timeZone: SHANGHAI_TZ,
      hour12: false,
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function formatClockTime(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleTimeString('zh-CN', {
      timeZone: SHANGHAI_TZ,
      hour12: false,
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return '—';
  }
}

/** Convert an ISO timestamp to YYYY-MM-DD in Asia/Shanghai (UTC+08:00, no DST). */
export function shanghaiDateKey(iso) {
  if (!iso) return '';
  const raw = String(iso).trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) return raw;
  const ts = Date.parse(raw);
  if (Number.isNaN(ts)) return /^\d{4}-\d{2}-\d{2}/.test(raw) ? raw.slice(0, 10) : '';
  const shifted = new Date(ts + 8 * 3600 * 1000);
  return shifted.toISOString().slice(0, 10);
}

export function todayShanghaiKey() {
  return shanghaiDateKey(new Date().toISOString());
}

export function shortMonthDay(dateKey) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(dateKey || ''))) return String(dateKey || '');
  return `${dateKey.slice(5, 7)}/${dateKey.slice(8, 10)}`;
}

export function relativeDayLabel(dateKey, todayKey = todayShanghaiKey()) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(dateKey || ''))) return { label: dateKey || '—', weekday: '' };
  const dMs = Date.parse(`${dateKey}T00:00:00Z`);
  const tMs = Date.parse(`${todayKey}T00:00:00Z`);
  const diffDays = Math.round((tMs - dMs) / 86400000);
  const weekday = WEEKDAYS_ZH[new Date(dMs).getUTCDay()] || '';
  if (diffDays === 0) return { label: '今天', weekday };
  if (diffDays === 1) return { label: '昨天', weekday };
  if (diffDays === 2) return { label: '前天', weekday };
  return { label: shortMonthDay(dateKey), weekday };
}

export async function copyTextToClipboard(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return true;
  }
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  const ok = document.execCommand('copy');
  ta.remove();
  return ok;
}
