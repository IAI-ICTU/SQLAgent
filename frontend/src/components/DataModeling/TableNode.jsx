import React from 'react';
import { Handle, Position } from 'reactflow';
import { Database } from 'lucide-react';
import { colorForType } from '../../utils/typeColor';
import {
  MANY_TO_MANY_SOURCE_HANDLE,
  MANY_TO_MANY_TARGET_HANDLE,
  columnHandleId,
} from './relationshipModel';

export const TableNode = ({ data }) => {
  const columns = data.columns || [];
  const fkColumns = new Set((data.foreignKeys || []).map((fk) => fk.column));
  const accent = data.isSelected ? 'var(--teal-200)' : data.isRelated || data.isJunction ? 'var(--gold-200)' : 'rgba(120,90,40,0.72)';
  const opacity = data.isSearchDimmed ? 0.34 : 1;
  const rowCountText = data.rowCount == null ? 'rows n/a' : `${Number(data.rowCount).toLocaleString()} rows`;
  const columnCountText = `${columns.length} cols`;
  const headerBackground = data.isSelected
    ? 'var(--erd-table-header-selected)'
    : data.isJunction
      ? 'var(--erd-table-header-junction)'
      : 'var(--erd-table-header)';

  return (
    <div style={{
      position: 'relative',
      width: 280,
      opacity,
      background: 'var(--erd-table-node-bg)',
      border: `1px solid ${accent}`,
      borderRadius: 4,
      boxShadow: data.isSelected
        ? '0 0 18px rgba(11,196,227,0.24), 0 10px 30px rgba(0,0,0,0.38)'
        : data.isRelated || data.isJunction
          ? '0 0 12px rgba(200,170,110,0.16), 0 8px 24px rgba(0,0,0,0.32)'
          : '0 8px 24px rgba(0,0,0,0.28)',
      overflow: 'visible',
      transition: 'opacity 120ms, border-color 120ms, box-shadow 120ms',
    }}>
      <Handle
        id={MANY_TO_MANY_TARGET_HANDLE}
        type="target"
        position={Position.Top}
        style={relationshipHandleStyle('var(--gold-200)')}
      />
      <Handle
        id={MANY_TO_MANY_SOURCE_HANDLE}
        type="source"
        position={Position.Bottom}
        style={relationshipHandleStyle('var(--gold-200)')}
      />

      <div style={{
        position: 'relative',
        display: 'grid',
        gridTemplateColumns: '28px minmax(0, 1fr) auto',
        alignItems: 'center',
        gap: 9,
        minHeight: 48,
        padding: '8px 11px',
        borderBottom: '1px solid var(--erd-table-header-border)',
        background: headerBackground,
        boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.05)',
        borderTopLeftRadius: 3,
        borderTopRightRadius: 3,
      }}>
        <span style={{
          position: 'absolute',
          top: -1,
          left: -1,
          right: -1,
          height: 2,
          background: `linear-gradient(90deg, transparent, ${accent}, transparent)`,
          opacity: data.isSelected || data.isRelated || data.isJunction ? 0.95 : 0.56,
          borderTopLeftRadius: 4,
          borderTopRightRadius: 4,
          pointerEvents: 'none',
        }} />
        <div style={{
          width: 26,
          height: 26,
          display: 'grid',
          placeItems: 'center',
          color: data.isSelected ? 'var(--teal-100)' : 'var(--gold-200)',
          background: data.isSelected ? 'var(--erd-table-icon-selected-bg)' : 'var(--erd-table-icon-bg)',
          border: `1px solid ${data.isSelected ? 'var(--erd-table-icon-selected-border)' : 'var(--erd-table-icon-border)'}`,
          borderRadius: 3,
          boxShadow: data.isSelected ? '0 0 12px rgba(11,196,227,0.12)' : 'none',
        }}>
          <Database size={14} strokeWidth={1.8} />
        </div>
        <div style={{ minWidth: 0, flex: 1 }}>
          <div style={{
            color: 'var(--text-primary)',
            fontFamily: "'JetBrains Mono',monospace",
            fontWeight: 800,
            fontSize: 13,
            letterSpacing: 0,
            lineHeight: 1.3,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}>
            {data.name}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 5, marginTop: 4, minWidth: 0 }}>
            <MetaPill>{rowCountText}</MetaPill>
            <MetaPill>{columnCountText}</MetaPill>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 4, alignItems: 'center', flexShrink: 0 }}>
          {data.isJunction && (
            <span style={{
              color: 'var(--gold-200)',
              border: '1px solid rgba(200,170,110,0.38)',
              background: 'rgba(200,170,110,0.08)',
              borderRadius: 2,
              padding: '2px 5px',
              fontSize: 8,
              fontWeight: 700,
              letterSpacing: '0.1em',
              fontFamily: "'Nunito Sans',sans-serif",
            }}>
              JUNCTION
            </span>
          )}
        {data.isSearchMatch && (
          <span style={{
            color: 'var(--teal-200)',
            border: '1px solid rgba(11,196,227,0.28)',
            background: 'rgba(11,196,227,0.08)',
            borderRadius: 2,
            padding: '2px 5px',
            fontSize: 8,
            fontWeight: 700,
            letterSpacing: '0.12em',
            fontFamily: "'Nunito Sans',sans-serif",
          }}>
            MATCH
          </span>
        )}
        </div>
      </div>

      <div style={{ padding: '7px 0 9px', background: 'var(--erd-table-body-bg)' }}>
        {columns.map((column) => {
          const isFk = fkColumns.has(column.name);
          return (
            <div key={column.name} style={{
              position: 'relative',
              display: 'grid',
              gridTemplateColumns: '62px minmax(0, 1fr) auto',
              alignItems: 'center',
              gap: 6,
              minHeight: 24,
              padding: '2px 10px',
              fontSize: 11,
            }}>
              <Handle
                id={columnHandleId('target', column.name)}
                type="target"
                position={Position.Left}
                style={columnHandleStyle('var(--gold-200)', 'left')}
              />
              {isFk && (
                <Handle
                  id={columnHandleId('source', column.name)}
                  type="source"
                  position={Position.Right}
                  style={columnHandleStyle('var(--teal-200)', 'right')}
                />
              )}
              <div style={{ display: 'flex', alignItems: 'center', gap: 4, color: 'var(--gold-400)' }}>
                {column.is_primary_key && <ColumnBadge color="var(--gold-300)" label="PK" />}
                {isFk && <ColumnBadge color="var(--teal-200)" label="FK" />}
              </div>
              <span style={{
                minWidth: 0,
                color: column.is_primary_key ? 'var(--text-primary)' : 'var(--text-secondary)',
                fontFamily: "'JetBrains Mono',monospace",
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}>
                {column.name}
              </span>
              <span style={{
                color: colorForType(column.data_type),
                border: `1px solid ${colorForType(column.data_type)}33`,
                background: `${colorForType(column.data_type)}12`,
                borderRadius: 2,
                padding: '1px 5px',
                fontFamily: "'JetBrains Mono',monospace",
                fontSize: 9,
                maxWidth: 96,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}>
                {column.data_type}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};

const ColumnBadge = ({ color, label }) => (
  <span style={{
    color,
    border: `1px solid ${color}55`,
    background: `${color}12`,
    borderRadius: 2,
    padding: '1px 4px',
    fontFamily: "'JetBrains Mono',monospace",
    fontSize: 8,
    fontWeight: 700,
    lineHeight: 1.35,
  }}>
    {label}
  </span>
);

const MetaPill = ({ children }) => (
  <span style={{
    minWidth: 0,
    maxWidth: 108,
    color: 'var(--text-secondary)',
    background: 'var(--erd-table-meta-bg)',
    border: '1px solid var(--erd-table-meta-border)',
    borderRadius: 2,
    padding: '2px 5px',
    fontFamily: "'JetBrains Mono',monospace",
    fontSize: 8,
    fontWeight: 700,
    lineHeight: 1.25,
    overflow: 'hidden',
    textOverflow: 'ellipsis',
    whiteSpace: 'nowrap',
  }}>
    {children}
  </span>
);

const columnHandleStyle = (color, side) => ({
  width: 7,
  height: 7,
  minWidth: 7,
  minHeight: 7,
  borderRadius: 1,
  background: color,
  border: '1px solid var(--bg-void)',
  opacity: 0.9,
  zIndex: 5,
  [side]: -4,
  top: '50%',
});

const relationshipHandleStyle = (color) => ({
  width: 8,
  height: 8,
  minWidth: 8,
  minHeight: 8,
  borderRadius: 1,
  background: color,
  border: '1px solid var(--bg-void)',
  opacity: 0.75,
  zIndex: 5,
});
