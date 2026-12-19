import { request } from '@/services/api';

const BASE = '/api/v1/victim/assistant';

export async function fetchSuggestions() {
  const { data } = await request(`${BASE}/suggestions`);
  return data;
}

export async function fetchOverview() {
  const { data } = await request(`${BASE}/overview`);
  return data;
}

export async function markSuggestionRead(suggestionId) {
  const { data } = await request(`${BASE}/suggestions/read`, {
    method: 'POST',
    body: { suggestion_id: suggestionId },
  });
  return data;
}

export async function sendChatMessage(message, language) {
  const { data } = await request(`${BASE}/chat`, {
    method: 'POST',
    body: { message, language },
  });
  return data;
}

export async function fetchChatHistory() {
  const { data } = await request(`${BASE}/chat/history`);
  return data;
}
