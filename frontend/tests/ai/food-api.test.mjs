import test from 'node:test';
import assert from 'node:assert/strict';

import {
  DEFAULT_API_BASE_URL,
  FOOD_RESOURCES_AI_ROUTES,
  FoodResourcesApiError,
  analyzeFoodResources,
  askFoodResourcesAI,
  fetchFoodResourcesSummary,
} from '../../src/components/food-resources-ai/api.js';

function jsonResponse(status, payload) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => 'application/json' },
    json: async () => payload,
  };
}

test('route constants match backend endpoints', () => {
  assert.equal(DEFAULT_API_BASE_URL, '/api/v1');
  assert.deepEqual(FOOD_RESOURCES_AI_ROUTES, {
    analyze: '/resources/ai/analyze',
    summary: '/resources/ai/summary',
    chat: '/resources/ai/chat',
  });
});

test('fetchFoodResourcesSummary issues GET with auth header and credentials', async () => {
  let captured;
  const fetchImpl = async (url, init) => {
    captured = { url, init };
    return jsonResponse(200, { success: true, analysis: { data_status: 'ok' } });
  };
  const payload = await fetchFoodResourcesSummary({
    baseUrl: 'https://api.aegis.example/api/v1/',
    token: 'id-token-123',
    fetchImpl,
  });
  assert.equal(captured.url, 'https://api.aegis.example/api/v1/resources/ai/summary');
  assert.equal(captured.init.method, 'GET');
  assert.equal(captured.init.headers.Authorization, 'Bearer id-token-123');
  assert.equal(captured.init.headers.Accept, 'application/json');
  assert.equal(captured.init.credentials, 'same-origin');
  assert.equal(captured.init.body, undefined);
  assert.equal(payload.analysis.data_status, 'ok');
});

test('analyzeFoodResources posts snapshot as JSON', async () => {
  let captured;
  const fetchImpl = async (url, init) => {
    captured = { url, init };
    return jsonResponse(200, { success: true, analysis: {} });
  };
  const snapshot = { resource_requests: [{ request_id: 'R1', category: 'food', quantity_requested: 5 }] };
  await analyzeFoodResources(snapshot, { token: 't', fetchImpl });
  assert.equal(captured.url, '/api/v1/resources/ai/analyze');
  assert.equal(captured.init.method, 'POST');
  assert.equal(captured.init.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(captured.init.body), snapshot);
});

test('analyzeFoodResources rejects non-object snapshot locally', async () => {
  await assert.rejects(() => analyzeFoodResources(null, { fetchImpl: async () => jsonResponse(200, {}) }), FoodResourcesApiError);
  await assert.rejects(() => analyzeFoodResources([], { fetchImpl: async () => jsonResponse(200, {}) }), FoodResourcesApiError);
});

test('askFoodResourcesAI posts trimmed question and validates empty input', async () => {
  let captured;
  const fetchImpl = async (url, init) => {
    captured = { url, init };
    return jsonResponse(200, { success: true, answer: 'Shortages: water', chat: { intent: 'shortages', grounded: true } });
  };
  const res = await askFoodResourcesAI('  What are the shortages?  ', { fetchImpl });
  assert.equal(captured.url, '/api/v1/resources/ai/chat');
  assert.equal(captured.init.method, 'POST');
  assert.deepEqual(JSON.parse(captured.init.body), { question: 'What are the shortages?' });
  assert.equal(res.answer, 'Shortages: water');
  await assert.rejects(() => askFoodResourcesAI('   ', { fetchImpl }), FoodResourcesApiError);
  await assert.rejects(() => askFoodResourcesAI(null, { fetchImpl }), FoodResourcesApiError);
});

test('structured error response maps status, code and details', async () => {
  const fetchImpl = async () =>
    jsonResponse(403, { success: false, error: 'Not authorised', code: 'FORBIDDEN', details: [{ field: 'role', issue: 'denied' }] });
  await assert.rejects(
    () => fetchFoodResourcesSummary({ fetchImpl }),
    (err) => {
      assert.ok(err instanceof FoodResourcesApiError);
      assert.equal(err.status, 403);
      assert.equal(err.code, 'FORBIDDEN');
      assert.equal(err.message, 'Not authorised');
      assert.equal(err.details.length, 1);
      return true;
    }
  );
});

test('network error is wrapped as FoodResourcesApiError', async () => {
  const fetchImpl = async () => {
    throw new TypeError('network down');
  };
  await assert.rejects(
    () => fetchFoodResourcesSummary({ fetchImpl }),
    (err) => err instanceof FoodResourcesApiError && err.code === 'NETWORK_ERROR'
  );
});

test('timeout abort is mapped to TIMEOUT error', async () => {
  const fetchImpl = async (url, init) =>
    new Promise((resolve, reject) => {
      init.signal.addEventListener('abort', () => {
        const err = new Error('aborted');
        err.name = 'AbortError';
        reject(err);
      });
    });
  await assert.rejects(
    () => fetchFoodResourcesSummary({ fetchImpl, timeoutMs: 10 }),
    (err) => err instanceof FoodResourcesApiError && err.code === 'TIMEOUT'
  );
});

test('invalid success response is rejected', async () => {
  const fetchImpl = async () => jsonResponse(200, null);
  await assert.rejects(
    () => fetchFoodResourcesSummary({ fetchImpl }),
    (err) => err instanceof FoodResourcesApiError && err.code === 'INVALID_RESPONSE'
  );
});

test('getToken function is awaited for bearer token', async () => {
  let capturedHeader;
  const fetchImpl = async (url, init) => {
    capturedHeader = init.headers.Authorization;
    return jsonResponse(200, { success: true, analysis: {} });
  };
  await fetchFoodResourcesSummary({ getToken: async () => 'async-token', fetchImpl });
  assert.equal(capturedHeader, 'Bearer async-token');
});
