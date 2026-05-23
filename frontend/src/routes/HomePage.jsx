import React from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { BracketBox, HexButton, HexDivider, LabelCaps, StatusBadge } from '../components/Components';
import { UserMenu } from '../components/workspace/UserMenu';
import { useActiveConnection } from '../hooks/useActiveConnection';
import { useAuthStore } from '../store/useAuthStore';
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

export function HomePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const status = useAuthStore((s) => s.status);
  const active = useActiveConnection({ enabled: status === 'authed' });

  const isAuthed = status === 'authed';
  const primaryCta = isAuthed
    ? {
      label: active.data ? t('home.ctaWorkspace') : t('home.ctaPickDb'),
      onClick: () => navigate(active.data ? '/workspace' : '/databases'),
    }
    : { label: t('home.ctaStart'), onClick: () => navigate('/login') };

  return (
    <div className="micro-checker-bg" style={{ height: '100vh', backgroundColor: 'var(--bg-void)', color: 'var(--text-primary)', overflowY: 'auto' }}>
      <Header
        isAuthed={isAuthed}
        onLogin={() => navigate('/login')}
        onWorkspace={() => navigate(active.data ? '/workspace' : '/databases')}
        onHelp={() => navigate('/help')}
      />

      <main style={{ maxWidth: 1180, margin: '0 auto', padding: '40px 24px 64px' }}>
        <Hero primaryCta={primaryCta} isAuthed={isAuthed} />
        <FeatureGrid />
        <HowItWorks />
        <CallToAction primaryCta={primaryCta} isAuthed={isAuthed} />
      </main>

      <Footer />
    </div>
  );
}

function Header({ isAuthed, onLogin, onWorkspace, onHelp }) {
  const { t, i18n } = useTranslation();
  const setLanguage = useSettingsStore((s) => s.setLanguage);
  const currentLanguage = i18n.language === 'vi' ? 'vi' : 'en';
  const nextLanguage = currentLanguage === 'vi' ? 'en' : 'vi';

  return (
    <header style={{
      height: 56,
      padding: '0 24px',
      display: 'flex',
      alignItems: 'center',
      background: 'var(--surface-strong)',
      borderBottom: '1px solid rgba(120,90,40,0.45)',
      backdropFilter: 'blur(6px)',
      position: 'sticky',
      top: 0,
      zIndex: 10,
      gap: 12,
    }}>
      <span style={{
        fontFamily: DISPLAY_FONT,
        fontSize: 16,
        color: 'var(--gold-200)',
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
      }}>
        SQL AGENTS
      </span>
      <div style={{ flex: 1 }} />
      <button
        type="button"
        onClick={() => setLanguage(nextLanguage)}
        title={t('settings.display.language')}
        aria-label={t('settings.display.language')}
        style={languageToggleStyle}
      >
        {currentLanguage.toUpperCase()}
        <span style={{ color: 'var(--text-disabled)' }}>/</span>
        <span style={{ color: 'var(--text-disabled)' }}>{nextLanguage.toUpperCase()}</span>
      </button>
      {isAuthed ? (
        <>
          <HexButton variant="secondary" size="sm" onClick={onWorkspace}>{t('home.ctaWorkspace')}</HexButton>
          <UserMenu />
        </>
      ) : (
        <>
          <HexButton variant="ghost" size="sm" onClick={onHelp}>{t('userMenu.help')}</HexButton>
          <HexButton variant="primary" size="sm" onClick={onLogin}>{t('home.ctaStart')}</HexButton>
        </>
      )}
    </header>
  );
}

function Hero({ primaryCta, isAuthed }) {
  const { t } = useTranslation();
  return (
    <section style={{ position: 'relative', padding: '56px 0 40px' }}>
      <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 18 }}>
        <StatusBadge status="info" label={t('home.kicker')} />
      </div>

      <h1 style={{
        margin: 0,
        textAlign: 'center',
        fontFamily: DISPLAY_FONT,
        fontSize: 'clamp(34px, 6vw, 56px)',
        letterSpacing: '0.12em',
        textTransform: 'uppercase',
        color: 'var(--text-primary)',
        lineHeight: 1.1,
      }}>
        {t('home.heroTitle1')} <span style={{ color: 'var(--gold-200)' }}>{t('home.heroTitleVi')}</span>
        {t('home.heroTitle2')}
        <br />
        <span style={{ color: 'var(--teal-200)' }}>{t('home.heroTitleSQL')}</span>.
      </h1>

      <p style={{
        margin: '20px auto 0',
        maxWidth: 720,
        textAlign: 'center',
        color: 'var(--text-secondary)',
        fontSize: 15,
        lineHeight: 1.7,
      }}>
        {t('home.heroDescription')}
      </p>

      <div style={{ display: 'flex', justifyContent: 'center', gap: 12, marginTop: 32, flexWrap: 'wrap' }}>
        <HexButton variant="primary" size="lg" onClick={primaryCta.onClick}>
          {primaryCta.label}
        </HexButton>
        <a
          href="#features"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            height: 44,
            padding: '0 24px',
            border: '1px solid rgba(120,90,40,0.7)',
            borderRadius: 2,
            color: 'var(--gold-200)',
            textDecoration: 'none',
            fontSize: 12,
            fontWeight: 700,
            letterSpacing: '0.12em',
            textTransform: 'uppercase',
            fontFamily: "'Nunito Sans',sans-serif",
          }}
        >
          {t('home.ctaSeeFeatures')}
        </a>
      </div>

      {!isAuthed && (
        <p style={{
          marginTop: 14,
          textAlign: 'center',
          fontSize: 10,
          letterSpacing: '0.16em',
          textTransform: 'uppercase',
          color: 'var(--text-disabled)',
        }}>
          {t('home.loginHint')}
        </p>
      )}

      <div style={{ marginTop: 56 }}>
        <DemoPreview />
      </div>
    </section>
  );
}

function DemoPreview() {
  const { t } = useTranslation();
  return (
    <BracketBox color="teal" style={{ padding: 18, background: 'linear-gradient(180deg,var(--bg-deep),var(--teal-500))' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
        <span style={{
          width: 6, height: 6, borderRadius: '50%',
          background: 'var(--color-success)', boxShadow: '0 0 6px var(--color-success)',
        }} />
        <LabelCaps>{t('home.demoLabel')}</LabelCaps>
      </div>

      <div style={{ display: 'grid', gap: 10 }}>
        <ChatBubble role="user" text={t('home.demoUserMsg')} />
        <ChatBubble role="agent" agent="orchestrator" text={t('home.demoOrchMsg')} />
        <CodeBlock>{`SELECT p.name, SUM(oi.quantity) AS sold
FROM order_items oi
JOIN products p ON p.id = oi.product_id
JOIN orders o ON o.id = oi.order_id
WHERE o.created_at >= '2026-01-01'
  AND o.created_at <  '2026-04-01'
GROUP BY p.name
ORDER BY sold DESC
LIMIT 5;`}</CodeBlock>
        <ChatBubble role="agent" agent="analysis" text={t('home.demoAnalysisMsg')} />
      </div>
    </BracketBox>
  );
}

function ChatBubble({ role, agent, text }) {
  const isUser = role === 'user';
  const tag = !isUser ? agentTag(agent) : null;
  return (
    <div style={{
      padding: '10px 12px',
      borderRadius: 2,
      background: isUser ? 'rgba(200,170,110,0.06)' : 'rgba(11,196,227,0.05)',
      border: `1px solid ${isUser ? 'rgba(120,90,40,0.4)' : 'rgba(11,196,227,0.25)'}`,
      display: 'flex',
      alignItems: 'flex-start',
      gap: 10,
    }}>
      {tag && (
        <span style={{
          fontSize: 9,
          fontWeight: 800,
          letterSpacing: '0.14em',
          color: tag.color,
          padding: '2px 6px',
          border: `1px solid ${tag.border}`,
          borderRadius: 2,
          background: 'var(--surface-glass)',
          flexShrink: 0,
        }}>
          {tag.label}
        </span>
      )}
      {isUser && (
        <span style={{
          fontSize: 9,
          fontWeight: 800,
          letterSpacing: '0.14em',
          color: 'var(--gold-200)',
          padding: '2px 6px',
          border: '1px solid rgba(120,90,40,0.5)',
          borderRadius: 2,
          background: 'var(--surface-glass)',
          flexShrink: 0,
        }}>
          USER
        </span>
      )}
      <span style={{ fontSize: 13, color: 'var(--text-primary)', lineHeight: 1.55 }}>{text}</span>
    </div>
  );
}

function agentTag(agent) {
  if (agent === 'analysis') return { label: 'ANALYSIS', color: 'var(--gold-200)', border: 'rgba(200,170,110,0.45)' };
  if (agent === 'orchestrator') return { label: 'ORCHESTRATOR', color: 'var(--gold-300)', border: 'rgba(200,155,60,0.45)' };
  return { label: 'SQL AGENT', color: 'var(--teal-200)', border: 'rgba(11,196,227,0.45)' };
}

function CodeBlock({ children }) {
  return (
    <pre style={{
      margin: 0,
      padding: 12,
      background: 'var(--bg-void)',
      border: '1px solid rgba(11,196,227,0.25)',
      borderLeft: '3px solid var(--teal-200)',
      borderRadius: 2,
      fontFamily: "'JetBrains Mono',monospace",
      fontSize: 12,
      lineHeight: 1.55,
      color: 'var(--teal-100)',
      overflowX: 'auto',
      whiteSpace: 'pre',
    }}>
      {children}
    </pre>
  );
}

const FEATURE_DEFS = [
  { key: 'orchestrator', color: 'var(--gold-300)', border: 'rgba(200,155,60,0.4)', glow: 'rgba(200,155,60,0.18)' },
  { key: 'sql', color: 'var(--teal-200)', border: 'rgba(11,196,227,0.4)', glow: 'rgba(11,196,227,0.18)' },
  { key: 'schema', color: 'var(--color-error)', border: 'rgba(200,47,49,0.35)', glow: 'rgba(200,47,49,0.18)' },
  { key: 'analysis', color: 'var(--gold-200)', border: 'rgba(200,170,110,0.4)', glow: 'rgba(200,170,110,0.18)' },
  { key: 'brainstorm', color: 'var(--color-success)', border: 'rgba(10,206,132,0.4)', glow: 'rgba(10,206,132,0.18)' },
  { key: 'multiDb', color: 'var(--teal-100)', border: 'rgba(168,240,255,0.35)', glow: 'rgba(168,240,255,0.18)' },
];

function FeatureGrid() {
  const { t } = useTranslation();
  return (
    <section id="features" style={{ padding: '56px 0 32px' }}>
      <SectionHeading kicker={t('home.featuresKicker')} title={t('home.featuresTitle')} />

      <div style={{
        marginTop: 28,
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
        gap: 14,
      }}>
        {FEATURE_DEFS.map((f) => (
          <FeatureCard
            key={f.key}
            color={f.color}
            border={f.border}
            glow={f.glow}
            title={t(`home.features.${f.key}.title`)}
            desc={t(`home.features.${f.key}.desc`)}
          />
        ))}
      </div>
    </section>
  );
}

function FeatureCard({ color, border, glow, title, desc }) {
  const [hover, setHover] = React.useState(false);
  return (
    <BracketBox
      color="gold"
      style={{
        padding: 18,
        background: 'linear-gradient(180deg,var(--bg-raised),var(--bg-deep))',
        boxShadow: hover ? `0 0 18px ${glow}` : 'none',
        transition: 'box-shadow 200ms ease',
      }}
    >
      <div
        onMouseEnter={() => setHover(true)}
        onMouseLeave={() => setHover(false)}
      >
        <div style={{
          width: 32, height: 32, marginBottom: 14,
          display: 'grid', placeItems: 'center',
          border: `1px solid ${border}`,
          background: 'var(--surface-glass)',
          borderRadius: 2,
        }}>
          <span style={{
            width: 10, height: 10, background: color,
            transform: 'rotate(45deg)',
            boxShadow: `0 0 8px ${glow}`,
          }} />
        </div>
        <h3 style={{
          margin: 0,
          fontFamily: DISPLAY_FONT,
          fontSize: 14,
          letterSpacing: '0.16em',
          textTransform: 'uppercase',
          color,
          marginBottom: 8,
        }}>
          {title}
        </h3>
        <p style={{ margin: 0, fontSize: 13, lineHeight: 1.6, color: 'var(--text-secondary)' }}>{desc}</p>
      </div>
    </BracketBox>
  );
}

function HowItWorks() {
  const { t } = useTranslation();
  const steps = ['1', '2', '3'].map((n) => ({
    n: `0${n}`,
    title: t(`home.steps.${n}.title`),
    desc: t(`home.steps.${n}.desc`),
  }));

  return (
    <section style={{ padding: '40px 0' }}>
      <SectionHeading kicker={t('home.stepsKicker')} title={t('home.stepsTitle')} />

      <div style={{
        marginTop: 28,
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
        gap: 14,
      }}>
        {steps.map((s) => (
          <div key={s.n} style={{
            position: 'relative',
            padding: '20px 18px',
            background: 'var(--bg-deep)',
            border: '1px solid rgba(120,90,40,0.35)',
            borderRadius: 2,
          }}>
            <span style={{
              position: 'absolute',
              top: -14,
              left: 16,
              padding: '3px 10px',
              fontFamily: "'JetBrains Mono',monospace",
              fontSize: 11,
              fontWeight: 800,
              letterSpacing: '0.16em',
              color: 'var(--text-inverse)',
              background: 'var(--gold-200)',
              borderRadius: 2,
            }}>
              {s.n}
            </span>
            <h4 style={{
              margin: '4px 0 8px',
              fontFamily: DISPLAY_FONT,
              fontSize: 14,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--text-primary)',
            }}>
              {s.title}
            </h4>
            <p style={{ margin: 0, fontSize: 13, lineHeight: 1.6, color: 'var(--text-secondary)' }}>{s.desc}</p>
          </div>
        ))}
      </div>
    </section>
  );
}

function CallToAction({ primaryCta, isAuthed }) {
  const { t } = useTranslation();
  return (
    <section style={{ padding: '40px 0 16px' }}>
      <BracketBox color="gold" style={{
        padding: '36px 28px',
        background: 'radial-gradient(ellipse at top, rgba(200,155,60,0.08), transparent 70%), var(--bg-deep)',
        textAlign: 'center',
      }}>
        <h2 style={{
          margin: 0,
          fontFamily: DISPLAY_FONT,
          fontSize: 'clamp(22px, 3.5vw, 32px)',
          letterSpacing: '0.12em',
          textTransform: 'uppercase',
          color: 'var(--gold-200)',
        }}>
          {t('home.ctaCloseTitle')}
        </h2>
        <p style={{
          maxWidth: 560,
          margin: '14px auto 24px',
          color: 'var(--text-secondary)',
          fontSize: 14,
          lineHeight: 1.6,
        }}>
          {isAuthed ? t('home.ctaCloseDescAuthed') : t('home.ctaCloseDescGuest')}
        </p>
        <HexButton variant="primary" size="lg" onClick={primaryCta.onClick}>
          {primaryCta.label}
        </HexButton>
      </BracketBox>
    </section>
  );
}

function SectionHeading({ kicker, title }) {
  return (
    <div style={{ textAlign: 'center' }}>
      <LabelCaps style={{ color: 'var(--gold-200)' }}>{kicker}</LabelCaps>
      <h2 style={{
        margin: '8px 0 0',
        fontFamily: DISPLAY_FONT,
        fontSize: 'clamp(22px, 3.2vw, 30px)',
        letterSpacing: '0.1em',
        textTransform: 'uppercase',
        color: 'var(--text-primary)',
      }}>
        {title}
      </h2>
      <div style={{ maxWidth: 240, margin: '14px auto 0' }}>
        <HexDivider />
      </div>
    </div>
  );
}

function Footer() {
  const { t } = useTranslation();
  return (
    <footer style={{
      borderTop: '1px solid rgba(120,90,40,0.3)',
      padding: '20px 24px',
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      gap: 12,
      flexWrap: 'wrap',
      color: 'var(--text-disabled)',
      fontSize: 11,
      letterSpacing: '0.1em',
    }}>
      <span style={{ fontFamily: DISPLAY_FONT, color: 'var(--gold-400)', textTransform: 'uppercase' }}>
        {t('home.footerProject')}
      </span>
      <span>LangGraph · LangChain · React · FastAPI</span>
    </footer>
  );
}
