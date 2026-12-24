/** Shared constants, storage keys, labels, and monochrome icons. */

export const BOOKMARK_KEY = 'storage_radar_bookmarks_v2';
export const LEGACY_BOOKMARK_KEY = 'storage_radar_bookmarks_v1';
export const THEME_KEY = 'storage_radar_theme_v1';
export const GH_TOKEN_KEY = 'storage_radar_gh_token_v1';
export const ADMIN_TOKEN_KEY = 'storage_radar_admin_token_v1';
export const LAST_SEEN_KEY = 'storage_radar_last_seen_at_v1';
export const VIEW_KEY = 'storage_radar_view_v1';
export const DAILY_GROUP_KEY = 'storage_radar_daily_group_v1';

export const STATIC_MODE = document.querySelector('meta[name="radar-mode"]')?.content === 'static';

export const KIND_ORDER = ['研究论文', '市场报告', '政策文件', '产业动态'];
export const KIND_SHORT = { '研究论文': '科研', '市场报告': '报告', '政策文件': '政策', '产业动态': '产业' };
export const SEG_COLOR = {
  '研究论文': 'var(--seg-1)',
  '市场报告': 'var(--seg-2)',
  '政策文件': 'var(--seg-3)',
  '产业动态': 'var(--seg-4)',
};
export const TECH_SHORT = {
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
export const REGION_LABELS = {
  CN: '中国',
  US: '美国',
  EU: '欧洲',
  UK: '英国',
  AU: '澳洲',
  IN: '印度',
  INTL: '国际',
};
export const EVENT_TYPE_LABELS = {
  consultation: '征求意见',
  standard: '技术标准',
  policy_rule: '政策法规',
  safety_incident: '安全警示',
  bidding_price: '招中标/报价',
  order_contract: '大单/签约',
  capital_earnings: '资本/财报/扩产',
  project_milestone: '项目进展',
  tech_breakthrough: '顶刊/技术突破',
  market_report: '权威报告',
  industry_update: '行业动态',
};

export const ICON_KIND = {
  '': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
  '研究论文': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M9 3h6M10 3v6l-4.5 7.8A2 2 0 0 0 7.2 20h9.6a2 2 0 0 0 1.7-3.2L14 9V3"/></svg>',
  '市场报告': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/></svg>',
  '政策文件': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h5"/></svg>',
  '产业动态': '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 21h18M5 21V7l8-4v18M19 21V11l-6-4"/></svg>',
};

export const ICON_BOOKMARK = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>';
export const ICON_BOOKMARK_FILL = '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>';
export const ICON_CLOSE = '<svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
export const ICON_MOON = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>';
export const ICON_SUN = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="12" cy="12" r="4.5"/><path d="M12 2.5v2.2M12 19.3v2.2M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.9 19.1l1.6-1.6M17.5 6.5l1.6-1.6"/></svg>';
export const ICON_COPY = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';
export const ICON_CHECK = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';
export const ICON_CHEVRON = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
