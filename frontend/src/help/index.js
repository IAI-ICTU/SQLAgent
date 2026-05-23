import { sectionsEn } from './sections.en';
import { sectionsVi } from './sections.vi';

const REGISTRY = { en: sectionsEn, vi: sectionsVi };

export function getHelpSections(lang = 'en') {
  const code = lang === 'vi' ? 'vi' : 'en';
  return REGISTRY[code] || REGISTRY.en;
}

export function getHelpSectionById(lang, id) {
  return getHelpSections(lang).find((section) => section.id === id) || null;
}

export function getDefaultHelpSectionId() {
  return 'overview';
}

if (import.meta.env.DEV) {
  const enIds = sectionsEn.map((section) => section.id);
  const viIds = sectionsVi.map((section) => section.id);
  if (enIds.length !== viIds.length || enIds.some((id, index) => id !== viIds[index])) {
    console.warn('help: EN/VI topic ids must match', { enIds, viIds });
  }
}
