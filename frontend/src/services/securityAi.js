// Client for the Security AI backend. Fetches LIVE data (GET /summary); never returns mock data.
export class SecurityAiError extends Error {
  constructor(message, status) { super(message); this.name = 'SecurityAiError'; this.status = status; }
}

export const SUMMARY_PATH = '/api/v1/security/ai/summary';

export async function fetchSecurityAiSummary({ apiBaseUrl, getAuthToken, signal, fetchImpl }) {
  const doFetch = fetchImpl || ((...a) => fetch(...a));
  if (typeof apiBaseUrl !== 'string') throw new SecurityAiError('Security AI API base URL is not configured', 0);
  const token = typeof getAuthToken === 'function' ? await getAuthToken() : null;
  if (!token) throw new SecurityAiError('You are not signed in', 401);
  let res;
  try {
    res = await doFetch(apiBaseUrl.replace(/\/$/, '') + SUMMARY_PATH, {
      method: 'GET', signal, headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' },
    });
  } catch (e) {
    if (e && e.name === 'AbortError') throw e;
    throw new SecurityAiError('Could not reach the Security AI service', 0);
  }
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON body handled below */ }
  if (!res.ok) {
    const msg = { 401: 'Your session has expired or is invalid. Please sign in again.',
                  403: 'Your account is not authorized for Security AI.',
                  503: 'Security AI is not connected to the AEGIS backend yet.' }[res.status]
      || (body && body.error) || `Security AI request failed (${res.status})`;
    throw new SecurityAiError(msg, res.status);
  }
  if (!body || body.success !== true || typeof body.intelligence !== 'object' || body.intelligence === null) {
    throw new SecurityAiError('Unexpected response from Security AI', res.status);
  }
  return body.intelligence;
}
