// ResultsPanel.jsx — Query results + SQL output panel.
// Same visuals as the kit; consumes the live result object passed in by ChatPanel.

import React from 'react';
import { useTranslation } from 'react-i18next';
import { LabelCaps, StatusBadge, AgentTag } from './Components';

const SQL_KEYWORDS = ['SELECT', 'FROM', 'WHERE', 'GROUP', 'BY', 'ORDER', 'JOIN', 'LEFT',
  'RIGHT', 'INNER', 'OUTER', 'ON', 'AS', 'AND', 'OR', 'LIMIT', 'COUNT', 'SUM', 'AVG',
  'HAVING', 'DISTINCT', 'CASE', 'WHEN', 'THEN', 'ELSE', 'END', 'NULL', 'NOT', 'IN',
  'EXISTS', 'UNION', 'ALL', 'WITH'];

const colorize = (line) =>
  line.split(/(\s+|[(),;])/).map((tok, j) => {
    const up = tok.trim().toUpperCase();
    if (SQL_KEYWORDS.includes(up)) return <span key={j} style={{ color: 'var(--teal-200)' }}>{tok}</span>;
    if (/^'[^']*'$/.test(tok.trim())) return <span key={j} style={{ color: 'var(--color-success)' }}>{tok}</span>;
    if (/^[0-9]+(\.[0-9]+)?$/.test(tok.trim())) return <span key={j} style={{ color: 'var(--gold-300)' }}>{tok}</span>;
    return <span key={j}>{tok}</span>;
  });

const cellRender = (val, locale) => {
  if (val == null) return <span style={{ color: 'var(--text-disabled)', fontStyle: 'italic' }}>null</span>;
  if (typeof val === 'number') return val.toLocaleString(locale);
  // numeric stored as string?
  if (typeof val === 'string' && /^-?[0-9]+(\.[0-9]+)?$/.test(val)) {
    const n = Number(val);
    if (!Number.isNaN(n) && Math.abs(n) < 1e15) return n.toLocaleString(locale);
  }
  return String(val);
};

const isNumericCol = (rows, col) =>
  rows.length > 0 && rows.every((r) => {
    const v = r[col];
    return v == null || typeof v === 'number' || (typeof v === 'string' && /^-?[0-9]+(\.[0-9]+)?$/.test(v));
  });

export const ResultsPanel = ({ result }) => {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const [tab, setTab] = React.useState('results');

  if (!result) {
    return (
      <div style={{
        width: 360, flexShrink: 0, background: 'var(--bg-deep)',
        borderLeft: '1px solid rgba(120,90,40,0.4)',
        display: 'flex', flexDirection: 'column', alignItems: 'center',
        justifyContent: 'center', gap: 12, padding: 24, height: '100%',
      }}>
        <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="var(--gold-400)" strokeWidth="1">
          <ellipse cx="12" cy="5" rx="9" ry="3" />
          <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
          <path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3" />
        </svg>
        <LabelCaps>{t('results.empty.title')}</LabelCaps>
        <div style={{ fontSize: 11, color: 'var(--text-disabled)', textAlign: 'center', lineHeight: 1.6 }}>
          {t('results.empty.line1')}<br />{t('results.empty.line2')}
        </div>
      </div>
    );
  }

  const rows = result.rows || [];
  const columns = result.columns || [];
  const status = result.status || 'success';
  const sql = result.sql || '';

  return (
    <div style={{
      width: 360, flexShrink: 0, background: 'var(--bg-deep)',
      borderLeft: '1px solid rgba(120,90,40,0.4)',
      display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden',
    }}>
      <div style={{ display: 'flex', borderBottom: '1px solid rgba(120,90,40,0.3)', padding: '0 16px' }}>
        {['results', 'sql', 'meta'].map((tabId) => (
          <button key={tabId} onClick={() => setTab(tabId)} style={{
            padding: '11px 14px', background: 'transparent', border: 'none',
            borderBottom: tab === tabId ? '2px solid var(--gold-200)' : '2px solid transparent',
            color: tab === tabId ? 'var(--gold-200)' : 'var(--text-disabled)', cursor: 'pointer',
            fontSize: 10, fontWeight: 700, letterSpacing: '0.15em', textTransform: 'uppercase',
            fontFamily: "'Nunito Sans',sans-serif", marginBottom: -1, transition: 'all 150ms',
          }}>
            {tabId === 'results' ? t('results.tabs.results', { count: rows.length }) : tabId === 'sql' ? t('results.tabs.sql') : t('results.tabs.meta')}
          </button>
        ))}
        <div style={{ flex: 1 }} />
        <div style={{ display: 'flex', alignItems: 'center' }}>
          <StatusBadge status={status} label={status === 'success' ? t('common.ok') : t('common.error')} />
        </div>
      </div>

      <div style={{ flex: 1, overflow: 'auto' }}>
        {tab === 'results' && columns.length > 0 && (
          <table style={{
            width: 'max-content',
            minWidth: '100%',
            borderCollapse: 'collapse',
            fontSize: 12,
          }}>
            <thead>
              <tr style={{ borderBottom: '1px solid rgba(200,170,110,0.35)', position: 'sticky', top: 0, background: 'var(--bg-deep)', zIndex: 1 }}>
                {columns.map((c) => (
                  <th key={c} style={{
                    padding: '8px 14px', textAlign: 'left',
                    fontSize: 9, fontWeight: 700, letterSpacing: '0.15em', textTransform: 'uppercase',
                    color: 'var(--text-secondary)', fontFamily: "'Nunito Sans',sans-serif", whiteSpace: 'nowrap',
                  }}>{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i} style={{ borderBottom: '1px solid rgba(240,230,211,0.04)' }}
                  onMouseEnter={(e) => (e.currentTarget.style.background = 'rgba(26,42,63,0.6)')}
                  onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}>
                  {columns.map((c) => {
                    const numeric = isNumericCol(rows, c);
                    return (
                      <td key={c} style={{
                        padding: '7px 14px',
                        fontFamily: numeric ? "'JetBrains Mono',monospace" : "'Nunito Sans',sans-serif",
                        fontSize: numeric ? 11 : 12,
                        color: numeric ? 'var(--teal-100)' : 'var(--text-primary)',
                        whiteSpace: 'nowrap',
                        maxWidth: 360,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                      }}
                      title={row[c] == null ? '' : String(row[c])}
                      >
                        {cellRender(row[c], locale)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {tab === 'results' && columns.length === 0 && (
          <div style={{ padding: 16, fontSize: 11, color: 'var(--text-disabled)' }}>{t('results.emptyResult')}</div>
        )}

        {tab === 'sql' && (
          <div style={{ padding: 16 }}>
            <LabelCaps style={{ display: 'block', marginBottom: 8 }}>{t('results.generatedSql')}</LabelCaps>
            <div style={{
              background: 'var(--bg-void)', border: '1px solid rgba(11,196,227,0.25)',
              borderRadius: 2, padding: '12px 14px', position: 'relative',
            }}>
              <pre style={{
                fontFamily: "'JetBrains Mono',monospace", fontSize: 11,
                color: 'var(--teal-100)', lineHeight: 1.8, margin: 0, whiteSpace: 'pre-wrap',
              }}>
                {(sql || `-- ${t('results.noSqlCaptured')}`).split('\n').map((line, i) => (
                  <div key={i}>{colorize(line)}</div>
                ))}
              </pre>
              <button onClick={() => navigator.clipboard?.writeText(sql)} style={{
                position: 'absolute', top: 8, right: 8, background: 'transparent',
                border: '1px solid rgba(120,90,40,0.4)', borderRadius: 2,
                color: 'var(--gold-400)', cursor: 'pointer', padding: '2px 8px',
                fontSize: 9, fontWeight: 700, letterSpacing: '0.1em', textTransform: 'uppercase',
                fontFamily: "'Nunito Sans',sans-serif",
              }}>{t('common.copy')}</button>
            </div>
          </div>
        )}

        {tab === 'meta' && (
          <div style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 10 }}>
            {[
              [t('results.meta.agent'), <AgentTag key="a" agent={result.agent || 'sql'} />],
              [t('results.meta.time'), <span key="t" style={{ color: 'var(--teal-100)', fontFamily: 'monospace', fontSize: 12 }}>{result.ms ?? '—'}{result.ms != null ? 'ms' : ''}</span>],
              [t('results.meta.rows'), <span key="r" style={{ color: 'var(--teal-100)', fontFamily: 'monospace', fontSize: 12 }}>{new Intl.NumberFormat(locale).format(rows.length)}</span>],
              [t('results.meta.truncated'), <span key="tr" style={{ color: result.truncated ? 'var(--gold-300)' : 'var(--text-secondary)', fontSize: 11 }}>{result.truncated ? t('common.yes') : t('common.no')}</span>],
              [t('results.meta.model'), <span key="m" style={{ color: 'var(--gold-200)', fontSize: 11 }}>{result.model || 'gpt-4o-mini'}</span>],
            ].map(([k, v]) => (
              <div key={k} style={{
                display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                padding: '8px 0', borderBottom: '1px solid rgba(240,230,211,0.04)',
              }}>
                <LabelCaps>{k}</LabelCaps>
                {v}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
