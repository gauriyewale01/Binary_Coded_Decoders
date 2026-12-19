import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const read = (rel) => fs.readFileSync(path.resolve(here, '../..', rel), 'utf8');

test('global assistant is role-aware, structured and works for guests', () => {
  const source = read('src/components/common/GlobalAegisAssistant.jsx');
  assert.match(source, /\/api\/v1\/assistant\/greeting/);
  assert.match(source, /\/api\/v1\/public\/assistant\/chat/);
  assert.match(source, /AssistantAnswer/);
  assert.match(source, /structured/);
  assert.match(source, /suggested_prompts/);
  assert.match(source, /role_label/);
});

test('citizen assistant is proactive with an overview briefing and prompt chips', () => {
  const panel = read('src/components/victim-ai/VictimAssistantPanel.jsx');
  assert.match(panel, /fetchOverview/);
  assert.match(panel, /overview\.prompts|topic\?\.prompts/);
  assert.match(panel, /next_steps/);
  assert.match(panel, /PromptChips/);
  const api = read('src/components/victim-ai/services/api.js');
  assert.match(api, /\/overview/);
  const page = read('src/pages/citizen/Chatbot.jsx');
  assert.match(page, /\/api\/v1\/public\/assistant\/chat/);
  assert.match(page, /AssistantAnswer/);
  assert.doesNotMatch(page, /A live AI service is not connected/);
});

test('auth token provider is registered synchronously with a persisted fallback', () => {
  const api = read('src/services/api.js');
  assert.match(api, /persistedToken/);
  assert.match(api, /aegis\.session/);
  const ctx = read('src/context/AuthContext.jsx');
  assert.doesNotMatch(ctx, /useEffect\(\(\) => \{\s*setAuthTokenProvider/);
  assert.match(ctx, /setAuthTokenProvider\(/);
});

test('routing guards protect administration routes and fix home redirect', () => {
  const app = read('src/App.jsx');
  assert.match(app, /HomeRedirect/);
  assert.match(app, /RequireDepartment department="Administration"/);
  assert.match(app, /StaffStandaloneLayout/);
  assert.match(app, /path="\/approvals"/);
  const satellite = read('src/pages/department/AdminSatellite.jsx');
  assert.match(satellite, /before_preview\.png/);
  assert.match(satellite, /after_preview\.png/);
  assert.match(satellite, /Authorization: `Bearer \$\{token\}`/);
  assert.match(satellite, /severity/);
});
