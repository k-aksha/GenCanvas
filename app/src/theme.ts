import {useSyncExternalStore} from 'react';

/** The look is chosen per browser. index.html applies it before the first paint. */
type Choice = 'system' | 'light' | 'dark';
const KEY = 'theme';
const system = window.matchMedia('(prefers-color-scheme: dark)');
const listeners = new Set<() => void>();

let choice: Choice = (() => {
  try { const c = localStorage.getItem(KEY); return c === 'light' || c === 'dark' ? c : 'system'; } catch { return 'system'; }
})();
const isDark = () => (choice === 'system' ? system.matches : choice === 'dark');
function apply() {
  document.documentElement.dataset.theme = isDark() ? 'dark' : 'light';
  listeners.forEach(l => l());
}
system.addEventListener('change', apply);
window.addEventListener('storage', e => {  // changed in another tab
  if (e.key === KEY || e.key === null) { choice = e.newValue === 'light' || e.newValue === 'dark' ? e.newValue : 'system'; apply(); }
});
apply();

function choose(c: Choice) {
  choice = c;
  try { c === 'system' ? localStorage.removeItem(KEY) : localStorage.setItem(KEY, c); } catch { /* storage is blocked: the choice lasts until the page is closed */ }
  apply();
}
const subscribe = (l: () => void) => (listeners.add(l), () => { listeners.delete(l); });
/** Switching back to what the device uses also goes back to following it. */
export const setDark = (on: boolean) => choose(on === system.matches ? 'system' : on ? 'dark' : 'light');
export const useDark = () => useSyncExternalStore(subscribe, isDark);
