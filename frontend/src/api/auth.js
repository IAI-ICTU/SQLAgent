const BASE = import.meta.env.VITE_API_BASE || '';

export function oauthLoginUrl(provider) {
  return `${BASE}/api/auth/${provider}/login`;
}

export class ApiError extends Error {
  constructor(message, { status, code, detail } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

function apiErrorFromResponse(body, status, fallback) {
  const detail = body?.detail;
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    return new ApiError(detail.message || fallback, {
      status,
      code: detail.code,
      detail,
    });
  }
  if (Array.isArray(detail)) {
    return new ApiError(formatValidationErrors(detail) || fallback, {
      status,
      code: 'validation_failed',
      detail,
    });
  }
  return new ApiError(typeof detail === 'string' ? detail : fallback, {
    status,
    detail,
  });
}

function formatValidationErrors(detail) {
  return detail
    .map((item) => {
      const field = Array.isArray(item.loc)
        ? item.loc.filter((part) => part !== 'body').join('.')
        : '';
      return field ? `${field}: ${item.msg}` : item.msg;
    })
    .filter(Boolean)
    .join('\n');
}

export async function getMe() {
  const res = await fetch(`${BASE}/api/auth/me`, {
    credentials: 'include',
  });
  if (!res.ok) throw new Error(`getMe failed: ${res.status}`);
  return res.json();
}

export async function register({ email, password, name }) {
  const res = await fetch(`${BASE}/api/auth/register`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password, name }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw apiErrorFromResponse(body, res.status, `register failed: ${res.status}`);
  return body;
}

export async function login({ email, password }) {
  const res = await fetch(`${BASE}/api/auth/login`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw apiErrorFromResponse(body, res.status, `login failed: ${res.status}`);
  return body;
}

export async function changePassword({ current_password, new_password }) {
  const res = await fetch(`${BASE}/api/auth/password/change`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ current_password, new_password }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw apiErrorFromResponse(body, res.status, `change password failed: ${res.status}`);
  return body;
}

export async function logout() {
  const res = await fetch(`${BASE}/api/auth/logout`, {
    method: 'POST',
    credentials: 'include',
  });
  if (!res.ok) throw new Error(`logout failed: ${res.status}`);
  return res.json();
}

export async function logoutAll() {
  const res = await fetch(`${BASE}/api/auth/logout/all`, {
    method: 'POST',
    credentials: 'include',
  });
  if (!res.ok) throw new Error(`logoutAll failed: ${res.status}`);
  return res.json();
}
