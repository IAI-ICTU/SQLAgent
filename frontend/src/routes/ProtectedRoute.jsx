import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuthStore } from '../store/useAuthStore';

export function ProtectedRoute({ children }) {
  const status = useAuthStore((s) => s.status);
  const refresh = useAuthStore((s) => s.refresh);
  const location = useLocation();

  React.useEffect(() => {
    if (status === 'unknown') refresh();
  }, [status, refresh]);

  if (status === 'unknown' || status === 'loading') {
    return (
      <div className="micro-checker-bg" style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', backgroundColor: 'var(--bg-void)', color: 'var(--text-secondary)' }}>
        Loading...
      </div>
    );
  }

  if (status === 'guest') {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  return children;
}
