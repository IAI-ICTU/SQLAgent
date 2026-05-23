import { Position } from 'reactflow';

export const MANY_TO_MANY_SOURCE_HANDLE = 'relationship-source';
export const MANY_TO_MANY_TARGET_HANDLE = 'relationship-target';

export function columnHandleId(kind, columnName) {
  return `${kind}:${columnName}`;
}

export function buildRelationshipGraph(schemaName, tables = []) {
  const tableNames = new Set(tables.map((table) => table.name));
  const junctionTables = detectJunctionTables(tables, tableNames);
  const relationMaps = createEmptyRelationMaps(tables, junctionTables);

  const nodes = tables.map((table) => {
    const junction = junctionTables.get(table.name) || null;
    return {
      id: table.name,
      type: 'table',
      position: { x: 0, y: 0 },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
      data: {
        name: table.name,
        schemaName,
        columns: table.columns || [],
        foreignKeys: table.foreign_keys || [],
        rowCount: table.row_count,
        isJunction: Boolean(junction),
        junctionTargets: junction?.refs.map((ref) => ref.refTable) || [],
      },
    };
  });

  const fkEdges = [];
  tables.forEach((table) => {
    (table.foreign_keys || []).forEach((fk, index) => {
      if (!tableNames.has(fk.ref_table)) return;

      const isSelfReference = table.name === fk.ref_table;
      const relation = {
        id: `${table.name}.${fk.column}->${fk.ref_table}.${fk.ref_column}.${index}`,
        relationshipKind: 'foreignKey',
        table: table.name,
        column: fk.column,
        refTable: fk.ref_table,
        refColumn: fk.ref_column,
        source: table.name,
        target: fk.ref_table,
        cardinality: isSelfReference ? 'SELF N:1' : 'N:1',
        inverseCardinality: isSelfReference ? 'SELF N:1' : '1:N',
        sourceCardinality: 'N',
        targetCardinality: '1',
        isSelfReference,
        label: isSelfReference ? `SELF N:1 ${fk.column} -> ${fk.ref_column}` : `N:1 ${fk.column} -> ${fk.ref_column}`,
      };

      relationMaps.outgoing.get(table.name)?.push(relation);
      relationMaps.incoming.get(fk.ref_table)?.push({
        ...relation,
        cardinality: relation.inverseCardinality,
      });

      fkEdges.push({
        id: relation.id,
        source: relation.source,
        target: relation.target,
        sourceHandle: columnHandleId('source', fk.column),
        targetHandle: columnHandleId('target', fk.ref_column),
        type: 'relationship',
        data: relation,
      });
    });
  });

  const manyToManyEdges = buildManyToManyEdges(junctionTables, relationMaps);

  return {
    nodes,
    edges: [...fkEdges, ...manyToManyEdges],
    relationMaps,
  };
}

export function enhanceNodes(nodes, searchQuery, selectedTableName, relationMaps) {
  const query = normalizeSearch(searchQuery);
  const related = relationNames(selectedTableName, relationMaps);

  return nodes.map((node) => {
    const columns = node.data?.columns || [];
    const matchesSearch = !query
      || node.id.toLowerCase().includes(query)
      || columns.some((column) => column.name.toLowerCase().includes(query));
    return {
      ...node,
      data: {
        ...node.data,
        isSelected: node.id === selectedTableName,
        isRelated: related.has(node.id),
        isSearchMatch: Boolean(query) && matchesSearch,
        isSearchDimmed: Boolean(query) && !matchesSearch,
      },
    };
  });
}

export function enhanceEdges(edges, searchQuery, selectedTableName, relationMaps) {
  const query = normalizeSearch(searchQuery);
  const related = relationNames(selectedTableName, relationMaps);

  return edges.map((edge) => {
    const data = edge.data || {};
    const searchActive = Boolean(query);
    const searchableText = [
      edge.source,
      edge.target,
      data.column,
      data.refColumn,
      data.refTable,
      data.label,
      data.junctionTable,
    ].filter(Boolean).join(' ').toLowerCase();
    const edgeSearchMatch = searchActive && searchableText.includes(query);
    const selectedTouchesEdge = selectedTableName && (
      edge.source === selectedTableName
      || edge.target === selectedTableName
      || data.junctionTable === selectedTableName
      || (related.has(edge.source) && related.has(edge.target))
    );
    const isRelated = selectedTableName ? selectedTouchesEdge : edgeSearchMatch;
    const isManyToMany = data.relationshipKind === 'manyToMany';
    const baseColor = isManyToMany ? 'var(--gold-200)' : 'rgba(120,90,40,0.66)';
    const color = isRelated ? 'var(--teal-200)' : baseColor;
    const opacity = searchActive && !edgeSearchMatch ? 0.16 : isRelated ? 1 : 0.66;

    return {
      ...edge,
      animated: Boolean(selectedTableName && isRelated && !isManyToMany),
      style: {
        stroke: color,
        strokeWidth: isRelated ? 2 : 1.25,
        opacity,
      },
      data: {
        ...data,
        isHighlighted: Boolean(isRelated),
        isDimmed: searchActive && !edgeSearchMatch,
      },
    };
  });
}

function createEmptyRelationMaps(tables, junctionTables) {
  const incoming = new Map();
  const outgoing = new Map();
  const manyToMany = new Map();

  tables.forEach((table) => {
    incoming.set(table.name, []);
    outgoing.set(table.name, []);
    manyToMany.set(table.name, []);
  });

  return { incoming, outgoing, manyToMany, junctionTables };
}

function detectJunctionTables(tables, tableNames) {
  const junctions = new Map();

  tables.forEach((table) => {
    const columns = table.columns || [];
    const foreignKeys = (table.foreign_keys || []).filter((fk) => tableNames.has(fk.ref_table));
    const refs = uniqueReferences(foreignKeys).filter((ref) => ref.refTable !== table.name);
    if (foreignKeys.length < 2 || refs.length < 2) return;

    const fkColumns = new Set(foreignKeys.map((fk) => fk.column));
    const primaryColumns = columns.filter((column) => column.is_primary_key).map((column) => column.name);
    const nonKeyColumns = columns.filter((column) => !column.is_primary_key && !fkColumns.has(column.name));
    const primaryKeyIsForeignKey = primaryColumns.length > 0 && primaryColumns.every((name) => fkColumns.has(name));
    const compactSurrogateKeyShape = primaryColumns.length <= 1 && nonKeyColumns.length <= 4;
    const nameSuggestsJunction = /(^|_)(assignment|assignments|junction|map|mapping|xref|link|links|bridge|bridges|membership|memberships)(_|$)/i.test(table.name);

    if (primaryKeyIsForeignKey || compactSurrogateKeyShape || nameSuggestsJunction) {
      junctions.set(table.name, {
        table: table.name,
        refs,
        fkColumns,
        extraColumns: nonKeyColumns.map((column) => column.name),
      });
    }
  });

  return junctions;
}

function buildManyToManyEdges(junctionTables, relationMaps) {
  const edges = [];

  junctionTables.forEach((junction) => {
    for (let i = 0; i < junction.refs.length; i += 1) {
      for (let j = i + 1; j < junction.refs.length; j += 1) {
        const left = junction.refs[i];
        const right = junction.refs[j];
        const relation = {
          id: `m2m:${junction.table}:${left.refTable}:${right.refTable}`,
          relationshipKind: 'manyToMany',
          source: left.refTable,
          target: right.refTable,
          table: left.refTable,
          refTable: right.refTable,
          column: left.column,
          refColumn: right.column,
          junctionTable: junction.table,
          cardinality: `N:N via ${junction.table}`,
          inverseCardinality: `N:N via ${junction.table}`,
          sourceCardinality: 'N',
          targetCardinality: 'N',
          label: `N:N via ${junction.table}`,
        };

        edges.push({
          id: relation.id,
          source: relation.source,
          target: relation.target,
          sourceHandle: MANY_TO_MANY_SOURCE_HANDLE,
          targetHandle: MANY_TO_MANY_TARGET_HANDLE,
          type: 'relationship',
          data: relation,
        });

        pushManyToMany(relationMaps, relation.source, relation);
        pushManyToMany(relationMaps, relation.target, relation);
        pushManyToMany(relationMaps, junction.table, relation);
      }
    }
  });

  return edges;
}

function pushManyToMany(relationMaps, tableName, relation) {
  if (!relationMaps.manyToMany.has(tableName)) {
    relationMaps.manyToMany.set(tableName, []);
  }
  relationMaps.manyToMany.get(tableName).push(relation);
}

function uniqueReferences(foreignKeys) {
  const seen = new Set();
  const refs = [];
  foreignKeys.forEach((fk) => {
    const key = `${fk.ref_table}.${fk.ref_column}`;
    if (seen.has(key)) return;
    seen.add(key);
    refs.push({
      column: fk.column,
      refTable: fk.ref_table,
      refColumn: fk.ref_column,
    });
  });
  return refs;
}

function relationNames(selectedTableName, relationMaps) {
  const related = new Set();
  if (!selectedTableName) return related;

  related.add(selectedTableName);
  (relationMaps.incoming.get(selectedTableName) || []).forEach((rel) => {
    related.add(rel.table);
    related.add(rel.refTable);
  });
  (relationMaps.outgoing.get(selectedTableName) || []).forEach((rel) => {
    related.add(rel.table);
    related.add(rel.refTable);
  });
  (relationMaps.manyToMany.get(selectedTableName) || []).forEach((rel) => {
    related.add(rel.source);
    related.add(rel.target);
    related.add(rel.junctionTable);
  });

  return related;
}

function normalizeSearch(value) {
  return (value || '').trim().toLowerCase();
}
