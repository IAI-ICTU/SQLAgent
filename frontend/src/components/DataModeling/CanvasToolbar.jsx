import React from 'react';
import { Maximize2, Network, Search } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { LabelCaps } from '../Components';

const iconButton = {
  width: 32,
  height: 32,
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  background: 'rgba(3,151,171,0.12)',
  border: '1px solid rgba(11,196,227,0.32)',
  borderRadius: 2,
  color: 'var(--teal-200)',
  cursor: 'pointer',
};

export const CanvasToolbar = ({
  searchQuery,
  onSearchChange,
  onFitView,
  onAutoLayout,
  savedStatus,
  tableCount,
}) => {
  const { t } = useTranslation();

  return (
    <div style={{
      position: 'absolute',
      top: 14,
      left: 14,
      right: 14,
      zIndex: 10,
      display: 'flex',
      alignItems: 'center',
      gap: 10,
      pointerEvents: 'none',
    }}>
      <div style={{
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        minWidth: 300,
        height: 36,
        padding: '0 10px',
        background: 'var(--surface-strong)',
        border: '1px solid rgba(120,90,40,0.55)',
        borderRadius: 2,
        pointerEvents: 'auto',
        boxShadow: '0 10px 30px rgba(0,0,0,0.35)',
      }}>
        <Search size={14} color="var(--gold-400)" strokeWidth={1.7} />
        <input
          value={searchQuery}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder={t('dataModel.searchTable')}
          aria-label={t('dataModel.searchTable')}
          style={{
            flex: 1,
            height: 28,
            minWidth: 0,
            background: 'transparent',
            border: 'none',
            outline: 'none',
            color: 'var(--text-primary)',
            fontFamily: "'JetBrains Mono',monospace",
            fontSize: 11,
          }}
        />
        <LabelCaps style={{ color: 'var(--text-disabled)' }}>{t('dataModel.tableCount', { count: tableCount })}</LabelCaps>
      </div>

      <button type="button" title={t('dataModel.fitView')} aria-label={t('dataModel.fitView')} onClick={onFitView} style={{ ...iconButton, pointerEvents: 'auto' }}>
        <Maximize2 size={15} strokeWidth={1.7} />
      </button>
      <button type="button" title={t('dataModel.autoLayout')} aria-label={t('dataModel.autoLayout')} onClick={onAutoLayout} style={{ ...iconButton, pointerEvents: 'auto' }}>
        <Network size={15} strokeWidth={1.7} />
      </button>

      <div style={{ flex: 1 }} />

      <div style={{
        pointerEvents: 'auto',
        height: 30,
        display: 'flex',
        alignItems: 'center',
        padding: '0 10px',
        background: 'var(--surface-strong)',
        border: '1px solid rgba(120,90,40,0.38)',
        borderRadius: 2,
        color: savedStatus === 'saved' ? 'var(--color-success)' : 'var(--gold-300)',
        fontFamily: "'Nunito Sans',sans-serif",
        fontSize: 9,
        fontWeight: 700,
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
      }}>
        {savedStatus === 'saved' ? t('dataModel.saved') : t('dataModel.unsaved')}
      </div>
    </div>
  );
};
