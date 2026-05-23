const BASE = import.meta.env.VITE_API_BASE || '';

const opts = (extra = {}) => ({ credentials: 'include', ...extra });

async function jsonOrThrow(res, fallback) {
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = body?.detail;
    throw new Error(typeof detail === 'string' ? detail : fallback || `request failed: ${res.status}`);
  }
  return body;
}

export async function listUsers({ search, role, status, page = 1, pageSize = 20 } = {}) {
  const qs = new URLSearchParams();
  if (search) qs.set('search', search);
  if (role) qs.set('role', role);
  if (status) qs.set('status', status);
  qs.set('page', String(page));
  qs.set('page_size', String(pageSize));
  const res = await fetch(`${BASE}/api/admin/users?${qs.toString()}`, opts());
  return jsonOrThrow(res, `list users failed: ${res.status}`);
}

export async function getUserDetail(userId) {
  const res = await fetch(`${BASE}/api/admin/users/${userId}`, opts());
  return jsonOrThrow(res, `get user detail failed: ${res.status}`);
}

export async function updateUserRole(userId, role) {
  const res = await fetch(`${BASE}/api/admin/users/${userId}/role`, opts({
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ role }),
  }));
  return jsonOrThrow(res, `update role failed: ${res.status}`);
}

export async function setUserActive(userId, isActive) {
  const res = await fetch(`${BASE}/api/admin/users/${userId}/status`, opts({
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ is_active: isActive }),
  }));
  return jsonOrThrow(res, `update status failed: ${res.status}`);
}

export async function forceLogoutUser(userId) {
  const res = await fetch(`${BASE}/api/admin/users/${userId}/sessions/revoke-all`, opts({ method: 'POST' }));
  return jsonOrThrow(res, `force logout failed: ${res.status}`);
}

export async function resetUserPassword(userId, password) {
  const res = await fetch(`${BASE}/api/admin/users/${userId}/password/reset`, opts({
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password }),
  }));
  return jsonOrThrow(res, `reset password failed: ${res.status}`);
}

export async function deleteUser(userId) {
  const res = await fetch(`${BASE}/api/admin/users/${userId}`, opts({ method: 'DELETE' }));
  return jsonOrThrow(res, `delete user failed: ${res.status}`);
}

export async function fetchAdminSchema(schemaName = 'public') {
  const qs = new URLSearchParams({ schema: schemaName });
  const res = await fetch(`${BASE}/api/admin/schema?${qs.toString()}`, opts());
  return jsonOrThrow(res, `fetch admin schema failed: ${res.status}`);
}

export async function fetchAdminTablePreview({ schemaName = 'public', tableName, limit = 20 }) {
  const qs = new URLSearchParams({
    schema: schemaName,
    table: tableName,
    limit: String(limit),
  });
  const res = await fetch(`${BASE}/api/admin/schema/tables/preview?${qs.toString()}`, opts());
  return jsonOrThrow(res, `preview admin table failed: ${res.status}`);
}
