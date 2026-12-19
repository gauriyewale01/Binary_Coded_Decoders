import { config } from './config';

export class ApiError extends Error {
  constructor(message, { status = 0, details = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
  }
}

// Future Cognito integration: AuthContext registers a function returning the current ID/access token.
let tokenProvider = null;
export const setAuthTokenProvider = (fn) => { tokenProvider = fn; };

// Synchronous fallback so the very first request after a page reload never races
// the React effect that registers the async token provider.
function persistedToken() {
  try {
    const raw = localStorage.getItem('aegis.session');
    if (!raw) return null;
    const session = JSON.parse(raw);
    return session && typeof session.token === 'string' ? session.token : null;
  } catch {
    return null;
  }
}

function extractMessage(data) {
  if (!data) return '';
  if (typeof data.message === 'string') return data.message;
  if (typeof data.error === 'string') return data.error;
  if (typeof data.detail === 'string') return data.detail;
  if (Array.isArray(data.detail)) {
    return data.detail.map((d) => `${(d.loc || []).filter((x) => x !== 'body').join('.')}: ${d.msg}`).join('; ');
  }
  return '';
}

export async function request(path, { method = 'GET', body, formData, signal } = {}) {
  const headers = { Accept: 'application/json' };
  if (body) headers['Content-Type'] = 'application/json';
  let token = null;
  try {
    token = tokenProvider ? await tokenProvider() : null;
  } catch {
    token = null;
  }
  if (!token) token = persistedToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let res;
  try {
    res = await fetch(`${config.apiBaseUrl}${path}`, {
      method,
      headers,
      body: formData || (body ? JSON.stringify(body) : undefined),
      signal,
    });
  } catch (err) {
    if (err?.name === 'AbortError') throw err;
    throw new ApiError(`Cannot reach the AEGIS server at ${config.apiBaseUrl}. Check your connection and that the backend is running.`, { status: 0 });
  }

  let data = null;
  try { data = await res.json(); } catch { /* non-JSON body */ }

  if (!res.ok) {
    throw new ApiError(extractMessage(data) || `The server responded with an error (HTTP ${res.status}).`, { status: res.status, details: data });
  }
  if (!data || data.success === false) {
    throw new ApiError(extractMessage(data) || 'The server did not confirm the request.', { status: res.status, details: data });
  }
  return { data, status: res.status };
}
