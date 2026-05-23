import React from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { oauthLoginUrl } from '../api/auth';
import { BracketBox } from '../components/Components';
import { useAuthStore } from '../store/useAuthStore';
import { useSettingsStore } from '../store/useSettingsStore';

export function LoginPage() {
  const { t } = useTranslation();
  const status = useAuthStore((s) => s.status);
  const loginWithPassword = useAuthStore((s) => s.loginWithPassword);
  const navigate = useNavigate();
  const [email, setEmail] = React.useState('');
  const [password, setPassword] = React.useState('');
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState('');

  if (status === 'authed') return <Navigate to="/databases" replace />;

  async function onSubmit(event) {
    event.preventDefault();
    setSubmitting(true);
    setErrorMsg('');
    try {
      await loginWithPassword({ email, password });
      navigate('/databases', { replace: true });
    } catch (error) {
      setErrorMsg(error.message || t('auth.loginError'));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="micro-checker-bg" style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', backgroundColor: 'var(--bg-void)', color: 'var(--text-primary)', padding: 24 }}>
      <BracketBox color="gold" style={{ padding: 32, width: 'min(420px, 100%)' }}>
        <h1 style={{
          margin: 0,
          marginBottom: 24,
          fontSize: 22,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          textAlign: 'center',
          color: 'var(--gold-200)',
          fontFamily: "'BeaufortforLOL','Cinzel',serif",
        }}>
          {t('auth.loginTitle')}
        </h1>

        <form onSubmit={onSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12, marginBottom: 16 }}>
          <input
            type="email"
            required
            placeholder={t('auth.email')}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            style={inputStyle}
          />
          <input
            type="password"
            required
            placeholder={t('auth.password')}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            style={inputStyle}
          />
          {errorMsg && <div style={errorStyle}>{errorMsg}</div>}
          <button
            type="submit"
            disabled={submitting}
            style={{ ...primaryBtnStyle, opacity: submitting ? 0.72 : 1 }}
          >
            {submitting ? t('auth.signingIn') : t('auth.signIn')}
          </button>
        </form>

        <div style={{ textAlign: 'center', fontSize: 11, color: 'var(--text-secondary)', marginBottom: 12 }}>
          {t('auth.orContinueWith')}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <LoginButton provider="google" label={t('auth.continueWithGoogle')} icon={<GoogleIcon />} />
          <LoginButton provider="github" label={t('auth.continueWithGithub')} icon={<GithubIcon />} />
        </div>

        <div style={{ textAlign: 'center', marginTop: 16, fontSize: 11, color: 'var(--text-secondary)' }}>
          {t('auth.newHere')} <Link to="/register" style={linkStyle}>{t('auth.createAccount')}</Link>
        </div>
        <div style={{ textAlign: 'center', marginTop: 10, fontSize: 11 }}>
          <Link to="/help/getting-started" style={linkStyle}>{t('help.needHelp')}</Link>
        </div>
      </BracketBox>
      <AuthLanguageToggle />
    </div>
  );
}

function LoginButton({ provider, label, icon }) {
  return (
    <a
      href={oauthLoginUrl(provider)}
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 12,
        width: '100%',
        minHeight: 42,
        padding: '10px 16px',
        background: 'linear-gradient(180deg,var(--bg-card),var(--bg-deep))',
        border: '1px solid rgba(200,170,110,0.45)',
        borderRadius: 2,
        color: 'var(--text-primary)',
        textDecoration: 'none',
        fontSize: 12,
        fontWeight: 700,
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
        fontFamily: "'BeaufortforLOL','Cinzel',serif",
      }}
    >
      {icon}
      {label}
    </a>
  );
}

export function AuthLanguageToggle() {
  const { t, i18n } = useTranslation();
  const setLanguage = useSettingsStore((s) => s.setLanguage);
  const currentLanguage = i18n.language === 'vi' ? 'vi' : 'en';
  const nextLanguage = currentLanguage === 'vi' ? 'en' : 'vi';

  return (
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
  );
}

export const inputStyle = {
  background: 'var(--bg-deep)',
  border: '1px solid rgba(200,170,110,0.45)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  padding: '10px 12px',
  fontSize: 12,
  fontFamily: "'JetBrains Mono', monospace",
  outline: 'none',
  minHeight: 38,
  boxSizing: 'border-box',
};

export const primaryBtnStyle = {
  padding: '12px 16px',
  minHeight: 42,
  background: 'linear-gradient(180deg,var(--gold-200),#A0823F)',
  border: '1px solid var(--gold-200)',
  borderRadius: 2,
  color: 'var(--text-inverse)',
  cursor: 'pointer',
  fontWeight: 700,
  letterSpacing: '0.14em',
  textTransform: 'uppercase',
  fontSize: 12,
  fontFamily: "'BeaufortforLOL','Cinzel',serif",
};

export const linkStyle = {
  color: 'var(--gold-200)',
  textDecoration: 'none',
  fontWeight: 700,
};

export const errorStyle = {
  color: '#FF6B6D',
  fontSize: 11,
  lineHeight: 1.4,
  fontFamily: "'Nunito Sans', sans-serif",
};

const languageToggleStyle = {
  position: 'fixed',
  top: 18,
  right: 18,
  height: 28,
  display: 'inline-flex',
  alignItems: 'center',
  gap: 4,
  padding: '0 10px',
  background: 'var(--surface-strong)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--gold-200)',
  cursor: 'pointer',
  fontSize: 10,
  fontWeight: 800,
  letterSpacing: '0.14em',
  textTransform: 'uppercase',
  fontFamily: "'JetBrains Mono',monospace",
  zIndex: 10,
};

function GoogleIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.3 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3 0 5.8 1.1 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 13 4 4 13 4 24s9 20 20 20 20-9 20-20c0-1.3-.1-2.3-.4-3.5z" />
      <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 16.1 19 13 24 13c3 0 5.8 1.1 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.4 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 10-2 13.6-5.2l-6.3-5.3C29.3 35 26.8 36 24 36c-5.3 0-9.7-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.4-2.4 4.4-4.4 5.7l6.3 5.3C40.8 35.6 44 30.3 44 24c0-1.3-.1-2.3-.4-3.5z" />
    </svg>
  );
}

function GithubIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="var(--text-primary)" aria-hidden="true">
      <path d="M12 0C5.4 0 0 5.4 0 12c0 5.3 3.4 9.8 8.2 11.4.6.1.8-.3.8-.6v-2.1c-3.3.7-4-1.6-4-1.6-.6-1.4-1.4-1.8-1.4-1.8-1.1-.7.1-.7.1-.7 1.2.1 1.9 1.3 1.9 1.3 1.1 1.9 2.9 1.4 3.6 1 .1-.8.4-1.4.8-1.7-2.7-.3-5.5-1.3-5.5-6 0-1.3.5-2.4 1.3-3.2-.1-.3-.6-1.6.1-3.3 0 0 1-.3 3.3 1.2 1-.3 2-.4 3-.4s2 .1 3 .4c2.3-1.5 3.3-1.2 3.3-1.2.7 1.7.2 3 .1 3.3.8.8 1.3 1.9 1.3 3.2 0 4.7-2.8 5.7-5.5 6 .4.4.8 1.1.8 2.2v3.3c0 .3.2.7.8.6C20.6 21.8 24 17.3 24 12 24 5.4 18.6 0 12 0z" />
    </svg>
  );
}
