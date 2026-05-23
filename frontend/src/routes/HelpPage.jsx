import React from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useNavigate, useParams } from 'react-router-dom';
import { BracketBox, HexButton } from '../components/Components';
import { HelpContent } from '../components/help/HelpContent';
import { HelpSidebar } from '../components/help/HelpSidebar';
import { getDefaultHelpSectionId, getHelpSectionById, getHelpSections } from '../help';
import { useSettingsStore } from '../store/useSettingsStore';

const DISPLAY_FONT = "'BeaufortforLOL','Cinzel',serif";
const languageToggleStyle = {
  height: 28,
  display: 'inline-flex',
  alignItems: 'center',
  gap: 4,
  padding: '0 10px',
  background: 'transparent',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--gold-200)',
  cursor: 'pointer',
  fontSize: 10,
  fontWeight: 800,
  letterSpacing: '0.14em',
  textTransform: 'uppercase',
  fontFamily: "'JetBrains Mono',monospace",
};

export function HelpPage() {
  const { t, i18n } = useTranslation();
  const { topicId } = useParams();
  const navigate = useNavigate();
  const setLanguage = useSettingsStore((s) => s.setLanguage);

  const lang = i18n.language === 'vi' ? 'vi' : 'en';
  const nextLanguage = lang === 'vi' ? 'en' : 'vi';
  const sections = React.useMemo(() => getHelpSections(lang), [lang]);

  if (!topicId) {
    return <Navigate to={`/help/${getDefaultHelpSectionId()}`} replace />;
  }

  const section = getHelpSectionById(lang, topicId);
  if (!section) {
    return <Navigate to={`/help/${getDefaultHelpSectionId()}`} replace />;
  }

  return (
    <div className="micro-checker-bg" style={{
      height: '100vh',
      backgroundColor: 'var(--bg-void)',
      color: 'var(--text-primary)',
      display: 'flex',
      flexDirection: 'column',
      overflow: 'hidden',
    }}>
      <header style={{
        height: 56,
        padding: '0 24px',
        display: 'flex',
        alignItems: 'center',
        gap: 16,
        background: 'var(--surface-strong)',
        borderBottom: '1px solid rgba(120,90,40,0.45)',
        flexShrink: 0,
      }}>
        <span style={{
          fontFamily: DISPLAY_FONT,
          fontSize: 16,
          color: 'var(--gold-200)',
          letterSpacing: '0.16em',
          textTransform: 'uppercase',
          whiteSpace: 'nowrap',
        }}>
          {t('help.title')}
        </span>
        <div style={{ flex: 1 }} />
        <HexButton variant="ghost" size="sm" onClick={() => navigate('/')}>
          {t('help.home')}
        </HexButton>
        <button
          type="button"
          onClick={() => setLanguage(nextLanguage)}
          title={t('settings.display.language')}
          aria-label={t('settings.display.language')}
          style={languageToggleStyle}
        >
          {lang.toUpperCase()}
          <span style={{ color: 'var(--text-disabled)' }}>/</span>
          <span style={{ color: 'var(--text-disabled)' }}>{nextLanguage.toUpperCase()}</span>
        </button>
        <HexButton variant="ghost" size="sm" onClick={() => navigate(-1)}>
          {t('common.back')}
        </HexButton>
      </header>

      <div style={{ flex: 1, display: 'flex', minHeight: 0, minWidth: 0 }}>
        <aside style={{
          width: 270,
          flexShrink: 0,
          borderRight: '1px solid rgba(120,90,40,0.3)',
          overflowY: 'auto',
          padding: '20px 14px',
          background: 'var(--surface-glass)',
        }}>
          <HelpSidebar
            sections={sections}
            activeId={section.id}
            onPick={(id) => navigate(`/help/${id}`)}
          />
        </aside>

        <main style={{ flex: 1, overflowY: 'auto', padding: '32px 48px', minWidth: 0 }}>
          <BracketBox color="gold" style={{
            padding: 32,
            maxWidth: 900,
            margin: '0 auto',
            background: 'var(--surface-muted)',
            border: '1px solid rgba(120,90,40,0.3)',
          }}>
            <HelpContent markdown={section.markdown} />
          </BracketBox>
        </main>
      </div>
    </div>
  );
}
