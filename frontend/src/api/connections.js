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

export async function listConnections() {
  const response = await handle(await fetch(`${BASE}/api/connections`, jsonOpts()));
  return response.json();
}

export async function createConnection(payload) {
  const response = await handle(await fetch(`${BASE}/api/connections`, jsonOpts({
    method: 'POST',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function updateConnection(id, payload) {
  const response = await handle(await fetch(`${BASE}/api/connections/${id}`, jsonOpts({
    method: 'PATCH',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function deleteConnection(id) {
  await handle(await fetch(`${BASE}/api/connections/${id}`, jsonOpts({ method: 'DELETE' })));
}

export async function testConnection(payload) {
  const response = await handle(await fetch(`${BASE}/api/connections/test`, jsonOpts({
    method: 'POST',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function activateConnection(id) {
  const response = await handle(await fetch(`${BASE}/api/connections/${id}/activate`, jsonOpts({ method: 'POST' })));
  return response.json();
}

export async function getActiveConnection() {
  const response = await handle(await fetch(`${BASE}/api/connections/active`, jsonOpts()));
  const text = await response.text();
  return text ? JSON.parse(text) : null;
}

export async function getImportedTables(schemaName = 'public') {
  const params = new URLSearchParams({ schema: schemaName });
  const response = await handle(await fetch(
    `${BASE}/api/connections/active/imported-tables?${params.toString()}`,
    jsonOpts(),
  ));
  return response.json();
}

export async function saveImportedTables({ schemaName = 'public', tables }) {
  const response = await handle(await fetch(`${BASE}/api/connections/active/imported-tables`, jsonOpts({
    method: 'PUT',
    body: JSON.stringify({ schema: schemaName, tables }),
  })));
  return response.json();
}
