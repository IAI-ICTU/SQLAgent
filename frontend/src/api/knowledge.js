// Knowledge API — instructions and Question/SQL pairs that augment the
// agent's prompt context. Mirrors WrenAI's "Knowledge" feature.

const BASE = import.meta.env.VITE_API_BASE || '';

const jsonOpts = (extra = {}) => ({
  credentials: 'include',
  headers: { 'Content-Type': 'application/json' },
  ...extra,
});

async function handle(response) {
  if (response.status === 401) {
    window.location.href = '/login';
    throw new Error('unauthenticated');
  }
  if (!response.ok) {
    throw new Error(await response.text() || `HTTP ${response.status}`);
  }
  return response;
}

// ---------- Instructions ----------

export async function listInstructions() {
  const response = await handle(await fetch(`${BASE}/api/knowledge/instructions`, jsonOpts()));
  return response.json();
}

export async function createInstruction(payload) {
  const response = await handle(await fetch(`${BASE}/api/knowledge/instructions`, jsonOpts({
    method: 'POST',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function updateInstruction(id, payload) {
  const response = await handle(await fetch(`${BASE}/api/knowledge/instructions/${id}`, jsonOpts({
    method: 'PATCH',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function deleteInstruction(id) {
  await handle(await fetch(`${BASE}/api/knowledge/instructions/${id}`, jsonOpts({ method: 'DELETE' })));
}

// ---------- SQL pairs ----------

export async function listSqlPairs() {
  const response = await handle(await fetch(`${BASE}/api/knowledge/sql-pairs`, jsonOpts()));
  return response.json();
}

export async function createSqlPair(payload) {
  const response = await handle(await fetch(`${BASE}/api/knowledge/sql-pairs`, jsonOpts({
    method: 'POST',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function updateSqlPair(id, payload) {
  const response = await handle(await fetch(`${BASE}/api/knowledge/sql-pairs/${id}`, jsonOpts({
    method: 'PATCH',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function deleteSqlPair(id) {
  await handle(await fetch(`${BASE}/api/knowledge/sql-pairs/${id}`, jsonOpts({ method: 'DELETE' })));
}
