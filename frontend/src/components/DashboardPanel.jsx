// DashboardPanel — per-user dashboard of pinned query tiles.
// Inspired by Wren AI's Dashboard but simplified: no drag-resize (use up/down
// reorder), no cron (use a simple seconds-interval auto-refresh toggle).

import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  ArrowDown, ArrowUp, Pencil, RefreshCw, Trash2, X, Check,
} from 'lucide-react';
import {
  deleteTile,
  fetchTileData,
  getDashboard,
  moveTile,
  updateDashboardSettings,
  updateTile,
} from '../api/dashboard';
import { HexButton, LabelCaps, ScanLine, StatusBadge } from './Components';
import { InlineChart } from './charts/InlineChart';

const DASHBOARD_QUERY_KEY = ['dashboard'];

const TILE_TYPE_LABELS = {
  table: 'knowledge.title' /* placeholder; uses dashboard.tile.* below */,
};

export function DashboardPanel() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const dashboardQuery = useQuery({
    queryKey: DASHBOARD_QUERY_KEY,
    queryFn: getDashboard,
  });

  const settingsMut = useMutation({
    mutationFn: updateDashboardSettings,
    onSuccess: (data) => qc.setQueryData(DASHBOARD_QUERY_KEY, data),
  });

  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: ['dashboard.tile.data'] });
  };

  if (dashboardQuery.isLoading) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--bg-deep)' }}>
        <ScanLine label={t('common.loading')} />
      </div>
    );
  }
  if (dashboardQuery.error) {
    return (
      <div style={{ flex: 1, padding: 24, color: 'var(--color-error)', background: 'var(--bg-deep)' }}>
        {dashboardQuery.error.message}
      </div>
    );
  }

  const dashboard = dashboardQuery.data;
  const tiles = dashboard?.tiles || [];

  return (
    <div style={{
      flex: 1, display: 'flex', flexDirection: 'column',
      minHeight: 0, background: 'var(--bg-deep)', overflow: 'hidden',
    }}>
      <div style={{
        padding: '14px 24px',
        borderBottom: '1px solid rgba(120,90,40,0.3)',
        display: 'flex', alignItems: 'center', gap: 16,
      }}>
        <div style={{ flex: 1 }}>
          <span style={{
            fontFamily: "'BeaufortforLOL','Cinzel',serif",
            fontSize: 16,
            fontWeight: 700,
            color: 'var(--gold-200)',
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
          }}>
            {t('dashboard.title')}
          </span>
          <span style={{ marginLeft: 12, fontSize: 11, color: 'var(--text-disabled)' }}>
            {t('dashboard.tileCount', { count: tiles.length })}
          </span>
        </div>

        <AutoRefreshControls
          enabled={!!dashboard?.auto_refresh_enabled}
          seconds={dashboard?.auto_refresh_seconds || 60}
          onToggle={(value) => settingsMut.mutate({ auto_refresh_enabled: value })}
          onChangeSeconds={(value) => settingsMut.mutate({ auto_refresh_seconds: value })}
          submitting={settingsMut.isPending}
        />

        <HexButton variant="secondary" size="sm" onClick={refreshAll}>
          <RefreshCw size={11} /> {t('dashboard.refreshAll')}
        </HexButton>
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: '20px 24px' }}>
        {tiles.length === 0 ? (
          <EmptyState />
        ) : (
          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))',
            gap: 16,
          }}>
            {tiles.map((tile, idx) => (
              <DashboardTile
                key={tile.id}
                tile={tile}
                isFirst={idx === 0}
                isLast={idx === tiles.length - 1}
                autoRefreshEnabled={!!dashboard?.auto_refresh_enabled}
                autoRefreshSeconds={dashboard?.auto_refresh_seconds || 60}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// ===================================================================== //
// Auto-refresh controls
// ===================================================================== //

function AutoRefreshControls({ enabled, seconds, onToggle, onChangeSeconds, submitting }) {
  const { t } = useTranslation();
  const [draftSeconds, setDraftSeconds] = React.useState(seconds);
  React.useEffect(() => setDraftSeconds(seconds), [seconds]);

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <LabelCaps>{t('dashboard.autoRefresh')}</LabelCaps>
      <button
        type="button"
        onClick={() => onToggle(!enabled)}
        disabled={submitting}
        style={{
          width: 40, height: 20, borderRadius: 2, cursor: 'pointer', border: 'none',
          background: enabled ? 'linear-gradient(180deg,var(--gold-300),var(--gold-400))' : 'var(--bg-elevated)',
          fontSize: 8, fontWeight: 700, color: enabled ? 'var(--text-inverse)' : 'var(--text-disabled)',
          letterSpacing: '0.1em', textTransform: 'uppercase',
        }}
      >
        {enabled ? t('settings.display.on') : t('settings.display.off')}
      </button>
      <input
        type="number"
        min={10}
        max={3600}
        step={5}
        value={draftSeconds}
        disabled={!enabled || submitting}
        onChange={(e) => setDraftSeconds(Number(e.target.value))}
        onBlur={() => {
          if (draftSeconds !== seconds && draftSeconds >= 10 && draftSeconds <= 3600) {
            onChangeSeconds(draftSeconds);
          }
        }}
        style={{
          width: 60, height: 24, padding: '0 6px',
          background: 'var(--bg-card)',
          border: '1px solid rgba(120,90,40,0.45)',
          borderRadius: 2, color: 'var(--text-primary)',
          fontFamily: "'JetBrains Mono',monospace", fontSize: 11,
          opacity: enabled ? 1 : 0.5,
        }}
      />
      <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>{t('dashboard.seconds')}</span>
    </div>
  );
}

// ===================================================================== //
// DashboardTile
// ===================================================================== //

function DashboardTile({ tile, isFirst, isLast, autoRefreshEnabled, autoRefreshSeconds }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [editing, setEditing] = React.useState(false);

  const dataQuery = useQuery({
    queryKey: ['dashboard.tile.data', tile.id],
    queryFn: () => fetchTileData(tile.id),
    refetchInterval: autoRefreshEnabled ? autoRefreshSeconds * 1000 : false,
    refetchIntervalInBackground: false,
    retry: false,
  });

  const updateMut = useMutation({
    mutationFn: (payload) => updateTile(tile.id, payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
      qc.invalidateQueries({ queryKey: ['dashboard.tile.data', tile.id] });
      setEditing(false);
    },
  });
  const deleteMut = useMutation({
    mutationFn: () => deleteTile(tile.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY }),
  });
  const moveMut = useMutation({
    mutationFn: (direction) => moveTile(tile.id, direction),
    onSuccess: () => qc.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY }),
  });

  return (
    <div style={tileCardStyle}>
      <div style={tileHeaderStyle}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{
            fontSize: 9, color: 'var(--gold-400)', letterSpacing: '0.14em',
            textTransform: 'uppercase', marginBottom: 4,
          }}>
            {t(`dashboard.tile.types.${tile.tile_type}`)}
          </div>
          <div style={{
            fontSize: 14, fontWeight: 700, color: 'var(--text-primary)',
            fontFamily: "'Nunito Sans',sans-serif",
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}>
            {tile.title}
          </div>
        </div>
        <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
          <IconButton
            title={t('dashboard.moveUp')}
            onClick={() => moveMut.mutate('up')}
            disabled={isFirst || moveMut.isPending}
          >
            <ArrowUp size={11} />
          </IconButton>
          <IconButton
            title={t('dashboard.moveDown')}
            onClick={() => moveMut.mutate('down')}
            disabled={isLast || moveMut.isPending}
          >
            <ArrowDown size={11} />
          </IconButton>
          <IconButton
            title={t('common.edit')}
            onClick={() => setEditing(true)}
          >
            <Pencil size={11} />
          </IconButton>
          <IconButton
            title={t('dashboard.refresh')}
            onClick={() => dataQuery.refetch()}
            disabled={dataQuery.isFetching}
          >
            <RefreshCw size={11} />
          </IconButton>
          <IconButton
            title={t('common.delete')}
            onClick={() => {
              if (window.confirm(t('dashboard.confirmDelete'))) deleteMut.mutate();
            }}
            variant="danger"
          >
            <Trash2 size={11} />
          </IconButton>
        </div>
      </div>

      {editing && (
        <TileEditor
          tile={tile}
          columns={dataQuery.data?.columns || []}
          onCancel={() => setEditing(false)}
          onSubmit={(payload) => updateMut.mutate(payload)}
          submitting={updateMut.isPending}
          error={updateMut.error}
        />
      )}

      <div style={{ padding: editing ? 0 : '12px 16px 14px', minHeight: 120 }}>
        {dataQuery.isLoading && <ScanLine label={t('dashboard.loadingData')} />}
        {dataQuery.error && (
          <div style={errorBoxStyle}>
            <StatusBadge status="error" label={t('common.error')} />
            <div style={{ marginTop: 6, fontSize: 11, color: 'var(--text-secondary)' }}>
              {dataQuery.error.message}
            </div>
          </div>
        )}
        {dataQuery.data && !editing && (
          <TileBody tile={tile} data={dataQuery.data} />
        )}
      </div>

      <div style={tileFooterStyle}>
        {dataQuery.dataUpdatedAt > 0 && (
          <span>
            {t('dashboard.lastUpdated', {
              time: new Date(dataQuery.dataUpdatedAt).toLocaleTimeString(),
            })}
          </span>
        )}
      </div>
    </div>
  );
}

// ===================================================================== //
// Tile body — renders based on tile_type
// ===================================================================== //

function TileBody({ tile, data }) {
  const { t } = useTranslation();
  const rows = data.rows || [];
  const columns = data.columns || [];

  if (rows.length === 0) {
    return <EmptyDataState text={t('dashboard.noData')} />;
  }

  if (tile.tile_type === 'number') return <NumberTile tile={tile} rows={rows} columns={columns} />;
  if (tile.tile_type === 'bar') return <BarTile tile={tile} rows={rows} columns={columns} />;
  return <TableTile rows={rows} columns={columns} />;
}

function TableTile({ rows, columns }) {
  return (
    <div style={{
      maxHeight: 280, overflow: 'auto',
      border: '1px solid rgba(120,90,40,0.25)', borderRadius: 2,
    }}>
      <table style={{
        width: 'max-content', minWidth: '100%',
        borderCollapse: 'collapse', fontSize: 12,
      }}>
        <thead>
          <tr style={{
            borderBottom: '1px solid rgba(200,170,110,0.35)',
            position: 'sticky', top: 0, background: 'var(--bg-deep)', zIndex: 1,
          }}>
            {columns.map((c) => (
              <th key={c} style={{
                padding: '6px 12px', textAlign: 'left',
                fontSize: 9, fontWeight: 700, letterSpacing: '0.14em',
                textTransform: 'uppercase', color: 'var(--text-secondary)',
                fontFamily: "'Nunito Sans',sans-serif", whiteSpace: 'nowrap',
              }}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} style={{ borderBottom: '1px solid rgba(240,230,211,0.04)' }}>
              {columns.map((c) => (
                <td key={c} style={{
                  padding: '5px 12px', fontSize: 11.5,
                  fontFamily: "'JetBrains Mono',monospace",
                  color: 'var(--text-primary)', whiteSpace: 'nowrap',
                  maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis',
                }}
                title={row[c] == null ? '' : String(row[c])}
                >
                  {row[c] == null ? <span style={{ color: 'var(--text-disabled)', fontStyle: 'italic' }}>null</span> : String(row[c])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function NumberTile({ tile, rows, columns }) {
  const valueField = tile.config?.value_field
    || columns.find((c) => isNumericColumn(rows, c))
    || columns[0];
  const raw = rows[0]?.[valueField];
  const num = Number(raw);
  const display = Number.isFinite(num)
    ? num.toLocaleString()
    : (raw == null ? '—' : String(raw));

  return (
    <div style={{ padding: '12px 4px', textAlign: 'center' }}>
      <div style={{
        fontFamily: "'JetBrains Mono',monospace",
        fontSize: 42,
        fontWeight: 700,
        color: 'var(--gold-200)',
        lineHeight: 1.1,
      }}>
        {display}
      </div>
      <div style={{ fontSize: 10, color: 'var(--text-disabled)', marginTop: 6, letterSpacing: '0.15em', textTransform: 'uppercase' }}>
        {valueField}
      </div>
    </div>
  );
}

function BarTile({ tile, rows, columns }) {
  const xField = tile.config?.x_field
    || columns.find((c) => !isNumericColumn(rows, c))
    || columns[0];
  const yField = tile.config?.y_field
    || columns.find((c) => isNumericColumn(rows, c) && c !== xField)
    || columns.find((c) => c !== xField);

  const data = rows.slice(0, 12).map((r) => ({
    label: String(r[xField] ?? ''),
    value: Number(r[yField]) || 0,
  }));

  const spec = {
    type: 'bar',
    title: tile.title,
    color: tile.config?.color || 'teal',
    data,
  };
  return <InlineChart spec={spec} />;
}

// ===================================================================== //
// Tile editor (edit title + type + config)
// ===================================================================== //

function TileEditor({ tile, columns, onCancel, onSubmit, submitting, error }) {
  const { t } = useTranslation();
  const [title, setTitle] = React.useState(tile.title || '');
  const [tileType, setTileType] = React.useState(tile.tile_type || 'table');
  const [valueField, setValueField] = React.useState(tile.config?.value_field || '');
  const [xField, setXField] = React.useState(tile.config?.x_field || '');
  const [yField, setYField] = React.useState(tile.config?.y_field || '');

  const handleSubmit = () => {
    const trimmedTitle = title.trim();
    if (!trimmedTitle) return;
    const config = {};
    if (tileType === 'number' && valueField) config.value_field = valueField;
    if (tileType === 'bar') {
      if (xField) config.x_field = xField;
      if (yField) config.y_field = yField;
    }
    onSubmit({ title: trimmedTitle, tile_type: tileType, config });
  };

  return (
    <div style={{ padding: '12px 16px 14px', borderTop: '1px solid rgba(120,90,40,0.25)' }}>
      <LabelCaps>{t('dashboard.editor.title')}</LabelCaps>
      <input
        type="text"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        style={inputStyle}
      />
      <div style={{ marginTop: 8 }}>
        <LabelCaps>{t('dashboard.editor.type')}</LabelCaps>
        <div style={{ display: 'flex', gap: 6, marginTop: 4 }}>
          {['table', 'bar', 'number'].map((typ) => (
            <button
              key={typ}
              type="button"
              onClick={() => setTileType(typ)}
              style={{
                padding: '4px 10px',
                background: tileType === typ ? 'rgba(11,196,227,0.1)' : 'transparent',
                border: `1px solid ${tileType === typ ? 'rgba(11,196,227,0.45)' : 'rgba(120,90,40,0.4)'}`,
                color: tileType === typ ? 'var(--teal-200)' : 'var(--gold-400)',
                fontSize: 10, fontWeight: 700, letterSpacing: '0.12em',
                textTransform: 'uppercase', cursor: 'pointer',
                fontFamily: "'Nunito Sans',sans-serif",
                borderRadius: 2,
              }}
            >
              {t(`dashboard.tile.types.${typ}`)}
            </button>
          ))}
        </div>
      </div>
      {tileType === 'number' && columns.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <LabelCaps>{t('dashboard.editor.valueField')}</LabelCaps>
          <ColumnSelect value={valueField} onChange={setValueField} columns={columns} />
        </div>
      )}
      {tileType === 'bar' && columns.length > 0 && (
        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
          <div style={{ flex: 1 }}>
            <LabelCaps>{t('dashboard.editor.xField')}</LabelCaps>
            <ColumnSelect value={xField} onChange={setXField} columns={columns} />
          </div>
          <div style={{ flex: 1 }}>
            <LabelCaps>{t('dashboard.editor.yField')}</LabelCaps>
            <ColumnSelect value={yField} onChange={setYField} columns={columns} />
          </div>
        </div>
      )}
      {error && (
        <div style={{
          marginTop: 8, padding: '6px 10px', fontSize: 11,
          color: 'var(--color-error)', border: '1px solid rgba(200,47,49,0.35)',
          background: 'rgba(200,47,49,0.08)', borderRadius: 2,
        }}>
          {error.message}
        </div>
      )}
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, marginTop: 10 }}>
        <HexButton variant="ghost" size="sm" onClick={onCancel}>
          <X size={11} /> {t('common.cancel')}
        </HexButton>
        <HexButton variant="primary" size="sm" onClick={handleSubmit} disabled={submitting || !title.trim()}>
          <Check size={11} /> {submitting ? t('common.processing') : t('common.save')}
        </HexButton>
      </div>
    </div>
  );
}

function ColumnSelect({ value, onChange, columns }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      style={{
        ...inputStyle,
        height: 28, padding: '0 8px',
        fontFamily: "'JetBrains Mono',monospace",
      }}
    >
      <option value="">—</option>
      {columns.map((c) => (
        <option key={c} value={c}>{c}</option>
      ))}
    </select>
  );
}

// ===================================================================== //
// Atoms
// ===================================================================== //

function IconButton({ children, onClick, title, variant, disabled }) {
  const isDanger = variant === 'danger';
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      disabled={disabled}
      style={{
        width: 24, height: 24,
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        background: 'transparent',
        border: `1px solid ${isDanger ? 'rgba(200,47,49,0.4)' : 'rgba(120,90,40,0.4)'}`,
        borderRadius: 2,
        color: isDanger ? 'var(--color-error)' : 'var(--gold-200)',
        cursor: disabled ? 'default' : 'pointer',
        opacity: disabled ? 0.4 : 1,
      }}
    >
      {children}
    </button>
  );
}

function EmptyState() {
  const { t } = useTranslation();
  return (
    <div style={{
      padding: '64px 32px', textAlign: 'center',
      border: '1px dashed rgba(120,90,40,0.35)', borderRadius: 2,
      background: 'var(--surface-glass)', color: 'var(--text-secondary)',
    }}>
      <LabelCaps style={{ display: 'block', marginBottom: 8 }}>{t('dashboard.empty.title')}</LabelCaps>
      <div style={{ fontSize: 12, color: 'var(--text-disabled)', maxWidth: 480, margin: '0 auto', lineHeight: 1.7 }}>
        {t('dashboard.empty.desc')}
      </div>
    </div>
  );
}

function EmptyDataState({ text }) {
  return (
    <div style={{
      padding: '24px 8px', textAlign: 'center', fontSize: 11,
      color: 'var(--text-disabled)', fontStyle: 'italic',
    }}>
      {text}
    </div>
  );
}

function isNumericColumn(rows, col) {
  return rows.length > 0 && rows.every((r) => {
    const v = r[col];
    return v == null || typeof v === 'number'
      || (typeof v === 'string' && /^-?[0-9]+(\.[0-9]+)?$/.test(v));
  });
}

// keep TILE_TYPE_LABELS reference live
void TILE_TYPE_LABELS;

const tileCardStyle = {
  background: 'var(--bg-raised)',
  border: '1px solid rgba(120,90,40,0.35)',
  borderRadius: 2,
  display: 'flex',
  flexDirection: 'column',
};

const tileHeaderStyle = {
  display: 'flex',
  alignItems: 'flex-start',
  gap: 10,
  padding: '12px 16px',
  borderBottom: '1px solid rgba(120,90,40,0.25)',
};

const tileFooterStyle = {
  padding: '6px 16px',
  borderTop: '1px solid rgba(120,90,40,0.2)',
  fontSize: 9,
  color: 'var(--text-disabled)',
  fontFamily: "'JetBrains Mono',monospace",
};

const errorBoxStyle = {
  padding: '12px',
  border: '1px solid rgba(200,47,49,0.35)',
  background: 'rgba(200,47,49,0.06)',
  borderRadius: 2,
};

const inputStyle = {
  marginTop: 4,
  width: '100%',
  height: 28,
  background: 'var(--bg-card)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  padding: '0 8px',
  fontSize: 12,
  fontFamily: "'Nunito Sans',sans-serif",
  outline: 'none',
  boxSizing: 'border-box',
};
