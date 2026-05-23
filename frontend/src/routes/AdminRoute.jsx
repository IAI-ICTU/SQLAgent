import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useAuthStore } from '../store/useAuthStore';

export function AdminRoute({ children }) {
  const { t } = useTranslation();
  const status = useAuthStore((s) => s.status);
  const refresh = useAuthStore((s) => s.refresh);
  const role = useAuthStore((s) => s.user?.role);
  const location = useLocation();

  React.useEffect(() => {
    if (status === 'unknown') refresh();
  }, [status, refresh]);

  if (status === 'unknown' || status === 'loading') {
    return (
      <div className="micro-checker-bg" style={{
        minHeight: '100vh',
        display: 'grid',
        placeItems: 'center',
        backgroundColor: 'var(--bg-void)',
        color: 'var(--text-secondary)',
      }}>
        {t('common.loading')}
      </div>
    );
  }

  if (status === 'guest') {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  if (role !== 'admin') {
    return <Navigate to="/" replace />;
  }

  return children;
}
