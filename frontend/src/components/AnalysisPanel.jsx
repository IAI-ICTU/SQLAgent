// AnalysisPanel.jsx — Analysis Agent (live).
// Stream answer token-by-token from POST /api/agents/analysis.

import React from 'react';
import { useTranslation } from 'react-i18next';
import { AgentTag, BoldText, HexButton, LabelCaps, ScanLine, ToolStep } from './Components';
import { streamAgent } from '../api/agents';
import { useAgentStore } from '../store/useAgentStore';
import { useWorkspaceStore } from '../store/useWorkspaceStore';

const SUGGESTION_KEYS = [
  'analysis.suggestions.monthlyTrend',
  'analysis.suggestions.groupComparison',
  'analysis.suggestions.recentOutliers',
];

export const AnalysisPanel = () => {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const suggestions = React.useMemo(() => SUGGESTION_KEYS.map((key) => t(key)), [t]);

  const buf = useAgentStore((s) => s.agentStreams.analysis);
  const applyEvent = useAgentStore((s) => s.applyEvent);
  const resetBuffer = useAgentStore((s) => s.resetAgentBuffer);
  const threadId = useAgentStore((s) => s.threadId);
  const userId = useAgentStore((s) => s.userId);
  const model = useWorkspaceStore((s) => s.agentModels.analysis);
  const memoryEnabled = useWorkspaceStore((s) => s.memoryEnabled);

  const [input, setInput] = React.useState('');
  const [history, setHistory] = React.useState([]); // [{question, answer, ts}]
  const [showSteps, setShowSteps] = React.useState(false);
  const abortRef = React.useRef(null);

  const send = async () => {
    if (!input.trim() || buf.status === 'streaming') return;
    const question = input.trim();
    setInput('');
    setHistory((h) => [...h, { role: 'user', text: question, ts: _now(locale) }]);
    resetBuffer('analysis');
    const ac = new AbortController();
    abortRef.current = ac;
    try {
      await streamAgent({
        agent: 'analysis',
        question,
        model,
        threadId,
        userId,
        memoryEnabled,
        signal: ac.signal,
        onEvent: applyEvent,
      });
    } catch (err) {
      console.error('analysis stream error', err);
    } finally {
      const final = useAgentStore.getState().agentStreams.analysis.tokens
                  || useAgentStore.getState().agentStreams.analysis.message;
      setHistory((h) => [...h, { role: 'agent', text: final, ts: _now(locale) }]);
      abortRef.current = null;
    }
  };

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', height: '100%', background: 'var(--bg-deep)', overflow: 'hidden' }}>
      <div style={{ flex: 1, overflowY: 'auto', padding: '20px 24px', display: 'flex', flexDirection: 'column', gap: 18 }}>
        {history.length === 0 && buf.status === 'idle' && (
          <div style={{ margin: 'auto', textAlign: 'center', color: 'var(--text-disabled)', fontSize: 12, lineHeight: 1.7, maxWidth: 480 }}>
            <LabelCaps>{t('analysis.title')}</LabelCaps>
            <div style={{ marginTop: 6 }}>
              {t('analysis.empty.prefix')} <strong style={{ color: 'var(--gold-200)' }}>{t('analysis.empty.trends')}</strong>, <strong style={{ color: 'var(--gold-200)' }}>{t('analysis.empty.compare')}</strong>,
              <strong style={{ color: 'var(--gold-200)' }}> {t('analysis.empty.causes')}</strong>. {t('analysis.empty.suffix')}
            </div>
          </div>
        )}

        {history.map((m, i) => (
          <div key={i} style={{ display: 'flex', gap: 12, flexDirection: m.role === 'user' ? 'row-reverse' : 'row' }}>
            <Avatar role={m.role} />
            <div style={{ maxWidth: '74%', display: 'flex', flexDirection: 'column', gap: 6,
              alignItems: m.role === 'user' ? 'flex-end' : 'flex-start' }}>
              {m.role === 'agent' && <AgentTag agent="analysis" />}
              <Bubble role={m.role} text={m.text} />
              <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>{m.ts}</span>
            </div>
          </div>
        ))}

        {buf.status === 'streaming' && (
          <div style={{ display: 'flex', gap: 12 }}>
            <Avatar role="agent" />
            <div style={{ maxWidth: '74%', display: 'flex', flexDirection: 'column', gap: 6 }}>
              <AgentTag agent="analysis" />
              {buf.toolCalls.length > 0 && (
                <div style={{ background: 'var(--teal-500)', border: '1px solid rgba(200,170,110,0.15)', borderRadius: 2, padding: '6px 12px', maxWidth: 480 }}>
                  <button onClick={() => setShowSteps((p) => !p)} style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 0, display: 'flex', alignItems: 'center', gap: 6 }}>
                    <span style={{ fontSize: 9, color: 'var(--gold-400)' }}>{showSteps ? '▼' : '▶'}</span>
                    <LabelCaps>{t('analysis.queriesExecuted', { count: buf.toolCalls.length })}</LabelCaps>
                  </button>
                  {showSteps && buf.toolCalls.map((s, i) => <ToolStep key={i} step={s} />)}
                </div>
              )}
              {buf.tokens
                ? <Bubble role="agent" text={buf.tokens} />
                : <div style={{ width: 220 }}><ScanLine label={t('analysis.processing')} /></div>}
            </div>
          </div>
        )}

        {buf.status === 'error' && (
          <div style={{ color: 'var(--color-error)', fontSize: 12, padding: '8px 12px', border: '1px solid rgba(200,47,49,0.3)', borderRadius: 2, background: 'rgba(200,47,49,0.05)' }}>
            {buf.error}
          </div>
        )}
      </div>

      <div style={{ padding: '14px 20px', borderTop: '1px solid rgba(200,155,60,0.2)', background: 'var(--bg-raised)' }}>
        <div style={{ display: 'flex', gap: 10, background: 'var(--bg-card)', border: '1px solid rgba(200,155,60,0.3)', borderRadius: 2, padding: '8px 12px' }}>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }}
            rows={2}
            placeholder={t('analysis.inputPlaceholder')}
            style={{ flex: 1, background: 'transparent', border: 'none', outline: 'none', resize: 'none', color: 'var(--text-primary)', fontFamily: "'Nunito Sans',sans-serif", fontSize: 13, lineHeight: 1.6 }}
          />
          {buf.status === 'streaming'
            ? <HexButton variant="danger" size="sm" onClick={() => abortRef.current?.abort()}>{t('common.stop')}</HexButton>
            : <HexButton variant="secondary" size="sm" onClick={send} disabled={!input.trim()}>{t('analysis.analyze')}</HexButton>}
        </div>
        <div style={{ marginTop: 6, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {suggestions.map((q) => (
            <button key={q} onClick={() => setInput(q)} style={{
              background: 'transparent', border: '1px solid rgba(200,155,60,0.25)',
              borderRadius: 2, color: 'var(--gold-400)', cursor: 'pointer', padding: '3px 10px',
              fontSize: 10, fontFamily: "'Nunito Sans',sans-serif",
            }}>{q}</button>
          ))}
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
      : 'linear-gradient(135deg,var(--gold-300),var(--gold-500))',
    border: `1px solid ${role === 'user' ? 'rgba(200,155,60,0.5)' : 'rgba(200,155,60,0.4)'}`,
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    fontSize: 10, fontWeight: 700, color: 'var(--text-inverse)', fontFamily: "'BeaufortforLOL','Cinzel',serif",
  }}>
    {role === 'user' ? 'U' : 'AN'}
  </div>
);

const Bubble = ({ role, text }) => (
  <div style={{
    background: role === 'user' ? 'rgba(200,155,60,0.1)' : 'var(--bg-card)',
    border: `1px solid ${role === 'user' ? 'rgba(120,90,40,0.5)' : 'rgba(200,155,60,0.2)'}`,
    borderRadius: 2, padding: '10px 14px',
    fontSize: 13, lineHeight: 1.6, color: 'var(--text-primary)', fontFamily: "'Nunito Sans',sans-serif",
    whiteSpace: 'pre-wrap', wordBreak: 'break-word',
  }}>
    <BoldText text={text || ''} />
  </div>
);

const _now = (locale) =>
  new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(new Date());
