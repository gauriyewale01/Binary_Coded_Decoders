import assert from 'node:assert/strict';
import test from 'node:test';
import {
  ADMIN_AI_ROUTES,
  AdminAiApiError,
  askAdminAi,
  fetchAdminAiSummary,
  fetchConsolidatedIntelligence,
} from '../../src/components/admin-ai/api.js';

function jsonResponse(payload, { status = 200 } = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => 'application/json' },
    json: async () => payload,
  };
}

test('routes match the backend contract exactly', () => {
  assert.deepEqual(ADMIN_AI_ROUTES, {
    consolidate: '/admin/ai/consolidate',
    summary: '/admin/ai/summary',
    chat: '/admin/ai/chat',
  });
});

test('summary request uses GET, base URL, bearer token and same-origin credentials', async () => {
  const calls = [];
  const result = await fetchAdminAiSummary({
    baseUrl: 'https://aegis.example/api/v1/',
    getToken: async () => 'id-token-123',
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      return jsonResponse({ success: true, intelligence: { data_status: 'ok' } });
    },
  });
  assert.equal(result.intelligence.data_status, 'ok');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'https://aegis.example/api/v1/admin/ai/summary');
  assert.equal(calls[0].options.method, 'GET');
  assert.equal(calls[0].options.headers.Authorization, 'Bearer id-token-123');
  assert.equal(calls[0].options.headers.Accept, 'application/json');
  assert.equal(calls[0].options.credentials, 'same-origin');
  assert.equal(calls[0].options.body, undefined);
});

test('consolidate posts snapshot JSON', async () => {
  let captured;
  const snapshot = { incidents: [{ incident_id: 'A-1' }] };
  await fetchConsolidatedIntelligence(snapshot, {
    baseUrl: '/api/v1',
    fetchImpl: async (url, options) => {
      captured = { url, options };
      return jsonResponse({ success: true, intelligence: {} });
    },
  });
  assert.equal(captured.url, '/api/v1/admin/ai/consolidate');
  assert.equal(captured.options.method, 'POST');
  assert.equal(captured.options.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(captured.options.body), snapshot);
});

test('chat posts question and validates empty input locally', async () => {
  let captured;
  await askAdminAi('Give me the summary', {
    baseUrl: '/api/v1',
    token: 'abc',
    fetchImpl: async (url, options) => {
      captured = { url, options };
      return jsonResponse({ success: true, answer: 'ok' });
    },
  });
  assert.equal(captured.url, '/api/v1/admin/ai/chat');
  assert.equal(captured.options.method, 'POST');
  assert.deepEqual(JSON.parse(captured.options.body), { question: 'Give me the summary' });
  assert.equal(captured.options.headers.Authorization, 'Bearer abc');

  await assert.rejects(
    () => askAdminAi('   ', { fetchImpl: async () => jsonResponse({}) }),
    (error) => error instanceof AdminAiApiError && error.code === 'VALIDATION_ERROR'
  );
});

test('structured API errors are surfaced with status, code and details', async () => {
  await assert.rejects(
    () =>
      fetchAdminAiSummary({
        fetchImpl: async () =>
          jsonResponse(
            { success: false, error: 'Administration AI access requires an authorised role', code: 'FORBIDDEN', details: [{ field: 'role' }] },
            { status: 403 }
          ),
      }),
    (error) => {
      assert.ok(error instanceof AdminAiApiError);
      assert.equal(error.status, 403);
      assert.equal(error.code, 'FORBIDDEN');
      assert.equal(error.details.length, 1);
      assert.match(error.message, /authorised role/);
      return true;
    }
  );
});

test('network failure becomes a typed network error', async () => {
  await assert.rejects(
    () =>
      fetchAdminAiSummary({
        fetchImpl: async () => {
          throw new TypeError('fetch failed');
        },
      }),
    (error) => error instanceof AdminAiApiError && error.code === 'NETWORK_ERROR'
  );
});

test('timeout aborts the request and becomes a typed timeout error', async () => {
  await assert.rejects(
    () =>
      fetchAdminAiSummary({
        timeoutMs: 10,
        fetchImpl: (url, options) =>
          new Promise((resolve, reject) => {
            options.signal.addEventListener('abort', () => {
              const error = new Error('aborted');
              error.name = 'AbortError';
              reject(error);
            });
          }),
      }),
    (error) => error instanceof AdminAiApiError && error.code === 'TIMEOUT'
  );
});

test('invalid success response is rejected', async () => {
  await assert.rejects(
    () =>
      fetchAdminAiSummary({
        fetchImpl: async () => ({
          ok: true,
          status: 200,
          headers: { get: () => 'application/json' },
          json: async () => {
            throw new SyntaxError('bad json');
          },
        }),
      }),
    (error) => error instanceof AdminAiApiError && error.code === 'INVALID_RESPONSE'
  );
});

test('consolidate rejects non-object snapshot client-side', async () => {
  await assert.rejects(
    () => fetchConsolidatedIntelligence(null, { fetchImpl: async () => jsonResponse({}) }),
    (error) => error instanceof AdminAiApiError && error.code === 'VALIDATION_ERROR'
  );
});
