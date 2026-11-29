/**
 * Shared icon library. Single source of truth for all SVG icons.
 * Import what you need: import { icon, attrIcon } from '../icons';
 *
 * - icon.name        — returns an SVG element (fixed size per icon)
 * - attrIcon(emoji)  — maps backend emoji key to SVG, falls back to text
 * - pathIcon(d)      — quick single-path icon from a d string
 */

const I = (children) => (
  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{children}</svg>
);

const sized = (size, children) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">{children}</svg>
);

/** Quick single-path icon from a d attribute string. */
export const pathIcon = (d) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={d}/></svg>
);

/** All named icons. Use: icon.home, icon.search, icon.tabJourney, etc. */
export const icon = {
  // Tabs
  tabJourney: I(<polygon points="3 11 22 2 13 21 11 13 3 11"/>),
  tabDream: I(<><path d="M3 9l9-7 9 7v11a2 2 0 01-2 2H5a2 2 0 01-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></>),
  tabExplore: I(<><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></>),
  tabFinance: I(<><line x1="12" y1="1" x2="12" y2="23"/><path d="M17 5H9.5a3.5 3.5 0 000 7h5a3.5 3.5 0 010 7H6"/></>),
  tabAlerts: I(<><path d="M18 8A6 6 0 006 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 01-3.46 0"/></>),
  tabSimulate: I(<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>),

  // UI
  home: sized(32, <><path d="M3 9l9-7 9 7v11a2 2 0 01-2 2H5a2 2 0 01-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></>),
  dollar: sized(32, <><line x1="12" y1="1" x2="12" y2="23"/><path d="M17 5H9.5a3.5 3.5 0 000 7h5a3.5 3.5 0 010 7H6"/></>),
  chat: I(<path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/>),
  search: <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>,
  sun: I(<><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></>),
  moon: I(<path d="M21 12.79A9 9 0 1111.21 3 7 7 0 0021 12.79z"/>),
  refresh: <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M1 4v6h6M23 20v-6h-6M20.49 9A9 9 0 005.64 5.64L1 10m22 4l-4.64 4.36A9 9 0 013.51 15"/></svg>,
  profile: I(<><path d="M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2M12 3a4 4 0 100 8 4 4 0 000-8"/></>),
};

// Life DNA attribute icons (mapped from emoji keys sent by backend)
const ATTR_ICONS = {
  '🐕': I(<><circle cx="6" cy="9" r="1.4"/><circle cx="10.5" cy="6.5" r="1.4"/><circle cx="13.5" cy="6.5" r="1.4"/><circle cx="18" cy="9" r="1.4"/><path d="M8 13c-2 0-3.5 1.5-3.5 3.5S6 20 8 20c1.5 0 2.5-.8 4-.8s2.5.8 4 .8c2 0 3.5-1.5 3.5-3.5S18 13 16 13c-1.2 0-2 1-2 2 0 .5-1 1.2-2 1.2s-2-.7-2-1.2c0-1-.8-2-2-2z"/></>),
  '🏃': I(<><circle cx="14" cy="4.5" r="2"/><path d="M11 8l3 2v4"/><path d="M14 14l3 3v3"/><path d="M14 14l-4 1-1 4"/><path d="M14 9l3-1"/><path d="M11 9L9 8"/></>),
  '🚂': I(<><rect x="3" y="6" width="14" height="8" rx="2"/><path d="M17 9h3a2 2 0 012 2v3H17z"/><circle cx="7" cy="17" r="1.5"/><circle cx="17" cy="17" r="1.5"/><line x1="6" y1="9" x2="14" y2="9"/></>),
  '🚗': I(<><path d="M3 13l2-5h14l2 5"/><path d="M3 13v5h2v-2h14v2h2v-5"/><path d="M3 13h18"/><circle cx="7" cy="16" r="1.2"/><circle cx="17" cy="16" r="1.2"/></>),
  '☕': I(<><path d="M3 8h14v8a4 4 0 01-4 4H7a4 4 0 01-4-4V8z"/><path d="M17 10h1.5a2.5 2.5 0 010 5H17"/><line x1="7" y1="2" x2="7" y2="5"/><line x1="11" y1="2" x2="11" y2="5"/><line x1="15" y1="2" x2="15" y2="5"/></>),
  '🎒': I(<><path d="M5 10v9a2 2 0 002 2h10a2 2 0 002-2v-9"/><path d="M5 10a4 4 0 014-4h6a4 4 0 014 4"/><path d="M9 6V4a3 3 0 016 0v2"/><line x1="9" y1="14" x2="15" y2="14"/></>),
  '🌳': I(<path d="M12 2a5 5 0 015 5c0 .8-.2 1.5-.5 2.2A4 4 0 0119 13a4 4 0 01-4 4h-2v5h-2v-5H9a4 4 0 01-4-4 4 4 0 012.5-3.8A5 5 0 017 7a5 5 0 015-5z"/>),
  '👶': I(<><circle cx="12" cy="12" r="9"/><circle cx="9" cy="11" r=".7" fill="currentColor"/><circle cx="15" cy="11" r=".7" fill="currentColor"/><path d="M9 15s1 1.5 3 1.5 3-1.5 3-1.5"/></>),
  '🍷': I(<><path d="M7 3h10l-1 7a4 4 0 01-4 4 4 4 0 01-4-4z"/><line x1="12" y1="14" x2="12" y2="21"/><line x1="8" y1="21" x2="16" y2="21"/></>),
  '🍽️': I(<><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/></>),
  '🔨': I(<><path d="M14 4l6 6-3 3-6-6z"/><path d="M11 7L4 14l3 3 7-7"/></>),
  '🏡': I(<><path d="M3 11l9-7 9 7v9a2 2 0 01-2 2H5a2 2 0 01-2-2z"/><polyline points="9 22 9 14 15 14 15 22"/><path d="M16 7V4h2v5"/></>),
  '👫': I(<><circle cx="8" cy="6" r="2"/><circle cx="16" cy="6" r="2"/><path d="M5 21v-5a3 3 0 016 0v5"/><path d="M13 21v-5a3 3 0 016 0v5"/></>),
  '🏠': I(<><path d="M3 11l9-7 9 7v9a2 2 0 01-2 2H5a2 2 0 01-2-2z"/><polyline points="9 22 9 14 15 14 15 22"/></>),
  '🏢': I(<><rect x="5" y="3" width="14" height="18" rx="1"/><line x1="9" y1="7" x2="9.01" y2="7"/><line x1="15" y1="7" x2="15.01" y2="7"/><line x1="9" y1="11" x2="9.01" y2="11"/><line x1="15" y1="11" x2="15.01" y2="11"/><line x1="9" y1="15" x2="9.01" y2="15"/><line x1="15" y1="15" x2="15.01" y2="15"/><path d="M10 21v-3h4v3"/></>),
  '📈': I(<><polyline points="3 17 9 11 13 15 21 7"/><polyline points="14 7 21 7 21 14"/></>),
  '📉': I(<><polyline points="3 7 9 13 13 9 21 17"/><polyline points="14 17 21 17 21 10"/></>),
  '💰': I(<><circle cx="12" cy="12" r="9"/><path d="M14.5 9.5C14 8.7 13 8 12 8s-2.5.5-2.5 2c0 1.3 1 1.7 2.5 2 1.5.3 2.5.7 2.5 2 0 1.5-1.5 2-2.5 2s-2-.7-2.5-1.5"/><line x1="12" y1="6" x2="12" y2="8"/><line x1="12" y1="16" x2="12" y2="18"/></>),
  '👀': I(<><path d="M2 12s4-8 10-8 10 8 10 8-4 8-10 8-10-8-10-8z"/><circle cx="12" cy="12" r="3"/></>),
  '⚠️': I(<><path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></>),
  '✓': I(<polyline points="20 6 9 17 4 12"/>),
  '◉': I(<><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3" fill="currentColor"/></>),
  '●': I(<circle cx="12" cy="12" r="6" fill="currentColor"/>),
  '○': I(<circle cx="12" cy="12" r="8"/>),
  '💡': I(<><path d="M9 18h6M10 22h4M12 2a7 7 0 014 12.7c-.5.4-1 1.3-1 2.3v1H9v-1c0-1-.5-1.9-1-2.3A7 7 0 0112 2z"/></>),
  '✅': I(<><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></>),
  '🚌': I(<><rect x="3" y="6" width="18" height="10" rx="2"/><path d="M3 12h18"/><circle cx="7" cy="18" r="1.2"/><circle cx="17" cy="18" r="1.2"/><line x1="7" y1="6" x2="7" y2="12"/><line x1="12" y1="6" x2="12" y2="12"/><line x1="17" y1="6" x2="17" y2="12"/></>),
};

/** Get SVG icon for a Life DNA attribute. Falls back to emoji text. */
export function attrIcon(emoji) {
  return ATTR_ICONS[emoji] || <span>{emoji}</span>;
}
