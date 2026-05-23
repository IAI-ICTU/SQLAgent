// Zustand store for transient agent runtime state.
//
// Holds:
//   - schema           : the live DB schema (loaded once on mount, refresh-able)
//   - schemaError      : last error from /api/schema
//   - messages         : ChatPanel's transcript (orchestrator-driven)
//   - agentStreams     : per-agent rolling buffers used by every panel
//                        { sql:{tokens,toolCalls,result,status,...}, analysis:{...}, ... }
//   - activeAgent      : which agent is currently emitting events
//   - routingHistory   : log of routing decisions (for OrchestratorView)

import { create } from 'zustand';
import { AGENT_MODEL_RECOMMENDATIONS, MODEL_OPTIONS } from './agentModelOptions';

const AGENTS = ['sql', 'analysis', 'schema', 'brainstorm', 'planner'];
const CLIENT_USER_STORAGE_KEY = 'sql-agents-user-id';
const THREAD_STORAGE_PREFIX = 'sql-agents-thread-id';

const emptyAgentBuffer = () => ({
  status: 'idle',         // 'idle' | 'streaming' | 'done' | 'error'
  tokens: '',             // running concatenation of token events
  message: '',            // final message (after 'message' event)
  toolCalls: [],          // [{name, args, output_preview, status}]
  result: null,           // {sql, columns, rows, row_count} from execute_sql
  error: null,
  elapsedMs: null,
});

const initialAgentStreams = () =>
  Object.fromEntries(AGENTS.map((a) => [a, emptyAgentBuffer()]));

const getOrCreateClientId = (key, prefix) => {
  if (typeof window === 'undefined') return `${prefix}-default`;
  const existing = window.localStorage.getItem(key);
  if (existing) return existing;
  const id = `${prefix}-${globalThis.crypto?.randomUUID ? globalThis.crypto.randomUUID() : Date.now()}`;
  window.localStorage.setItem(key, id);
  return id;
};

const normalizeSessionUserId = (userId) => {
  if (typeof userId === 'string' && userId.trim()) return userId.trim();
  return getOrCreateClientId(CLIENT_USER_STORAGE_KEY, 'demo-user');
};

const threadStorageKeyForUser = (userId) =>
  `${THREAD_STORAGE_PREFIX}:user:${encodeURIComponent(normalizeSessionUserId(userId))}`;

const newThreadId = () =>
  `thread-${globalThis.crypto?.randomUUID ? globalThis.crypto.randomUUID() : Date.now()}`;

const getOrCreateThreadId = (userId) => {
  if (typeof window === 'undefined') return newThreadId();
  const key = threadStorageKeyForUser(userId);
  const existing = window.localStorage.getItem(key);
  if (existing) return existing;
  const id = newThreadId();
  window.localStorage.setItem(key, id);
  return id;
};

const timeFromIso = (iso) => {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' }).format(date);
};

const turnToMessage = (turn, index) => {
  const role = turn.role === 'user' ? 'user' : 'agent';
  const meta = turn.metadata || {};
  const route = meta.route?.intent ? meta.route : null;
  const agent = role === 'agent'
    ? (turn.agent || route?.target_short || route?.intent || 'orchestrator')
    : undefined;
  const persistedResult = meta.result && typeof meta.result === 'object' ? meta.result : null;
  const result = persistedResult
    ? {
        agent: persistedResult.agent || agent || 'sql',
        status: 'success',
        sql: persistedResult.sql || '',
        columns: Array.isArray(persistedResult.columns) ? persistedResult.columns : [],
        rows: Array.isArray(persistedResult.rows) ? persistedResult.rows : [],
        row_count: persistedResult.row_count ?? null,
        truncated: !!persistedResult.truncated,
      }
    : null;
  const persistedSteps = Array.isArray(meta.tool_calls) ? meta.tool_calls : [];
  return {
    id: turn.id || `history-${index}`,
    role,
    agent,
    text: turn.content || '',
    ts: timeFromIso(turn.created_at),
    route,
    status: 'done',
    steps: persistedSteps,
    result,
    fromHistory: true,
  };
};

const initialUserId = normalizeSessionUserId(null);
let activeSessionUserId = initialUserId;

export const useAgentStore = create((set, get) => ({
  schema: null,
  schemaError: null,
  schemaLoading: false,

  threadId: getOrCreateThreadId(initialUserId),
  userId: initialUserId,
  messages: [],            // ChatPanel transcript
  agentStreams: initialAgentStreams(),
  activeAgent: null,
  routingHistory: [],      // [{id, input, intent, agent, confidence, reason, ms, status}]
  globalError: null,

  setSchema: (schema) => set({ schema, schemaError: null, schemaLoading: false }),
  setSchemaError: (err) => set({ schemaError: String(err), schemaLoading: false }),
  setSchemaLoading: (v) => set({ schemaLoading: v }),

  startNewThread: () => {
    const id = newThreadId();
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(threadStorageKeyForUser(get().userId), id);
    }
    set({ threadId: id, messages: [], routingHistory: [], agentStreams: initialAgentStreams() });
  },

  switchToThread: (threadId, turns = []) => {
    if (!threadId) return;
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(threadStorageKeyForUser(get().userId), threadId);
    }
    set({
      threadId,
      messages: turns
        .filter((turn) => turn && (turn.role === 'user' || turn.role === 'assistant'))
        .map(turnToMessage),
      routingHistory: [],
      agentStreams: initialAgentStreams(),
      activeAgent: null,
      globalError: null,
    });
  },

  resetAgentBuffer: (agent) =>
    set((s) => ({ agentStreams: { ...s.agentStreams, [agent]: emptyAgentBuffer() } })),

  resetAllBuffers: () => set({ agentStreams: initialAgentStreams() }),

  reset: () => {
    const id = newThreadId();
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(threadStorageKeyForUser(get().userId), id);
    }
    set({
      schema: null,
      schemaError: null,
      schemaLoading: false,
      threadId: id,
      messages: [],
      agentStreams: initialAgentStreams(),
      activeAgent: null,
      routingHistory: [],
      globalError: null,
    });
  },

  appendMessage: (msg) => set((s) => ({ messages: [...s.messages, msg] })),

  updateMessage: (id, patch) =>
    set((s) => ({
      messages: s.messages.map((m) => (m.id === id ? { ...m, ...patch } : m)),
    })),

  setActiveAgent: (agent) => set({ activeAgent: agent }),

  pushRouting: (entry) =>
    set((s) => ({ routingHistory: [{ ...entry, id: Date.now() }, ...s.routingHistory].slice(0, 50) })),

  // Apply a single SSE event to the agent buffer + activeAgent + routing log.
  applyEvent: (ev) => {
    const { agent, type } = ev;
    if (type === 'route') {
      // ev.intent / ev.target_short / ev.confidence / ev.reason / ev.method
      set({ activeAgent: ev.target_short });
      return;
    }

    const a = AGENTS.includes(agent) ? agent : null;
    if (!a) return;

    set((s) => {
      const buf = { ...s.agentStreams[a] };
      switch (type) {
        case 'start':
          Object.assign(buf, emptyAgentBuffer(), { status: 'streaming' });
          break;
        case 'token':
          buf.tokens = (buf.tokens || '') + (ev.content || '');
          break;
        case 'tool_start':
          buf.toolCalls = [...(buf.toolCalls || []), {
            name: ev.name, args: ev.args, status: 'running',
          }];
          break;
        case 'tool_end': {
          const calls = [...(buf.toolCalls || [])];
          for (let i = calls.length - 1; i >= 0; i--) {
            if (calls[i].name === ev.name && calls[i].status === 'running') {
              calls[i] = { ...calls[i], status: 'done', output_preview: ev.output_preview };
              break;
            }
          }
          buf.toolCalls = calls;
          break;
        }
        case 'result':
          buf.result = {
            sql: ev.sql,
            columns: ev.columns,
            rows: ev.rows,
            row_count: ev.row_count,
            truncated: ev.truncated,
          };
          break;
        case 'message':
          buf.message = ev.content || '';
          buf.tokens = ev.content || buf.tokens || '';
          break;
        case 'scope_block':
          buf.message = ev.content || '';
          buf.tokens = ev.content || '';
          buf.error = null;
          break;
        case 'done':
          buf.status = 'done';
          buf.elapsedMs = ev.elapsed_ms ?? null;
          break;
        case 'error':
          buf.status = 'error';
          buf.error = ev.message || 'unknown error';
          break;
        default:
          break;
      }
      return {
        agentStreams: { ...s.agentStreams, [a]: buf },
        activeAgent: type === 'start' ? a : (type === 'done' || type === 'error' ? null : s.activeAgent),
      };
    });
  },
}));

export function activateAgentSessionForUser(userId) {
  const nextUserId = normalizeSessionUserId(userId);
  if (activeSessionUserId === nextUserId) return;

  activeSessionUserId = nextUserId;
  useAgentStore.setState({
    schema: null,
    schemaError: null,
    schemaLoading: false,
    userId: nextUserId,
    threadId: getOrCreateThreadId(nextUserId),
    messages: [],
    agentStreams: initialAgentStreams(),
    activeAgent: null,
    routingHistory: [],
    globalError: null,
  });
}

export { AGENTS, AGENT_MODEL_RECOMMENDATIONS, MODEL_OPTIONS };
