import React from 'react';
import ReactFlow, { Background, Handle, MarkerType, Position } from 'reactflow';
import { useTranslation } from 'react-i18next';
import 'reactflow/dist/style.css';
import { AgentTag, BoldText, BracketBox, HexButton, LabelCaps, ScanLine, StatusBadge } from './Components';
import { routeQuery } from '../api/agents';
import { useAgentStore } from '../store/useAgentStore';

const AGENT_CONFIG = {
  orchestrator:{ color: 'var(--gold-300)', bg: 'rgba(200,155,60,0.08)', border: 'rgba(200,155,60,0.35)' },
  sql:        { color: 'var(--teal-200)', bg: 'rgba(11,196,227,0.08)',   border: 'rgba(11,196,227,0.35)' },
  analysis:   { color: 'var(--gold-200)', bg: 'rgba(200,170,110,0.08)', border: 'rgba(200,170,110,0.35)' },
  schema:     { color: 'var(--color-error)', bg: 'rgba(200,47,49,0.08)',    border: 'rgba(200,47,49,0.35)' },
  brainstorm: { color: 'var(--color-success)', bg: 'rgba(10,206,132,0.08)',   border: 'rgba(10,206,132,0.35)' },
  planner:    { color: 'var(--teal-100)', bg: 'rgba(11,196,227,0.08)',   border: 'rgba(11,196,227,0.35)' },
};

const AGENT_ORDER = ['sql', 'analysis', 'schema', 'brainstorm', 'planner'];

const flowStyle = {
  background: 'var(--bg-deep)',
  width: '100%',
  height: 184,
};

const handleStyle = { opacity: 0, pointerEvents: 'none' };

const getAgentLabel = (t, agent) => t(`orchestrator.agents.${agent}.label`);
const getAgentDesc = (t, agent) => t(`orchestrator.agents.${agent}.desc`);

const normalizeConfidencePct = (value) => {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return null;
  const pct = numeric <= 1 ? numeric * 100 : numeric;
  return Math.max(0, Math.min(100, Math.round(pct)));
};

const getConfidencePct = (entry) => {
  const pct = normalizeConfidencePct(entry?.confidence);
  if (pct != null) return pct;
  if (entry?.method === 'rule' || entry?.method === 'keyword') return 100;
  return null;
};

const getLatencyMs = (entry) => {
  const value = entry?.ms ?? entry?.latency_ms ?? entry?.elapsed_ms;
  const numeric = Number(value);
  return Number.isFinite(numeric) ? Math.round(numeric) : null;
};

const MetricBox = ({ color, children }) => (
  <div style={{
    background: 'var(--bg-card)',
    border: `1px solid ${color}40`,
    borderRadius: 2,
    padding: '12px 14px',
    minHeight: 74,
    boxSizing: 'border-box',
  }}>
    {children}
  </div>
);

const ConfidenceBar = ({ pct, color, emptyLabel }) => {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, width: '100%' }}>
      <div style={{
        flex: 1, height: 6, borderRadius: 3,
        background: 'rgba(240,230,211,0.06)',
        overflow: 'hidden',
        position: 'relative',
      }}>
        <div style={{
          position: 'absolute', top: 0, left: 0, height: '100%',
          width: `${pct ?? 0}%`,
          borderRadius: 3,
          background: `linear-gradient(90deg, ${color}88, ${color})`,
          boxShadow: `0 0 8px ${color}60`,
          transition: 'width 600ms cubic-bezier(0.22,1,0.36,1)',
        }} />
      </div>
      <span style={{
        fontFamily: "'JetBrains Mono',monospace", fontSize: 11,
        fontWeight: 700, color, minWidth: 38, textAlign: 'right',
      }}>{pct == null ? emptyLabel : `${pct}%`}</span>
    </div>
  );
};

/* ── Single detail field row ── */
const DetailField = ({ label, children, mono }) => (
  <div style={{
    display: 'flex', alignItems: 'flex-start', gap: 12,
    padding: '7px 0',
    borderBottom: '1px solid rgba(240,230,211,0.04)',
  }}>
    <span style={{
      width: 100, flexShrink: 0,
      fontSize: 9, fontWeight: 700, letterSpacing: '0.14em',
      textTransform: 'uppercase', color: 'var(--text-disabled)',
      fontFamily: "'Nunito Sans',sans-serif",
      lineHeight: '20px',
    }}>{label}</span>
    <span style={{
      flex: 1, fontSize: 12, color: 'var(--text-primary)', lineHeight: '20px',
      fontFamily: mono ? "'JetBrains Mono',monospace" : "'Nunito Sans',sans-serif",
      wordBreak: 'break-word',
    }}>{children}</span>
  </div>
);

/* ── Expanded detail panel shown below a selected row ── */
const RoutingDetailPanel = ({ entry, onClose }) => {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  if (!entry) return null;
  const cfg = AGENT_CONFIG[entry.agent] || AGENT_CONFIG.sql;
  const latencyMs = getLatencyMs(entry);
  const confidencePct = getConfidencePct(entry);

  return (
    <tr>
      <td colSpan={6} style={{ padding: 0 }}>
        <style>{`
          @keyframes hx-detail-in {
            from { opacity: 0; max-height: 0; transform: translateY(-8px); }
            to   { opacity: 1; max-height: 600px; transform: translateY(0); }
          }
        `}</style>
        <div style={{
          margin: '0 16px 8px',
          background: 'var(--bg-raised)',
          border: `1px solid ${cfg.color}40`,
          borderRadius: 4,
          overflow: 'hidden',
          animation: 'hx-detail-in 350ms cubic-bezier(0.22,1,0.36,1) forwards',
          boxShadow: `0 4px 24px rgba(0,0,0,0.35), inset 0 1px 0 ${cfg.color}18`,
        }}>
          {/* Header */}
          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'space-between',
            padding: '10px 16px',
            background: `linear-gradient(135deg, ${cfg.color}10, transparent)`,
            borderBottom: `1px solid ${cfg.color}25`,
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <div style={{
                width: 6, height: 6, borderRadius: '50%',
                background: cfg.color,
                boxShadow: `0 0 8px ${cfg.color}80`,
              }} />
              <LabelCaps style={{ color: cfg.color }}>{t('orchestrator.routingDetails')}</LabelCaps>
              <AgentTag agent={entry.agent} />
            </div>
            <button onClick={(e) => { e.stopPropagation(); onClose(); }} style={{
              background: 'rgba(240,230,211,0.05)',
              border: '1px solid rgba(240,230,211,0.1)',
              borderRadius: 2, cursor: 'pointer',
              color: 'var(--text-disabled)', fontSize: 14, lineHeight: 1,
              width: 24, height: 24,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              transition: 'all 150ms',
            }}
              onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--text-primary)'; e.currentTarget.style.borderColor = 'rgba(240,230,211,0.3)'; }}
              onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-disabled)'; e.currentTarget.style.borderColor = 'rgba(240,230,211,0.1)'; }}
            >×</button>
          </div>

          {/* Body */}
          <div style={{ padding: '12px 16px', display: 'flex', gap: 20 }}>
            {/* Left column — details */}
            <div style={{ flex: 1, minWidth: 0 }}>
              <DetailField label={t('orchestrator.fields.question')}>
                <span style={{ color: 'var(--gold-200)' }}>
                  <BoldText text={entry.input} inline />
                </span>
              </DetailField>

              <DetailField label={t('orchestrator.fields.intent')}>
                <span style={{
                  fontSize: 10, fontWeight: 700, letterSpacing: '0.1em',
                  textTransform: 'uppercase', color: cfg.color,
                  fontFamily: "'Nunito Sans',sans-serif",
                }}>{entry.intent}</span>
              </DetailField>

              <DetailField label={t('orchestrator.fields.agent')} >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <AgentTag agent={entry.agent} />
                  <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>{getAgentDesc(t, entry.agent)}</span>
                </div>
              </DetailField>

              <DetailField label={t('orchestrator.fields.method')}>
                <span style={{
                  display: 'inline-flex', alignItems: 'center', gap: 5,
                  padding: '2px 8px', borderRadius: 2, fontSize: 10, fontWeight: 700,
                  letterSpacing: '0.1em', textTransform: 'uppercase',
                  background: entry.method === 'rule' || entry.method === 'keyword'
                    ? 'rgba(10,206,132,0.1)' : 'rgba(11,196,227,0.1)',
                  border: entry.method === 'rule' || entry.method === 'keyword'
                    ? '1px solid rgba(10,206,132,0.3)' : '1px solid rgba(11,196,227,0.3)',
                  color: entry.method === 'rule' || entry.method === 'keyword'
                    ? 'var(--color-success)' : 'var(--teal-200)',
                  fontFamily: "'JetBrains Mono',monospace",
                }}>
                  {entry.method === 'rule' || entry.method === 'keyword' ? '⚡' : '🤖'} {entry.method || '—'}
                </span>
              </DetailField>

              {entry.reason && (
                <DetailField label={t('orchestrator.fields.reason')}>
                  <span style={{ color: 'var(--text-secondary)', fontSize: 11, lineHeight: 1.6 }}>
                    <BoldText text={entry.reason} inline />
                  </span>
                </DetailField>
              )}
            </div>

            {/* Right column — metrics */}
            <div style={{
              width: 220, flexShrink: 0,
              display: 'flex', flexDirection: 'column', gap: 12,
            }}>
              <MetricBox color="var(--gold-200)">
                <LabelCaps style={{ marginBottom: 8, display: 'block' }}>{t('orchestrator.metrics.confidence')}</LabelCaps>
                <ConfidenceBar pct={confidencePct} color={cfg.color} emptyLabel={t('common.notAvailable')} />
              </MetricBox>

              <MetricBox color="var(--teal-200)">
                <div style={{
                background: 'var(--teal-500)',
                border: '1px solid rgba(11,196,227,0.15)',
                borderRadius: 2,
                margin: -4,
                padding: 4,
              }}>
                <LabelCaps style={{ marginBottom: 6, display: 'block' }}>{t('orchestrator.metrics.latency')}</LabelCaps>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 4 }}>
                  <span style={{
                    fontFamily: "'JetBrains Mono',monospace",
                    fontSize: 22, fontWeight: 700, color: 'var(--teal-100)',
                    lineHeight: 1,
                  }}>{latencyMs ?? t('common.notAvailable')}</span>
                  {latencyMs != null && (
                    <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>ms</span>
                  )}
                </div>
                {latencyMs != null && (
                  <div style={{
                    marginTop: 4, fontSize: 9, color: 'var(--text-disabled)',
                    fontFamily: "'Nunito Sans',sans-serif",
                  }}>
                    {latencyMs < 300 ? t('orchestrator.latency.fast') : latencyMs < 1000 ? t('orchestrator.latency.normal') : latencyMs < 3000 ? t('orchestrator.latency.slow') : t('orchestrator.latency.verySlow')}
                  </div>
                )}
                </div>
              </MetricBox>

              {/* Status */}
              <div style={{
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                padding: '8px 14px',
                background: entry.status === 'error' ? 'rgba(200,47,49,0.06)' : 'rgba(10,206,132,0.06)',
                border: `1px solid ${entry.status === 'error' ? 'rgba(200,47,49,0.2)' : 'rgba(10,206,132,0.2)'}`,
                borderRadius: 2,
              }}>
                <StatusBadge
                  status={entry.status === 'error' ? 'error' : 'success'}
                  label={entry.status === 'error' ? t('common.error') : t('common.success')}
                />
              </div>

              {/* Timestamp */}
              {entry.id && (
                <div style={{ textAlign: 'center', fontSize: 9, color: 'var(--text-disabled)', fontFamily: "'JetBrains Mono',monospace" }}>
                  {new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit', second: '2-digit' }).format(new Date(entry.id))}
                </div>
              )}
            </div>
          </div>
        </div>
      </td>
    </tr>
  );
};

function OrchestratorNode({ data }) {
  const { t } = useTranslation();

  return (
    <BracketBox color="gold" style={{
      background: 'var(--bg-card)', border: '1px solid rgba(200,170,110,0.45)', borderRadius: 2,
      padding: '12px 20px', textAlign: 'center', boxShadow: '0 0 16px rgba(200,170,110,0.15)',
      minWidth: 170,
    }}>
      <Handle type="source" position={Position.Right} style={handleStyle} />
      <div style={{ fontFamily: "'BeaufortforLOL','Cinzel',serif", fontSize: 11, fontWeight: 700, color: 'var(--gold-200)', letterSpacing: '0.15em', textTransform: 'uppercase', marginBottom: 4 }}>
        {getAgentLabel(t, 'orchestrator')}
      </div>
      <div style={{ fontSize: 9, color: 'var(--text-disabled)', lineHeight: 1.6 }}>
        {t('orchestrator.node.intentClassification')}<br />{t('orchestrator.node.rulesFallback')}
      </div>
      {data.routing && <div style={{ marginTop: 6 }}><ScanLine label={t('orchestrator.classifying')} /></div>}
    </BracketBox>
  );
}

function AgentNode({ data }) {
  const { t } = useTranslation();
  const cfg = AGENT_CONFIG[data.agent];
  const active = data.active;
  return (
    <div onClick={() => data.onNavigate(data.agent)} style={{
      background: active ? cfg.bg : 'var(--bg-raised)',
      border: `1px solid ${active ? cfg.border : 'rgba(120,90,40,0.25)'}`,
      borderRadius: 2, padding: '10px 12px', width: 184, cursor: 'pointer',
      textAlign: 'center', transition: 'all 200ms',
      boxShadow: active ? `0 0 12px ${cfg.color}30` : 'none',
    }}>
      <Handle type="target" position={Position.Left} style={handleStyle} />
      <div style={{ fontSize: 9, fontWeight: 700, letterSpacing: '0.12em', textTransform: 'uppercase', color: active ? cfg.color : 'var(--text-disabled)', fontFamily: "'Nunito Sans',sans-serif", marginBottom: 3 }}>
        {getAgentLabel(t, data.agent)}
      </div>
      <div style={{ fontSize: 8, color: 'var(--text-disabled)' }}>{getAgentDesc(t, data.agent)}</div>
      <div style={{ marginTop: 6 }}>
        <span style={{ fontSize: 10, fontWeight: 700, color: cfg.color, fontFamily: "'JetBrains Mono',monospace" }}>{data.count}</span>
        <span style={{ fontSize: 8, color: 'var(--text-disabled)', marginLeft: 3 }}>{t('orchestrator.calls', { count: data.count })}</span>
      </div>
    </div>
  );
}

const nodeTypes = { orchestrator: OrchestratorNode, agent: AgentNode };

export const OrchestratorView = ({ onNavigate }) => {
  const { t } = useTranslation();
  const activeAgent = useAgentStore((s) => s.activeAgent);
  const setActiveAgent = useAgentStore((s) => s.setActiveAgent);
  const pushRouting = useAgentStore((s) => s.pushRouting);
  const routingHistory = useAgentStore((s) => s.routingHistory);

  const [selectedEntryId, setSelectedEntryId] = React.useState(null);
  const [inputDemo, setInputDemo] = React.useState('');
  const [routing, setRouting] = React.useState(false);
  const [routeResult, setRouteResult] = React.useState(null);
  const lastAutoSelectedId = React.useRef(null);

  React.useEffect(() => {
    const latestId = routingHistory[0]?.id;
    if (latestId && latestId !== lastAutoSelectedId.current) {
      lastAutoSelectedId.current = latestId;
      setSelectedEntryId(latestId);
    }
  }, [routingHistory]);

  const selectedEntry = React.useMemo(
    () => routingHistory.find((row) => row.id === selectedEntryId) || null,
    [routingHistory, selectedEntryId],
  );

  const displayActive = activeAgent || routeResult?.agent || selectedEntry?.agent || null;
  const counts = React.useMemo(() => {
    const c = Object.fromEntries(AGENT_ORDER.map((a) => [a, 0]));
    for (const row of routingHistory) {
      if (c[row.agent] != null) c[row.agent] += 1;
    }
    return c;
  }, [routingHistory]);

  const nodes = React.useMemo(() => ([
    {
      id: 'orchestrator',
      type: 'orchestrator',
      position: { x: 26, y: 58 },
      data: { routing },
      draggable: false,
    },
    ...AGENT_ORDER.map((agent, i) => ({
      id: agent,
      type: 'agent',
      position: { x: 300 + i * 208, y: 48 },
      data: { agent, active: displayActive === agent, count: counts[agent], onNavigate },
      draggable: false,
    })),
  ]), [routing, displayActive, counts, onNavigate]);

  const edges = React.useMemo(() => AGENT_ORDER.map((agent) => {
    const cfg = AGENT_CONFIG[agent];
    const active = displayActive === agent;
    return {
      id: `orchestrator-${agent}`,
      source: 'orchestrator',
      target: agent,
      animated: active,
      markerEnd: { type: MarkerType.ArrowClosed, color: active ? cfg.color : 'rgba(120,90,40,0.35)' },
      style: {
        stroke: active ? cfg.color : 'rgba(120,90,40,0.35)',
        strokeWidth: active ? 2 : 1,
        filter: active ? `drop-shadow(0 0 4px ${cfg.color})` : 'none',
      },
    };
  }), [displayActive]);

  const handleRoute = async () => {
    const question = inputDemo.trim();
    if (!question || routing) return;
    setRouting(true);
    setRouteResult(null);
    const startedAt = Date.now();
    try {
      const decision = await routeQuery(question);
      const agent = decision.target_short || decision.intent;
      const entry = {
        input: question,
        intent: decision.intent,
        agent,
        confidence: decision.confidence ?? null,
        reason: decision.reason,
        method: decision.method,
        ms: Date.now() - startedAt,
        status: 'success',
      };
      setRouteResult({ ...decision, agent });
      setActiveAgent(agent);
      pushRouting(entry);
    } catch (err) {
      pushRouting({
        input: question,
        intent: 'sql',
        agent: 'sql',
        confidence: 0,
        reason: err.message || String(err),
        method: 'api',
        ms: Date.now() - startedAt,
        status: 'error',
      });
    } finally {
      setRouting(false);
    }
  };

  const avgMs = React.useMemo(() => {
    const withMs = routingHistory.filter((r) => typeof r.ms === 'number');
    if (!withMs.length) return null;
    return Math.round(withMs.reduce((sum, r) => sum + r.ms, 0) / withMs.length);
  }, [routingHistory]);

  const successRate = React.useMemo(() => {
    if (!routingHistory.length) return null;
    const ok = routingHistory.filter((r) => r.status === 'success').length;
    return Math.round((ok / routingHistory.length) * 100);
  }, [routingHistory]);

  const handleRowClick = (row) => {
    setSelectedEntryId((prev) => (prev === row.id ? null : row.id));
  };

  return (
    <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', height: '100%', background: 'var(--bg-deep)', overflow: 'hidden' }}>
      <div style={{
        flex: '0 0 auto',
        padding: '20px 24px 0',
        borderBottom: '1px solid rgba(120,90,40,0.3)',
        overflow: 'hidden',
        position: 'relative',
        zIndex: 1,
      }}>
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.18 }}
          nodesConnectable={false}
          nodesDraggable={false}
          panOnDrag={false}
          zoomOnScroll={false}
          zoomOnPinch={false}
          zoomOnDoubleClick={false}
          proOptions={{ hideAttribution: true }}
          style={flowStyle}
        >
          <Background color="rgba(120,90,40,0.18)" gap={28} size={1} />
        </ReactFlow>

        <div style={{
          marginTop: 10,
          display: 'flex',
          gap: 8,
          padding: '8px 0',
          justifyContent: 'flex-end',
          alignItems: 'center',
          flexWrap: 'wrap',
          minHeight: 28,
        }}>
          <LabelCaps style={{ alignSelf: 'center' }}>{t('orchestrator.sharedTools')}</LabelCaps>
          {['get_schema()', 'execute_sql()', 'analysis_tools', 'schema_metadata', 'planner_graph'].map((t) => (
            <span key={t} style={{ fontFamily: "'JetBrains Mono',monospace", fontSize: 10, color: 'var(--teal-200)', background: 'var(--teal-500)', border: '1px solid rgba(11,196,227,0.25)', borderRadius: 2, padding: '2px 8px' }}>{t}</span>
          ))}
        </div>

        <div style={{ padding: '12px 0' }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', background: 'var(--bg-card)', border: '1px solid rgba(200,170,110,0.3)', borderRadius: 2, padding: '6px 12px', minHeight: 42 }}>
            <input value={inputDemo} onChange={(e) => setInputDemo(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleRoute()}
              placeholder={t('orchestrator.routePlaceholder')}
              style={{ flex: 1, background: 'transparent', border: 'none', outline: 'none', color: 'var(--text-primary)', fontFamily: "'Nunito Sans',sans-serif", fontSize: 12 }} />
            {routeResult && (
              <span style={{ fontSize: 10, color: AGENT_CONFIG[routeResult.agent].color, fontWeight: 700, fontFamily: "'Nunito Sans',sans-serif", alignSelf: 'center', marginRight: 8 }}>
                → {getAgentLabel(t, routeResult.agent)} ({(routeResult.confidence * 100).toFixed(0)}%)
              </span>
            )}
            <HexButton variant="primary" size="sm" onClick={handleRoute} disabled={routing}>
              {routing ? t('orchestrator.routing') : t('orchestrator.route')}
            </HexButton>
          </div>
        </div>
      </div>

      <div style={{ flex: '1 1 auto', minHeight: 0, overflowY: 'auto', padding: 0, position: 'relative', zIndex: 0 }}>
        <div style={{
          padding: '12px 24px 6px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 16,
          flexWrap: 'wrap',
        }}>
          <LabelCaps>{t('orchestrator.routingLog', { count: routingHistory.length })}</LabelCaps>
          <div style={{ display: 'flex', gap: 12 }}>
            <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>{t('orchestrator.avg')}: <span style={{ color: 'var(--teal-100)', fontFamily: 'monospace' }}>{avgMs == null ? '—' : `${avgMs}ms`}</span></span>
            <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>{t('orchestrator.successRate')}: <span style={{ color: 'var(--color-success)', fontFamily: 'monospace' }}>{successRate == null ? '—' : `${successRate}%`}</span></span>
          </div>
        </div>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
          <thead>
            <tr style={{ borderBottom: '1px solid rgba(200,170,110,0.3)' }}>
              {[
                '#',
                t('orchestrator.table.input'),
                t('orchestrator.table.intent'),
                t('orchestrator.table.agent'),
                t('orchestrator.table.latency'),
                t('orchestrator.table.status'),
              ].map((h) => (
                <th key={h} style={{ padding: '7px 24px', textAlign: 'left', fontSize: 9, fontWeight: 700, letterSpacing: '0.15em', textTransform: 'uppercase', color: 'var(--text-secondary)', fontFamily: "'Nunito Sans',sans-serif", whiteSpace: 'nowrap' }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {routingHistory.length === 0 && (
              <tr>
                <td colSpan={6} style={{ padding: '18px 24px', color: 'var(--text-disabled)', fontSize: 12 }}>
                  {t('orchestrator.emptyLog')}
                </td>
              </tr>
            )}
            {routingHistory.map((row, idx) => {
              const cfg = AGENT_CONFIG[row.agent] || AGENT_CONFIG.sql;
              const isSelected = selectedEntryId === row.id;
              const latencyMs = getLatencyMs(row);
              return (
                <React.Fragment key={row.id}>
                  <tr onClick={() => handleRowClick(row)}
                    style={{
                      borderBottom: isSelected ? 'none' : '1px solid rgba(240,230,211,0.04)',
                      background: isSelected ? 'rgba(26,42,63,0.6)' : 'transparent',
                      cursor: 'pointer', transition: 'background 150ms',
                    }}
                    onMouseEnter={(e) => (e.currentTarget.style.background = 'rgba(26,42,63,0.5)')}
                    onMouseLeave={(e) => (e.currentTarget.style.background = isSelected ? 'rgba(26,42,63,0.6)' : 'transparent')}>
                    <td style={{ padding: '8px 24px', color: 'var(--text-disabled)', fontFamily: 'monospace', fontSize: 11 }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                        <span style={{
                          fontSize: 8, color: isSelected ? cfg.color : 'var(--text-disabled)',
                          transition: 'transform 150ms',
                          display: 'inline-block',
                          transform: isSelected ? 'rotate(90deg)' : 'rotate(0deg)',
                        }}>▶</span>
                        {String(routingHistory.length - idx).padStart(2, '0')}
                      </span>
                    </td>
                    <td style={{ padding: '8px 24px', color: 'var(--text-primary)', maxWidth: 360 }}>
                      <span style={{ fontFamily: "'Nunito Sans',sans-serif", fontSize: 12 }}>
                        <BoldText text={row.input} inline />
                      </span>
                      {!isSelected && row.reason && (
                        <div style={{ marginTop: 2, color: 'var(--text-disabled)', fontSize: 10, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          <BoldText text={row.reason} inline />
                        </div>
                      )}
                    </td>
                    <td style={{ padding: '8px 24px' }}>
                      <span style={{ fontSize: 9, fontWeight: 700, letterSpacing: '0.1em', textTransform: 'uppercase', color: cfg.color, fontFamily: "'Nunito Sans',sans-serif" }}>{row.intent}</span>
                    </td>
                    <td style={{ padding: '8px 24px' }}><AgentTag agent={row.agent} /></td>
                    <td style={{ padding: '8px 24px', color: 'var(--teal-100)', fontFamily: 'monospace', fontSize: 11 }}>{latencyMs == null ? t('common.notAvailable') : `${latencyMs}ms`}</td>
                    <td style={{ padding: '8px 24px' }}>
                      <StatusBadge status={row.status === 'error' ? 'error' : 'success'} label={row.status === 'error' ? t('common.error') : t('common.ok')} />
                    </td>
                  </tr>
                  {isSelected && (
                    <RoutingDetailPanel
                      entry={row}
                      onClose={() => setSelectedEntryId(null)}
                    />
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};
