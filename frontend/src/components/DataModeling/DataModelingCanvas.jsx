import React from 'react';
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  useEdgesState,
  useNodesState,
} from 'reactflow';
import { useTranslation } from 'react-i18next';
import 'reactflow/dist/style.css';

import { LabelCaps, ScanLine } from '../Components';
import { useAgentStore } from '../../store/useAgentStore';
import { applyDagreLayout } from './layout';
import { clearPositions, loadPositions, savePositions } from './persistence';
import { CanvasToolbar } from './CanvasToolbar';
import { RelationshipEdge } from './RelationshipEdge';
import { TableInspector } from './TableInspector';
import { TableNode } from './TableNode';
import {
  buildRelationshipGraph,
  enhanceEdges,
  enhanceNodes,
} from './relationshipModel';

const nodeTypes = { table: TableNode };
const edgeTypes = { relationship: RelationshipEdge };

export const DataModelingCanvas = ({
  selectedTableName: controlledSelectedTableName,
  onSelectedTableNameChange,
} = {}) => {
  const { t } = useTranslation();
  const schema = useAgentStore((s) => s.schema);
  const error = useAgentStore((s) => s.schemaError);
  const loading = useAgentStore((s) => s.schemaLoading);

  const schemaName = schema?.schema || schema?.schema_name || 'public';
  const tables = schema?.tables || [];
  const tableCount = tables.length;

  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [flowInstance, setFlowInstance] = React.useState(null);
  const [localSelectedTableName, setLocalSelectedTableName] = React.useState(null);
  const [searchQuery, setSearchQuery] = React.useState('');
  const [savedStatus, setSavedStatus] = React.useState('saved');
  const selectionControlled = controlledSelectedTableName !== undefined;
  const selectedTableName = selectionControlled ? controlledSelectedTableName : localSelectedTableName;
  const setSelectedTableName = React.useCallback((nextName) => {
    if (selectionControlled) {
      onSelectedTableNameChange?.(nextName);
    } else {
      setLocalSelectedTableName(nextName);
    }
  }, [onSelectedTableNameChange, selectionControlled]);

  const tableByName = React.useMemo(
    () => new Map(tables.map((table) => [table.name, table])),
    [tables],
  );

  const baseGraph = React.useMemo(
    () => buildRelationshipGraph(schemaName, tables),
    [schemaName, tables],
  );
  const relationMaps = baseGraph.relationMaps;

  React.useEffect(() => {
    if (!schema || tableCount === 0) {
      setNodes([]);
      setEdges([]);
      return;
    }

    const layouted = applyDagreLayout(baseGraph.nodes, baseGraph.edges);
    const saved = loadPositions(schemaName);
    const withSavedPositions = layouted.map((node) => (
      saved[node.id] ? { ...node, position: saved[node.id] } : node
    ));

    setNodes(withSavedPositions);
    setEdges(baseGraph.edges);
    setSavedStatus('saved');

    window.setTimeout(() => {
      flowInstance?.fitView?.({ padding: 0.22, duration: 240 });
    }, 0);
  }, [
    baseGraph,
    flowInstance,
    schema,
    schemaName,
    setEdges,
    setNodes,
    tableCount,
  ]);

  React.useEffect(() => {
    if (!selectedTableName) return;
    if (tableCount === 0 || !tableByName.has(selectedTableName)) {
      setSelectedTableName(null);
    }
  }, [selectedTableName, setSelectedTableName, tableByName, tableCount]);

  React.useEffect(() => {
    setNodes((current) => enhanceNodes(current, searchQuery, selectedTableName, relationMaps));
    setEdges((current) => enhanceEdges(current, searchQuery, selectedTableName, relationMaps));
  }, [relationMaps, searchQuery, selectedTableName, setEdges, setNodes]);

  const selectedTable = selectedTableName ? tableByName.get(selectedTableName) : null;

  const fitView = React.useCallback(() => {
    flowInstance?.fitView?.({ padding: 0.22, duration: 240 });
  }, [flowInstance]);

  const autoLayout = React.useCallback(() => {
    clearPositions(schemaName);
    const layouted = applyDagreLayout(baseGraph.nodes, baseGraph.edges);
    setNodes(enhanceNodes(layouted, searchQuery, selectedTableName, relationMaps));
    setEdges(enhanceEdges(baseGraph.edges, searchQuery, selectedTableName, relationMaps));
    setSavedStatus('saved');
    window.setTimeout(() => flowInstance?.fitView?.({ padding: 0.22, duration: 240 }), 0);
  }, [baseGraph, flowInstance, relationMaps, schemaName, searchQuery, selectedTableName, setEdges, setNodes]);

  const handleNodesChange = React.useCallback((changes) => {
    onNodesChange(changes);
    if (changes.some((change) => change.type === 'position' && change.dragging)) {
      setSavedStatus('unsaved');
    }
  }, [onNodesChange]);

  const handleNodeDragStop = React.useCallback((_, draggedNode) => {
    const nextNodes = nodes.map((node) => (
      node.id === draggedNode.id ? { ...node, position: draggedNode.position } : node
    ));
    savePositions(schemaName, nextNodes);
    setNodes(nextNodes);
    setSavedStatus('saved');
  }, [nodes, schemaName, setNodes]);

  const handleNodeClick = React.useCallback((_, node) => {
    setSelectedTableName(node.id);
  }, [setSelectedTableName]);

  if (loading && !schema) {
    return (
      <DataModelingShell>
        <div style={{ width: 260 }}>
          <ScanLine label={t('dataModel.loadingSchema')} />
        </div>
      </DataModelingShell>
    );
  }

  if (error && !schema) {
    return (
      <DataModelingShell>
        <div style={{ maxWidth: 520, textAlign: 'center' }}>
          <LabelCaps style={{ color: 'var(--color-error)' }}>{t('dataModel.databaseUnavailable')}</LabelCaps>
          <div style={{ marginTop: 10, color: 'var(--text-disabled)', fontSize: 12, lineHeight: 1.6 }}>
            {String(error)}
          </div>
        </div>
      </DataModelingShell>
    );
  }

  if (!loading && !error && tableCount === 0) {
    return (
      <DataModelingShell>
        <div style={{ textAlign: 'center' }}>
          <LabelCaps>{t('dataModel.schemaTitle', { name: schemaName })}</LabelCaps>
          <div style={{ marginTop: 8, color: 'var(--text-disabled)', fontSize: 12 }}>
            {t('dataModel.noTablesFound')}
          </div>
        </div>
      </DataModelingShell>
    );
  }

  return (
    <div className="micro-checker-bg" style={{ flex: 1, position: 'relative', backgroundColor: 'var(--bg-void)', overflow: 'hidden' }}>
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
        onPaneClick={() => setSelectedTableName(null)}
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
          nodeColor={(node) => node.data?.isSelected ? 'var(--teal-200)' : node.data?.isRelated ? 'var(--gold-200)' : 'var(--bg-card)'}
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
          onClose={() => setSelectedTableName(null)}
        />
      )}
    </div>
  );
};

const DataModelingShell = ({ children }) => (
  <div className="micro-checker-bg" style={{
    flex: 1,
    minHeight: 0,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: 'var(--bg-void)',
    borderTop: '1px solid rgba(120,90,40,0.18)',
  }}>
    {children}
  </div>
);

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
