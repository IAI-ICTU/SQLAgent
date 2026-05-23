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
    const text = await response.text().catch(() => '');
    throw new Error(text || `HTTP ${response.status}`);
  }
  return response;
}

export async function getModelProviderSettings() {
  const response = await handle(await fetch(`${BASE}/api/model-providers`, jsonOpts()));
  return response.json();
}

export async function setProviderMode(providerMode) {
  const response = await handle(await fetch(`${BASE}/api/model-providers/mode`, jsonOpts({
    method: 'PUT',
    body: JSON.stringify({ providerMode }),
  })));
  return response.json();
}

export async function saveProviderKey(provider, apiKey) {
  const response = await handle(await fetch(`${BASE}/api/model-providers/${provider}/key`, jsonOpts({
    method: 'PUT',
    body: JSON.stringify({ apiKey }),
  })));
  return response.json();
}

export async function deleteProviderKey(provider) {
  const response = await handle(await fetch(`${BASE}/api/model-providers/${provider}/key`, jsonOpts({
    method: 'DELETE',
  })));
  return response.json();
}

export async function testProviderKey(provider) {
  const response = await handle(await fetch(`${BASE}/api/model-providers/${provider}/test`, jsonOpts({
    method: 'POST',
  })));
  return response.json();
}

export async function saveModelPreferences(enabledModelValues) {
  const response = await handle(await fetch(`${BASE}/api/model-providers/preferences`, jsonOpts({
    method: 'PUT',
    body: JSON.stringify({ enabledModelValues }),
  })));
  return response.json();
}
