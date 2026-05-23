import React from 'react';
import { useTranslation } from 'react-i18next';

const TYPE_COLORS = {
  postgresql: '#336791',
  mysql: '#00758F',
  sqlite: 'var(--color-success)',
};

export function ConnectionCard({ conn, onUse, onOpen, onEdit, onDelete }) {
  const { t } = useTranslation();
  const color = TYPE_COLORS[conn.db_type] || 'var(--text-disabled)';
  const endpoint = conn.db_type === 'sqlite'
    ? conn.database
    : `${conn.username || '-'}@${conn.host || '-'}:${conn.port || '-'}/${conn.database || '-'}`;

  return (
    <div style={{
      position: 'relative',
      minHeight: 142,
      background: 'var(--bg-raised)',
      border: `1px solid ${conn.is_active ? 'var(--gold-200)' : 'rgba(120,90,40,0.35)'}`,
      borderRadius: 2,
      padding: 16,
      display: 'flex',
      flexDirection: 'column',
      gap: 10,
    }}>
      {conn.is_active && (
        <span style={{
          position: 'absolute',
          top: -10,
          right: 12,
          background: 'var(--gold-200)',
          color: 'var(--text-inverse)',
          padding: '2px 8px',
          fontSize: 9,
          fontWeight: 700,
          letterSpacing: '0.16em',
          textTransform: 'uppercase',
        }}>
          {t('databases.active')}
        </span>
      )}

      <div>
        <div style={{ fontSize: 13, color: 'var(--text-primary)', fontWeight: 700, letterSpacing: '0.06em' }}>
          {conn.name}
        </div>
        <div style={{ marginTop: 4, fontSize: 9, color, letterSpacing: '0.16em', textTransform: 'uppercase' }}>
          {conn.db_type}
        </div>
      </div>

      <div style={{
        fontSize: 10,
        color: 'var(--text-secondary)',
        fontFamily: "'JetBrains Mono',monospace",
        overflowWrap: 'anywhere',
      }}>
        {endpoint}
      </div>

      <div style={{ flex: 1 }} />
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {conn.is_active
          ? <button onClick={onOpen} style={mini('gold')}>{t('databases.openWorkspace')}</button>
          : <button onClick={onUse} style={mini('gold')}>{t('databases.useThis')}</button>}
        <button onClick={onEdit} style={mini()}>{t('common.edit')}</button>
        <button onClick={onDelete} style={mini('red')}>{t('common.delete')}</button>
      </div>
    </div>
  );
}

function mini(variant) {
  const base = {
    background: 'transparent',
    border: '1px solid rgba(120,90,40,0.35)',
    borderRadius: 2,
    padding: '4px 10px',
    cursor: 'pointer',
    fontSize: 9,
    fontWeight: 700,
    letterSpacing: '0.14em',
    textTransform: 'uppercase',
    fontFamily: "'Nunito Sans',sans-serif",
    color: 'var(--gold-400)',
  };
  if (variant === 'gold') return { ...base, color: 'var(--gold-200)', borderColor: 'var(--gold-200)' };
  if (variant === 'red') return { ...base, color: 'var(--color-error)', borderColor: 'rgba(200,47,49,0.5)' };
  return base;
}
