// Dashboard API — pinned query tiles + auto-refresh settings.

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

export async function getDashboard() {
  const response = await handle(await fetch(`${BASE}/api/dashboard`, jsonOpts()));
  return response.json();
}

export async function updateDashboardSettings(payload) {
  const response = await handle(await fetch(`${BASE}/api/dashboard/settings`, jsonOpts({
    method: 'PATCH',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function createTile(payload) {
  const response = await handle(await fetch(`${BASE}/api/dashboard/tiles`, jsonOpts({
    method: 'POST',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function updateTile(id, payload) {
  const response = await handle(await fetch(`${BASE}/api/dashboard/tiles/${id}`, jsonOpts({
    method: 'PATCH',
    body: JSON.stringify(payload),
  })));
  return response.json();
}

export async function deleteTile(id) {
  await handle(await fetch(`${BASE}/api/dashboard/tiles/${id}`, jsonOpts({ method: 'DELETE' })));
}

export async function moveTile(id, direction) {
  await handle(await fetch(`${BASE}/api/dashboard/tiles/${id}/move`, jsonOpts({
    method: 'POST',
    body: JSON.stringify({ direction }),
  })));
}

export async function fetchTileData(id) {
  const response = await handle(await fetch(`${BASE}/api/dashboard/tiles/${id}/data`, jsonOpts()));
  return response.json();
}
