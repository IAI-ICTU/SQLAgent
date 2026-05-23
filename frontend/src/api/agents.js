// SSE client for the FastAPI multi-agent backend.
// Uses @microsoft/fetch-event-source so we can POST a body and still get SSE.

import { fetchEventSource } from '@microsoft/fetch-event-source';

const API_BASE = `${import.meta.env.VITE_API_BASE || ''}/api`;

class FatalError extends Error {}

async function handleResponse(resp) {
  if (resp.status === 401) {
    window.location.href = '/login';
    throw new FatalError('unauthenticated');
  }
  if (resp.status === 409) {
    window.location.href = '/databases';
    throw new FatalError('no active connection');
  }
  if (!resp.ok) {
    const txt = await resp.text().catch(() => resp.statusText);
    throw new FatalError(`HTTP ${resp.status}: ${txt}`);
  }
  return resp;
}

/**
 * Stream the orchestrator + chosen agent for a question.
 *
 * @param {object}   p
 * @param {string}   p.question         - NL question.
 * @param {string=}  p.forceAgent       - 'sql' | 'analysis' | 'schema' | 'brainstorm' | 'planner' (skip routing).
 * @param {object=}  p.modelOverrides   - per-agent model override.
 * @param {Array=}   p.approvedPlan     - human-approved Planner steps.
 * @param {Array=}   p.history          - prior {role, content} turns to include.
 * @param {(ev:object)=>void} p.onEvent - called for every JSON event.
 * @param {AbortSignal=} p.signal
 */
export async function streamQuery({
  question,
  forceAgent,
  modelOverrides = {},
  approvedPlan = null,
  threadId = 'default-thread',
  userId = 'demo-user',
  memoryEnabled = true,
  history = [],
  onEvent,
  signal,
}) {
  return _streamSSE(`${API_BASE}/query`, {
    question,
    thread_id: threadId,
    user_id: userId,
    memory_enabled: memoryEnabled,
    force_agent: forceAgent ?? null,
    model_overrides: modelOverrides,
    approved_plan: approvedPlan,
    history,
  }, onEvent, signal);
}

// Compatibility name from the integration spec.
export async function runQuery(question, {
  forceAgent,
  modelOverrides = {},
  approvedPlan = null,
  threadId = 'default-thread',
  userId = 'demo-user',
  memoryEnabled = true,
  history = [],
  onEvent,
  signal,
} = {}) {
  return streamQuery({
    question,
    forceAgent,
    modelOverrides,
    approvedPlan,
    threadId,
    userId,
    memoryEnabled,
    history,
    onEvent,
    signal,
  });
}

/**
 * Stream a specific agent directly (no routing).
 *
 * @param {object}   p
 * @param {string}   p.agent     - 'sql' | 'analysis' | 'schema' | 'brainstorm' | 'planner'
 * @param {string}   p.question
 * @param {string=}  p.model
 * @param {Array=}   p.approvedPlan
 * @param {Array=}   p.history
 * @param {(ev:object)=>void} p.onEvent
 * @param {AbortSignal=} p.signal
 */
export async function streamAgent({
  agent,
  question,
  model,
  approvedPlan = null,
  threadId = 'default-thread',
  userId = 'demo-user',
  memoryEnabled = true,
  history = [],
  onEvent,
  signal,
}) {
  return _streamSSE(`${API_BASE}/agents/${agent}`, {
    question,
    thread_id: threadId,
    user_id: userId,
    memory_enabled: memoryEnabled,
    model: model || null,
    approved_plan: approvedPlan,
    history,
  }, onEvent, signal);
}

/**
 * Generate a Planner plan without executing SQL/Analysis specialists.
 *
 * @param {object} p
 * @param {string} p.question
 * @param {string=} p.model
 * @param {Array=} p.history
 * @param {AbortSignal=} p.signal
 */
export async function previewPlannerPlan({
  question,
  model,
  threadId = 'default-thread',
  userId = 'demo-user',
  memoryEnabled = true,
  history = [],
  signal,
}) {
  const r = await handleResponse(await fetch(`${API_BASE}/planner/plan`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({
      question,
      thread_id: threadId,
      user_id: userId,
      memory_enabled: memoryEnabled,
      model: model || null,
      history,
    }),
    signal,
  }));
  return r.json();
}

async function _streamSSE(url, body, onEvent, signal) {
  await fetchEventSource(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Accept': 'text/event-stream' },
    credentials: 'include',
    body: JSON.stringify(body),
    signal,
    openWhenHidden: true,
    onopen: async (resp) => {
      await handleResponse(resp);
    },
    onmessage: (msg) => {
      if (!msg.data) return;
      try {
        onEvent(JSON.parse(msg.data));
      } catch (err) {
        console.warn('[sse] bad json', msg.data, err);
      }
    },
    onerror: (err) => {
      // Anything thrown from here aborts the connection (no auto-retry).
      throw err instanceof FatalError ? err : new FatalError(String(err));
    },
  });
}

/** GET /api/schema?schema=public — JSON-serialized SchemaInfo. */
export async function fetchSchema(schemaName = 'public') {
  const r = await handleResponse(await fetch(
    `${API_BASE}/schema?schema=${encodeURIComponent(schemaName)}`,
    { credentials: 'include' },
  ));
  return r.json();
}

// Compatibility name from the integration spec.
export const getSchema = fetchSchema;

/** GET /api/tables/preview?schema=public&table=...&limit=20 */
export async function fetchTablePreview({ schemaName = 'public', tableName, limit = 20 }) {
  const params = new URLSearchParams({
    schema: schemaName,
    table: tableName,
    limit: String(limit),
  });
  const r = await handleResponse(await fetch(
    `${API_BASE}/tables/preview?${params.toString()}`,
    { credentials: 'include' },
  ));
  return r.json();
}

/** GET /api/health */
export async function fetchHealth() {
  const r = await fetch(`${API_BASE}/health`, { credentials: 'include' });
  return r.json();
}

/** GET /api/agents */
export async function fetchAgents() {
  const r = await handleResponse(await fetch(`${API_BASE}/agents`, { credentials: 'include' }));
  return r.json();
}

/** POST /api/route (routing decision only). */
export async function routeQuery(question) {
  const r = await handleResponse(await fetch(`${API_BASE}/route`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, history: [] }),
  }));
  const payload = await r.json();
  return { ...payload, target_short: payload.intent === 'chat' ? 'orchestrator' : payload.intent };
}
