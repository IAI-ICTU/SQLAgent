import React from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuthStore } from '../store/useAuthStore';

export function AuthCallbackPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const refresh = useAuthStore((s) => s.refresh);
  const status = params.get('status');
  const reason = params.get('reason');

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      if (status === 'ok') {
        await refresh();
        if (!cancelled) navigate('/databases', { replace: true });
        return;
      }
      window.setTimeout(() => {
        if (!cancelled) navigate('/login', { replace: true });
      }, 1500);
    })();
    return () => {
      cancelled = true;
    };
  }, [status, refresh, navigate]);

  return (
    <div className="micro-checker-bg" style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', backgroundColor: 'var(--bg-void)', color: 'var(--text-primary)' }}>
      <div style={{ textAlign: 'center' }}>
        {status === 'ok' ? (
          <p style={{ fontFamily: "'JetBrains Mono',monospace" }}>{t('auth.loginSuccess')}</p>
        ) : (
          <>
            <p style={{ color: 'var(--color-error)' }}>{t('auth.loginError')}</p>
            <p style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{reason || 'unknown'}</p>
          </>
        )}
      </div>
    </div>
  );
}
