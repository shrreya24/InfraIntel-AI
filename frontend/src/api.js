export function createApi(origin, token, onUnauthorized) {
  return async function request(path, options = {}, { blob = false } = {}) {
    const headers = new Headers(options.headers);
    if (token) headers.set('Authorization', 'Bearer ' + token);

    let response;
    try {
      response = await fetch(origin + '/api' + path, { ...options, headers, credentials: 'omit', cache: 'no-store' });
    } catch {
      throw new Error('The workspace could not be reached. A free Render instance may be waking up.');
    }
    if (response.ok) {
      if (response.status === 204) return;
      return blob ? response.blob() : response.json();
    }
    const payload = await response.json().catch(() => null);
    if (response.status === 401 && token) onUnauthorized?.();
    const detail = typeof payload?.detail === 'string' ? payload.detail : 'The request could not be completed.';
    throw new Error(detail);
  };
}
