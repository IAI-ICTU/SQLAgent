// SchemaAdvisorPanel.jsx — Schema Advisor Agent (live).

import React from 'react';
import { useTranslation } from 'react-i18next';
import { AgentTag, BoldText, HexButton, LabelCaps, ScanLine, ToolStep } from './Components';
import { streamAgent } from '../api/agents';
import { useAgentStore } from '../store/useAgentStore';
import { useWorkspaceStore } from '../store/useWorkspaceStore';

const SUGGESTION_KEYS = [
  'schemaAdvisor.suggestions.missingPrimaryKey',
  'schemaAdvisor.suggestions.hotPathIndex',
  'schemaAdvisor.suggestions.normalization',
];

// Pull ```sql ... ``` blocks out of the agent's prose so we can render them
// as a separate code panel.
function splitSqlBlock(text) {
  if (!text) return { prose: '', sql: '' };
  const m = text.match(/```sql\s*([\s\S]*?)```/i) || text.match(/```\s*([\s\S]*?)```/);
  if (!m) return { prose: text, sql: '' };
  const sql = m[1].trim();
  const prose = (text.slice(0, m.index) + text.slice(m.index + m[0].length)).trim();
  return { prose, sql };
}

export const SchemaAdvisorPanel = () => {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const suggestions = React.useMemo(() => SUGGESTION_KEYS.map((key) => t(key)), [t]);

  const buf = useAgentStore((s) => s.agentStreams.schema);
  const applyEvent = useAgentStore((s) => s.applyEvent);
  const resetBuffer = useAgentStore((s) => s.resetAgentBuffer);
  const threadId = useAgentStore((s) => s.threadId);
  const userId = useAgentStore((s) => s.userId);
  const model = useWorkspaceStore((s) => s.agentModels.schema);
  const memoryEnabled = useWorkspaceStore((s) => s.memoryEnabled);

  const [input, setInput] = React.useState('');
  const [history, setHistory] = React.useState([]);
  const [showSteps, setShowSteps] = React.useState(false);
  const [showSql, setShowSql] = React.useState({});
  const abortRef = React.useRef(null);

  const send = async () => {
    if (!input.trim() || buf.status === 'streaming') return;
    const question = input.trim();
    setInput('');
    setHistory((h) => [...h, { role: 'user', text: question, ts: _now(locale) }]);
    resetBuffer('schema');
    const ac = new AbortController();
    abortRef.current = ac;
    try {
      await streamAgent({ agent: 'schema', question, model, threadId, userId, memoryEnabled, signal: ac.signal, onEvent: applyEvent });
    } catch (err) {
      console.error('schema-advisor stream error', err);
    } finally {
      const final = useAgentStore.getState().agentStreams.schema.tokens
                  || useAgentStore.getState().agentStreams.schema.message;
      const id = `m-${Date.now()}`;
      setHistory((h) => [...h, { id, role: 'agent', text: final, ts: _now(locale) }]);
      setShowSql((p) => ({ ...p, [id]: true }));
      abortRef.current = null;
    }
  };

  const renderAgent = (text, key) => {
    const { prose, sql } = splitSqlBlock(text);
    return (
      <>
        {prose && <Bubble role="agent" text={prose} />}
        {sql && (
          <div style={{ width: '100%' }}>
            <button onClick={() => setShowSql((p) => ({ ...p, [key]: !p[key] }))} style={{
              background: 'transparent', border: '1px solid rgba(10,206,132,0.3)', borderRadius: 2,
              color: 'var(--color-success)', cursor: 'pointer', padding: '4px 12px', fontSize: 10,
              fontWeight: 700, letterSpacing: '0.1em', textTransform: 'uppercase',
              fontFamily: "'Nunito Sans',sans-serif", display: 'flex', alignItems: 'center', gap: 5,
            }}>
              <span>{showSql[key] ? '▼' : '▶'}</span> {t('schemaAdvisor.recommendedSql')}
            </button>
            {showSql[key] && (
              <div style={{ marginTop: 6, background: 'var(--bg-void)', border: '1px solid rgba(10,206,132,0.2)', borderRadius: 2, padding: '10px 14px' }}>
                <pre style={{ fontFamily: "'JetBrains Mono',monospace", fontSize: 11, color: 'var(--teal-100)', lineHeight: 1.8, margin: 0, whiteSpace: 'pre-wrap' }}>
                  {sql}
                </pre>
              </div>
            )}
          </div>
        )}
      </>
    );
  };

  return (
    <div style={{ flex: 1, display: 'flex', height: '100%', background: 'var(--bg-deep)', overflow: 'hidden' }}>
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <div style={{ flex: 1, overflowY: 'auto', padding: '20px 24px', display: 'flex', flexDirection: 'column', gap: 18 }}>
          {history.length === 0 && buf.status === 'idle' && (
            <div style={{ margin: 'auto', textAlign: 'center', color: 'var(--text-disabled)', fontSize: 12, lineHeight: 1.7, maxWidth: 480 }}>
              <LabelCaps>{t('schemaAdvisor.title')}</LabelCaps>
              <div style={{ marginTop: 6 }}>
                {t('schemaAdvisor.empty.prefix')} <strong style={{ color: 'var(--color-error)' }}>{t('schemaAdvisor.empty.tableDesign')}</strong>, <strong style={{ color: 'var(--color-error)' }}>{t('schemaAdvisor.empty.indexes')}</strong>, <strong style={{ color: 'var(--color-error)' }}>{t('schemaAdvisor.empty.normalization')}</strong>, <strong style={{ color: 'var(--color-error)' }}>{t('schemaAdvisor.empty.dataTypes')}</strong>.
              </div>
            </div>
          )}

          {history.map((m) => (
            <div key={m.id || m.ts + m.role} style={{ display: 'flex', gap: 12, flexDirection: m.role === 'user' ? 'row-reverse' : 'row' }}>
              <Avatar role={m.role} />
              <div style={{ maxWidth: '80%', display: 'flex', flexDirection: 'column', gap: 6,
                alignItems: m.role === 'user' ? 'flex-end' : 'flex-start' }}>
                {m.role === 'agent' && <AgentTag agent="schema" />}
                {m.role === 'user'
                  ? <Bubble role="user" text={m.text} />
                  : renderAgent(m.text, m.id)}
                <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>{m.ts}</span>
              </div>
            </div>
          ))}

          {buf.status === 'streaming' && (
            <div style={{ display: 'flex', gap: 12 }}>
              <Avatar role="agent" />
              <div style={{ maxWidth: '80%', display: 'flex', flexDirection: 'column', gap: 6 }}>
                <AgentTag agent="schema" />
                {buf.toolCalls.length > 0 && (
                  <div style={{ background: 'var(--teal-500)', border: '1px solid rgba(200,47,49,0.15)', borderRadius: 2, padding: '6px 12px' }}>
                    <button onClick={() => setShowSteps((p) => !p)} style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 0, display: 'flex', alignItems: 'center', gap: 6 }}>
                      <span style={{ fontSize: 9, color: 'var(--gold-400)' }}>{showSteps ? '▼' : '▶'}</span>
                      <LabelCaps>{t('schemaAdvisor.toolCalls', { count: buf.toolCalls.length })}</LabelCaps>
                    </button>
                    {showSteps && buf.toolCalls.map((s, i) => <ToolStep key={i} step={s} />)}
                  </div>
                )}
                {buf.tokens
                  ? renderAgent(buf.tokens, 'live')
                  : <div style={{ width: 220 }}><ScanLine label={t('schemaAdvisor.processing')} /></div>}
              </div>
            </div>
          )}

          {buf.status === 'error' && (
            <div style={{ color: 'var(--color-error)', fontSize: 12, padding: '8px 12px', border: '1px solid rgba(200,47,49,0.3)', borderRadius: 2, background: 'rgba(200,47,49,0.05)' }}>
              {buf.error}
            </div>
          )}
        </div>

        <div style={{ padding: '14px 20px', borderTop: '1px solid rgba(200,47,49,0.2)', background: 'var(--bg-raised)' }}>
          <div style={{ display: 'flex', gap: 10, background: 'var(--bg-card)', border: '1px solid rgba(200,47,49,0.25)', borderRadius: 2, padding: '8px 12px' }}>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }}
              rows={2}
              placeholder={t('schemaAdvisor.inputPlaceholder')}
              style={{ flex: 1, background: 'transparent', border: 'none', outline: 'none', resize: 'none', color: 'var(--text-primary)', fontFamily: "'Nunito Sans',sans-serif", fontSize: 13, lineHeight: 1.6 }}
            />
            {buf.status === 'streaming'
              ? <HexButton variant="ghost" size="sm" onClick={() => abortRef.current?.abort()}>{t('common.stop')}</HexButton>
              : <HexButton variant="danger" size="sm" onClick={send} disabled={!input.trim()}>{t('schemaAdvisor.advise')}</HexButton>}
          </div>
          <div style={{ marginTop: 6, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {suggestions.map((q) => (
              <button key={q} onClick={() => setInput(q)} style={{
                background: 'transparent', border: '1px solid rgba(200,47,49,0.2)', borderRadius: 2,
                color: '#6B1A1A', cursor: 'pointer', padding: '3px 10px', fontSize: 10,
                fontFamily: "'Nunito Sans',sans-serif",
              }}>{q}</button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};

const Avatar = ({ role }) => (
  <div style={{
    width: 30, height: 30, borderRadius: 2, flexShrink: 0,
    background: role === 'user'
      ? 'linear-gradient(135deg,var(--gold-300),var(--gold-400))'
      : 'linear-gradient(135deg,#6B1A1A,#1A0A0A)',
    border: `1px solid ${role === 'user' ? 'rgba(200,155,60,0.5)' : 'rgba(200,47,49,0.4)'}`,
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    fontSize: 9, fontWeight: 700,
    color: role === 'user' ? 'var(--text-inverse)' : 'var(--color-error)',
    fontFamily: "'BeaufortforLOL','Cinzel',serif",
  }}>
    {role === 'user' ? 'U' : 'SC'}
  </div>
);

const Bubble = ({ role, text }) => (
  <div style={{
    background: role === 'user' ? 'rgba(200,155,60,0.1)' : 'var(--bg-card)',
    border: `1px solid ${role === 'user' ? 'rgba(120,90,40,0.5)' : 'rgba(200,47,49,0.2)'}`,
    borderRadius: 2, padding: '10px 14px',
    fontSize: 13, lineHeight: 1.6, color: 'var(--text-primary)', fontFamily: "'Nunito Sans',sans-serif",
    whiteSpace: 'pre-wrap', wordBreak: 'break-word',
  }}>
    <BoldText text={text || ''} />
  </div>
);

const _now = (locale) =>
  new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(new Date());
