// SchemaPanel.jsx — Schema explorer sidebar.
// Refactored to consume live schema from /api/schema via the Zustand store.

import React from 'react';
import { useTranslation } from 'react-i18next';
import { LabelCaps, StatusBadge, ScanLine } from './Components';
import { useAgentStore } from '../store/useAgentStore';
import { colorForType } from '../utils/typeColor';

export const SchemaPanel = ({ onTableSelect, selectedTable }) => {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const schema = useAgentStore((s) => s.schema);
  const error = useAgentStore((s) => s.schemaError);
  const loading = useAgentStore((s) => s.schemaLoading);

  const [expanded, setExpanded] = React.useState({});
  const toggle = (name) => setExpanded((p) => ({ ...p, [name]: !p[name] }));

  const tables = schema?.tables ?? [];

  return (
    <div style={{
      width: 240, flexShrink: 0, background: 'var(--bg-deep)',
      borderRight: '1px solid rgba(120,90,40,0.4)',
      display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden',
    }}>
      <div style={{ padding: '14px 16px 10px', borderBottom: '1px solid rgba(120,90,40,0.3)' }}>
        <LabelCaps>{t('schema.title', { name: schema?.schema || 'public' })}</LabelCaps>
        <div style={{ marginTop: 4, fontSize: 11, color: 'var(--text-disabled)' }}>
          {t('schema.tableCountWithDb', { count: tables.length, db: 'PostgreSQL' })}
        </div>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: '8px 0' }}>
        {loading && (
          <div style={{ padding: '12px 16px' }}>
            <ScanLine label={t('schema.loading')} />
          </div>
        )}

        {error && !loading && (
          <div style={{ padding: '12px 16px', fontSize: 11, color: 'var(--color-error)', lineHeight: 1.5 }}>
            <div style={{ fontWeight: 700, marginBottom: 4 }}>{t('schema.connectionError')}</div>
            <div style={{ color: 'var(--text-disabled)' }}>{error}</div>
          </div>
        )}

        {!loading && !error && tables.length === 0 && (
          <div style={{ padding: '12px 16px', fontSize: 11, color: 'var(--text-disabled)' }}>
            {t('schema.empty')}
          </div>
        )}

        {tables.map((table) => (
          <div key={table.name}>
            <div
              onClick={() => { toggle(table.name); onTableSelect && onTableSelect(table); }}
              style={{
                display: 'flex', alignItems: 'center', gap: 8,
                padding: '7px 16px', cursor: 'pointer',
                background: selectedTable?.name === table.name ? 'rgba(11,196,227,0.07)' : 'transparent',
                borderLeft: selectedTable?.name === table.name ? '2px solid var(--teal-200)' : '2px solid transparent',
                transition: 'all 150ms',
              }}
              onMouseEnter={(e) => (e.currentTarget.style.background = 'rgba(240,230,211,0.04)')}
              onMouseLeave={(e) => (e.currentTarget.style.background = selectedTable?.name === table.name ? 'rgba(11,196,227,0.07)' : 'transparent')}
            >
              <span style={{ fontSize: 9, color: 'var(--gold-400)', width: 8 }}>
                {expanded[table.name] ? '▼' : '▶'}
              </span>
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="var(--gold-200)" strokeWidth="1.5">
                <ellipse cx="12" cy="5" rx="9" ry="3" />
                <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
                <path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3" />
              </svg>
              <span style={{ fontSize: 12, color: 'var(--text-primary)', flex: 1, fontFamily: "'Nunito Sans',sans-serif" }}>
                {table.name}
              </span>
              {table.row_count != null && (
                <span style={{ fontSize: 9, color: 'var(--text-disabled)' }}>
                  {Number(table.row_count).toLocaleString(locale)}
                </span>
              )}
            </div>

            {expanded[table.name] && (
              <div style={{ paddingBottom: 4 }}>
                {table.columns.map((col) => (
                  <div key={col.name} style={{
                    display: 'flex', alignItems: 'center', gap: 6,
                    padding: '4px 16px 4px 36px', fontSize: 11,
                  }}>
                    {col.is_primary_key && <span style={{ color: 'var(--gold-300)', fontSize: 8, flexShrink: 0 }}>PK</span>}
                    {!col.is_primary_key && <span style={{ width: 14 }} />}
                    <span style={{ color: 'var(--text-secondary)', flex: 1, fontFamily: "'JetBrains Mono',monospace" }}>
                      {col.name}
                    </span>
                    <span style={{
                      fontSize: 9, color: colorForType(col.data_type),
                      fontFamily: "'JetBrains Mono',monospace", opacity: 0.85,
                    }}>
                      {col.data_type}
                    </span>
                  </div>
                ))}
                {table.foreign_keys?.length > 0 && (
                  <div style={{ padding: '4px 16px 4px 36px' }}>
                    {table.foreign_keys.map((fk) => (
                      <div key={fk.column} style={{ fontSize: 9, color: 'var(--text-disabled)', display: 'flex', gap: 4 }}>
                        <span>↗</span>
                        <span style={{ fontFamily: "'JetBrains Mono',monospace" }}>
                          {fk.column} → {fk.ref_table}.{fk.ref_column}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      <div style={{ padding: '10px 16px', borderTop: '1px solid rgba(120,90,40,0.25)' }}>
        <div style={{ fontSize: 10, color: 'var(--text-disabled)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span>localhost:5433</span>
          <StatusBadge status={error ? 'error' : 'success'} label={error ? t('schema.down') : t('schema.connected')} />
        </div>
      </div>
    </div>
  );
};
