const API_BASE = `${import.meta.env.VITE_API_BASE || ''}/api`;

async function handleResponse(resp) {
  if (resp.status === 401) {
    window.location.href = '/login';
    throw new Error('unauthenticated');
  }

  const payload = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(payload.detail || `HTTP ${resp.status}`);
  }
  return payload;
}

export async function listThreads({ agent = null, limit = 50 } = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (agent) params.set('agent', agent);
  const resp = await fetch(`${API_BASE}/threads?${params.toString()}`, {
    credentials: 'include',
  });
  return handleResponse(resp);
}

export async function getThreadTurns(threadId, { limit = 200 } = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  const resp = await fetch(`${API_BASE}/threads/${encodeURIComponent(threadId)}/turns?${params.toString()}`, {
    credentials: 'include',
  });
  return handleResponse(resp);
}

export async function renameThread(threadId, title) {
  const resp = await fetch(`${API_BASE}/threads/${encodeURIComponent(threadId)}`, {
    method: 'PATCH',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  return handleResponse(resp);
}

export async function deleteThread(threadId) {
  const resp = await fetch(`${API_BASE}/threads/${encodeURIComponent(threadId)}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  return handleResponse(resp);
}
