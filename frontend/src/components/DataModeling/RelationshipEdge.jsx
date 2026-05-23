import React from 'react';
import {
  BaseEdge,
  EdgeLabelRenderer,
  Position,
  getSmoothStepPath,
} from 'reactflow';

export const RelationshipEdge = ({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition = Position.Right,
  targetPosition = Position.Left,
  data = {},
  style = {},
}) => {
  const isSelfReference = Boolean(data.isSelfReference);
  const [path, labelX, labelY] = isSelfReference
    ? getSelfReferencePath(sourceX, sourceY, targetX, targetY)
    : getSmoothStepPath({
      sourceX,
      sourceY,
      sourcePosition,
      targetX,
      targetY,
      targetPosition,
      borderRadius: 18,
    });

  const color = style.stroke || (data.relationshipKind === 'manyToMany' ? 'var(--gold-200)' : 'rgba(120,90,40,0.66)');
  const isManyToMany = data.relationshipKind === 'manyToMany';
  const label = data.label || data.cardinality || 'N:1';
  const edgeStyle = {
    ...style,
    stroke: color,
    fill: 'none',
    strokeDasharray: isManyToMany ? '7 5' : isSelfReference ? '5 4' : style.strokeDasharray,
  };

  return (
    <>
      <BaseEdge id={id} path={path} style={edgeStyle} />
      <EndpointMarker
        x={sourceX}
        y={sourceY}
        position={sourcePosition}
        cardinality={data.sourceCardinality || 'N'}
        color={color}
      />
      <EndpointMarker
        x={targetX}
        y={targetY}
        position={targetPosition}
        cardinality={data.targetCardinality || '1'}
        color={color}
      />
      <EdgeLabelRenderer>
        <div style={{
          position: 'absolute',
          transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
          pointerEvents: 'all',
          zIndex: data.isHighlighted || isSelfReference ? 30 : 20,
          color: data.isHighlighted ? 'var(--teal-200)' : isManyToMany ? 'var(--gold-200)' : 'var(--text-primary)',
          background: 'var(--surface-strong)',
          border: `1px solid ${data.isHighlighted ? 'var(--teal-200)' : color}`,
          borderRadius: 2,
          padding: '2px 6px',
          fontFamily: "'JetBrains Mono',monospace",
          fontSize: 9,
          fontWeight: 700,
          letterSpacing: '0.06em',
          whiteSpace: 'nowrap',
          boxShadow: data.isHighlighted
            ? '0 0 12px rgba(11,196,227,0.2), 0 4px 16px rgba(0,0,0,0.42)'
            : '0 4px 14px rgba(0,0,0,0.36)',
          opacity: data.isDimmed ? 0.45 : 1,
        }}>
          {label}
        </div>
      </EdgeLabelRenderer>
    </>
  );
};

// Crow's-foot notation (Information Engineering / IE):
//   "N"  -> many: fan of 3 lines (apex at table edge, prongs into the line)
//          + perpendicular "one" bar behind it = "one or many" (1..N)
//   "1"  -> one: single perpendicular bar near the table edge.
//          A second bar farther in marks "exactly one" (1..1) — we use the
//          single-bar variant since FK references are always exactly one.
//
// All markers are drawn OUTSIDE the table node so they sit on the connector
// and don't get clipped by the node's own background.
const EndpointMarker = ({ x, y, position, cardinality, color }) => (
  cardinality === 'N'
    ? <ManyMarker x={x} y={y} position={position} color={color} />
    : <OneMarker x={x} y={y} position={position} color={color} />
);

const ManyMarker = ({ x, y, position, color }) => {
  // IE crow's foot convention: the closed APEX sits on the line side; the
  // three prongs FAN BACK toward the entity. So we draw 3 lines from the
  // apex (away from the table) to points on the table edge.
  const direction = unitForPosition(position);
  const normal = { x: -direction.y, y: direction.x };
  const footLength = 14;
  const spread = 9;
  const apex = pointFrom(x, y, direction, footLength);  // single point on the line
  const center = { x, y };                              // central prong tip on table edge
  const upperTip = { x: x + normal.x * spread, y: y + normal.y * spread };
  const lowerTip = { x: x - normal.x * spread, y: y - normal.y * spread };

  return (
    <g stroke={color} strokeWidth={1.8} strokeLinecap="round" fill="none">
      <line x1={apex.x} y1={apex.y} x2={center.x} y2={center.y} />
      <line x1={apex.x} y1={apex.y} x2={upperTip.x} y2={upperTip.y} />
      <line x1={apex.x} y1={apex.y} x2={lowerTip.x} y2={lowerTip.y} />
    </g>
  );
};

const OneMarker = ({ x, y, position, color }) => {
  const direction = unitForPosition(position);
  const normal = { x: -direction.y, y: direction.x };
  const center = pointFrom(x, y, direction, 9);
  const half = 9;

  return (
    <g stroke={color} strokeWidth={2} strokeLinecap="round" fill="none">
      <line
        x1={center.x + normal.x * half}
        y1={center.y + normal.y * half}
        x2={center.x - normal.x * half}
        y2={center.y - normal.y * half}
      />
    </g>
  );
};

function getSelfReferencePath(sourceX, sourceY, targetX, targetY) {
  const top = Math.min(sourceY, targetY) - 94;
  const sourceControlX = sourceX + 92;
  const targetControlX = targetX - 92;
  const path = `M ${sourceX},${sourceY} C ${sourceControlX},${top} ${targetControlX},${top} ${targetX},${targetY}`;
  return [path, (sourceX + targetX) / 2, top];
}

function unitForPosition(position) {
  switch (position) {
    case Position.Left:
      return { x: -1, y: 0 };
    case Position.Top:
      return { x: 0, y: -1 };
    case Position.Bottom:
      return { x: 0, y: 1 };
    case Position.Right:
    default:
      return { x: 1, y: 0 };
  }
}

function pointFrom(x, y, direction, length) {
  return {
    x: x + direction.x * length,
    y: y + direction.y * length,
  };
}
