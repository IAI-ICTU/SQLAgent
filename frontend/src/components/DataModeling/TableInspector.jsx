import React from 'react';
import { ArrowRight, FileSearch, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { HexButton, LabelCaps, StatusBadge } from '../Components';
import { fetchTablePreview } from '../../api/agents';
import { colorForType } from '../../utils/typeColor';

const INSPECTOR_WIDTH_KEY = 'erd:table-inspector-width';
const MIN_INSPECTOR_WIDTH = 320;
const MAX_INSPECTOR_WIDTH = 1080;
const DEFAULT_INSPECTOR_WIDTH = 420;

export const TableInspector = ({
  table,
  incoming = [],
  outgoing = [],
  manyToMany = [],
  junction = null,
  loadPreviewData = fetchTablePreview,
  onClose,
}) => {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const numberFormatter = React.useMemo(() => new Intl.NumberFormat(locale), [locale]);

  const [preview, setPreview] = React.useState(null);
  const [previewLoading, setPreviewLoading] = React.useState(false);
  const [previewError, setPreviewError] = React.useState('');
  const panelRef = React.useRef(null);
  const [width, setWidth] = React.useState(() => {
    if (typeof window === 'undefined') return DEFAULT_INSPECTOR_WIDTH;
    const saved = Number(window.localStorage.getItem(INSPECTOR_WIDTH_KEY));
    return clampInspectorWidth(Number.isFinite(saved) && saved > 0 ? saved : DEFAULT_INSPECTOR_WIDTH);
  });
  const [resizing, setResizing] = React.useState(false);

  React.useEffect(() => {
    setPreview(null);
    setPreviewError('');
    setPreviewLoading(false);
  }, [table?.name, table?.schema, table?.schema_name]);

  if (!table) return null;

  const fkColumns = new Set((table.foreign_keys || []).map((fk) => fk.column));

  const startResize = (event) => {
    event.preventDefault();
    event.stopPropagation();
    setResizing(true);

    const previousCursor = document.body.style.cursor;
    const previousUserSelect = document.body.style.userSelect;
    document.body.style.cursor = 'ew-resize';
    document.body.style.userSelect = 'none';

    const onMove = (moveEvent) => {
      const bounds = panelRef.current?.parentElement?.getBoundingClientRect();
      const rightEdge = bounds?.right ?? window.innerWidth;
      const nextWidth = clampInspectorWidth(rightEdge - moveEvent.clientX, bounds?.width);
      setWidth(nextWidth);
    };

    const onUp = () => {
      setResizing(false);
      document.body.style.cursor = previousCursor;
      document.body.style.userSelect = previousUserSelect;
      const finalWidth = panelRef.current?.getBoundingClientRect().width;
      if (finalWidth) {
        window.localStorage.setItem(INSPECTOR_WIDTH_KEY, String(Math.round(finalWidth)));
      }
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
    };

    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
  };

  const loadPreview = async () => {
    if (previewLoading) return;
    setPreviewLoading(true);
    setPreviewError('');
    try {
      const data = await loadPreviewData({
        schemaName: table.schema || table.schema_name || 'public',
        tableName: table.name,
        limit: 20,
      });
      setPreview(data);
    } catch (err) {
      setPreviewError(err?.message || String(err));
    } finally {
      setPreviewLoading(false);
    }
  };

  return (
    <aside style={{
      width,
      position: 'absolute',
      top: 0,
      right: 0,
      bottom: 0,
      zIndex: 12,
      background: 'var(--bg-deep)',
      borderLeft: '1px solid rgba(200,170,110,0.46)',
      boxShadow: '-20px 0 48px rgba(0,0,0,0.42)',
      display: 'flex',
      flexDirection: 'column',
    }} ref={panelRef}>
      <button
        type="button"
        aria-label={t('dataModel.resizeInspector')}
        title={t('dataModel.resizePanel')}
        onPointerDown={startResize}
        style={{
          position: 'absolute',
          top: 0,
          left: -5,
          bottom: 0,
          width: 10,
          padding: 0,
          border: 'none',
          background: resizing ? 'rgba(11,196,227,0.16)' : 'transparent',
          cursor: 'ew-resize',
          zIndex: 2,
        }}
      >
        <span style={{
          position: 'absolute',
          top: 0,
          left: 4,
          bottom: 0,
          width: 1,
          background: resizing ? 'var(--teal-200)' : 'rgba(200,170,110,0.46)',
          boxShadow: resizing ? '0 0 10px rgba(11,196,227,0.65)' : 'none',
        }} />
      </button>
      <div style={{
        padding: '16px 16px 12px',
        borderBottom: '1px solid rgba(120,90,40,0.35)',
        display: 'flex',
        alignItems: 'flex-start',
        gap: 10,
      }}>
        <div style={{ minWidth: 0, flex: 1 }}>
          <LabelCaps>{table.schema || table.schema_name || 'public'}</LabelCaps>
          <div style={{
            marginTop: 4,
            color: 'var(--text-primary)',
            fontFamily: "'BeaufortforLOL','Cinzel',serif",
            fontSize: 20,
            fontWeight: 700,
            overflowWrap: 'anywhere',
          }}>
            {table.name}
          </div>
          <div style={{ marginTop: 8, display: 'flex', gap: 8, alignItems: 'center' }}>
            <StatusBadge status="gold" label={t('dataModel.columnCount', { count: table.columns?.length || 0 })} />
            {junction && <StatusBadge status="warning" label={t('dataModel.junction')} />}
            <span style={{ color: 'var(--text-disabled)', fontFamily: "'JetBrains Mono',monospace", fontSize: 10 }}>
              {table.row_count == null
                ? t('dataModel.rowsUnavailable')
                : t('dataModel.rowCount', {
                    count: Number(table.row_count),
                    formatted: numberFormatter.format(Number(table.row_count)),
                  })}
            </span>
          </div>
        </div>
        <button type="button" aria-label={t('dataModel.closeInspector')} onClick={onClose} style={{
          width: 28,
          height: 28,
          border: '1px solid rgba(120,90,40,0.4)',
          background: 'transparent',
          color: 'var(--gold-400)',
          borderRadius: 2,
          cursor: 'pointer',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          flexShrink: 0,
        }}>
          <X size={14} strokeWidth={1.8} />
        </button>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: '14px 16px' }}>
        <LabelCaps>{t('dataModel.columns')}</LabelCaps>
        <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 5 }}>
          {(table.columns || []).map((column) => (
            <div key={column.name} style={{
              display: 'grid',
              gridTemplateColumns: 'minmax(0,1fr) auto',
              gap: 8,
              alignItems: 'center',
              padding: '7px 8px',
              background: 'var(--bg-card)',
              border: '1px solid rgba(120,90,40,0.28)',
              borderRadius: 2,
            }}>
              <div style={{ minWidth: 0 }}>
                <div style={{
                  color: 'var(--text-primary)',
                  fontFamily: "'JetBrains Mono',monospace",
                  fontSize: 11,
                  overflowWrap: 'anywhere',
                }}>
                  {column.name}
                </div>
                <div style={{ marginTop: 3, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {column.is_primary_key && <span style={{ color: 'var(--gold-300)', fontSize: 9, fontWeight: 700 }}>PK</span>}
                  {fkColumns.has(column.name) && <span style={{ color: 'var(--teal-200)', fontSize: 9, fontWeight: 700 }}>FK</span>}
                  {!column.is_nullable && <span style={{ color: 'var(--gold-200)', fontSize: 9, fontWeight: 700 }}>NOT NULL</span>}
                  {column.default && <span style={{ color: 'var(--text-disabled)', fontSize: 9, fontFamily: "'JetBrains Mono',monospace" }}>{t('dataModel.defaultValue')}</span>}
                </div>
              </div>
              <span style={{
                color: colorForType(column.data_type),
                border: `1px solid ${colorForType(column.data_type)}33`,
                background: `${colorForType(column.data_type)}12`,
                borderRadius: 2,
                padding: '2px 6px',
                fontFamily: "'JetBrains Mono',monospace",
                fontSize: 9,
                maxWidth: 112,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}>
                {column.data_type}
              </span>
            </div>
          ))}
        </div>

        <div style={{ marginTop: 18 }}>
          <LabelCaps>{t('dataModel.relationships')}</LabelCaps>
          <RelationList title={t('dataModel.references')} items={outgoing} />
          <RelationList title={t('dataModel.referencedBy')} items={incoming} />
          <RelationList title={t('dataModel.manyToMany')} items={manyToMany} />
        </div>

        {(preview || previewError || previewLoading) && (
          <PreviewDataPanel
            preview={preview}
            loading={previewLoading}
            error={previewError}
          />
        )}
      </div>

      <div style={{ padding: 16, borderTop: '1px solid rgba(120,90,40,0.35)' }}>
        <HexButton
          variant="teal"
          size="sm"
          onClick={loadPreview}
          disabled={previewLoading}
          style={{ width: '100%', justifyContent: 'center' }}
        >
          <FileSearch size={13} />
          {previewLoading ? t('dataModel.loadingPreview') : t('dataModel.previewDataSample', { count: 20 })}
        </HexButton>
      </div>
    </aside>
  );
};

const PreviewDataPanel = ({ preview, loading, error }) => {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const numberFormatter = React.useMemo(() => new Intl.NumberFormat(locale), [locale]);
  const columns = preview?.columns || [];
  const rows = preview?.rows || [];

  return (
    <div style={{ marginTop: 18 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
        <LabelCaps>{t('dataModel.previewData')}</LabelCaps>
        {preview && (
          <span style={{ color: 'var(--text-disabled)', fontFamily: "'JetBrains Mono',monospace", fontSize: 10 }}>
            {t('dataModel.previewRows', { count: rows.length, formatted: numberFormatter.format(rows.length), total: 20 })}
          </span>
        )}
      </div>

      {loading && (
        <div style={{
          marginTop: 8,
          padding: '9px 10px',
          border: '1px solid rgba(11,196,227,0.24)',
          background: 'rgba(11,196,227,0.06)',
          color: 'var(--teal-200)',
          borderRadius: 2,
          fontSize: 11,
          fontFamily: "'Nunito Sans',sans-serif",
        }}>
          {t('dataModel.loadingSampleRows', { count: 20 })}
        </div>
      )}

      {error && (
        <div style={{
          marginTop: 8,
          padding: '9px 10px',
          border: '1px solid rgba(200,47,49,0.35)',
          background: 'rgba(200,47,49,0.08)',
          color: 'var(--color-error)',
          borderRadius: 2,
          fontSize: 11,
          lineHeight: 1.5,
          fontFamily: "'Nunito Sans',sans-serif",
          overflowWrap: 'anywhere',
        }}>
          {error}
        </div>
      )}

      {preview && !error && (
        columns.length === 0 ? (
          <div style={{ marginTop: 8, color: 'var(--text-disabled)', fontSize: 11 }}>
            {t('dataModel.noPreviewColumns')}
          </div>
        ) : (
          <div style={{
            marginTop: 8,
            maxWidth: '100%',
            maxHeight: 380,
            overflow: 'auto',
            border: '1px solid rgba(120,90,40,0.35)',
            borderRadius: 2,
            background: 'var(--bg-void)',
          }}>
            <table style={{
              width: '100%',
              minWidth: Math.max(320, columns.length * 110),
              borderCollapse: 'collapse',
              color: 'var(--text-primary)',
              fontFamily: "'JetBrains Mono',monospace",
              fontSize: 10,
            }}>
              <thead>
                <tr>
                  {columns.map((column, index) => (
                    <th key={column} style={{
                      textAlign: 'left',
                      padding: '7px 8px',
                      color: 'var(--gold-200)',
                      background: 'var(--bg-raised)',
                      borderBottom: '1px solid rgba(120,90,40,0.35)',
                      borderRight: index < columns.length - 1 ? '1px solid rgba(120,90,40,0.2)' : 'none',
                      position: 'sticky',
                      top: 0,
                      zIndex: 3,
                      boxShadow: '0 1px 0 rgba(120,90,40,0.35)',
                      whiteSpace: 'nowrap',
                    }}>
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 ? (
                  <tr>
                    <td colSpan={columns.length} style={{ padding: '9px 8px', color: 'var(--text-disabled)' }}>
                      {t('dataModel.emptyTable')}
                    </td>
                  </tr>
                ) : rows.map((row, rowIndex) => (
                  <tr key={rowIndex} style={{ background: rowIndex % 2 ? 'rgba(240,230,211,0.02)' : 'transparent' }}>
                    {columns.map((column, cellIndex) => (
                      <td key={column} style={{
                        padding: '7px 8px',
                        borderTop: rowIndex === 0 ? 'none' : '1px solid rgba(120,90,40,0.16)',
                        borderRight: cellIndex < columns.length - 1 ? '1px solid rgba(120,90,40,0.12)' : 'none',
                        maxWidth: 170,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                        color: row[column] == null ? 'var(--text-disabled)' : 'var(--text-primary)',
                      }}>
                        {formatPreviewValue(row[column])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </div>
  );
};

function formatPreviewValue(value) {
  if (value == null) return 'NULL';
  if (typeof value === 'object') {
    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }
  return String(value);
}

function clampInspectorWidth(value, containerWidth) {
  const viewportLimit = typeof window === 'undefined' ? MAX_INSPECTOR_WIDTH : window.innerWidth - 240;
  const containerLimit = containerWidth ? containerWidth - 260 : viewportLimit;
  const maxWidth = Math.max(MIN_INSPECTOR_WIDTH, Math.min(MAX_INSPECTOR_WIDTH, viewportLimit, containerLimit));
  return Math.min(Math.max(Math.round(value), MIN_INSPECTOR_WIDTH), maxWidth);
}

const RelationList = ({ title, items }) => {
  const { t } = useTranslation();

  return (
    <div style={{ marginTop: 9 }}>
      <div style={{
        color: 'var(--gold-400)',
        fontSize: 9,
        fontWeight: 700,
        letterSpacing: '0.12em',
        textTransform: 'uppercase',
        fontFamily: "'Nunito Sans',sans-serif",
        marginBottom: 5,
      }}>
        {title}
      </div>
      {items.length === 0 ? (
        <div style={{ color: 'var(--text-disabled)', fontSize: 10, padding: '4px 0' }}>{t('common.none')}</div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          {items.map((item) => (
            <div key={`${item.id || item.table}.${item.column}.${item.refTable}.${item.refColumn}`} style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              color: 'var(--text-secondary)',
              background: 'var(--bg-card)',
              border: '1px solid rgba(120,90,40,0.28)',
              borderRadius: 2,
              padding: '6px 8px',
              fontFamily: "'JetBrains Mono',monospace",
              fontSize: 10,
              overflowWrap: 'anywhere',
            }}>
              <span style={{
                color: item.relationshipKind === 'manyToMany' ? 'var(--gold-200)' : 'var(--teal-200)',
                border: `1px solid ${item.relationshipKind === 'manyToMany' ? 'rgba(200,170,110,0.42)' : 'rgba(11,196,227,0.32)'}`,
                background: item.relationshipKind === 'manyToMany' ? 'rgba(200,170,110,0.08)' : 'rgba(11,196,227,0.08)',
                borderRadius: 2,
                padding: '1px 5px',
                fontSize: 9,
                fontWeight: 700,
                whiteSpace: 'nowrap',
              }}>
                {item.cardinality || 'N:1'}
              </span>
              {item.relationshipKind === 'manyToMany' ? (
                <span>{item.source} <span style={{ color: 'var(--gold-400)' }}>{t('dataModel.via')} {item.junctionTable}</span> {item.target}</span>
              ) : (
                <>
                  <span>{item.table}.{item.column}</span>
                  <ArrowRight size={12} color="var(--gold-400)" strokeWidth={1.7} />
                  <span>{item.refTable}.{item.refColumn}</span>
                </>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
