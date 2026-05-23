const storageKey = (schemaName) => `erd:positions:${schemaName || 'public'}`;

export function loadPositions(schemaName) {
  if (typeof window === 'undefined') return {};
  try {
    const raw = window.localStorage.getItem(storageKey(schemaName));
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

export function savePositions(schemaName, nodes) {
  if (typeof window === 'undefined') return;
  const map = Object.fromEntries(
    (nodes || []).map((node) => [node.id, node.position]).filter(([, pos]) => pos)
  );
  window.localStorage.setItem(storageKey(schemaName), JSON.stringify(map));
}

export function clearPositions(schemaName) {
  if (typeof window === 'undefined') return;
  window.localStorage.removeItem(storageKey(schemaName));
}
