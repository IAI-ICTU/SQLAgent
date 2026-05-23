import React from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { BracketBox } from '../components/Components';
import { useAuthStore } from '../store/useAuthStore';
import {
  AuthLanguageToggle,
  errorStyle,
  inputStyle,
  linkStyle,
  primaryBtnStyle,
} from './LoginPage';

export function RegisterPage() {
  const { t } = useTranslation();
  const status = useAuthStore((s) => s.status);
  const registerWithPassword = useAuthStore((s) => s.registerWithPassword);
  const navigate = useNavigate();

  const [name, setName] = React.useState('');
  const [email, setEmail] = React.useState('');
  const [password, setPassword] = React.useState('');
  const [confirm, setConfirm] = React.useState('');
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState('');

  if (status === 'authed') return <Navigate to="/databases" replace />;

  async function onSubmit(event) {
    event.preventDefault();
    setErrorMsg('');

    if (password !== confirm) {
      setErrorMsg(t('auth.passwordsDontMatch'));
      return;
    }
    if (password.length < 8) {
      setErrorMsg(t('auth.passwordMinError'));
      return;
    }

    setSubmitting(true);
    try {
      await registerWithPassword({ email, password, name: name.trim() || null });
      navigate('/databases', { replace: true });
    } catch (error) {
      setErrorMsg(registrationErrorMessage(error, t));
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
          {t('auth.createAccountTitle')}
        </h1>

        <form onSubmit={onSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <input
            type="text"
            placeholder={t('auth.nameOptional')}
            value={name}
            onChange={(event) => setName(event.target.value)}
            style={inputStyle}
          />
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
            minLength={8}
            placeholder={t('auth.passwordMinPlaceholder')}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            style={inputStyle}
          />
          <input
            type="password"
            required
            placeholder={t('auth.confirmPassword')}
            value={confirm}
            onChange={(event) => setConfirm(event.target.value)}
            style={inputStyle}
          />
          {errorMsg && <div style={errorStyle}>{errorMsg}</div>}
          <button
            type="submit"
            disabled={submitting}
            style={{ ...primaryBtnStyle, opacity: submitting ? 0.72 : 1 }}
          >
            {submitting ? t('auth.creatingAccount') : t('auth.createAccount')}
          </button>
        </form>

        <div style={{ textAlign: 'center', marginTop: 16, fontSize: 11, color: 'var(--text-secondary)' }}>
          {t('auth.alreadyHaveAccount')} <Link to="/login" style={linkStyle}>{t('auth.signIn')}</Link>
        </div>
        <div style={{ textAlign: 'center', marginTop: 10, fontSize: 11 }}>
          <Link to="/help/getting-started" style={linkStyle}>{t('help.needHelp')}</Link>
        </div>
      </BracketBox>
      <AuthLanguageToggle />
    </div>
  );
}

function registrationErrorMessage(error, t) {
  if (error?.code === 'email_already_registered') {
    return t('auth.emailAlreadyRegistered');
  }
  if (error?.code === 'password_policy_failed') {
    return passwordPolicyMessage(error.message, t);
  }
  if (error?.code === 'validation_failed') {
    return validationErrorMessage(error.detail, t);
  }
  if (error?.status === 429) {
    return t('auth.tooManyRegistrations');
  }
  return error?.message || t('auth.registrationFailed');
}

function validationErrorMessage(detail, t) {
  const items = Array.isArray(detail) ? detail : [];
  if (items.some((item) => item.loc?.includes('email'))) {
    return t('auth.invalidEmail');
  }
  if (items.some((item) => item.loc?.includes('password'))) {
    return t('auth.invalidPassword');
  }
  if (items.some((item) => item.loc?.includes('name'))) {
    return t('auth.invalidName');
  }
  return t('auth.registrationFailed');
}

function passwordPolicyMessage(message, t) {
  if (message?.includes('at least')) return t('auth.passwordMinError');
  if (message?.includes('at most')) return t('auth.passwordMaxError');
  return message || t('auth.invalidPassword');
}
