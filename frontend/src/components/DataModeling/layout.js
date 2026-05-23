import dagre from 'dagre';

export const TABLE_NODE_WIDTH = 280;

const nodeHeight = (node) => {
  const columns = node.data?.columns?.length || 1;
  return Math.max(126, 76 + columns * 28);
};

export function applyDagreLayout(nodes, edges, { direction = 'LR' } = {}) {
  const graph = new dagre.graphlib.Graph();
  graph.setGraph({
    rankdir: direction,
    nodesep: 64,
    ranksep: 112,
    marginx: 36,
    marginy: 36,
  });
  graph.setDefaultEdgeLabel(() => ({}));

  nodes.forEach((node) => {
    graph.setNode(node.id, {
      width: TABLE_NODE_WIDTH,
      height: nodeHeight(node),
    });
  });
  edges.forEach((edge) => {
    if (edge.source !== edge.target) {
      graph.setEdge(edge.source, edge.target);
    }
  });

  dagre.layout(graph);

  return nodes.map((node) => {
    const point = graph.node(node.id);
    const height = nodeHeight(node);
    return {
      ...node,
      position: {
        x: Math.round(point.x - TABLE_NODE_WIDTH / 2),
        y: Math.round(point.y - height / 2),
      },
    };
  });
}
