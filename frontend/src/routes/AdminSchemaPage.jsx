import React from 'react';
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  useEdgesState,
  useNodesState,
} from 'reactflow';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { Database, KeyRound, Link2, Search, TableProperties } from 'lucide-react';
import 'reactflow/dist/style.css';

import { fetchAdminSchema, fetchAdminTablePreview } from '../api/admin';
import { HexButton, LabelCaps, ScanLine } from '../components/Components';
import { CanvasToolbar } from '../components/DataModeling/CanvasToolbar';
import { applyDagreLayout } from '../components/DataModeling/layout';
import { clearPositions, loadPositions, savePositions } from '../components/DataModeling/persistence';
import { RelationshipEdge } from '../components/DataModeling/RelationshipEdge';
import {
  buildRelationshipGraph,
  enhanceEdges,
  enhanceNodes,
} from '../components/DataModeling/relationshipModel';
import { TableNode } from '../components/DataModeling/TableNode';
import { TableInspector } from '../components/DataModeling/TableInspector';

const nodeTypes = { table: TableNode };
const edgeTypes = { relationship: RelationshipEdge };
const DEFAULT_INTERNAL_SCHEMA = 'app';

const DOMAIN_RULES = [
  {
    id: 'identity',
    tables: [
      'users', 'oauth_accounts', 'sessions', 'organizations', 'workspaces',
      'workspace_members', 'roles', 'permissions', 'role_permissions', 'resource_grants',
    ],
  },
  {
    id: 'connections',
    tables: ['user_db_connections', 'active_connections'],
  },
  {
    id: 'conversations',
    tables: ['conversation_threads', 'conversation_messages', 'agent_runs', 'tool_calls', 'message_artifacts'],
  },
  {
    id: 'knowledge',
    tables: ['knowledge_instructions', 'knowledge_sql_pairs', 'dashboards', 'dashboard_tiles'],
  },
  {
    id: 'memory',
    tables: ['memory_items', 'memory_embeddings'],
  },
  {
    id: 'audit',
    tables: ['audit_events', 'deletion_jobs'],
  },
];

export function AdminSchemaPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';

  /* ─── data fetching ─── */
  const [schema, setSchema] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');

  const loadSchema = React.useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await fetchAdminSchema(DEFAULT_INTERNAL_SCHEMA);
      setSchema(data);
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    loadSchema();
  }, [loadSchema]);

  /* ─── filter to internal tables only ─── */
  const allTables = schema?.tables || [];
  const internalTables = React.useMemo(
    () => allTables.filter((table) => table.is_internal),
    [allTables],
  );

  const internalSchema = React.useMemo(
    () => (schema ? { ...schema, tables: internalTables } : null),
    [schema, internalTables],
  );

  const schemaName = schema?.schema || schema?.schema_name || 'public';
  const tableCount = internalTables.length;

  /* ─── ReactFlow state ─── */
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [flowInstance, setFlowInstance] = React.useState(null);
  const [selectedTableName, setSelectedTableName] = React.useState(null);
  const [searchQuery, setSearchQuery] = React.useState('');
  const [savedStatus, setSavedStatus] = React.useState('saved');

  const tableByName = React.useMemo(
    () => new Map(internalTables.map((table) => [table.name, table])),
    [internalTables],
  );

  const persistenceKey = `admin-internal-${schemaName}`;

  const baseGraph = React.useMemo(
    () => buildRelationshipGraph(schemaName, internalTables),
    [schemaName, internalTables],
  );
  const relationMaps = baseGraph.relationMaps;

  const schemaStats = React.useMemo(
    () => summarizeSchema(internalTables),
    [internalTables],
  );

  const filteredTables = React.useMemo(
    () => filterTables(internalTables, searchQuery),
    [internalTables, searchQuery],
  );

  const groupedTables = React.useMemo(
    () => groupTablesByDomain(filteredTables),
    [filteredTables],
  );

  /* build nodes/edges when data changes */
  React.useEffect(() => {
    if (!internalSchema || tableCount === 0) {
      setNodes([]);
      setEdges([]);
      return;
    }

    const layouted = applyDagreLayout(baseGraph.nodes, baseGraph.edges);
    const saved = loadPositions(persistenceKey);
    const withSavedPositions = layouted.map((node) =>
      saved[node.id] ? { ...node, position: saved[node.id] } : node,
    );

    setNodes(withSavedPositions);
    setEdges(baseGraph.edges);
    setSavedStatus('saved');

    window.setTimeout(() => {
      flowInstance?.fitView?.({ padding: 0.22, duration: 240 });
    }, 0);
  }, [baseGraph, flowInstance, internalSchema, persistenceKey, setEdges, setNodes, tableCount]);

  /* clear selection when table disappears */
  React.useEffect(() => {
    if (!selectedTableName) return;
    if (tableCount === 0 || !tableByName.has(selectedTableName)) {
      setSelectedTableName(null);
    }
  }, [selectedTableName, tableByName, tableCount]);

  /* apply search / selection highlighting */
  React.useEffect(() => {
    setNodes((current) => enhanceNodes(current, searchQuery, selectedTableName, relationMaps));
    setEdges((current) => enhanceEdges(current, searchQuery, selectedTableName, relationMaps));
  }, [relationMaps, searchQuery, selectedTableName, setEdges, setNodes]);

  const selectedTable = selectedTableName ? tableByName.get(selectedTableName) : null;

  /* ─── canvas actions ─── */
  const fitView = React.useCallback(() => {
    flowInstance?.fitView?.({ padding: 0.22, duration: 240 });
  }, [flowInstance]);

  const autoLayout = React.useCallback(() => {
    clearPositions(persistenceKey);
    const layouted = applyDagreLayout(baseGraph.nodes, baseGraph.edges);
    setNodes(enhanceNodes(layouted, searchQuery, selectedTableName, relationMaps));
    setEdges(enhanceEdges(baseGraph.edges, searchQuery, selectedTableName, relationMaps));
    setSavedStatus('saved');
    window.setTimeout(() => flowInstance?.fitView?.({ padding: 0.22, duration: 240 }), 0);
  }, [baseGraph, flowInstance, persistenceKey, relationMaps, searchQuery, selectedTableName, setEdges, setNodes]);

  const handleNodesChange = React.useCallback(
    (changes) => {
      onNodesChange(changes);
      if (changes.some((change) => change.type === 'position' && change.dragging)) {
        setSavedStatus('unsaved');
      }
    },
    [onNodesChange],
  );

  const handleNodeDragStop = React.useCallback(
    (_, draggedNode) => {
      const nextNodes = nodes.map((node) =>
        node.id === draggedNode.id ? { ...node, position: draggedNode.position } : node,
      );
      savePositions(persistenceKey, nextNodes);
      setNodes(nextNodes);
      setSavedStatus('saved');
    },
    [nodes, persistenceKey, setNodes],
  );

  const handleNodeClick = React.useCallback(
    (_, node) => {
      setSelectedTableName(node.id);
    },
    [],
  );

  const selectTable = React.useCallback((tableName) => {
    setSelectedTableName(tableName);
    const node = nodes.find((item) => item.id === tableName);
    if (node && flowInstance?.setCenter) {
      flowInstance.setCenter(
        node.position.x + 140,
        node.position.y + 140,
        { zoom: 0.9, duration: 260 },
      );
    }
  }, [flowInstance, nodes]);

  /* ─── header bar ─── */
  const headerBar = (
    <div style={headerStyle}>
      <HexButton variant="ghost" size="sm" onClick={() => navigate('/admin')}>
        {t('common.back')}
      </HexButton>
      <h1 style={titleStyle}>{t('admin.schema.title')}</h1>
      <div style={{ flex: 1 }} />
      <div style={summaryChipStyle}>
        <LabelCaps>{t('admin.schema.schema')}</LabelCaps>
        <span style={summaryValueStyle}>{schemaName}</span>
      </div>
      <div style={summaryChipStyle}>
        <LabelCaps>{t('admin.schema.internal')}</LabelCaps>
        <span style={summaryValueStyle}>{number(tableCount, locale)}</span>
      </div>
      <div style={summaryChipStyle}>
        <LabelCaps>{t('admin.schema.columns')}</LabelCaps>
        <span style={summaryValueStyle}>{number(schemaStats.columns, locale)}</span>
      </div>
      <div style={summaryChipStyle}>
        <LabelCaps>{t('admin.schema.foreignKeys')}</LabelCaps>
        <span style={summaryValueStyle}>{number(schemaStats.foreignKeys, locale)}</span>
      </div>
      <HexButton variant="ghost" size="sm" onClick={loadSchema} disabled={loading}>
        {t('admin.schema.refresh')}
      </HexButton>
    </div>
  );

  /* ─── loading / error / empty states ─── */
  if (loading && !schema) {
    return (
      <div className="micro-checker-bg" style={pageStyle}>
        {headerBar}
        <CenterShell>
          <div style={{ width: 260 }}>
            <ScanLine label={t('dataModel.loadingSchema')} />
          </div>
        </CenterShell>
      </div>
    );
  }

  if (error && !schema) {
    return (
      <div className="micro-checker-bg" style={pageStyle}>
        {headerBar}
        <CenterShell>
          <div style={{ maxWidth: 520, textAlign: 'center' }}>
            <LabelCaps style={{ color: 'var(--color-error)' }}>{t('dataModel.databaseUnavailable')}</LabelCaps>
            <div style={{ marginTop: 10, color: 'var(--text-disabled)', fontSize: 12, lineHeight: 1.6 }}>
              {String(error)}
            </div>
          </div>
        </CenterShell>
      </div>
    );
  }

  if (!loading && !error && tableCount === 0) {
    return (
      <div className="micro-checker-bg" style={pageStyle}>
        {headerBar}
        <CenterShell>
          <div style={{ textAlign: 'center' }}>
            <LabelCaps>{t('admin.schema.title')}</LabelCaps>
            <div style={{ marginTop: 8, color: 'var(--text-disabled)', fontSize: 12 }}>
              {t('admin.schema.noInternalTables')}
            </div>
          </div>
        </CenterShell>
      </div>
    );
  }

  /* ─── main canvas ─── */
  return (
    <div className="micro-checker-bg" style={pageStyle}>
      {headerBar}
      <div style={bodyStyle}>
        <aside style={sidebarStyle}>
          <div style={sidebarHeaderStyle}>
            <LabelCaps>{t('admin.schema.inventory')}</LabelCaps>
            <span style={sidebarCountStyle}>
              {number(filteredTables.length, locale)} / {number(tableCount, locale)}
            </span>
          </div>

          <div style={searchWrapStyle}>
            <Search size={14} color="var(--gold-400)" strokeWidth={1.8} />
            <input
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder={t('admin.schema.searchPlaceholder')}
              style={searchInputStyle}
            />
          </div>

          <div style={statsGridStyle}>
            <Metric icon={TableProperties} label={t('admin.schema.tables')} value={number(tableCount, locale)} />
            <Metric icon={Database} label={t('admin.schema.rows')} value={number(schemaStats.rows, locale)} />
            <Metric icon={KeyRound} label={t('admin.schema.primaryKeys')} value={number(schemaStats.primaryKeys, locale)} />
            <Metric icon={Link2} label={t('admin.schema.foreignKeys')} value={number(schemaStats.foreignKeys, locale)} />
          </div>

          <div style={domainListStyle}>
            {groupedTables.length === 0 ? (
              <div style={emptyListStyle}>{t('admin.schema.noMatches')}</div>
            ) : groupedTables.map((group) => (
              <section key={group.id} style={domainSectionStyle}>
                <div style={domainHeaderStyle}>
                  <LabelCaps>{t(`admin.schema.domains.${group.id}`)}</LabelCaps>
                  <span style={domainCountStyle}>{number(group.tables.length, locale)}</span>
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {group.tables.map((table) => (
                    <TableListItem
                      key={table.name}
                      table={table}
                      selected={table.name === selectedTableName}
                      incoming={relationMaps.incoming.get(table.name)?.length || 0}
                      outgoing={relationMaps.outgoing.get(table.name)?.length || 0}
                      locale={locale}
                      t={t}
                      onClick={() => selectTable(table.name)}
                    />
                  ))}
                </div>
              </section>
            ))}
          </div>
        </aside>

        <div style={canvasShellStyle}>
        <DataModelingStyles />
        <CanvasToolbar
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          onFitView={fitView}
          onAutoLayout={autoLayout}
          savedStatus={savedStatus}
          tableCount={tableCount}
        />
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodesChange={handleNodesChange}
          onEdgesChange={onEdgesChange}
          onNodeClick={handleNodeClick}
          onPaneClick={() => {
            setSelectedTableName(null);
          }}
          onNodeDragStop={handleNodeDragStop}
          onInit={setFlowInstance}
          fitView
          fitViewOptions={{ padding: 0.22 }}
          minZoom={0.2}
          maxZoom={1.6}
          onlyRenderVisibleElements={tableCount > 50}
          nodesDraggable
          nodesConnectable={false}
          elementsSelectable
        >
          <Background color="rgba(120,90,40,0.35)" gap={22} size={1} />
          <Controls showInteractive={false} />
          <MiniMap
            nodeColor={(node) =>
              node.data?.isSelected
                ? 'var(--teal-200)'
                : node.data?.isRelated
                  ? 'var(--gold-200)'
                  : 'var(--bg-card)'
            }
            maskColor="var(--bg-overlay)"
            pannable
            zoomable
          />
        </ReactFlow>
        {selectedTable && (
          <TableInspector
            table={selectedTable}
            incoming={relationMaps.incoming.get(selectedTable.name) || []}
            outgoing={relationMaps.outgoing.get(selectedTable.name) || []}
            manyToMany={relationMaps.manyToMany.get(selectedTable.name) || []}
            junction={relationMaps.junctionTables.get(selectedTable.name) || null}
            loadPreviewData={fetchAdminTablePreview}
            onClose={() => {
              setSelectedTableName(null);
            }}
          />
        )}
        </div>
      </div>
    </div>
  );
}

/* ─── small helpers ─── */

function CenterShell({ children }) {
  return (
    <div
      style={{
        flex: 1,
        minHeight: 0,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        borderTop: '1px solid rgba(120,90,40,0.18)',
      }}
    >
      {children}
    </div>
  );
}

function number(value, locale) {
  return Number(value || 0).toLocaleString(locale);
}

function summarizeSchema(tables) {
  return tables.reduce((acc, table) => {
    const columns = table.columns || [];
    const foreignKeys = table.foreign_keys || [];
    acc.columns += columns.length;
    acc.foreignKeys += foreignKeys.length;
    acc.primaryKeys += columns.filter((column) => column.is_primary_key).length;
    acc.rows += Number(table.row_count || 0);
    return acc;
  }, { columns: 0, foreignKeys: 0, primaryKeys: 0, rows: 0 });
}

function filterTables(tables, query) {
  const normalized = (query || '').trim().toLowerCase();
  if (!normalized) return tables;
  return tables.filter((table) => {
    const haystack = [
      table.name,
      ...(table.columns || []).map((column) => column.name),
      ...(table.foreign_keys || []).flatMap((fk) => [fk.column, fk.ref_table, fk.ref_column]),
    ].filter(Boolean).join(' ').toLowerCase();
    return haystack.includes(normalized);
  });
}

function groupTablesByDomain(tables) {
  const groups = DOMAIN_RULES.map((rule) => ({ ...rule, tables: [] }));
  const other = { id: 'other', tables: [] };
  const byId = new Map(groups.map((group) => [group.id, group]));

  tables.forEach((table) => {
    const name = table.name.toLowerCase();
    const rule = DOMAIN_RULES.find((item) => item.tables.includes(name));
    (rule ? byId.get(rule.id) : other).tables.push(table);
  });

  return [...groups, other]
    .map((group) => ({
      id: group.id,
      tables: [...group.tables].sort((a, b) => a.name.localeCompare(b.name)),
    }))
    .filter((group) => group.tables.length > 0);
}

function Metric({ icon: Icon, label, value }) {
  return (
    <div style={metricStyle}>
      <Icon size={14} color="var(--gold-200)" strokeWidth={1.7} />
      <div style={{ minWidth: 0 }}>
        <LabelCaps style={{ color: 'var(--text-disabled)' }}>{label}</LabelCaps>
        <div style={metricValueStyle}>{value}</div>
      </div>
    </div>
  );
}

function TableListItem({ table, selected, incoming, outgoing, locale, t, onClick }) {
  const columns = table.columns || [];
  const pkCount = columns.filter((column) => column.is_primary_key).length;
  const fkCount = table.foreign_keys?.length || 0;

  return (
    <button
      type="button"
      onClick={onClick}
      style={{
        ...tableItemStyle,
        borderColor: selected ? 'var(--teal-200)' : 'rgba(120,90,40,0.3)',
        background: selected ? 'rgba(11,196,227,0.08)' : 'var(--bg-deep)',
        boxShadow: selected ? '0 0 16px rgba(11,196,227,0.18)' : 'none',
      }}
    >
      <div style={tableItemTopStyle}>
        <span style={tableNameStyle}>{table.name}</span>
        <span style={rowCountStyle}>
          {table.row_count == null ? 'n/a' : Number(table.row_count).toLocaleString(locale)}
        </span>
      </div>
      <div style={tableMetaStyle}>
        <span>{columns.length} {t('admin.schema.columns')}</span>
        <span>{pkCount} PK</span>
        <span>{fkCount} FK</span>
        <span>{incoming} {t('admin.schema.incoming')}</span>
        <span>{outgoing} {t('admin.schema.outgoing')}</span>
      </div>
    </button>
  );
}

const DataModelingStyles = () => (
  <style>{`
    .react-flow__pane { cursor: grab; }
    .react-flow__pane:active { cursor: grabbing; }
    .react-flow__controls {
      background: var(--surface-strong);
      border: 1px solid rgba(120,90,40,0.42);
      box-shadow: 0 10px 30px rgba(0,0,0,0.35);
    }
    .react-flow__controls-button {
      background: var(--bg-raised);
      border-bottom: 1px solid rgba(120,90,40,0.32);
      color: var(--gold-200);
      fill: var(--gold-200);
    }
    .react-flow__controls-button:hover {
      background: var(--bg-card);
    }
    .react-flow__minimap {
      background: var(--surface-strong);
      border: 1px solid rgba(120,90,40,0.42);
      border-radius: 2px;
    }
  `}</style>
);

/* ─── styles ─── */

const pageStyle = {
  height: '100vh',
  backgroundColor: 'var(--bg-void)',
  color: 'var(--text-primary)',
  display: 'flex',
  flexDirection: 'column',
  overflow: 'hidden',
};

const bodyStyle = {
  flex: 1,
  minHeight: 0,
  display: 'grid',
  gridTemplateColumns: '360px minmax(0, 1fr)',
  borderTop: '1px solid rgba(120,90,40,0.16)',
};

const sidebarStyle = {
  minWidth: 0,
  display: 'flex',
  flexDirection: 'column',
  gap: 12,
  padding: 14,
  borderRight: '1px solid rgba(120,90,40,0.28)',
  background: 'var(--bg-overlay)',
  overflow: 'hidden',
};

const sidebarHeaderStyle = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  gap: 10,
};

const sidebarCountStyle = {
  color: 'var(--gold-200)',
  fontFamily: "'JetBrains Mono',monospace",
  fontSize: 11,
};

const searchWrapStyle = {
  height: 34,
  display: 'flex',
  alignItems: 'center',
  gap: 8,
  padding: '0 10px',
  background: 'var(--bg-deep)',
  border: '1px solid rgba(120,90,40,0.36)',
  borderRadius: 2,
};

const searchInputStyle = {
  flex: 1,
  minWidth: 0,
  border: 'none',
  outline: 'none',
  background: 'transparent',
  color: 'var(--text-primary)',
  fontFamily: "'Nunito Sans',sans-serif",
  fontSize: 12,
};

const statsGridStyle = {
  display: 'grid',
  gridTemplateColumns: '1fr 1fr',
  gap: 8,
};

const metricStyle = {
  minHeight: 54,
  display: 'flex',
  alignItems: 'center',
  gap: 9,
  padding: '9px 10px',
  background: 'var(--bg-deep)',
  border: '1px solid rgba(120,90,40,0.28)',
  borderRadius: 2,
};

const metricValueStyle = {
  marginTop: 3,
  color: 'var(--text-primary)',
  fontFamily: "'JetBrains Mono',monospace",
  fontSize: 14,
  fontWeight: 700,
};

const domainListStyle = {
  flex: 1,
  minHeight: 0,
  overflowY: 'auto',
  display: 'flex',
  flexDirection: 'column',
  gap: 14,
  paddingRight: 2,
};

const domainSectionStyle = {
  display: 'flex',
  flexDirection: 'column',
  gap: 7,
};

const domainHeaderStyle = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  gap: 10,
};

const domainCountStyle = {
  minWidth: 24,
  textAlign: 'right',
  color: 'var(--text-disabled)',
  fontFamily: "'JetBrains Mono',monospace",
  fontSize: 10,
};

const tableItemStyle = {
  width: '100%',
  minHeight: 58,
  textAlign: 'left',
  cursor: 'pointer',
  padding: '9px 10px',
  border: '1px solid rgba(120,90,40,0.3)',
  borderRadius: 2,
};

const tableItemTopStyle = {
  display: 'flex',
  alignItems: 'center',
  gap: 8,
};

const tableNameStyle = {
  flex: 1,
  minWidth: 0,
  color: 'var(--text-primary)',
  fontFamily: "'JetBrains Mono',monospace",
  fontSize: 12,
  overflow: 'hidden',
  textOverflow: 'ellipsis',
  whiteSpace: 'nowrap',
};

const rowCountStyle = {
  color: 'var(--gold-400)',
  fontFamily: "'JetBrains Mono',monospace",
  fontSize: 10,
};

const tableMetaStyle = {
  marginTop: 7,
  display: 'flex',
  flexWrap: 'wrap',
  gap: 6,
  color: 'var(--text-disabled)',
  fontFamily: "'JetBrains Mono',monospace",
  fontSize: 9,
};

const emptyListStyle = {
  padding: 18,
  textAlign: 'center',
  color: 'var(--text-disabled)',
  fontSize: 12,
  border: '1px solid rgba(120,90,40,0.24)',
  borderRadius: 2,
};

const canvasShellStyle = {
  minWidth: 0,
  position: 'relative',
  overflow: 'hidden',
};

const headerStyle = {
  display: 'flex',
  alignItems: 'center',
  gap: 12,
  padding: '14px 24px',
  borderBottom: '1px solid rgba(120,90,40,0.25)',
  flexWrap: 'wrap',
  flexShrink: 0,
};

const titleStyle = {
  margin: 0,
  fontFamily: "'BeaufortforLOL','Cinzel',serif",
  fontSize: 24,
  letterSpacing: '0.16em',
  textTransform: 'uppercase',
  color: 'var(--gold-200)',
};

const summaryChipStyle = {
  display: 'flex',
  alignItems: 'center',
  gap: 8,
  padding: '4px 12px',
  background: 'var(--surface-muted)',
  border: '1px solid rgba(120,90,40,0.35)',
  borderRadius: 2,
};

const summaryValueStyle = {
  color: 'var(--text-primary)',
  fontFamily: "'JetBrains Mono',monospace",
  fontSize: 12,
};
