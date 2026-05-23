import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Navigate } from 'react-router-dom';
import { getSchema } from '../api/agents';
import { getModelProviderSettings } from '../api/modelProviders';
import { BrainstormPanel } from '../components/BrainstormPanel';
import { ChatPanel } from '../components/ChatPanel';
import { DashboardPanel } from '../components/DashboardPanel';
import { DataModelingCanvas } from '../components/DataModeling/DataModelingCanvas';
import { HexDivider, LabelCaps } from '../components/Components';
import { ImportTablesPanel } from '../components/ImportTablesPanel';
import { KnowledgePanel } from '../components/KnowledgePanel';
import { ResultsPanel } from '../components/ResultsPanel';
import { SchemaPanel } from '../components/SchemaPanel';
import { ConversationSidebar } from '../components/workspace/ConversationSidebar';
import { WorkspaceHeader } from '../components/workspace/WorkspaceHeader';
import { useActiveConnection } from '../hooks/useActiveConnection';
import { useAgentStore } from '../store/useAgentStore';
import { AGENT_MODEL_RECOMMENDATIONS, MODEL_OPTIONS, useWorkspaceStore } from '../store/useWorkspaceStore';

const NAV_ITEMS = [
  { id: 'sql', short: 'CHAT', color: 'var(--teal-200)', labelKey: 'workspace.nav.agents' },
  { id: 'tables', short: 'TABLE', color: 'var(--teal-200)', labelKey: 'workspace.nav.importTables' },
  { id: 'datamodel', short: 'ERD', color: 'var(--teal-200)' },
  { id: 'brainstorm', short: 'BRAIN', color: 'var(--color-success)' },
  { id: 'knowledge', short: 'KNOW', color: 'var(--gold-200)' },
  { id: 'dashboard', short: 'DASH', color: 'var(--gold-300)' },
];

const CHAT_DIRECT_AGENT_MODE_ITEMS = [
  { id: 'sql', color: 'var(--teal-200)' },
  { id: 'analysis', color: 'var(--gold-200)' },
  { id: 'schema', color: 'var(--color-error)' },
];

const CHAT_MODE_ITEMS = [
  { id: 'orchestrator', color: 'var(--gold-200)' },
  ...CHAT_DIRECT_AGENT_MODE_ITEMS,
];

const CHAT_AGENT_SCREEN_IDS = CHAT_DIRECT_AGENT_MODE_ITEMS.map((item) => item.id);
const CHAT_SCREEN_IDS = ['orchestrator', ...CHAT_AGENT_SCREEN_IDS];

// Includes the orchestrator so users can pick the model used for routing
// classification, plus the direct/specialized agent panels.
const MODEL_SELECTOR_AGENT_IDS = [...CHAT_MODE_ITEMS.map((item) => item.id), 'brainstorm', 'planner'];

export function WorkspacePage() {
  const activeConn = useActiveConnection();

  if (activeConn.isLoading) return <FullscreenLoader />;
  if (!activeConn.data) return <Navigate to="/databases" replace />;
  return <WorkspaceInner connection={activeConn.data} />;
}

function WorkspaceInner({ connection }) {
  const { t } = useTranslation();
  const [selectedTable, setSelectedTable] = React.useState(null);
  const [currentResult, setCurrentResult] = React.useState(null);
  const [queuedQuestion, setQueuedQuestion] = React.useState('');
  const [tweaksOpen, setTweaksOpen] = React.useState(false);

  const setSchema = useAgentStore((s) => s.setSchema);
  const setSchemaError = useAgentStore((s) => s.setSchemaError);
  const setSchemaLoading = useAgentStore((s) => s.setSchemaLoading);
  const threadId = useAgentStore((s) => s.threadId);
  const startNewThread = useAgentStore((s) => s.startNewThread);
  const screen = useWorkspaceStore((s) => s.screen);
  const setScreen = useWorkspaceStore((s) => s.setScreen);
  const tweaks = useWorkspaceStore((s) => s.tweaks);
  const setTweak = useWorkspaceStore((s) => s.setTweak);
  const chatAgent = useWorkspaceStore((s) => s.chatAgent);
  const setChatAgent = useWorkspaceStore((s) => s.setChatAgent);
  const activeModelProviderMode = useWorkspaceStore((s) => s.modelProviderMode);
  const setModelProviderMode = useWorkspaceStore((s) => s.setModelProviderMode);
  const agentModels = useWorkspaceStore((s) => s.agentModels);
  const setAgentModel = useWorkspaceStore((s) => s.setAgentModel);
  const memoryEnabled = useWorkspaceStore((s) => s.memoryEnabled);
  const setMemoryEnabled = useWorkspaceStore((s) => s.setMemoryEnabled);

  const schemaQuery = useQuery({
    queryKey: ['schema', connection.id, 'public'],
    queryFn: () => getSchema('public'),
    staleTime: 5 * 60 * 1000,
  });
  const modelSettings = useQuery({
    queryKey: ['modelProviderSettings'],
    queryFn: getModelProviderSettings,
    staleTime: 30_000,
  });
  const modelRegistry = modelSettings.data?.modelRegistry || MODEL_OPTIONS;
  const modelRecommendations = modelSettings.data?.recommendations || AGENT_MODEL_RECOMMENDATIONS;
  const enabledModelValues = modelSettings.data?.enabledModelValues || MODEL_OPTIONS
    .filter((model) => model.providerMode !== 'openrouter')
    .map((model) => model.value);
  const backendProviderMode = modelSettings.data?.providerMode || activeModelProviderMode || 'direct';

  React.useEffect(() => {
    if (!modelSettings.data?.providerMode) return;
    if (activeModelProviderMode !== modelSettings.data.providerMode) {
      setModelProviderMode(modelSettings.data.providerMode);
    }
  }, [activeModelProviderMode, modelSettings.data?.providerMode, setModelProviderMode]);

  React.useEffect(() => {
    if (!modelSettings.data) return;
    if (activeModelProviderMode !== modelSettings.data.providerMode) return;
    const validInMode = new Set((modelSettings.data.modelRegistry || []).map((model) => model.value));
    for (const agent of MODEL_SELECTOR_AGENT_IDS) {
      const current = agentModels[agent];
      if (current && !validInMode.has(current)) {
        const recommended = modelSettings.data.recommendations?.[agent];
        if (recommended) setAgentModel(agent, recommended);
      }
    }
  }, [activeModelProviderMode, agentModels, modelSettings.data, setAgentModel]);

  React.useEffect(() => {
    setSchemaLoading(schemaQuery.isLoading || (schemaQuery.isFetching && !schemaQuery.data));
  }, [schemaQuery.isLoading, schemaQuery.isFetching, schemaQuery.data, setSchemaLoading]);

  React.useEffect(() => {
    if (schemaQuery.data) setSchema(schemaQuery.data);
  }, [schemaQuery.data, setSchema]);

  React.useEffect(() => {
    if (schemaQuery.error) setSchemaError(schemaQuery.error.message || String(schemaQuery.error));
  }, [schemaQuery.error, setSchemaError]);

  const openWorkspaceScreen = React.useCallback((id) => {
    setScreen(id);
  }, [setScreen]);

  const selectChatMode = React.useCallback((id) => {
    setChatAgent(id);
    setScreen('sql');
  }, [setChatAgent, setScreen]);

  const previousConnection = React.useRef(connection.id);
  React.useEffect(() => {
    if (previousConnection.current !== connection.id) {
      startNewThread();
      setCurrentResult(null);
      setSelectedTable(null);
      previousConnection.current = connection.id;
    }
  }, [connection.id, startNewThread]);

  React.useEffect(() => {
    const handler = (event) => {
      if (event.data?.type === '__activate_edit_mode') setTweaksOpen(true);
      if (event.data?.type === '__deactivate_edit_mode') setTweaksOpen(false);
    };
    window.addEventListener('message', handler);
    window.parent.postMessage({ type: '__edit_mode_available' }, '*');
    return () => window.removeEventListener('message', handler);
  }, []);

  const renderMain = () => {
    if (screen === 'datamodel') {
      return (
        <DataModelWorkspace
          selectedTable={selectedTable}
          setSelectedTable={setSelectedTable}
          tweaks={tweaks}
        />
      );
    }
    if (screen === 'tables') {
      return <ImportTablesPanel />;
    }
    if (screen === 'brainstorm') {
      return (
        <BrainstormPanel
          onAskQuestion={(question) => {
            setQueuedQuestion(question);
            setChatAgent('orchestrator');
            setScreen('sql');
          }}
        />
      );
    }
    if (screen === 'knowledge') {
      return <KnowledgePanel />;
    }
    if (screen === 'dashboard') {
      return <DashboardPanel />;
    }
    return (
      <AgentWorkspace
        agentMode={chatAgent}
        setAgentMode={selectChatMode}
        currentResult={currentResult}
        setCurrentResult={setCurrentResult}
        queuedQuestion={queuedQuestion}
        setQueuedQuestion={setQueuedQuestion}
        tweaks={tweaks}
        showHistorySidebar={tweaks.showHistorySidebar}
      />
    );
  };

  return (
    <div className="micro-checker-bg" style={{ height: '100%', display: 'flex', flexDirection: 'column', position: 'relative', zIndex: 1, backgroundColor: 'var(--bg-void)' }}>
      <WorkspaceHeader
        screen={CHAT_SCREEN_IDS.includes(screen) ? 'sql' : screen}
        setScreen={openWorkspaceScreen}
        navItems={NAV_ITEMS}
        connection={connection}
        tweaksOpen={tweaksOpen}
        onTweaks={() => setTweaksOpen((prev) => !prev)}
        onCloseTweaks={() => setTweaksOpen(false)}
      />

      <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
        {renderMain()}
      </div>

      <div style={{
        height: 24,
        display: 'flex',
        alignItems: 'center',
        padding: '0 16px',
        background: 'var(--bg-raised)',
        borderTop: '1px solid rgba(120,90,40,0.2)',
        flexShrink: 0,
        gap: 16,
      }}>
        <span style={footerAccent}>{t('workspace.footerLabel')}</span>
        <span style={footerText}>{connection.db_type}</span>
        <span style={footerText}>{connection.name}</span>
        <div style={{ flex: 1 }} />
        <span style={{ fontSize: 9, color: 'var(--text-disabled)', fontFamily: "'JetBrains Mono',monospace" }}>
          {threadId}
        </span>
        <div style={{ width: 5, height: 5, borderRadius: '50%', background: 'var(--color-success)', boxShadow: '0 0 6px rgba(10,206,132,0.6)' }} />
      </div>

      {tweaksOpen && (
        <TweaksPanel
          screen={screen}
          setScreen={setScreen}
          tweaks={tweaks}
          setTweak={setTweak}
          threadId={threadId}
          memoryEnabled={memoryEnabled}
          setMemoryEnabled={setMemoryEnabled}
          startNewThread={startNewThread}
          agentModels={agentModels}
          setAgentModel={setAgentModel}
          modelRegistry={modelRegistry}
          enabledModelValues={enabledModelValues}
          modelRecommendations={modelRecommendations}
          modelProviderMode={backendProviderMode}
          modelSettingsError={modelSettings.error}
          onClose={() => setTweaksOpen(false)}
        />
      )}
    </div>
  );
}

function DataModelWorkspace({ selectedTable, setSelectedTable, tweaks }) {
  const selectedTableName = selectedTable?.name || null;
  const handleTableNameChange = React.useCallback((name) => {
    setSelectedTable(name ? { name } : null);
  }, [setSelectedTable]);

  return (
    <div style={{ flex: 1, display: 'flex', minHeight: 0, background: 'var(--bg-void)', overflow: 'hidden' }}>
      {tweaks.showSchemaPanel && (
        <SchemaPanel onTableSelect={setSelectedTable} selectedTable={selectedTable} />
      )}
      <DataModelingCanvas
        selectedTableName={selectedTableName}
        onSelectedTableNameChange={handleTableNameChange}
      />
    </div>
  );
}

function AgentWorkspace({
  agentMode,
  setAgentMode,
  currentResult,
  setCurrentResult,
  queuedQuestion,
  setQueuedQuestion,
  tweaks,
  showHistorySidebar,
}) {
  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, background: 'var(--bg-deep)', overflow: 'hidden' }}>
      <div style={{ flex: 1, display: 'flex', minHeight: 0, overflow: 'hidden' }}>
        {showHistorySidebar && <ConversationSidebar />}
        <ChatPanel
          selectedAgent={agentMode}
          onAgentSelect={setAgentMode}
          onResultSelect={setCurrentResult}
          draftQuestion={queuedQuestion}
          onDraftConsumed={() => setQueuedQuestion('')}
        />
        {tweaks.showResultsPanel && <ResultsPanel result={currentResult} />}
      </div>
    </div>
  );
}

function TweaksPanel({
  screen,
  setScreen,
  tweaks,
  setTweak,
  threadId,
  memoryEnabled,
  setMemoryEnabled,
  startNewThread,
  agentModels,
  setAgentModel,
  modelRegistry,
  enabledModelValues,
  modelRecommendations,
  modelProviderMode,
  modelSettingsError,
  onClose,
}) {
  const { t } = useTranslation();
  const enabled = React.useMemo(() => new Set(enabledModelValues || []), [enabledModelValues]);

  return (
    <div style={{
      position: 'fixed',
      bottom: 32,
      right: 20,
      zIndex: 1000,
      background: 'var(--bg-raised)',
      border: '1px solid rgba(200,170,110,0.45)',
      borderRadius: 2,
      padding: 16,
      width: 250,
      maxHeight: 'calc(100vh - 100px)',
      overflowY: 'auto',
      boxShadow: '0 8px 48px rgba(0,0,0,0.8), 0 0 12px rgba(200,170,110,0.12)',
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
        <LabelCaps style={{ color: 'var(--gold-200)' }}>{t('workspace.tweaksTitle')}</LabelCaps>
        <button onClick={() => {
          onClose();
          window.parent.postMessage({ type: '__edit_mode_dismissed' }, '*');
        }} aria-label={t('common.close')} title={t('common.close')} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-disabled)', fontSize: 14, lineHeight: 1 }}>
          x
        </button>
      </div>
      <HexDivider />

      <ToggleRow
        label={t('workspace.schemaSidebar')}
        active={tweaks.showSchemaPanel}
        onClick={() => {
          const value = !tweaks.showSchemaPanel;
          setTweak('showSchemaPanel', value);
          window.parent.postMessage({ type: '__edit_mode_set_keys', edits: { showSchemaPanel: value } }, '*');
        }}
      />
      <ToggleRow
        label={t('workspace.resultsPanel')}
        active={tweaks.showResultsPanel}
        onClick={() => {
          const value = !tweaks.showResultsPanel;
          setTweak('showResultsPanel', value);
          window.parent.postMessage({ type: '__edit_mode_set_keys', edits: { showResultsPanel: value } }, '*');
        }}
      />
      <ToggleRow
        label={t('workspace.historySidebar')}
        active={tweaks.showHistorySidebar}
        onClick={() => {
          const value = !tweaks.showHistorySidebar;
          setTweak('showHistorySidebar', value);
          window.parent.postMessage({ type: '__edit_mode_set_keys', edits: { showHistorySidebar: value } }, '*');
        }}
      />

      <HexDivider />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 10 }}>
        <div>
          <LabelCaps>{t('workspace.memory')}</LabelCaps>
          <div style={{
            marginTop: 3,
            fontSize: 9,
            color: 'var(--text-disabled)',
            fontFamily: "'JetBrains Mono',monospace",
            maxWidth: 136,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}>
            {threadId}
          </div>
        </div>
        <SwitchButton active={memoryEnabled} onClick={() => setMemoryEnabled(!memoryEnabled)} />
      </div>
      <button onClick={startNewThread} style={panelButton}>
        {t('workspace.newThread')}
      </button>

      <HexDivider />
      <div style={{ marginTop: 10 }}>
        <LabelCaps style={{ display: 'block', marginBottom: 8 }}>{t('workspace.agentModels')}</LabelCaps>
        <div style={{ marginBottom: 8, color: 'var(--text-disabled)', fontSize: 10, fontFamily: "'JetBrains Mono',monospace" }}>
          {modelProviderMode}
        </div>
        {modelSettingsError && (
          <div style={{ marginBottom: 8, color: 'var(--color-error)', fontSize: 10, overflowWrap: 'anywhere' }}>
            {String(modelSettingsError)}
          </div>
        )}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {MODEL_SELECTOR_AGENT_IDS.map((agent) => {
            const recommendation = modelRecommendations?.[agent] || AGENT_MODEL_RECOMMENDATIONS[agent];
            const current = agentModels[agent] || recommendation;
            const options = optionsForAgent({
              registry: modelRegistry,
              enabled,
              current,
              recommendation,
            });
            return (
              <div key={agent}>
                <div style={{ fontSize: 9, color: 'var(--gold-400)', letterSpacing: '0.12em', textTransform: 'uppercase', marginBottom: 4 }}>
                  {t(`workspace.nav.${agent}`)}
                </div>
                <select
                  value={current}
                  onChange={(event) => setAgentModel(agent, event.target.value)}
                  style={selectStyle}
                >
                  {Object.entries(groupModelsByProvider(options)).map(([provider, models]) => (
                    <optgroup key={`${agent}-${provider}`} label={provider}>
                      {models.map((model) => {
                        const isRecommended = recommendation === model.value;
                        const isEnabled = enabled.has(model.value);
                        const label = model.label || model.value;
                        const displayLabel = isRecommended && !isEnabled
                          ? `${t('workspace.recommended', 'Recommended')}: ${label}`
                          : `${label}${isRecommended ? ` (${t('workspace.recommend', 'recommend')})` : ''}${!isEnabled ? ' *' : ''}`;
                        return (
                          <option key={`${agent}-${model.value}`} value={model.value}>
                            {displayLabel}
                          </option>
                        );
                      })}
                    </optgroup>
                  ))}
                </select>
              </div>
            );
          })}
        </div>
      </div>

      <HexDivider />
      <div style={{ marginTop: 10 }}>
        <LabelCaps style={{ display: 'block', marginBottom: 8 }}>{t('workspace.jumpToScreen')}</LabelCaps>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          {NAV_ITEMS.map((item) => (
            <button key={item.id} onClick={() => setScreen(item.id)} style={{
              background: screen === item.id ? `${item.color}15` : 'transparent',
              border: `1px solid ${screen === item.id ? item.color : 'rgba(120,90,40,0.25)'}`,
              borderRadius: 2,
              color: screen === item.id ? item.color : 'var(--gold-400)',
              cursor: 'pointer',
              padding: '5px 10px',
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.1em',
              textTransform: 'uppercase',
              textAlign: 'left',
              fontFamily: "'Nunito Sans',sans-serif",
            }}>
              {t(item.labelKey || `workspace.nav.${item.id}`)}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

function ToggleRow({ label, active, onClick }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 12 }}>
      <LabelCaps>{label}</LabelCaps>
      <SwitchButton active={active} onClick={onClick} />
    </div>
  );
}

function optionsForAgent({ registry, enabled, current, recommendation }) {
  const registryMap = new Map((registry || []).map((model) => [model.value, model]));
  const fallbackMap = new Map(MODEL_OPTIONS.map((model) => [model.value, model]));
  const values = [];
  for (const model of registry || []) {
    if (enabled.has(model.value)) values.push(model.value);
  }
  if (recommendation && !values.includes(recommendation)) values.unshift(recommendation);
  if (current && !values.includes(current)) values.unshift(current);
  return values
    .map((value) => registryMap.get(value) || fallbackMap.get(value) || { value, label: value, provider: 'custom' })
    .filter(Boolean);
}

function groupModelsByProvider(models) {
  return models.reduce((acc, model) => {
    const provider = model.provider || 'openai';
    if (!acc[provider]) acc[provider] = [];
    acc[provider].push(model);
    return acc;
  }, {});
}

function SwitchButton({ active, onClick }) {
  const { t } = useTranslation();

  return (
    <button onClick={onClick} style={{
      width: 40,
      height: 20,
      borderRadius: 2,
      cursor: 'pointer',
      border: 'none',
      background: active ? 'linear-gradient(180deg,var(--gold-300),var(--gold-400))' : 'var(--bg-elevated)',
      fontSize: 8,
      fontWeight: 700,
      color: active ? 'var(--text-inverse)' : 'var(--text-disabled)',
    }}>
      {active ? t('settings.display.on') : t('settings.display.off')}
    </button>
  );
}

function FullscreenLoader() {
  const { t } = useTranslation();

  return (
    <div className="micro-checker-bg" style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', backgroundColor: 'var(--bg-void)', color: 'var(--text-secondary)' }}>
      {t('workspace.loading')}
    </div>
  );
}

const footerAccent = {
  fontSize: 9,
  fontWeight: 700,
  letterSpacing: '0.15em',
  textTransform: 'uppercase',
  color: 'var(--gold-200)',
  fontFamily: "'Nunito Sans',sans-serif",
};

const footerText = {
  fontSize: 9,
  color: 'var(--text-disabled)',
  letterSpacing: '0.1em',
  textTransform: 'uppercase',
  fontFamily: "'Nunito Sans',sans-serif",
};

const panelButton = {
  marginTop: 8,
  width: '100%',
  background: 'transparent',
  border: '1px solid rgba(120,90,40,0.35)',
  borderRadius: 2,
  color: 'var(--gold-400)',
  cursor: 'pointer',
  padding: '5px 10px',
  fontSize: 10,
  fontWeight: 700,
  letterSpacing: '0.1em',
  textTransform: 'uppercase',
  fontFamily: "'Nunito Sans',sans-serif",
};

const selectStyle = {
  width: '100%',
  height: 28,
  background: 'var(--bg-card)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  padding: '0 8px',
  fontSize: 10,
  fontFamily: "'JetBrains Mono',monospace",
  outline: 'none',
};
