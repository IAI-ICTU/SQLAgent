import React from 'react';
import { useTranslation } from 'react-i18next';
import { getUserDetail } from '../../api/admin';
import { HexButton, LabelCaps } from '../Components';

export function UserDetailDrawer({ userId, onClose }) {
  const { t } = useTranslation();
  const [data, setData] = React.useState(null);
  const [error, setError] = React.useState('');

  React.useEffect(() => {
    let cancelled = false;
    setData(null);
    setError('');
    (async () => {
      try {
        const detail = await getUserDetail(userId);
        if (!cancelled) setData(detail);
      } catch (err) {
        if (!cancelled) setError(String(err.message || err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [userId]);

  return (
    <div onClick={onClose} style={{
      position: 'fixed',
      inset: 0,
      background: 'var(--bg-overlay)',
      display: 'grid',
      placeItems: 'center',
      zIndex: 100,
      padding: 20,
    }}>
      <div onClick={(e) => e.stopPropagation()} style={{
        width: 'min(560px, 100%)',
        maxHeight: '85vh',
        overflowY: 'auto',
        background: 'var(--bg-deep)',
        border: '1px solid rgba(200,170,110,0.45)',
        borderRadius: 2,
        padding: 24,
        color: 'var(--text-primary)',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <h2 style={{
            margin: 0,
            fontFamily: "'BeaufortforLOL','Cinzel',serif",
            fontSize: 16,
            letterSpacing: '0.16em',
            textTransform: 'uppercase',
            color: 'var(--gold-200)',
          }}>
            {t('admin.users.detail.title')}
          </h2>
          <div style={{ flex: 1 }} />
          <HexButton variant="ghost" size="sm" onClick={onClose}>{t('common.close')}</HexButton>
        </div>

        {error && <div style={{ color: 'var(--color-error)', marginTop: 14, fontSize: 12 }}>{error}</div>}
        {!data && !error && <div style={{ marginTop: 14, color: 'var(--text-secondary)', fontSize: 12 }}>{t('common.loading')}</div>}

        {data && (
          <div style={{ display: 'grid', gap: 11, marginTop: 18, fontSize: 12 }}>
            <Row label="ID" value={data.id} mono />
            <Row label={t('admin.users.col.email')} value={data.email} mono />
            <Row label={t('admin.users.col.name')} value={data.name || t('common.none')} />
            <Row label={t('admin.users.col.role')} value={data.role} />
            <Row label={t('admin.users.col.status')} value={data.is_active ? t('admin.users.statusActive') : t('admin.users.statusInactive')} />
            <Row label={t('admin.users.detail.hasPassword')} value={data.has_password ? t('common.yes') : t('common.no')} />
            <Row label={t('admin.users.detail.oauth')} value={data.oauth_providers?.join(', ') || t('common.none')} />
            <Row label={t('admin.users.detail.activeSessions')} value={String(data.active_session_count)} />
            <Row label={t('admin.users.detail.connections')} value={String(data.connection_count)} />
            <Row label={t('admin.users.detail.created')} value={formatDate(data.created_at)} mono />
            <Row label={t('admin.users.col.lastSeen')} value={formatDate(data.last_seen_at)} mono />
            {data.deactivated_at && (
              <Row label={t('admin.users.detail.deactivated')} value={formatDate(data.deactivated_at)} mono />
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Row({ label, value, mono }) {
  return (
    <div style={{ display: 'flex', gap: 12, alignItems: 'baseline' }}>
      <LabelCaps style={{ fontSize: 10, color: 'var(--text-secondary)', minWidth: 128 }}>{label}</LabelCaps>
      <span style={{
        fontFamily: mono ? "'JetBrains Mono',monospace" : "'Nunito Sans',sans-serif",
        overflowWrap: 'anywhere',
        minWidth: 0,
      }}>
        {value}
      </span>
    </div>
  );
}

function formatDate(value) {
  if (!value) return 'N/A';
  return new Date(value).toLocaleString();
}
