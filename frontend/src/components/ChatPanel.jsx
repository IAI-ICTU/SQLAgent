// ChatPanel.jsx — NL chat with the orchestrator (real backend, no mocks).
// Streams orchestrator routing decision + chosen agent's tokens/tool calls/result.

import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Bookmark,
  BookmarkCheck,
  Bot,
  Check,
  ChevronDown,
  Copy,
  CornerUpLeft,
  Database,
  Info,
  Pin,
  Table2,
  UserRound,
  X,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import {
  AgentTag, BoldText, BracketBox, HexButton, LabelCaps, ScanLine, ToolStep,
} from './Components';
import { previewPlannerPlan, streamQuery } from '../api/agents';
import { createTile } from '../api/dashboard';
import { createSqlPair, listSqlPairs } from '../api/knowledge';
import { useAgentStore } from '../store/useAgentStore';
import { useWorkspaceStore } from '../store/useWorkspaceStore';

const nowTime = (locale) =>
  new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(new Date());

const FALLBACK_SUGGESTION_KEYS = {
  orchestrator: [
    'chat.suggestions.autoInsight',
    'chat.suggestions.autoSql',
    'chat.suggestions.autoSchema',
  ],
  sql: [
    'chat.suggestions.sqlCountByGroup',
    'chat.suggestions.sqlLatestRecords',
    'chat.suggestions.sqlTopMetric',
  ],
  analysis: [
    'chat.suggestions.analysisTrend',
    'chat.suggestions.analysisOutliers',
    'chat.suggestions.analysisDrivers',
  ],
  schema: [
    'chat.suggestions.schemaIndexes',
    'chat.suggestions.schemaKeys',
    'chat.suggestions.schemaNaming',
  ],
  planner: [
    'chat.suggestions.plannerDecompose',
    'chat.suggestions.plannerMixed',
    'chat.suggestions.plannerCompareExplain',
  ],
  brainstorm: [],
};

const BRAINSTORM_CATEGORY_COLORS = {
  trend: { color: 'var(--teal-200)', bracket: 'teal' },
  compare: { color: 'var(--gold-200)', bracket: 'gold' },
  anomaly: { color: 'var(--color-error)', bracket: 'gold' },
  opportunity: { color: 'var(--color-success)', bracket: 'gold' },
};

const getBrainstormDefaultLabels = (t) => ({
  trend: t('brainstorm.categories.trend'),
  compare: t('brainstorm.categories.compare'),
  anomaly: t('brainstorm.categories.anomaly'),
  opportunity: t('brainstorm.categories.opportunity'),
  fallback: t('brainstorm.categories.fallback'),
});

const SQL_BLOCK_LANGUAGE_RE = /^(sql|postgresql|pgsql|mysql|sqlite|tsql)\s*\r?\n/i;

const CHAT_AGENT_OPTIONS = [
  { id: 'orchestrator', labelKey: 'workspace.nav.orchestrator', short: 'AUTO', color: 'var(--gold-200)' },
  { id: 'sql', labelKey: 'workspace.nav.sql', short: 'SQL', color: 'var(--teal-200)' },
  { id: 'analysis', labelKey: 'workspace.nav.analysis', short: 'ANL', color: 'var(--gold-200)' },
  { id: 'schema', labelKey: 'workspace.nav.schema', short: 'SCH', color: 'var(--color-error)' },
];

const SCROLL_BOTTOM_THRESHOLD = 96;
const COMPOSER_MAX_HEIGHT = 144;

const formatElapsed = (ms) => {
  const safeMs = Math.max(0, Number(ms) || 0);
  if (safeMs < 1000) return '<1s';
  return `${Math.floor(safeMs / 1000)}s`;
};

function buildSchemaAwareSuggestions({ schema, agent, language, fallback }) {
  const model = buildSuggestionModel(schema);
  if (!model.tables.length) return fallback;

  const vi = (language || '').startsWith('vi');
  const primary = model.primaryTable;
  const secondary = model.secondaryTable;
  const metric = primary?.metric;
  const date = primary?.date;
  const category = primary?.category;
  const fk = primary?.foreignKeys?.[0];
  const refTable = fk ? model.tableByName.get((fk.ref_table || '').toLowerCase()) : null;
  const refLabel = refTable?.labelColumn || refTable?.primaryKey;

  const tableName = quoteName(primary?.name);
  const metricName = quoteName(metric?.name);
  const dateName = quoteName(date?.name);
  const categoryName = quoteName(category?.name);
  const secondaryName = quoteName(secondary?.name);
  const fkName = quoteName(fk?.column);
  const refTableName = quoteName(refTable?.name);
  const refLabelName = quoteName(refLabel?.name);

  const suggestionsByAgent = {
    sql: vi ? [
      metric && category && `Tính tổng ${metricName} theo ${categoryName} trong bảng ${tableName}, sắp xếp top 10.`,
      date && `Đếm số bản ghi trong ${tableName} theo tháng dựa trên ${dateName}.`,
      fk && refTable && `Join ${tableName} với ${refTableName} qua ${fkName} để đếm số bản ghi theo ${refLabelName || refTableName}.`,
      `Preview 20 bản ghi mới nhất của ${tableName}${date ? ` theo ${dateName}` : ''}.`,
    ] : [
      metric && category && `Calculate total ${metricName} by ${categoryName} in ${tableName}, ordered by top 10.`,
      date && `Count records in ${tableName} by month using ${dateName}.`,
      fk && refTable && `Join ${tableName} with ${refTableName} through ${fkName} and count records by ${refLabelName || refTableName}.`,
      `Preview the 20 latest records from ${tableName}${date ? ` by ${dateName}` : ''}.`,
    ],
    analysis: vi ? [
      metric && date && `Phân tích xu hướng ${metricName} theo tháng trên ${tableName}; tháng nào tăng hoặc giảm mạnh nhất?`,
      metric && category && `Nhóm ${categoryName} nào có ${metricName} cao bất thường trong ${tableName}?`,
      metric && fk && refTable && `So sánh ${metricName} của ${tableName} theo ${refTableName}; nhóm nào nổi bật nhất?`,
      metric && `Tìm outlier của ${metricName} trong ${tableName} và giải thích các giá trị lệch nhất.`,
    ] : [
      metric && date && `Analyze the monthly trend of ${metricName} in ${tableName}; which month changed the most?`,
      metric && category && `Which ${categoryName} group has unusually high ${metricName} in ${tableName}?`,
      metric && fk && refTable && `Compare ${metricName} from ${tableName} by ${refTableName}; which group stands out?`,
      metric && `Find outliers in ${metricName} from ${tableName} and explain the largest deviations.`,
    ],
    schema: vi ? [
      `Rà soát primary key, foreign key và index cho schema này, ưu tiên ${tableName}.`,
      fk && `Cột foreign key ${fkName} trong ${tableName} có cần index hoặc ràng buộc rõ hơn không?`,
      secondary && `Kiểm tra quan hệ giữa ${tableName} và ${secondaryName}; có join path nào dễ gây sai không?`,
      `Bảng nào trong schema thiếu primary key, foreign key hoặc cột định danh rõ ràng?`,
    ] : [
      `Review primary keys, foreign keys, and indexes for this schema, prioritizing ${tableName}.`,
      fk && `Does foreign key column ${fkName} in ${tableName} need an index or clearer constraint?`,
      secondary && `Check relationships between ${tableName} and ${secondaryName}; are any join paths risky?`,
      `Which tables in this schema are missing clear primary keys, foreign keys, or identifiers?`,
    ],
    planner: vi ? [
      metric && date && category && `Lập plan: tìm giai đoạn ${metricName} cao nhất trong ${tableName}, rồi phân tích ${categoryName} nào đóng góp lớn nhất.`,
      metric && fk && refTable && `Lập plan: xác định top ${refTableName} theo ${metricName} từ ${tableName}, rồi phân tích khác biệt giữa các nhóm.`,
      date && secondary && `Lập plan nhiều bước để so sánh xu hướng giữa ${tableName} và ${secondaryName}, sau đó tổng hợp insight chính.`,
      `Lập plan khám phá data model này: chọn bảng quan trọng nhất, truy vấn metric chính, rồi gợi ý insight tiếp theo.`,
    ] : [
      metric && date && category && `Plan: find the period with the highest ${metricName} in ${tableName}, then analyze which ${categoryName} contributed most.`,
      metric && fk && refTable && `Plan: identify top ${refTableName} by ${metricName} from ${tableName}, then analyze differences between groups.`,
      date && secondary && `Create a multi-step plan to compare trends between ${tableName} and ${secondaryName}, then summarize the main insight.`,
      `Plan an exploration of this data model: choose the most important table, query its core metric, then suggest the next insight.`,
    ],
    orchestrator: vi ? [
      metric && date && `Cho tôi tổng quan xu hướng ${metricName} theo thời gian trong ${tableName}.`,
      category && `Nhóm ${categoryName} nào nổi bật nhất trong ${tableName}?`,
      fk && refTable && `Phân tích quan hệ giữa ${tableName} và ${refTableName}; bảng nào nên hỏi trước?`,
      `Dựa trên schema hiện tại, hãy gợi ý 5 câu hỏi phân tích hữu ích nhất.`,
    ] : [
      metric && date && `Give me an overview of ${metricName} over time in ${tableName}.`,
      category && `Which ${categoryName} group stands out most in ${tableName}?`,
      fk && refTable && `Analyze the relationship between ${tableName} and ${refTableName}; which table should I ask about first?`,
      `Based on the current schema, suggest the 5 most useful analysis questions.`,
    ],
  };

  return uniqueStrings(suggestionsByAgent[agent] || suggestionsByAgent.orchestrator)
    .slice(0, 3)
    .concat(fallback)
    .filter(Boolean)
    .filter((value, index, array) => array.indexOf(value) === index)
    .slice(0, 3);
}

function buildSuggestionModel(schema) {
  const rawTables = Array.isArray(schema?.tables) ? schema.tables : [];
  const tableByName = new Map();
  const incomingCounts = new Map();

  for (const table of rawTables) {
    tableByName.set((table.name || '').toLowerCase(), table);
    for (const fk of table.foreign_keys || []) {
      const key = (fk.ref_table || '').toLowerCase();
      incomingCounts.set(key, (incomingCounts.get(key) || 0) + 1);
    }
  }

  const tables = rawTables
    .map((table) => enrichTableForSuggestions(table, incomingCounts.get((table.name || '').toLowerCase()) || 0))
    .sort((a, b) => b.score - a.score);

  return {
    tables,
    tableByName: new Map(tables.map((table) => [table.name.toLowerCase(), table])),
    primaryTable: tables[0] || null,
    secondaryTable: tables[1] || null,
  };
}

function enrichTableForSuggestions(table, incomingCount) {
  const columns = (table.columns || []).map((column) => ({
    ...column,
    lowerName: (column.name || '').toLowerCase(),
    lowerType: (column.data_type || '').toLowerCase(),
  }));
  const foreignKeys = table.foreign_keys || [];
  const primaryKey = columns.find((column) => column.is_primary_key) || columns.find((column) => isIdColumn(column));
  const metric = columns.find(isBusinessMetricColumn);
  const date = columns.find(isDateLikeColumn);
  const category = columns.find(isCategoryColumn);
  const labelColumn = columns.find(isLabelColumn) || primaryKey;
  const rowScore = Math.log10(Math.max(1, Number(table.row_count || 0) + 1));

  return {
    ...table,
    columns,
    foreignKeys,
    primaryKey,
    metric,
    date,
    category,
    labelColumn,
    score: rowScore + columns.length * 0.08 + foreignKeys.length * 1.5 + incomingCount * 1.2
      + (metric ? 2 : 0) + (date ? 1.4 : 0) + (category ? 1 : 0),
  };
}

function isDateLikeColumn(column) {
  return /date|time|timestamp|datetime/.test(column.lowerType)
    || /(^|_)(date|time|created_at|updated_at|month|year|period)(_|$)/.test(column.lowerName);
}

function isBusinessMetricColumn(column) {
  if (column.is_primary_key || isIdColumn(column) || isDateLikeColumn(column)) return false;
  return /int|numeric|decimal|double|float|real|money|serial|number/.test(column.lowerType)
    || /(amount|total|balance|price|cost|revenue|sales|quantity|qty|score|rate|salary|value|duration|count)/.test(column.lowerName);
}

function isCategoryColumn(column) {
  if (column.is_primary_key || isIdColumn(column) || isDateLikeColumn(column)) return false;
  return /char|text|enum|bool/.test(column.lowerType)
    || /(status|type|category|kind|segment|group|role|frequency|symbol|region|city|country|district|department|gender|state)/.test(column.lowerName);
}

function isLabelColumn(column) {
  if (column.is_primary_key || isIdColumn(column)) return false;
  return /(name|title|label|code|email|description|type|status)/.test(column.lowerName)
    || /char|text|enum/.test(column.lowerType);
}

function isIdColumn(column) {
  return column.lowerName === 'id' || column.lowerName.endsWith('_id');
}

function quoteName(value) {
  return value ? `\`${value}\`` : '';
}

function uniqueStrings(values) {
  return (values || [])
    .filter((value) => typeof value === 'string' && value.trim())
    .map((value) => value.trim())
    .filter((value, index, array) => array.indexOf(value) === index);
}

export const ChatPanel = ({
  onResultSelect,
  draftQuestion,
  onDraftConsumed,
  selectedAgent = 'sql',
  onAgentSelect,
}) => {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const chatAgent = CHAT_AGENT_OPTIONS.some((item) => item.id === selectedAgent)
    ? selectedAgent
    : 'orchestrator';
  const isAutoRoute = chatAgent === 'orchestrator';
  const forceAgent = isAutoRoute ? null : chatAgent;
  const planModeEnabled = useWorkspaceStore((s) => s.planModeEnabled);
  const setPlanModeEnabled = useWorkspaceStore((s) => s.setPlanModeEnabled);
  const schema = useAgentStore((s) => s.schema);
  const suggestions = React.useMemo(
    () => buildSchemaAwareSuggestions({
      schema,
      agent: planModeEnabled ? 'planner' : chatAgent,
      language: i18n.language,
      fallback: (planModeEnabled ? FALLBACK_SUGGESTION_KEYS.planner : (FALLBACK_SUGGESTION_KEYS[chatAgent] || FALLBACK_SUGGESTION_KEYS.sql)).map((key) => t(key)),
    }),
    [chatAgent, i18n.language, planModeEnabled, schema, t],
  );
  const inputPlaceholder = planModeEnabled
    ? t('planner.inputPlaceholder')
    : chatAgent === 'analysis'
    ? t('analysis.inputPlaceholder')
    : chatAgent === 'schema'
      ? t('schemaAdvisor.inputPlaceholder')
      : chatAgent === 'brainstorm'
        ? t('brainstorm.hintPlaceholder')
        : t('chat.inputPlaceholder');
  const sendLabel = planModeEnabled
    ? t('planner.run')
    : chatAgent === 'analysis'
    ? t('analysis.analyze')
    : chatAgent === 'schema'
      ? t('schemaAdvisor.advise')
      : chatAgent === 'brainstorm'
        ? t('brainstorm.generate')
        : t('common.send');

  const messages = useAgentStore((s) => s.messages);
  const appendMessage = useAgentStore((s) => s.appendMessage);
  const updateMessage = useAgentStore((s) => s.updateMessage);
  const applyEvent = useAgentStore((s) => s.applyEvent);
  const setActiveAgent = useAgentStore((s) => s.setActiveAgent);
  const pushRouting = useAgentStore((s) => s.pushRouting);
  const threadId = useAgentStore((s) => s.threadId);
  const userId = useAgentStore((s) => s.userId);
  const agentModels = useWorkspaceStore((s) => s.agentModels);
  const memoryEnabled = useWorkspaceStore((s) => s.memoryEnabled);

  const [input, setInput] = React.useState('');
  const [loading, setLoading] = React.useState(false);
  const [expandedSteps, setExpandedSteps] = React.useState({});
  const [showJumpLatest, setShowJumpLatest] = React.useState(false);
  const scrollRef = React.useRef(null);
  const bottomRef = React.useRef(null);
  const inputRef = React.useRef(null);
  const abortRef = React.useRef(null);
  const activeMsgIdRef = React.useRef(null);
  const stickToBottomRef = React.useRef(true);
  const streamStartedAtRef = React.useRef(null);

  const emptyTitle = t(`chat.emptyByAgent.${chatAgent}.title`, { defaultValue: t('chat.empty.title') });
  const emptyDescription = t(`chat.emptyByAgent.${chatAgent}.description`, { defaultValue: t('chat.empty.description') });

  const scrollToLatest = React.useCallback((behavior = 'smooth') => {
    stickToBottomRef.current = true;
    setShowJumpLatest(false);
    bottomRef.current?.scrollIntoView({ behavior, block: 'end' });
  }, []);

  const handleScroll = React.useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distance <= SCROLL_BOTTOM_THRESHOLD;
    stickToBottomRef.current = nearBottom;
    setShowJumpLatest(!nearBottom && messages.length > 0);
  }, [messages.length]);

  React.useEffect(() => {
    if (!draftQuestion) return;
    setInput(draftQuestion);
    onDraftConsumed && onDraftConsumed();
  }, [draftQuestion, onDraftConsumed]);

  React.useEffect(() => {
    if (stickToBottomRef.current) {
      scrollToLatest('smooth');
    } else if (messages.length > 0) {
      setShowJumpLatest(true);
    }
  }, [messages, scrollToLatest]);

  React.useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    const nextHeight = Math.min(el.scrollHeight, COMPOSER_MAX_HEIGHT);
    el.style.height = `${nextHeight}px`;
    el.style.overflowY = el.scrollHeight > COMPOSER_MAX_HEIGHT ? 'auto' : 'hidden';
  }, [input]);

  React.useEffect(() => {
    if (!loading) return undefined;
    const interval = window.setInterval(() => {
      if (!activeMsgIdRef.current || !streamStartedAtRef.current) return;
      updateMessage(activeMsgIdRef.current, {
        elapsedMs: Date.now() - streamStartedAtRef.current,
      });
    }, 1000);
    return () => window.clearInterval(interval);
  }, [loading, updateMessage]);

  const buildHistory = React.useCallback(() => messages
    .filter((m) => m.text && (m.role === 'user' || m.role === 'agent'))
    .slice(-12)
    .map((m) => ({
      role: m.role === 'agent' ? 'assistant' : 'user',
      content: m.text,
    })), [messages]);

  const runAgentStream = async ({
    agentMsgId,
    question,
    startedAt,
    history,
    approvedPlan = null,
    initialRoutedAgent = isAutoRoute ? 'orchestrator' : chatAgent,
    initialRouteInfo = null,
  }) => {
    const ac = new AbortController();
    abortRef.current = ac;
    activeMsgIdRef.current = agentMsgId;
    streamStartedAtRef.current = startedAt;

    let textBuffer = '';
    let toolSteps = [];
    let lastResult = null;
    let routedAgent = initialRoutedAgent;
    let routeInfo = initialRouteInfo || (isAutoRoute
      ? {
          intent: 'auto',
          confidence: null,
          reason: t('chat.routing.autoRoute'),
          method: 'orchestrator',
          model: agentModels.orchestrator,
          guardrail: null,
        }
      : {
          intent: chatAgent,
          confidence: 1,
          reason: t('chat.routing.directAgent', { agent: t(`workspace.nav.${chatAgent}`) }),
          method: approvedPlan ? 'human_approved_plan' : 'direct',
          model: agentModels[chatAgent],
          guardrail: null,
        });
    const elapsedPatch = () => ({ elapsedMs: Date.now() - startedAt });

    const streamForceAgent = approvedPlan ? 'planner' : forceAgent;
    await streamQuery({
      question,
      forceAgent: streamForceAgent,
      modelOverrides: agentModels,
      approvedPlan,
      threadId,
      userId,
      memoryEnabled,
      history,
      signal: ac.signal,
      onEvent: (ev) => {
        applyEvent(ev);
        if (ev.type === 'route') {
          routedAgent = ev.target_short || ev.agent || ev.intent || routedAgent;
          routeInfo = {
            intent: ev.intent,
            confidence: ev.confidence,
            reason: ev.reason,
            method: approvedPlan ? 'human_approved_plan' : ev.method,
            model: ev.model || agentModels[routedAgent],
            guardrail: ev.guardrail || null,
            dbFreshness: ev.db_freshness || null,
          };
          updateMessage(agentMsgId, {
            agent: routedAgent,
            route: routeInfo,
            phase: 'routing',
            ...elapsedPatch(),
          });
        } else if (ev.type === 'start') {
          routedAgent = ev.agent || routedAgent;
          routeInfo = {
            ...(routeInfo || {}),
            intent: routedAgent,
            model: agentModels[routedAgent],
          };
          updateMessage(agentMsgId, {
            agent: routedAgent,
            route: routeInfo,
            phase: 'thinking',
            ...elapsedPatch(),
          });
        } else if (ev.type === 'guardrail') {
          routeInfo = {
            ...(routeInfo || {}),
            guardrail: ev.guardrail || null,
            method: 'guardrail',
          };
          updateMessage(agentMsgId, { route: routeInfo, phase: 'thinking', ...elapsedPatch() });
        } else if (ev.type === 'scope_block') {
          textBuffer = ev.content || '';
          routedAgent = ev.agent || 'orchestrator';
          routeInfo = {
            ...(routeInfo || {}),
            intent: 'chat',
            confidence: 1.0,
            reason: ev.guardrail?.reason || t('chat.routing.scopeGuardrail'),
            method: 'scope_guardrail',
            guardrail: ev.guardrail || null,
          };
          updateMessage(agentMsgId, {
            role: 'notice',
            agent: routedAgent,
            text: textBuffer,
            scopeSuggestions: ev.suggestions || [],
            route: routeInfo,
            status: 'done',
            phase: 'done',
            ...elapsedPatch(),
          });
        } else if (ev.type === 'token') {
          textBuffer += ev.content || '';
          updateMessage(agentMsgId, { text: textBuffer, phase: 'thinking', ...elapsedPatch() });
        } else if (ev.type === 'tool_start') {
          toolSteps = [...toolSteps, {
            name: ev.name,
            status: 'running',
            detail: _summariseArgs(ev.name, ev.args),
          }];
          updateMessage(agentMsgId, {
            steps: toolSteps,
            phase: 'using_tool',
            currentTool: ev.name,
            ...elapsedPatch(),
          });
        } else if (ev.type === 'tool_end') {
          toolSteps = toolSteps.map((s, i) =>
            i === toolSteps.length - 1 && s.name === ev.name
              ? { ...s, status: 'done' }
              : s
          );
          updateMessage(agentMsgId, {
            steps: toolSteps,
            phase: 'thinking',
            currentTool: ev.name,
            ...elapsedPatch(),
          });
        } else if (ev.type === 'result') {
          lastResult = {
            agent: routedAgent,
            status: 'success',
            sql: ev.sql,
            columns: ev.columns,
            rows: ev.rows,
            row_count: ev.row_count,
            truncated: ev.truncated,
          };
          updateMessage(agentMsgId, { result: lastResult, phase: 'showing_result', ...elapsedPatch() });
          onResultSelect && onResultSelect(lastResult);
        } else if (ev.type === 'message') {
          updateMessage(agentMsgId, { text: ev.content || textBuffer, phase: 'thinking', ...elapsedPatch() });
        } else if (ev.type === 'done') {
          const ms = Date.now() - startedAt;
          updateMessage(agentMsgId, { status: 'done', phase: 'done', ms, elapsedMs: ms });
          pushRouting({
            input: question,
            intent: routeInfo?.intent || routedAgent,
            agent: routedAgent,
            confidence: routeInfo?.confidence ?? 1.0,
            reason: routeInfo?.reason || t('chat.routing.completed'),
            method: routeInfo?.method || 'live',
            ms,
            status: 'success',
          });
          if (lastResult) {
            const enriched = { ...lastResult, ms };
            onResultSelect && onResultSelect(enriched);
          }
        } else if (ev.type === 'error') {
          updateMessage(agentMsgId, { status: 'error', phase: 'error', error: ev.message, ...elapsedPatch() });
          pushRouting({
            input: question,
            intent: routeInfo?.intent || routedAgent,
            agent: routedAgent,
            confidence: routeInfo?.confidence ?? 0,
            reason: ev.message || routeInfo?.reason || t('chat.routing.streamError'),
            method: routeInfo?.method || 'live',
            ms: Date.now() - startedAt,
            status: 'error',
          });
        }
      },
    });
  };

  const sendMessage = async () => {
    if (!input.trim() || loading) return;
    const question = input.trim();
    stickToBottomRef.current = true;
    const userMsg = { id: `u-${Date.now()}`, role: 'user', text: question, ts: nowTime(locale) };
    appendMessage(userMsg);
    setInput('');
    setLoading(true);

    const agentMsgId = `a-${Date.now()}`;
    const startedAt = Date.now();
    activeMsgIdRef.current = agentMsgId;
    streamStartedAtRef.current = startedAt;
    const agentMsg = {
      id: agentMsgId,
      role: 'agent',
      agent: planModeEnabled ? 'planner' : chatAgent,
      ts: nowTime(locale),
      text: '',
      steps: [],
      result: null,
      route: null,
      status: 'streaming',
      phase: planModeEnabled || isAutoRoute ? 'routing' : 'thinking',
      currentTool: null,
      elapsedMs: 0,
    };
    appendMessage(agentMsg);

    const elapsedPatch = () => ({ elapsedMs: Date.now() - startedAt });

    try {
      const history = buildHistory();
      if (planModeEnabled) {
        const ac = new AbortController();
        abortRef.current = ac;
        const plan = await previewPlannerPlan({
          question,
          model: agentModels.planner,
          threadId,
          userId,
          memoryEnabled,
          history,
          signal: ac.signal,
        });
        const steps = Array.isArray(plan.steps) ? plan.steps : [];
        const needsClarification = Boolean(plan.needs_clarification);
        const clarificationOptions = Array.isArray(plan.clarification_options)
          ? plan.clarification_options
          : [];
        updateMessage(agentMsgId, {
          agent: 'planner',
          text: needsClarification
            ? (plan.clarification_question || t('planner.clarificationFallback'))
            : (steps.length ? t('planner.approvalReady') : t('planner.approvalFailed')),
          plannerPlan: steps,
          plannerPlanErrors: plan.errors || [],
          plannerNeedsClarification: needsClarification,
          plannerClarificationOptions: clarificationOptions,
          approvalQuestion: question,
          approvalHistory: history,
          route: {
            intent: 'planner',
            confidence: 1,
            reason: needsClarification ? t('planner.clarificationRouteReason') : t('planner.approvalRouteReason'),
            method: needsClarification ? 'plan_clarification' : 'plan_preview',
            model: plan.model || agentModels.planner,
          },
          status: needsClarification ? 'done' : (steps.length ? 'awaiting_approval' : 'error'),
          phase: needsClarification ? 'done' : (steps.length ? 'awaiting_approval' : 'error'),
          ...elapsedPatch(),
        });
        if (needsClarification) {
          pushRouting({
            input: question,
            intent: 'planner',
            agent: 'planner',
            confidence: 1,
            reason: t('planner.clarificationRouteReason'),
            method: 'plan_clarification',
            ms: Date.now() - startedAt,
            status: 'needs_context',
          });
          return;
        }
        if (steps.length) {
          pushRouting({
            input: question,
            intent: 'planner',
            agent: 'planner',
            confidence: 1,
            reason: t('planner.approvalRouteReason'),
            method: 'plan_preview',
            ms: Date.now() - startedAt,
            status: 'awaiting_approval',
          });
        }
        return;
      }

      await runAgentStream({
        agentMsgId,
        question,
        startedAt,
        history,
      });
    } catch (err) {
      // Only set error if not already cancelled (cancel() sets its own status)
      if (!abortRef.current?.signal?.aborted) {
        updateMessage(agentMsgId, { status: 'error', phase: 'error', error: String(err), ...elapsedPatch() });
      }
    } finally {
      // Safety net: if the message is still 'streaming' (e.g. silent abort),
      // mark it as cancelled so the UI stops showing the spinner.
      const currentMessages = useAgentStore.getState().messages;
      const msg = currentMessages.find((m) => m.id === agentMsgId);
      if (msg && msg.status === 'streaming') {
        updateMessage(agentMsgId, {
          status: 'cancelled',
          phase: 'cancelled',
          text: msg.text || t('chat.cancelledByUser'),
          ...elapsedPatch(),
        });
      }
      setLoading(false);
      setActiveAgent(null);
      queryClient.invalidateQueries({ queryKey: ['threads'] });
      abortRef.current = null;
      activeMsgIdRef.current = null;
      streamStartedAtRef.current = null;
    }
  };

  const executeApprovedPlan = async (msg) => {
    if (!msg?.plannerPlan?.length || loading) return;
    const agentMsgId = msg.id;
    const question = msg.approvalQuestion || findPriorUserQuestion(messages, messages.findIndex((m) => m.id === msg.id));
    const startedAt = Date.now();
    setLoading(true);
    updateMessage(agentMsgId, {
      status: 'streaming',
      phase: 'thinking',
      text: '',
      steps: [],
      result: null,
      error: null,
      currentTool: null,
      elapsedMs: 0,
      route: {
        ...(msg.route || {}),
        method: 'human_approved_plan',
        reason: t('planner.approvedRouteReason'),
      },
    });
    try {
      await runAgentStream({
        agentMsgId,
        question,
        startedAt,
        history: msg.approvalHistory || buildHistory(),
        approvedPlan: msg.plannerPlan,
        initialRoutedAgent: 'planner',
        initialRouteInfo: {
          ...(msg.route || {}),
          intent: 'planner',
          confidence: 1,
          method: 'human_approved_plan',
          reason: t('planner.approvedRouteReason'),
          model: agentModels.planner,
        },
      });
    } catch (err) {
      if (!abortRef.current?.signal?.aborted) {
        updateMessage(agentMsgId, {
          status: 'error',
          phase: 'error',
          error: String(err),
          elapsedMs: Date.now() - startedAt,
        });
      }
    } finally {
      const currentMessages = useAgentStore.getState().messages;
      const current = currentMessages.find((m) => m.id === agentMsgId);
      if (current && current.status === 'streaming') {
        updateMessage(agentMsgId, {
          status: 'cancelled',
          phase: 'cancelled',
          text: current.text || t('chat.cancelledByUser'),
          elapsedMs: Date.now() - startedAt,
        });
      }
      setLoading(false);
      setActiveAgent(null);
      queryClient.invalidateQueries({ queryKey: ['threads'] });
      abortRef.current = null;
      activeMsgIdRef.current = null;
      streamStartedAtRef.current = null;
    }
  };

  const rejectApprovedPlan = (msg) => {
    if (!msg?.id || loading) return;
    updateMessage(msg.id, {
      status: 'cancelled',
      phase: 'cancelled',
      text: t('planner.rejected'),
      elapsedMs: msg.elapsedMs || 0,
    });
  };

  const cancel = () => {
    if (abortRef.current) {
      // Mark the message as cancelled immediately for instant UI feedback
      if (activeMsgIdRef.current) {
        updateMessage(activeMsgIdRef.current, {
          status: 'cancelled',
          phase: 'cancelled',
          text: t('chat.cancelledByUser'),
          elapsedMs: streamStartedAtRef.current ? Date.now() - streamStartedAtRef.current : 0,
        });
      }
      abortRef.current.abort();
    }
  };

  return (
    <div style={{
      flex: 1, display: 'flex', flexDirection: 'column', height: '100%',
      background: 'var(--bg-deep)', overflow: 'hidden', position: 'relative',
    }}>
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        style={{ flex: 1, overflowY: 'auto', padding: '20px 24px', display: 'flex', flexDirection: 'column', gap: 20 }}
      >
        {messages.length === 0 && (
          <div style={{ margin: 'auto', textAlign: 'center', color: 'var(--text-disabled)', fontSize: 12, lineHeight: 1.7, maxWidth: 520 }}>
            <LabelCaps>{emptyTitle}</LabelCaps>
            <div style={{ marginTop: 6 }}>
              {emptyDescription}
            </div>
          </div>
        )}

        {messages.map((msg, msgIdx) => (
          <div key={msg.id} style={{
            display: 'flex', gap: 12, alignItems: 'flex-start',
            flexDirection: msg.role === 'user' ? 'row-reverse' : 'row'
          }}>
            <MessageAvatar role={msg.role} />

            <div style={{
              maxWidth: msg.agent === 'brainstorm' ? '86%' : '72%', display: 'flex', flexDirection: 'column', gap: 6,
              alignItems: msg.role === 'user' ? 'flex-end' : 'flex-start'
            }}>
              {msg.role === 'agent' && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <AgentTag agent={msg.agent} />
                  {msg.route && (
                    <span style={{ fontSize: 10, color: 'var(--gold-400)', fontFamily: "'Nunito Sans',sans-serif" }}>
                      {t('chat.route')}: {msg.route.intent} · {Number.isFinite(msg.route.confidence) ? `${(msg.route.confidence * 100).toFixed(0)}%` : '--'} · {msg.route.method}
                      {msg.route.model ? ` · ${msg.route.model}` : ''}
                      {msg.route.guardrail ? ` · ${t('chat.guarded')}` : ''}
                    </span>
                  )}
                  <DatabaseFreshnessBadge freshness={msg.route?.dbFreshness || msg.route?.db_freshness} />
                  <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>{msg.ts}</span>
                </div>
              )}

              {msg.role === 'agent' && (msg.status === 'streaming' || msg.status === 'cancelled') && (
                <LiveStatusRow msg={msg} />
              )}

              {msg.role === 'agent' && msg.agent === 'planner' && msg.plannerPlan?.length > 0 && (
                <PlanApprovalPanel
                  msg={msg}
                  disabled={loading}
                  onApprove={() => executeApprovedPlan(msg)}
                  onReject={() => rejectApprovedPlan(msg)}
                />
              )}

              {msg.role === 'agent' && msg.steps?.length > 0 && (
                <div style={{
                  background: 'var(--teal-500)', border: '1px solid rgba(11,196,227,0.2)',
                  borderRadius: 2, padding: '8px 12px', maxWidth: 480,
                }}>
                  <button onClick={() => setExpandedSteps((p) => ({ ...p, [msg.id]: !p[msg.id] }))}
                    style={{
                      background: 'none', border: 'none', cursor: 'pointer', padding: 0,
                      display: 'flex', alignItems: 'center', gap: 6,
                      marginBottom: expandedSteps[msg.id] ? 6 : 0,
                    }}>
                    <span style={{ fontSize: 9, color: 'var(--gold-400)' }}>{expandedSteps[msg.id] ? '▼' : '▶'}</span>
                    <LabelCaps>{t('chat.toolCalls', { count: msg.steps.length })}</LabelCaps>
                  </button>
                  {expandedSteps[msg.id] && msg.steps.map((s, i) => <ToolStep key={i} step={s} />)}
                </div>
              )}

              {hasRenderableMessageContent(msg) && (
                <div style={{ position: 'relative', group: 'msg-bubble' }}>
                  <ProcessedMessageBubble
                    msg={msg}
                    onQuestionClick={(q) => setInput(q)}
                  />
                </div>
              )}

              {msg.role === 'agent' && msg.status === 'streaming' && !msg.text && (
                <div style={{ width: 220 }}>
                  <ScanLine label={t('chat.agentProcessing', { agent: (msg.agent || 'sql').toUpperCase() })} />
                </div>
              )}

              <MessageActionRow
                msg={msg}
                priorQuestion={findPriorUserQuestion(messages, msgIdx)}
                onReuse={(text) => {
                  setInput(text);
                  window.setTimeout(() => inputRef.current?.focus(), 0);
                }}
                onResultSelect={onResultSelect}
              />

              {msg.role === 'user' && <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>{msg.ts}</span>}
            </div>
          </div>
        ))}

        <div ref={bottomRef} />
      </div>

      {showJumpLatest && (
        <button
          type="button"
          onClick={() => scrollToLatest('smooth')}
          style={{
            position: 'absolute',
            right: 24,
            bottom: 98,
            zIndex: 12,
            background: 'rgba(3,25,38,0.96)',
            border: '1px solid rgba(11,196,227,0.36)',
            borderRadius: 2,
            color: 'var(--teal-200)',
            cursor: 'pointer',
            padding: '6px 12px',
            fontSize: 10,
            fontWeight: 800,
            letterSpacing: '0.1em',
            textTransform: 'uppercase',
            fontFamily: "'Nunito Sans',sans-serif",
            boxShadow: '0 10px 24px rgba(0,0,0,0.42)',
          }}
        >
          {t('chat.jumpToLatest')}
        </button>
      )}

      <div style={{
        padding: '14px 20px', borderTop: '1px solid rgba(120,90,40,0.35)',
        background: 'var(--bg-raised)',
      }}>
        <div style={{
          display: 'flex', gap: 10, alignItems: 'flex-end',
          background: 'var(--bg-card)', border: '1px solid rgba(120,90,40,0.45)',
          borderRadius: 2, padding: '8px 12px',
        }}>
          <AgentInputSelector
            activeAgent={chatAgent}
            onSelect={onAgentSelect}
            disabled={loading}
          />
          <div style={{ flex: 1, position: 'relative', minWidth: 0 }}>
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
              }}
              placeholder={inputPlaceholder}
              rows={1}
              style={{
                width: '100%',
                minHeight: 24,
                maxHeight: COMPOSER_MAX_HEIGHT,
                boxSizing: 'border-box',
                background: 'transparent',
                border: 'none',
                outline: 'none',
                resize: 'none',
                color: 'var(--text-primary)',
                fontFamily: "'Nunito Sans',sans-serif",
                fontSize: 13,
                lineHeight: 1.6,
                padding: input.trim() ? '0 30px 0 0' : 0,
                display: 'block',
                scrollbarWidth: 'thin',
              }}
            />
            {input.trim() && !loading && (
              <button
                type="button"
                onClick={() => {
                  setInput('');
                  inputRef.current?.focus();
                }}
                title={t('chat.clearDraft')}
                aria-label={t('chat.clearDraft')}
                style={{
                  position: 'absolute',
                  right: 0,
                  bottom: 1,
                  width: 24,
                  height: 24,
                  display: 'inline-flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  padding: 0,
                  background: 'var(--surface-glass)',
                  border: '1px solid rgba(120,90,40,0.32)',
                  borderRadius: 2,
                  color: 'var(--gold-400)',
                  cursor: 'pointer',
                }}
              >
                <X size={13} strokeWidth={2.2} />
              </button>
            )}
          </div>
          {loading
            ? <HexButton variant="danger" size="sm" onClick={cancel}>{t('common.stop')}</HexButton>
            : <HexButton variant="primary" size="sm" onClick={sendMessage} disabled={!input.trim()}>{sendLabel}</HexButton>}
        </div>
        <PlanModeToggle
          enabled={planModeEnabled}
          onChange={setPlanModeEnabled}
          disabled={loading}
        />
        <div style={{ marginTop: 6, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {suggestions.map((q) => (
            <button key={q} onClick={() => setInput(q)} style={{
              background: 'transparent', border: '1px solid rgba(120,90,40,0.35)',
              borderRadius: 2, color: 'var(--gold-400)', cursor: 'pointer', padding: '3px 10px',
              fontSize: 10, fontFamily: "'Nunito Sans',sans-serif",
            }}>{q}</button>
          ))}
        </div>
      </div>
    </div>
  );
};

const PlanModeToggle = ({ enabled, onChange, disabled }) => {
  const { t } = useTranslation();
  return (
    <div style={{
      marginTop: 8,
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: 10,
      color: 'var(--text-secondary)',
      fontFamily: "'Nunito Sans',sans-serif",
      fontSize: 11,
    }}>
      <span style={{ color: enabled ? 'var(--teal-200)' : 'var(--gold-400)' }}>{t('planner.modeToggleLabel')}</span>
      <button
        type="button"
        disabled={disabled}
        onClick={() => onChange && onChange(!enabled)}
        aria-pressed={enabled}
        style={{
          width: 72,
          height: 26,
          borderRadius: 2,
          border: `1px solid ${enabled ? 'rgba(10,206,132,0.45)' : 'rgba(120,90,40,0.38)'}`,
          background: enabled ? 'rgba(10,206,132,0.12)' : 'var(--surface-glass)',
          color: enabled ? 'var(--color-success)' : 'var(--text-disabled)',
          cursor: disabled ? 'not-allowed' : 'pointer',
          fontSize: 9,
          fontWeight: 800,
          letterSpacing: '0.08em',
          textTransform: 'uppercase',
          fontFamily: "'Nunito Sans',sans-serif",
          opacity: disabled ? 0.6 : 1,
        }}
      >
        {enabled ? t('common.on', 'ON') : t('common.off', 'OFF')}
      </button>
    </div>
  );
};

const PlanApprovalPanel = ({ msg, disabled, onApprove, onReject }) => {
  const { t } = useTranslation();
  const [expanded, setExpanded] = React.useState(true);
  const awaiting = msg.status === 'awaiting_approval';
  return (
    <div style={{
      width: 'min(620px, 100%)',
      background: 'rgba(3,25,38,0.72)',
      border: '1px solid rgba(11,196,227,0.24)',
      borderRadius: 2,
      padding: 12,
      boxShadow: '0 10px 28px rgba(0,0,0,0.28)',
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 8 }}>
        <button
          type="button"
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
          style={{
            background: 'none',
            border: 'none',
            padding: 0,
            cursor: 'pointer',
            display: 'inline-flex',
            alignItems: 'center',
            gap: 7,
            color: 'var(--teal-200)',
            minWidth: 0,
          }}
        >
          <ChevronDown
            size={13}
            style={{
              transform: expanded ? 'rotate(0deg)' : 'rotate(-90deg)',
              transition: 'transform 120ms ease',
              flexShrink: 0,
            }}
          />
          <LabelCaps>{t('planner.approvalTitle')}</LabelCaps>
        </button>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 10, flexShrink: 0 }}>
          <span style={{ fontSize: 10, color: awaiting ? 'var(--gold-200)' : 'var(--text-disabled)' }}>
            {awaiting ? t('planner.waitingForApproval') : t(`chat.phase.${msg.phase}`, { defaultValue: msg.phase })}
          </span>
          <button
            type="button"
            onClick={() => setExpanded((value) => !value)}
            style={{
              background: 'transparent',
              border: '1px solid rgba(11,196,227,0.28)',
              borderRadius: 2,
              color: 'var(--teal-200)',
              cursor: 'pointer',
              padding: '2px 8px',
              fontSize: 9,
              fontWeight: 800,
              letterSpacing: '0.08em',
              textTransform: 'uppercase',
              fontFamily: "'Nunito Sans',sans-serif",
            }}
          >
            {expanded ? t('planner.hidePlan') : t('planner.showPlan')}
          </button>
        </div>
      </div>
      {expanded && (
        <>
          <div style={{ display: 'grid', gap: 6 }}>
            {msg.plannerPlan.map((step) => (
              <div key={step.step_id} style={{
                display: 'grid',
                gridTemplateColumns: '48px minmax(0, 1fr)',
                gap: 8,
                alignItems: 'start',
                padding: '8px 10px',
                background: 'var(--surface-glass)',
                border: '1px solid rgba(120,90,40,0.2)',
                borderRadius: 2,
              }}>
                <div style={{
                  color: step.agent_type === 'analysis' ? 'var(--gold-200)' : 'var(--teal-200)',
                  fontSize: 10,
                  fontWeight: 900,
                  letterSpacing: '0.08em',
                  textTransform: 'uppercase',
                  fontFamily: "'JetBrains Mono',monospace",
                }}>
                  {step.agent_type}
                  <div style={{ color: 'var(--text-disabled)', marginTop: 2 }}>#{step.step_id}</div>
                </div>
                <div style={{ minWidth: 0 }}>
                  <div style={{ color: 'var(--text-primary)', fontSize: 12, lineHeight: 1.45 }}>
                    {step.description}
                  </div>
                  {step.depends_on?.length > 0 && (
                    <div style={{ marginTop: 4, color: 'var(--text-disabled)', fontSize: 10 }}>
                      {t('planner.dependsOn')}: {step.depends_on.join(', ')}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
          {msg.plannerPlanErrors?.length > 0 && (
            <div style={{ marginTop: 8, color: 'var(--color-error)', fontSize: 11 }}>
              {msg.plannerPlanErrors.join('; ')}
            </div>
          )}
        </>
      )}
      {awaiting && (
        <div style={{ display: 'flex', gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
          <button type="button" disabled={disabled} onClick={onApprove} style={actionButtonStyle('success', disabled)}>
            <Check size={11} />
            {t('planner.approveAndRun')}
          </button>
          <button type="button" disabled={disabled} onClick={onReject} style={actionButtonStyle('muted', disabled)}>
            <X size={11} />
            {t('planner.rejectPlan')}
          </button>
        </div>
      )}
    </div>
  );
};

const AgentInputSelector = ({ activeAgent, onSelect, disabled }) => {
  const { t } = useTranslation();
  const [open, setOpen] = React.useState(false);
  const rootRef = React.useRef(null);
  const activeOption = CHAT_AGENT_OPTIONS.find((item) => item.id === activeAgent) || CHAT_AGENT_OPTIONS[0];

  React.useEffect(() => {
    if (!open) return undefined;
    const onPointerDown = (event) => {
      if (!rootRef.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  React.useEffect(() => {
    if (disabled) setOpen(false);
  }, [disabled]);

  return (
    <div
      ref={rootRef}
      aria-label={t('workspace.agentMode')}
      style={{
        position: 'relative',
        width: 112,
        flexShrink: 0,
      }}
    >
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        disabled={disabled || !onSelect}
        title={t('chat.chooseAgent')}
        onClick={() => setOpen((value) => !value)}
        style={{
          width: '100%',
          height: 34,
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          padding: '0 9px',
          background: `${activeOption.color}12`,
          border: `1px solid ${activeOption.color}`,
          borderRadius: 2,
          color: activeOption.color,
          boxShadow: open ? `0 0 0 1px ${activeOption.color}22, 0 0 14px ${activeOption.color}18` : 'none',
          cursor: disabled || !onSelect ? 'not-allowed' : 'pointer',
          fontSize: 10,
          fontWeight: 800,
          letterSpacing: '0.08em',
          textTransform: 'uppercase',
          fontFamily: "'Nunito Sans',sans-serif",
          opacity: disabled ? 0.65 : 1,
          transition: 'background 180ms ease, border-color 180ms ease, color 180ms ease, box-shadow 180ms ease, opacity 160ms ease',
        }}
      >
        <span>{activeOption.short}</span>
        <ChevronDown
          size={13}
          strokeWidth={2.4}
          style={{ transform: open ? 'rotate(180deg)' : 'none', transition: 'transform 180ms cubic-bezier(0.22,1,0.36,1)' }}
        />
      </button>

      <div
        role="listbox"
        aria-label={t('workspace.agentMode')}
        aria-hidden={!open}
        style={{
          position: 'absolute',
          left: 0,
          bottom: 'calc(100% + 8px)',
          zIndex: 40,
          width: 164,
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 4,
          padding: 6,
          background: 'var(--bg-raised)',
          border: '1px solid rgba(120,90,40,0.55)',
          borderRadius: 2,
          boxShadow: open ? '0 12px 32px rgba(0,0,0,0.58), 0 0 14px rgba(200,170,110,0.08)' : 'var(--shadow-card)',
          opacity: open ? 1 : 0,
          transform: open ? 'translateY(0) scale(1)' : 'translateY(8px) scale(0.96)',
          transformOrigin: 'left bottom',
          pointerEvents: open ? 'auto' : 'none',
          transition: 'opacity 150ms ease, transform 220ms cubic-bezier(0.22,1,0.36,1), box-shadow 180ms ease',
        }}
      >
        {CHAT_AGENT_OPTIONS.map((item, index) => {
          const active = activeAgent === item.id;
          return (
            <button
              key={item.id}
              type="button"
              role="option"
              aria-selected={active}
              title={t(item.labelKey)}
              onClick={() => {
                onSelect && onSelect(item.id);
                setOpen(false);
              }}
              style={{
                height: 28,
                minWidth: 0,
                padding: '0 7px',
                background: active ? `${item.color}18` : 'var(--surface-glass)',
                border: `1px solid ${active ? item.color : 'rgba(120,90,40,0.32)'}`,
                borderRadius: 2,
                color: active ? item.color : 'var(--gold-400)',
                cursor: 'pointer',
                fontSize: 9,
                fontWeight: 800,
                letterSpacing: '0.08em',
                textTransform: 'uppercase',
                fontFamily: "'Nunito Sans',sans-serif",
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                opacity: open ? 1 : 0,
                transform: open ? 'translateY(0)' : 'translateY(4px)',
                transition: `opacity 150ms ease ${open ? 35 + index * 20 : 0}ms, transform 180ms cubic-bezier(0.22,1,0.36,1) ${open ? 35 + index * 20 : 0}ms, background 160ms ease, border-color 160ms ease, color 160ms ease`,
              }}
            >
              {item.short}
            </button>
          );
        })}
      </div>
    </div>
  );
};

const MessageAvatar = ({ role }) => {
  const { t } = useTranslation();
  const isUser = role === 'user';
  const isNotice = role === 'notice';
  const Icon = isUser ? UserRound : isNotice ? Info : Bot;
  const palette = isUser
    ? {
        background: 'linear-gradient(135deg,var(--gold-300),var(--gold-400))',
        border: 'rgba(200,155,60,0.5)',
        color: 'var(--text-inverse)',
        label: t('chat.avatar.user'),
      }
    : isNotice
      ? {
          background: 'linear-gradient(135deg,var(--gold-300),var(--gold-500))',
          border: 'rgba(200,155,60,0.45)',
          color: 'var(--text-primary)',
          label: t('chat.avatar.notice'),
        }
      : {
          background: 'linear-gradient(135deg,var(--teal-300),var(--teal-500))',
          border: 'rgba(11,196,227,0.45)',
          color: 'var(--teal-100)',
          label: t('chat.avatar.agent'),
        };

  return (
    <div
      title={palette.label}
      aria-label={palette.label}
      style={{
        width: 30,
        height: 30,
        borderRadius: 2,
        flexShrink: 0,
        background: palette.background,
        border: `1px solid ${palette.border}`,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        color: palette.color,
        boxShadow: isUser ? 'none' : `0 0 10px ${palette.border}`,
      }}
    >
      <Icon size={15} strokeWidth={2.2} />
    </div>
  );
};

const DatabaseFreshnessBadge = ({ freshness }) => {
  const { t } = useTranslation();
  if (!freshness?.status) return null;

  const status = String(freshness.status);
  const palette = {
    changed: {
      label: t('chat.dbFreshness.changed'),
      color: 'var(--color-error)',
      bg: 'rgba(200,47,49,0.12)',
      border: 'rgba(200,47,49,0.38)',
    },
    baseline: {
      label: t('chat.dbFreshness.baseline'),
      color: 'var(--gold-200)',
      bg: 'rgba(200,170,110,0.1)',
      border: 'rgba(200,170,110,0.35)',
    },
    unchanged: {
      label: t('chat.dbFreshness.unchanged'),
      color: 'var(--color-success)',
      bg: 'rgba(10,206,132,0.1)',
      border: 'rgba(10,206,132,0.32)',
    },
    unknown: {
      label: t('chat.dbFreshness.unknown'),
      color: 'var(--gold-300)',
      bg: 'rgba(200,155,60,0.1)',
      border: 'rgba(200,155,60,0.34)',
    },
  }[status] || {
    label: status,
    color: 'var(--text-disabled)',
    bg: 'var(--surface-glass)',
    border: 'rgba(240,230,211,0.12)',
  };

  const tableCount = freshness.current?.table_count;
  const rowEstimate = freshness.current?.total_row_estimate;
  const reason = freshness.reason ? ` ${freshness.reason}` : '';
  const title = [
    t(`chat.dbFreshnessHint.${status}`, { defaultValue: t('chat.dbFreshnessHint.unknown') }),
    Number.isFinite(tableCount) ? t('chat.dbFreshnessHint.tables', { count: tableCount }) : '',
    Number.isFinite(rowEstimate) ? t('chat.dbFreshnessHint.rows', { count: rowEstimate }) : '',
    reason,
  ].filter(Boolean).join('\n');

  return (
    <span
      title={title}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 4,
        height: 18,
        padding: '0 7px',
        borderRadius: 2,
        border: `1px solid ${palette.border}`,
        background: palette.bg,
        color: palette.color,
        fontSize: 9,
        fontWeight: 800,
        letterSpacing: '0.08em',
        textTransform: 'uppercase',
        fontFamily: "'Nunito Sans',sans-serif",
        whiteSpace: 'nowrap',
      }}
    >
      <Database size={10} />
      {palette.label}
    </span>
  );
};

const LiveStatusRow = ({ msg }) => {
  const { t } = useTranslation();
  const activeTool = msg.currentTool
    || [...(msg.steps || [])].reverse().find((step) => step.status === 'running')?.name
    || [...(msg.steps || [])].reverse().find((step) => step.name)?.name;
  const phase = msg.status === 'cancelled' ? 'cancelled' : (msg.phase || 'thinking');
  const tone = phase === 'using_tool'
    ? 'var(--teal-200)'
    : phase === 'cancelled'
      ? 'var(--gold-300)'
      : 'var(--gold-200)';

  return (
    <div style={{
      display: 'flex',
      alignItems: 'center',
      gap: 8,
      flexWrap: 'wrap',
      minHeight: 24,
      padding: '4px 8px',
      background: 'var(--surface-glass)',
      border: `1px solid ${phase === 'cancelled' ? 'rgba(200,155,60,0.28)' : 'rgba(11,196,227,0.18)'}`,
      borderRadius: 2,
      color: 'var(--text-secondary)',
      fontFamily: "'JetBrains Mono',monospace",
      fontSize: 10,
    }}>
      <span style={{ color: tone, fontWeight: 800, letterSpacing: '0.08em', textTransform: 'uppercase' }}>
        {t(`chat.phase.${phase}`, { defaultValue: phase })}
      </span>
      <span>{(msg.agent || 'agent').toUpperCase()}</span>
      {activeTool && (
        <span style={{ color: 'var(--teal-200)' }}>
          {t('chat.status.tool', { tool: activeTool })}
        </span>
      )}
      <span style={{ color: 'var(--text-disabled)' }}>
        {t('chat.status.elapsed', { elapsed: formatElapsed(msg.elapsedMs ?? msg.ms) })}
      </span>
    </div>
  );
};

const MessageActionRow = ({ msg, priorQuestion, onReuse, onResultSelect }) => {
  const { t } = useTranslation();
  if (!msg) return null;

  if (msg.role === 'user') {
    return (
      <div style={messageActionRowStyle}>
        <ReusePromptButton text={msg.text} onReuse={onReuse} />
      </div>
    );
  }

  if (msg.role !== 'agent' || msg.status === 'streaming') return null;

  const copyable = getCopyableMessageText(msg);
  const hasResult = Boolean(msg.result);
  if (!copyable && !hasResult) return null;

  return (
    <div style={messageActionRowStyle}>
      {copyable && <CopyOutputButton msg={msg} />}
      {hasResult && (
        <ViewResultsButton
          result={msg.result}
          onSelect={() => onResultSelect && onResultSelect(msg.result)}
        />
      )}
      {msg.result?.sql && <CopyOutputButton msg={msg} label={t('chat.copySql')} variant="sql" />}
      {msg.result?.sql && (
        <SaveSqlPairButton
          question={priorQuestion}
          sql={msg.result.sql}
        />
      )}
      {msg.result?.sql && (
        <PinToDashboardButton
          defaultTitle={priorQuestion || msg.text || 'Pinned tile'}
          sql={msg.result.sql}
          columns={msg.result.columns || []}
          rows={msg.result.rows || []}
        />
      )}
    </div>
  );
};

const ReusePromptButton = ({ text, onReuse }) => {
  const { t } = useTranslation();
  const value = (text || '').trim();
  if (!value) return null;

  return (
    <button
      type="button"
      onClick={() => onReuse && onReuse(value)}
      title={t('chat.reusePrompt')}
      style={actionButtonStyle('gold')}
    >
      <CornerUpLeft size={11} />
      {t('chat.reusePrompt')}
    </button>
  );
};

const ViewResultsButton = ({ result, onSelect }) => {
  const { t } = useTranslation();

  return (
    <button
      type="button"
      onClick={onSelect}
      style={actionButtonStyle('teal')}
    >
      <Table2 size={11} />
      {t('chat.viewResults', { count: result?.rows?.length ?? 0 })}
    </button>
  );
};

const messageActionRowStyle = {
  display: 'flex',
  gap: 6,
  alignItems: 'center',
  flexWrap: 'wrap',
};

function actionButtonStyle(tone = 'muted', disabled = false) {
  const palette = {
    muted: { bg: 'rgba(240,230,211,0.04)', border: 'rgba(240,230,211,0.1)', color: 'var(--text-disabled)' },
    gold: { bg: 'rgba(200,170,110,0.07)', border: 'rgba(200,170,110,0.35)', color: 'var(--gold-200)' },
    teal: { bg: 'rgba(11,196,227,0.07)', border: 'rgba(11,196,227,0.3)', color: 'var(--teal-200)' },
    success: { bg: 'rgba(10,206,132,0.12)', border: 'rgba(10,206,132,0.4)', color: 'var(--color-success)' },
  }[tone] || { bg: 'rgba(240,230,211,0.04)', border: 'rgba(240,230,211,0.1)', color: 'var(--text-disabled)' };

  return {
    background: palette.bg,
    border: `1px solid ${palette.border}`,
    borderRadius: 2,
    cursor: disabled ? 'default' : 'pointer',
    padding: '4px 10px',
    display: 'inline-flex',
    alignItems: 'center',
    gap: 5,
    fontSize: 10,
    fontWeight: 700,
    letterSpacing: '0.1em',
    textTransform: 'uppercase',
    fontFamily: "'Nunito Sans',sans-serif",
    color: palette.color,
    opacity: disabled ? 0.55 : 1,
  };
}

/* ── Copy output button ── */
function hasRenderableMessageContent(msg) {
  if (!msg) return false;
  if (msg.role === 'user') return true;
  const { prose, sql } = getMessageDisplayParts(msg);
  return Boolean(prose || sql);
}

function getCopyableMessageText(msg) {
  const { prose, sql } = getMessageDisplayParts(msg);
  return [prose, sql].filter(Boolean).join('\n\n').trim();
}

function getMessageDisplayParts(msg) {
  const rawText = msg?.text || msg?.error || '';
  if (msg?.role !== 'agent') {
    return { prose: rawText, sql: '' };
  }
  return splitSqlFences(rawText);
}

function splitSqlFences(text) {
  const sqlBlocks = [];
  let prose = String(text || '');

  prose = prose.replace(/```sql[ \t]*\r?\n?([\s\S]*?)```/gi, (_match, body) => {
    addSqlBlock(sqlBlocks, body);
    return '';
  });

  prose = prose.replace(/```[ \t]*\r?\n?([\s\S]*?)```/g, (match, body) => {
    if (!looksLikeSqlBlock(body)) return match;
    addSqlBlock(sqlBlocks, body);
    return '';
  });

  prose = prose.replace(/```sql[ \t]*\r?\n?([\s\S]*)$/i, (_match, body) => {
    addSqlBlock(sqlBlocks, body);
    return '';
  });

  prose = prose.replace(/```[ \t]*\r?\n?([\s\S]*)$/i, (match, body) => {
    if (!looksLikeSqlBlock(body)) return match;
    addSqlBlock(sqlBlocks, body);
    return '';
  });

  prose = prose
    .replace(/^\s*```sql\s*$/gim, '')
    .replace(/^\s*```\s*$/gm, '');

  return {
    prose: normalizeDisplayText(prose),
    sql: sqlBlocks.join('\n\n').trim(),
  };
}

function addSqlBlock(sqlBlocks, body) {
  const sql = normalizeSqlBlock(body);
  if (sql) sqlBlocks.push(sql);
}

function normalizeDisplayText(text) {
  return String(text || '')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function normalizeSqlBlock(value) {
  return String(value || '')
    .replace(SQL_BLOCK_LANGUAGE_RE, '')
    .trim();
}

function looksLikeSqlBlock(value) {
  const normalized = normalizeSqlBlock(value)
    .replace(/--.*$/gm, '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();

  if (!normalized) return false;
  if (/^(select|with|create|alter|insert|update|delete|drop|truncate|explain|grant|revoke|comment)\b/.test(normalized)) {
    return true;
  }
  return normalized.includes(';')
    && /\b(from|join|where|on|table|index|into|values|set)\b/.test(normalized);
}

const CopyOutputButton = ({ msg, label, variant }) => {
  const { t } = useTranslation();
  const [copied, setCopied] = React.useState(false);

  const handleCopy = async (e) => {
    e.stopPropagation();
    let text = '';

    if (variant === 'sql' && msg.result) {
      text = msg.result.sql || '';
    } else {
      text = getCopyableMessageText(msg);
    }

    try {
      await navigator.clipboard.writeText(text.trim());
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Fallback for older browsers
      const ta = document.createElement('textarea');
      ta.value = text.trim();
      ta.style.cssText = 'position:fixed;opacity:0';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    }
  };

  const isSqlVariant = variant === 'sql';
  const tone = copied ? 'success' : isSqlVariant ? 'teal' : 'muted';

  return (
    <button
      onClick={handleCopy}
      title={copied ? t('common.copied') : (label || t('chat.copyContent'))}
      style={actionButtonStyle(tone)}
      onMouseEnter={(e) => {
        if (!copied) {
          e.currentTarget.style.color = isSqlVariant ? 'var(--teal-100)' : 'var(--gold-200)';
          e.currentTarget.style.borderColor = isSqlVariant ? 'rgba(11,196,227,0.5)' : 'rgba(200,170,110,0.4)';
        }
      }}
      onMouseLeave={(e) => {
        if (!copied) {
          e.currentTarget.style.color = isSqlVariant ? 'var(--teal-200)' : 'var(--text-disabled)';
          e.currentTarget.style.borderColor = isSqlVariant ? 'rgba(11,196,227,0.3)' : 'rgba(240,230,211,0.1)';
        }
      }}
    >
      {copied ? <Check size={11} /> : <Copy size={11} />}
      {copied ? t('common.copied') : (label || t('common.copy'))}
    </button>
  );
};

function findPriorUserQuestion(messages, agentIdx) {
  for (let i = agentIdx - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m?.role === 'user' && (m.text || '').trim()) return m.text.trim();
  }
  return '';
}

const SaveSqlPairButton = ({ question, sql }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const savedPairsQuery = useQuery({
    queryKey: ['knowledge.sqlPairs'],
    queryFn: listSqlPairs,
    staleTime: 30 * 1000,
  });
  const mut = useMutation({
    mutationFn: () => createSqlPair({ question, sql }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['knowledge.sqlPairs'] }),
  });

  const trimmedQ = (question || '').trim();
  const trimmedSql = (sql || '').trim();
  const isAlreadySaved = (savedPairsQuery.data || []).some(
    (p) => p.question === trimmedQ && (p.sql || '') === trimmedSql,
  );
  const disabled = !trimmedQ || !trimmedSql || mut.isPending || isAlreadySaved;
  const label = isAlreadySaved
    ? t('chat.savedToKnowledge')
    : mut.isPending
      ? t('common.processing')
      : mut.isError
        ? t('chat.saveQAError')
        : t('chat.saveQA');

  return (
    <button
      onClick={() => !disabled && mut.mutate()}
      disabled={disabled}
      title={isAlreadySaved ? t('chat.savedToKnowledge') : t('chat.saveQATooltip')}
      style={{
        background: isAlreadySaved ? 'rgba(10,206,132,0.1)' : 'rgba(200,170,110,0.07)',
        border: `1px solid ${isAlreadySaved ? 'rgba(10,206,132,0.4)' : 'rgba(200,170,110,0.35)'}`,
        borderRadius: 2,
        color: isAlreadySaved ? 'var(--color-success)' : 'var(--gold-200)',
        cursor: disabled ? 'default' : 'pointer',
        padding: '4px 10px',
        fontSize: 10,
        fontWeight: 700,
        letterSpacing: '0.12em',
        textTransform: 'uppercase',
        fontFamily: "'Nunito Sans',sans-serif",
        display: 'inline-flex',
        alignItems: 'center',
        gap: 5,
        opacity: !trimmedQ || !trimmedSql ? 0.5 : 1,
      }}
    >
      {isAlreadySaved ? <BookmarkCheck size={11} /> : <Bookmark size={11} />}
      {label}
    </button>
  );
};

function isNumericColumn(rows, col) {
  return rows.length > 0 && rows.every((r) => {
    const v = r[col];
    return v == null || typeof v === 'number'
      || (typeof v === 'string' && /^-?[0-9]+(\.[0-9]+)?$/.test(v));
  });
}

const PinToDashboardButton = ({ defaultTitle, sql, columns, rows }) => {
  const { t } = useTranslation();
  const [open, setOpen] = React.useState(false);
  const [pinned, setPinned] = React.useState(false);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        title={t('chat.pinToDashboardTooltip')}
        style={{
          background: pinned ? 'rgba(10,206,132,0.12)' : 'rgba(11,196,227,0.07)',
          border: `1px solid ${pinned ? 'rgba(10,206,132,0.4)' : 'rgba(11,196,227,0.3)'}`,
          borderRadius: 2,
          color: pinned ? 'var(--color-success)' : 'var(--teal-200)',
          cursor: 'pointer',
          padding: '4px 10px',
          fontSize: 10,
          fontWeight: 700,
          letterSpacing: '0.12em',
          textTransform: 'uppercase',
          fontFamily: "'Nunito Sans',sans-serif",
          display: 'inline-flex',
          alignItems: 'center',
          gap: 5,
        }}
      >
        <Pin size={11} />
        {pinned ? t('chat.pinned') : t('chat.pinToDashboard')}
      </button>
      {open && (
        <PinModal
          defaultTitle={defaultTitle}
          sql={sql}
          columns={columns}
          rows={rows}
          onClose={() => setOpen(false)}
          onPinned={() => { setPinned(true); setOpen(false); }}
        />
      )}
    </>
  );
};

const PinModal = ({ defaultTitle, sql, columns, rows, onClose, onPinned }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [title, setTitle] = React.useState((defaultTitle || '').slice(0, 200));
  const [tileType, setTileType] = React.useState('table');
  const numericCols = columns.filter((c) => isNumericColumn(rows, c));
  const nonNumericCols = columns.filter((c) => !isNumericColumn(rows, c));
  const [valueField, setValueField] = React.useState(numericCols[0] || columns[0] || '');
  const [xField, setXField] = React.useState(nonNumericCols[0] || columns[0] || '');
  const [yField, setYField] = React.useState(numericCols[0] || columns[1] || columns[0] || '');

  const mut = useMutation({
    mutationFn: () => {
      const config = {};
      if (tileType === 'number' && valueField) config.value_field = valueField;
      if (tileType === 'bar') {
        if (xField) config.x_field = xField;
        if (yField) config.y_field = yField;
      }
      return createTile({
        title: title.trim() || 'Pinned tile',
        sql,
        tile_type: tileType,
        config,
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['dashboard'] });
      onPinned();
    },
  });

  return (
    <div
      onClick={onClose}
      style={{
        position: 'fixed', inset: 0, background: 'var(--bg-overlay)',
        zIndex: 2000, display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          width: 460, maxWidth: '90vw',
          background: 'var(--bg-raised)',
          border: '1px solid rgba(200,170,110,0.45)',
          borderRadius: 2, padding: 18,
          boxShadow: '0 8px 48px rgba(0,0,0,0.8)',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
          <LabelCaps style={{ color: 'var(--gold-200)' }}>{t('chat.pinModal.title')}</LabelCaps>
          <button
            onClick={onClose}
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-disabled)' }}
          >
            <X size={14} />
          </button>
        </div>

        <LabelCaps>{t('chat.pinModal.tileTitle')}</LabelCaps>
        <input
          type="text"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          maxLength={200}
          style={pinInputStyle}
        />

        <div style={{ marginTop: 10 }}>
          <LabelCaps>{t('chat.pinModal.tileType')}</LabelCaps>
          <div style={{ display: 'flex', gap: 6, marginTop: 4 }}>
            {['table', 'bar', 'number'].map((typ) => (
              <button
                key={typ}
                type="button"
                onClick={() => setTileType(typ)}
                style={{
                  padding: '5px 12px',
                  background: tileType === typ ? 'rgba(11,196,227,0.12)' : 'transparent',
                  border: `1px solid ${tileType === typ ? 'rgba(11,196,227,0.45)' : 'rgba(120,90,40,0.4)'}`,
                  color: tileType === typ ? 'var(--teal-200)' : 'var(--gold-400)',
                  fontSize: 10, fontWeight: 700, letterSpacing: '0.14em',
                  textTransform: 'uppercase', cursor: 'pointer',
                  fontFamily: "'Nunito Sans',sans-serif", borderRadius: 2,
                }}
              >
                {t(`dashboard.tile.types.${typ}`)}
              </button>
            ))}
          </div>
        </div>

        {tileType === 'number' && (
          <div style={{ marginTop: 10 }}>
            <LabelCaps>{t('dashboard.editor.valueField')}</LabelCaps>
            <select value={valueField} onChange={(e) => setValueField(e.target.value)} style={pinInputStyle}>
              {columns.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
        )}
        {tileType === 'bar' && (
          <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
            <div style={{ flex: 1 }}>
              <LabelCaps>{t('dashboard.editor.xField')}</LabelCaps>
              <select value={xField} onChange={(e) => setXField(e.target.value)} style={pinInputStyle}>
                {columns.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
            <div style={{ flex: 1 }}>
              <LabelCaps>{t('dashboard.editor.yField')}</LabelCaps>
              <select value={yField} onChange={(e) => setYField(e.target.value)} style={pinInputStyle}>
                {columns.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
          </div>
        )}

        {mut.error && (
          <div style={{
            marginTop: 10, padding: '6px 10px', fontSize: 11,
            color: 'var(--color-error)', border: '1px solid rgba(200,47,49,0.35)',
            background: 'rgba(200,47,49,0.08)', borderRadius: 2,
          }}>
            {mut.error.message}
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, marginTop: 16 }}>
          <HexButton variant="ghost" size="sm" onClick={onClose}>
            {t('common.cancel')}
          </HexButton>
          <HexButton
            variant="primary"
            size="sm"
            onClick={() => mut.mutate()}
            disabled={mut.isPending || !title.trim()}
          >
            <Pin size={11} /> {mut.isPending ? t('common.processing') : t('chat.pinModal.confirm')}
          </HexButton>
        </div>
      </div>
    </div>
  );
};

const pinInputStyle = {
  marginTop: 4,
  width: '100%',
  height: 30,
  background: 'var(--bg-card)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  padding: '0 10px',
  fontSize: 12,
  fontFamily: "'Nunito Sans',sans-serif",
  outline: 'none',
  boxSizing: 'border-box',
};

const ProcessedMessageBubble = ({ msg, onQuestionClick }) => {
  const { t } = useTranslation();
  const { prose, sql } = getMessageDisplayParts(msg);

  if (msg.role === 'notice') {
    return (
      <ScopeNotice
        text={msg.text || msg.error || ''}
        suggestions={msg.scopeSuggestions || []}
        onQuestionClick={onQuestionClick}
      />
    );
  }

  if (msg.role === 'agent' && msg.agent === 'planner' && msg.plannerNeedsClarification) {
    return (
      <PlannerClarificationBubble
        text={msg.text || msg.error || ''}
        options={msg.plannerClarificationOptions || []}
        onQuestionClick={onQuestionClick}
      />
    );
  }

  const brainstormCategories = msg.role === 'agent' && msg.agent === 'brainstorm'
    ? parseBrainstormCategories(msg.text, getBrainstormDefaultLabels(t))
    : null;

  if (brainstormCategories) {
    return (
      <BrainstormCards
        categories={brainstormCategories}
        onQuestionClick={onQuestionClick}
      />
    );
  }

  const looksLikeBrainstormJson = msg.role === 'agent'
    && msg.agent === 'brainstorm'
    && /^\s*```?(?:json)?\s*\{/.test(msg.text || '');

  if (looksLikeBrainstormJson && msg.status === 'streaming') {
    return (
      <div style={{ width: 260 }}>
        <ScanLine label={t('chat.processingSuggestions')} />
      </div>
    );
  }

  return (
    <>
      {prose && (
        <MessageTextBubble role={msg.role} text={prose} />
      )}
      {sql && msg.role === 'agent' && (
        <ExtractedSqlBlock sql={sql} />
      )}
    </>
  );
};

const MessageTextBubble = ({ role, text }) => (
  <div style={{
    background: role === 'user' ? 'rgba(200,155,60,0.1)' : 'var(--bg-card)',
    border: `1px solid ${role === 'user' ? 'rgba(120,90,40,0.5)' : 'rgba(120,90,40,0.35)'}`,
    borderRadius: 2, padding: '10px 14px',
    fontSize: 13, lineHeight: 1.6, color: 'var(--text-primary)',
    fontFamily: "'Nunito Sans',sans-serif", whiteSpace: 'pre-wrap',
  }}>
    <BoldText text={text} />
  </div>
);

const ExtractedSqlBlock = ({ sql }) => {
  const { t } = useTranslation();
  const [open, setOpen] = React.useState(false);

  return (
    <div style={{ width: '100%', marginTop: 6 }}>
      <button onClick={() => setOpen((value) => !value)} style={{
        background: 'transparent',
        border: '1px solid rgba(10,206,132,0.3)',
        borderRadius: 2,
        color: 'var(--color-success)',
        cursor: 'pointer',
        padding: '4px 12px',
        fontSize: 10,
        fontWeight: 700,
        letterSpacing: '0.1em',
        textTransform: 'uppercase',
        fontFamily: "'Nunito Sans',sans-serif",
        display: 'flex',
        alignItems: 'center',
        gap: 5,
      }}>
        <span>{open ? 'v' : '>'}</span>
        {t('schemaAdvisor.recommendedSql')}
      </button>
      {open && (
        <div style={{
          marginTop: 6,
          background: 'var(--bg-void)',
          border: '1px solid rgba(10,206,132,0.2)',
          borderRadius: 2,
          padding: '10px 14px',
        }}>
          <pre style={{
            fontFamily: "'JetBrains Mono',monospace",
            fontSize: 11,
            color: 'var(--teal-100)',
            lineHeight: 1.8,
            margin: 0,
            whiteSpace: 'pre-wrap',
          }}>
            {sql}
          </pre>
        </div>
      )}
    </div>
  );
};

const ScopeNotice = ({ text, suggestions, onQuestionClick }) => {
  const { t } = useTranslation();

  return (
    <div style={{
      background: 'rgba(200,155,60,0.08)',
      border: '1px solid rgba(200,155,60,0.35)',
      borderRadius: 2,
      padding: '10px 14px',
      fontSize: 13,
      lineHeight: 1.6,
      color: 'var(--text-primary)',
      fontFamily: "'Nunito Sans',sans-serif",
      whiteSpace: 'pre-wrap',
      maxWidth: 680,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        <span style={{
          width: 18,
          height: 18,
          borderRadius: 2,
          background: 'rgba(200,155,60,0.18)',
          border: '1px solid rgba(200,155,60,0.45)',
          color: 'var(--gold-300)',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontSize: 11,
          fontWeight: 700,
        }}>i</span>
        <LabelCaps style={{ color: 'var(--gold-300)' }}>{t('chat.scopeNotice.title')}</LabelCaps>
      </div>
      <BoldText text={text} />
      {suggestions.length > 0 && (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 10 }}>
          {suggestions.map((q) => (
            <button key={q} onClick={() => onQuestionClick(q)} style={{
              background: 'transparent',
              border: '1px solid rgba(200,155,60,0.35)',
              borderRadius: 2,
              color: 'var(--gold-300)',
              cursor: 'pointer',
              padding: '3px 10px',
              fontSize: 10,
              fontFamily: "'Nunito Sans',sans-serif",
            }}>{q}</button>
          ))}
        </div>
      )}
    </div>
  );
};

const PlannerClarificationBubble = ({ text, options, onQuestionClick }) => {
  const { t } = useTranslation();

  return (
    <div style={{
      background: 'rgba(3,25,38,0.72)',
      border: '1px solid rgba(11,196,227,0.3)',
      borderRadius: 2,
      padding: '10px 14px',
      fontSize: 13,
      lineHeight: 1.6,
      color: 'var(--text-primary)',
      fontFamily: "'Nunito Sans',sans-serif",
      whiteSpace: 'pre-wrap',
      maxWidth: 680,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        <span style={{
          width: 18,
          height: 18,
          borderRadius: 2,
          background: 'rgba(11,196,227,0.14)',
          border: '1px solid rgba(11,196,227,0.45)',
          color: 'var(--teal-200)',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontSize: 11,
          fontWeight: 700,
        }}>?</span>
        <LabelCaps style={{ color: 'var(--teal-200)' }}>{t('planner.clarificationTitle')}</LabelCaps>
      </div>
      <BoldText text={text} />
      {options.length > 0 && (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 10 }}>
          {options.map((q) => (
            <button key={q} onClick={() => onQuestionClick(q)} style={{
              background: 'transparent',
              border: '1px solid rgba(11,196,227,0.35)',
              borderRadius: 2,
              color: 'var(--teal-200)',
              cursor: 'pointer',
              padding: '3px 10px',
              fontSize: 10,
              fontFamily: "'Nunito Sans',sans-serif",
            }}>{q}</button>
          ))}
        </div>
      )}
    </div>
  );
};

const BrainstormCards = ({ categories, onQuestionClick }) => (
  <div style={{
    width: 'min(780px, 100%)',
    display: 'grid',
    gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
    gap: 10,
  }}>
    {categories.map((category) => {
      const meta = BRAINSTORM_CATEGORY_COLORS[category.id] || BRAINSTORM_CATEGORY_COLORS.trend;
      return (
        <BracketBox key={category.id} color={meta.bracket} style={{
          background: 'var(--bg-card)',
          border: '1px solid rgba(120,90,40,0.35)',
          borderRadius: 2,
          padding: '12px 14px',
        }}>
          <div style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 10,
            paddingBottom: 8,
            borderBottom: '1px solid rgba(240,230,211,0.05)',
          }}>
            <LabelCaps style={{ color: meta.color }}>{category.label}</LabelCaps>
            <span style={{
              fontFamily: "'JetBrains Mono',monospace",
              fontSize: 10,
              color: 'var(--text-disabled)',
            }}>
              {category.questions.length}
            </span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 10 }}>
            {category.questions.map((q, i) => (
              <button key={`${category.id}-${i}`} onClick={() => onQuestionClick(q)} style={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: 8,
                width: '100%',
                background: 'var(--surface-glass)',
                border: '1px solid rgba(240,230,211,0.05)',
                borderRadius: 2,
                padding: '8px 10px',
                color: 'var(--text-primary)',
                cursor: 'pointer',
                textAlign: 'left',
                fontFamily: "'Nunito Sans',sans-serif",
                fontSize: 12,
                lineHeight: 1.5,
              }}>
                <span style={{
                  width: 18,
                  height: 18,
                  flexShrink: 0,
                  borderRadius: 2,
                  border: `1px solid ${meta.color}40`,
                  color: meta.color,
                  background: `${meta.color}12`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: 9,
                  fontWeight: 700,
                  fontFamily: "'JetBrains Mono',monospace",
                }}>
                  {String(i + 1).padStart(2, '0')}
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <BoldText text={q} inline />
                </div>
              </button>
            ))}
          </div>
        </BracketBox>
      );
    })}
  </div>
);

function parseBrainstormCategories(text, fallbackLabels) {
  if (!text) return null;
  const cleaned = text.replace(/```(?:json)?\s*([\s\S]*?)```/i, '$1').trim();
  const start = cleaned.indexOf('{');
  const end = cleaned.lastIndexOf('}');
  if (start === -1 || end === -1 || end <= start) return null;

  try {
    const obj = JSON.parse(cleaned.slice(start, end + 1));
    if (!obj || !Array.isArray(obj.categories)) return null;
    const categories = obj.categories
      .filter((c) => c && Array.isArray(c.questions))
      .map((c) => ({
        id: c.id || 'trend',
        label: c.label || fallbackLabels[c.id] || fallbackLabels.fallback,
        questions: c.questions.filter((q) => typeof q === 'string' && q.trim()),
      }))
      .filter((c) => c.questions.length > 0);
    return categories.length ? categories : null;
  } catch {
    return null;
  }
}

function _summariseArgs(name, args) {
  if (!args) return '';
  if (name === 'execute_sql' && args.query) {
    const q = String(args.query).replace(/\s+/g, ' ').trim();
    return q.length > 80 ? q.slice(0, 80) + '…' : q;
  }
  if (name === 'get_schema') return args.schema_name || 'public';
  try { return JSON.stringify(args).slice(0, 80); } catch { return ''; }
}
