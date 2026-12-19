/**
 * API client for the AEGIS Administration AI module.
 *
 * The browser never sends a role/department in headers or body; authorization
 * is enforced by AEGIS API Gateway + Cognito claims on the backend.
 */
import { config } from '../../services/config.js';

export const DEFAULT_API_BASE_URL = '/api/v1';

export const ADMIN_AI_ROUTES = Object.freeze({
  consolidate: '/admin/ai/consolidate',
  summary: '/admin/ai/summary',
  chat: '/admin/ai/chat',
});

export class AdminAiApiError extends Error {
  constructor(message, { status = 0, code = 'REQUEST_FAILED', details = [] } = {}) {
    super(message);
    this.name = 'AdminAiApiError';
    this.status = status;
    this.code = code;
    this.details = Array.isArray(details) ? details : [];
  }
}

function resolveBaseUrl(explicitBaseUrl) {
  if (typeof explicitBaseUrl === 'string' && explicitBaseUrl.trim()) {
    return explicitBaseUrl.trim().replace(/\/+$/, '');
  }
  try {
    const fromEnv = import.meta.env?.VITE_AEGIS_API_BASE_URL;
    if (typeof fromEnv === 'string' && fromEnv.trim()) {
      return fromEnv.trim().replace(/\/+$/, '');
    }
  } catch {
    // import.meta.env is not available outside a bundler; fall back to same-origin API.
  }
  try {
    if (import.meta.env === undefined) return DEFAULT_API_BASE_URL;
  } catch {
    return DEFAULT_API_BASE_URL;
  }
  const base = (config && config.apiBaseUrl ? config.apiBaseUrl : '').replace(/\/+$/, '');
  return `${base}${DEFAULT_API_BASE_URL}`;
}

async function resolveToken(options) {
  if (typeof options.getToken === 'function') {
    const token = await options.getToken();
    return typeof token === 'string' ? token : '';
  }
  return typeof options.token === 'string' ? options.token : '';
}

function buildHeaders(token, hasBody) {
  const headers = { Accept: 'application/json' };
  if (hasBody) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

async function request(path, { method, body, ...options } = {}) {
  const baseUrl = resolveBaseUrl(options.baseUrl);
  const url = `${baseUrl}${path}`;
  const fetchImpl = options.fetchImpl || globalThis.fetch;
  if (typeof fetchImpl !== 'function') {
    throw new AdminAiApiError('Fetch API is not available in this environment', {
      code: 'FETCH_UNAVAILABLE',
    });
  }
  const token = await resolveToken(options);
  const hasBody = body !== undefined;
  const timeoutMs = typeof options.timeoutMs === 'number' && options.timeoutMs > 0 ? options.timeoutMs : 30000;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetchImpl(url, {
      method,
      headers: buildHeaders(token, hasBody),
      body: hasBody ? JSON.stringify(body) : undefined,
      credentials: 'same-origin',
      signal: controller.signal,
    });
    let payload = null;
    const contentType = response.headers?.get?.('content-type') || '';
    if (contentType.includes('application/json') || typeof response.json === 'function') {
      try {
        payload = await response.json();
      } catch {
        payload = null;
      }
    }
    if (!response.ok) {
      const message =
        (payload && typeof payload.error === 'string' && payload.error) ||
        (payload && typeof payload.message === 'string' && payload.message) ||
        `Request failed with HTTP ${response.status}`;
      throw new AdminAiApiError(message, {
        status: response.status,
        code: (payload && payload.code) || 'HTTP_ERROR',
        details: (payload && payload.details) || [],
      });
    }
    if (!payload || typeof payload !== 'object') {
      throw new AdminAiApiError('Server returned an invalid response', { status: response.status, code: 'INVALID_RESPONSE' });
    }
    return payload;
  } catch (error) {
    if (error instanceof AdminAiApiError) throw error;
    if (error && error.name === 'AbortError') {
      throw new AdminAiApiError('Request timed out. Please try again.', { code: 'TIMEOUT' });
    }
    throw new AdminAiApiError('Unable to reach AEGIS Administration AI. Check your connection and sign-in.', {
      code: 'NETWORK_ERROR',
    });
  } finally {
    clearTimeout(timer);
  }
}

export async function fetchConsolidatedIntelligence(snapshot, options = {}) {
  if (!snapshot || typeof snapshot !== 'object' || Array.isArray(snapshot)) {
    throw new AdminAiApiError('A snapshot object is required for consolidation.', {
      code: 'VALIDATION_ERROR',
    });
  }
  return request(ADMIN_AI_ROUTES.consolidate, { method: 'POST', body: snapshot, ...options });
}

export async function fetchAdminAiSummary(options = {}) {
  return request(ADMIN_AI_ROUTES.summary, { method: 'GET', ...options });
}

export async function askAdminAi(question, options = {}) {
  if (typeof question !== 'string' || !question.trim()) {
    throw new AdminAiApiError('Please enter a question for Administration AI.', {
      code: 'VALIDATION_ERROR',
    });
  }
  return request(ADMIN_AI_ROUTES.chat, { method: 'POST', body: { question }, ...options });
}
