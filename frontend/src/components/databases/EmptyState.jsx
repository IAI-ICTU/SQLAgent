import React from 'react';
import { useTranslation } from 'react-i18next';

export function EmptyState({ onAdd }) {
  const { t } = useTranslation();
  return (
    <div style={{
      padding: '48px 24px',
      textAlign: 'center',
      border: '1px dashed rgba(120,90,40,0.4)',
      borderRadius: 2,
    }}>
      <div style={{ fontSize: 13, color: 'var(--text-primary)', letterSpacing: '0.06em', marginBottom: 6, fontWeight: 700 }}>
        {t('databases.empty.title')}
      </div>
      <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 14 }}>
        {t('databases.empty.desc')}
      </div>
      <button onClick={onAdd} style={{
        background: 'linear-gradient(180deg,var(--gold-300),var(--gold-400))',
        border: 'none',
        borderRadius: 2,
        padding: '8px 18px',
        cursor: 'pointer',
        color: 'var(--text-inverse)',
        fontSize: 10,
        fontWeight: 700,
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
      }}>
        {t('databases.addConnection')}
      </button>
    </div>
  );
}
