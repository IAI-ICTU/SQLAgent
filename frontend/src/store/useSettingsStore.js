import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import i18n, { SUPPORTED_LANGUAGES } from '../i18n';

export const THEME_OPTIONS = ['default', 'light', 'dark'];

const validLang = (code) => SUPPORTED_LANGUAGES.some((l) => l.code === code);
const validTheme = (theme) => THEME_OPTIONS.includes(theme);

export const useSettingsStore = create(
  persist(
    (set, get) => ({
      language: 'vi',
      hexGrid: true,
      theme: 'default',

      setLanguage: (code) => {
        if (!validLang(code)) return;
        set({ language: code });
        i18n.changeLanguage(code);
        try {
          window.localStorage.setItem('sql-agents-language', code);
        } catch {
          // localStorage may be unavailable.
        }
      },

      setHexGrid: (enabled) => {
        set({ hexGrid: !!enabled });
        applyHexGrid(!!enabled);
      },

      setTheme: (theme) => {
        if (!validTheme(theme)) return;
        set({ theme });
        applyTheme(theme);
      },

      hydrate: () => {
        const { language, hexGrid, theme } = get();
        if (validLang(language) && i18n.language !== language) i18n.changeLanguage(language);
        applyHexGrid(hexGrid);
        const nextTheme = validTheme(theme) ? theme : 'default';
        if (nextTheme !== theme) set({ theme: nextTheme });
        applyTheme(nextTheme);
      },
    }),
    {
      name: 'sql-agents-settings',
      version: 1,
    },
  ),
);

function applyHexGrid(enabled) {
  if (typeof document === 'undefined') return;
  document.body.classList.toggle('no-hex-grid', !enabled);
}

function applyTheme(theme) {
  if (typeof document === 'undefined') return;
  const resolved = validTheme(theme) ? theme : 'default';
  document.documentElement.dataset.theme = resolved;
  document.documentElement.style.colorScheme = resolved === 'light' ? 'light' : 'dark';
}
