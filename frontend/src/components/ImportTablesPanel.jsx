import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckSquare, Database, RefreshCw, Save, Search, Square, Table2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { getImportedTables, saveImportedTables } from '../api/connections';
import { HexButton, LabelCaps, ScanLine, StatusBadge } from './Components';

export function ImportTablesPanel() {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const [schemaName, setSchemaName] = React.useState('public');
  const [search, setSearch] = React.useState('');
  const [selected, setSelected] = React.useState(() => new Set());
  const initializedKey = React.useRef('');

  const tablesQuery = useQuery({
    queryKey: ['importedTables', schemaName],
    queryFn: () => getImportedTables(schemaName),
    staleTime: 30_000,
  });

  const data = tablesQuery.data;
  const tables = data?.tables || [];
  const effectiveSchema = data?.schema || data?.schema_name || schemaName;

  React.useEffect(() => {
    if (!data) return;
    const key = [
      data.connection_id,
      data.schema || data.schema_name || schemaName,
      data.configured ? 'configured' : 'default',
      (data.imported_tables || []).join('|'),
    ].join(':');
    if (initializedKey.current === key) return;
    initializedKey.current = key;
    setSelected(new Set(data.imported_tables || []));
  }, [data, schemaName]);

  const saveMutation = useMutation({
    mutationFn: () => saveImportedTables({
      schemaName: effectiveSchema,
      tables: [...selected],
    }),
    onSuccess: (payload) => {
      setSelected(new Set(payload.imported_tables || []));
      initializedKey.current = '';
      queryClient.invalidateQueries({ queryKey: ['importedTables'] });
      queryClient.invalidateQueries({ queryKey: ['schema'] });
      queryClient.invalidateQueries({ queryKey: ['activeConnection'] });
    },
  });

  const importedSet = React.useMemo(() => new Set(data?.imported_tables || []), [data]);
  const allTableNames = React.useMemo(() => tables.map((table) => table.name), [tables]);
  const selectedCount = selected.size;
  const unsaved = React.useMemo(() => {
    if (!data) return false;
    if (selected.size !== importedSet.size) return true;
    return [...selected].some((name) => !importedSet.has(name));
  }, [data, importedSet, selected]);

  const filteredTables = React.useMemo(() => {
    const needle = search.trim().toLowerCase();
    if (!needle) return tables;
    return tables.filter((table) => {
      const columnText = (table.columns || []).join(' ').toLowerCase();
      return table.name.toLowerCase().includes(needle) || columnText.includes(needle);
    });
  }, [search, tables]);

  const toggleTable = React.useCallback((name) => {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  }, []);

  const selectAll = React.useCallback(() => {
    setSelected(new Set(allTableNames));
  }, [allTableNames]);

  const clearSelection = React.useCallback(() => {
    setSelected(new Set());
  }, []);

  return (
    <div style={shellStyle}>
      <div style={toolbarStyle}>
        <div style={{ minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 9, minWidth: 0 }}>
            <Table2 size={16} color="var(--teal-200)" strokeWidth={2} />
            <h1 style={titleStyle}>{t('importTables.title')}</h1>
            {data && (
              <StatusBadge
                status={data.configured ? 'success' : 'warning'}
                label={data.configured ? t('importTables.configured') : t('importTables.defaultScope')}
              />
            )}
            {unsaved && <StatusBadge status="info" label={t('importTables.unsaved')} />}
          </div>
          <div style={metaLineStyle}>
            <Database size={12} />
            <span>{data?.connection_name || t('common.loading')}</span>
            <span style={dotStyle} />
            <span>{t('importTables.selectedSummary', { selected: selectedCount, total: tables.length })}</span>
          </div>
        </div>

        <div style={controlsStyle}>
          <label style={fieldWrapStyle}>
            <span style={fieldLabelStyle}>{t('importTables.schema')}</span>
            <input
              value={schemaName}
              onChange={(event) => setSchemaName(event.target.value || 'public')}
              style={{ ...inputStyle, width: 118 }}
            />
          </label>
          <div style={searchWrapStyle}>
            <Search size={14} />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={t('importTables.searchPlaceholder')}
              style={searchInputStyle}
            />
          </div>
          <HexButton variant="ghost" size="sm" onClick={() => tablesQuery.refetch()}>
            <RefreshCw size={13} />
            {t('importTables.refresh')}
          </HexButton>
          <HexButton variant="secondary" size="sm" onClick={selectAll} disabled={!tables.length}>
            {t('importTables.selectAll')}
          </HexButton>
          <HexButton variant="ghost" size="sm" onClick={clearSelection} disabled={!selectedCount}>
            {t('importTables.clearSelection')}
          </HexButton>
          <HexButton
            variant="teal"
            size="sm"
            onClick={() => saveMutation.mutate()}
            disabled={!selectedCount || saveMutation.isPending || !unsaved}
          >
            <Save size={13} />
            {saveMutation.isPending ? t('importTables.saving') : t('importTables.save')}
          </HexButton>
        </div>
      </div>

      <div style={noticeStyle}>
        {data?.configured ? t('importTables.configuredHint') : t('importTables.defaultHint')}
      </div>

      {tablesQuery.isLoading && (
        <div style={centerStyle}>
          <div style={{ width: 280 }}>
            <ScanLine label={t('importTables.loading')} />
          </div>
        </div>
      )}

      {tablesQuery.error && !tablesQuery.isLoading && (
        <div style={centerStyle}>
          <div style={{ color: 'var(--color-error)', fontSize: 12 }}>
            {t('importTables.loadError')}: {String(tablesQuery.error.message || tablesQuery.error)}
          </div>
        </div>
      )}

      {!tablesQuery.isLoading && !tablesQuery.error && (
        <div style={tableShellStyle}>
          <div style={tableHeaderStyle}>
            <div />
            <LabelCaps>{t('importTables.table')}</LabelCaps>
            <LabelCaps>{t('importTables.columns')}</LabelCaps>
            <LabelCaps>{t('importTables.rows')}</LabelCaps>
            <LabelCaps>{t('importTables.primaryKeys')}</LabelCaps>
            <LabelCaps>{t('importTables.foreignKeys')}</LabelCaps>
            <LabelCaps>{t('importTables.status')}</LabelCaps>
          </div>
          <div style={rowsStyle}>
            {filteredTables.map((table) => {
              const isSelected = selected.has(table.name);
              return (
                <button
                  key={table.name}
                  type="button"
                  onClick={() => toggleTable(table.name)}
                  style={{
                    ...rowStyle,
                    background: isSelected ? 'rgba(11,196,227,0.08)' : 'transparent',
                    borderColor: isSelected ? 'rgba(11,196,227,0.45)' : 'rgba(120,90,40,0.22)',
                  }}
                >
                  <span style={checkCellStyle}>
                    {isSelected
                      ? <CheckSquare size={17} color="var(--teal-200)" strokeWidth={2} />
                      : <Square size={17} color="var(--text-disabled)" strokeWidth={2} />}
                  </span>
                  <span style={nameCellStyle}>
                    <span style={tableIconStyle}><Database size={12} /></span>
                    <span style={tableNameStyle}>{table.name}</span>
                    <span style={schemaBadgeStyle}>{table.schema || effectiveSchema}</span>
                  </span>
                  <span style={columnsCellStyle}>
                    {(table.columns || []).slice(0, 4).map((column) => (
                      <span key={`${table.name}-${column}`} style={columnChipStyle}>{column}</span>
                    ))}
                    {(table.columns || []).length > 4 && (
                      <span style={moreChipStyle}>+{(table.columns || []).length - 4}</span>
                    )}
                  </span>
                  <span style={metricStyle}>{formatNumber(table.row_count, locale)}</span>
                  <span style={metricStyle}>{formatNumber(table.primary_key_count, locale)}</span>
                  <span style={metricStyle}>{formatNumber(table.foreign_key_count, locale)}</span>
                  <span style={{ ...statusTextStyle, color: isSelected ? 'var(--teal-200)' : 'var(--text-disabled)' }}>
                    {isSelected ? t('importTables.imported') : t('importTables.notImported')}
                  </span>
                </button>
              );
            })}
            {!filteredTables.length && (
              <div style={emptyStyle}>
                {tables.length ? t('importTables.noMatches') : t('importTables.noTables')}
              </div>
            )}
          </div>
        </div>
      )}

      {saveMutation.error && (
        <div style={errorBarStyle}>
          {t('importTables.saveError')}: {String(saveMutation.error.message || saveMutation.error)}
        </div>
      )}
    </div>
  );
}

function formatNumber(value, locale) {
  if (value == null) return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  return number.toLocaleString(locale);
}

const shellStyle = {
  flex: 1,
  minHeight: 0,
  display: 'flex',
  flexDirection: 'column',
  background: 'var(--bg-void)',
  color: 'var(--text-primary)',
  overflow: 'hidden',
};

const toolbarStyle = {
  flexShrink: 0,
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  gap: 18,
  padding: '16px 18px 12px',
  background: 'var(--bg-deep)',
  borderBottom: '1px solid rgba(120,90,40,0.36)',
};

const titleStyle = {
  margin: 0,
  color: 'var(--gold-200)',
  fontFamily: "'BeaufortforLOL','Cinzel',serif",
  fontSize: 16,
  fontWeight: 700,
  letterSpacing: '0.08em',
  textTransform: 'uppercase',
  whiteSpace: 'nowrap',
};

const metaLineStyle = {
  marginTop: 7,
  display: 'flex',
  alignItems: 'center',
  gap: 8,
  color: 'var(--text-disabled)',
  fontSize: 11,
  fontFamily: "'JetBrains Mono',monospace",
  minWidth: 0,
};

const dotStyle = {
  width: 4,
  height: 4,
  borderRadius: '50%',
  background: 'var(--gold-400)',
  opacity: 0.7,
};

const controlsStyle = {
  display: 'flex',
  alignItems: 'flex-end',
  gap: 8,
  flexWrap: 'wrap',
  justifyContent: 'flex-end',
};

const fieldWrapStyle = {
  display: 'grid',
  gap: 4,
};

const fieldLabelStyle = {
  fontSize: 8,
  fontWeight: 800,
  color: 'var(--text-disabled)',
  letterSpacing: '0.14em',
  textTransform: 'uppercase',
};

const inputStyle = {
  height: 28,
  background: 'var(--bg-card)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  padding: '0 9px',
  fontSize: 11,
  fontFamily: "'JetBrains Mono',monospace",
  outline: 'none',
};

const searchWrapStyle = {
  height: 28,
  width: 250,
  display: 'flex',
  alignItems: 'center',
  gap: 7,
  padding: '0 9px',
  background: 'var(--bg-card)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--gold-400)',
};

const searchInputStyle = {
  minWidth: 0,
  flex: 1,
  background: 'transparent',
  border: 'none',
  color: 'var(--text-primary)',
  outline: 'none',
  fontSize: 11,
  fontFamily: "'JetBrains Mono',monospace",
};

const noticeStyle = {
  flexShrink: 0,
  padding: '8px 18px',
  background: 'var(--bg-raised)',
  borderBottom: '1px solid rgba(120,90,40,0.22)',
  color: 'var(--text-secondary)',
  fontSize: 11,
  lineHeight: 1.5,
};

const centerStyle = {
  flex: 1,
  display: 'grid',
  placeItems: 'center',
  padding: 24,
};

const tableShellStyle = {
  flex: 1,
  minHeight: 0,
  display: 'flex',
  flexDirection: 'column',
  padding: 14,
  overflow: 'hidden',
};

const tableHeaderStyle = {
  display: 'grid',
  gridTemplateColumns: '38px minmax(210px,1.2fr) minmax(280px,1.8fr) 110px 92px 92px 110px',
  gap: 0,
  alignItems: 'center',
  padding: '0 10px 8px',
  borderBottom: '1px solid rgba(120,90,40,0.32)',
};

const rowsStyle = {
  flex: 1,
  minHeight: 0,
  overflowY: 'auto',
  paddingTop: 6,
};

const rowStyle = {
  width: '100%',
  display: 'grid',
  gridTemplateColumns: '38px minmax(210px,1.2fr) minmax(280px,1.8fr) 110px 92px 92px 110px',
  alignItems: 'center',
  gap: 0,
  minHeight: 48,
  marginBottom: 6,
  border: '1px solid rgba(120,90,40,0.22)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  cursor: 'pointer',
  textAlign: 'left',
  padding: '0 10px',
  fontFamily: "'Nunito Sans',sans-serif",
};

const checkCellStyle = {
  display: 'flex',
  alignItems: 'center',
};

const nameCellStyle = {
  minWidth: 0,
  display: 'flex',
  alignItems: 'center',
  gap: 8,
};

const tableIconStyle = {
  width: 22,
  height: 22,
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  borderRadius: 2,
  color: 'var(--gold-200)',
  background: 'rgba(200,170,110,0.1)',
  border: '1px solid rgba(200,170,110,0.28)',
  flexShrink: 0,
};

const tableNameStyle = {
  minWidth: 0,
  overflow: 'hidden',
  textOverflow: 'ellipsis',
  whiteSpace: 'nowrap',
  color: 'var(--text-primary)',
  fontSize: 13,
  fontWeight: 800,
  fontFamily: "'JetBrains Mono',monospace",
};

const schemaBadgeStyle = {
  flexShrink: 0,
  padding: '2px 6px',
  borderRadius: 2,
  color: 'var(--text-disabled)',
  background: 'rgba(160,155,140,0.1)',
  border: '1px solid rgba(160,155,140,0.22)',
  fontSize: 9,
  fontFamily: "'JetBrains Mono',monospace",
};

const columnsCellStyle = {
  minWidth: 0,
  display: 'flex',
  alignItems: 'center',
  gap: 5,
  overflow: 'hidden',
};

const columnChipStyle = {
  maxWidth: 96,
  overflow: 'hidden',
  textOverflow: 'ellipsis',
  whiteSpace: 'nowrap',
  padding: '3px 6px',
  borderRadius: 2,
  color: 'var(--text-secondary)',
  background: 'rgba(240,230,211,0.04)',
  border: '1px solid rgba(120,90,40,0.2)',
  fontSize: 10,
  fontFamily: "'JetBrains Mono',monospace",
};

const moreChipStyle = {
  padding: '3px 6px',
  borderRadius: 2,
  color: 'var(--teal-200)',
  background: 'rgba(11,196,227,0.08)',
  border: '1px solid rgba(11,196,227,0.22)',
  fontSize: 10,
  fontFamily: "'JetBrains Mono',monospace",
};

const metricStyle = {
  color: 'var(--text-secondary)',
  fontSize: 11,
  fontFamily: "'JetBrains Mono',monospace",
};

const statusTextStyle = {
  fontSize: 10,
  fontWeight: 800,
  letterSpacing: '0.12em',
  textTransform: 'uppercase',
};

const emptyStyle = {
  marginTop: 24,
  textAlign: 'center',
  color: 'var(--text-disabled)',
  fontSize: 12,
};

const errorBarStyle = {
  flexShrink: 0,
  padding: '8px 18px',
  color: 'var(--color-error)',
  background: 'rgba(200,47,49,0.08)',
  borderTop: '1px solid rgba(200,47,49,0.35)',
  fontSize: 11,
};
