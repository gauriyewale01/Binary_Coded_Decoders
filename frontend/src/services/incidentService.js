import { request, ApiError } from './api';
import { normalizeStatus } from '@/utils/constants';

const MINE_KEY = 'aegis.myIncidentIds';

// IDs of incidents submitted from this browser. The v1 contract has no "reporter" filter,
// so the citizen history is built from these IDs (+ reporter_id when the backend provides it).
export const myReports = {
  ids() { try { return JSON.parse(localStorage.getItem(MINE_KEY) || '[]'); } catch { return []; } },
  add(id) {
    const ids = new Set(this.ids());
    ids.add(id);
    try { localStorage.setItem(MINE_KEY, JSON.stringify([...ids])); } catch { /* ignore */ }
  },
};

const normalize = (i) => ({
  ...i,
  latitude: Number(i.latitude),
  longitude: Number(i.longitude),
  status: normalizeStatus(i.status),
});

export const incidentService = {
  async list({ signal } = {}) {
    const { data } = await request('/api/v1/incidents', { signal });
    if (!Array.isArray(data.incidents)) throw new ApiError('Unexpected response from the server (no incidents list).');
    return data.incidents.map(normalize);
  },

  // Resolves only when the backend confirms creation AND returns an incident ID.
  async create(payload, { reporterId } = {}) {
    const { data, status } = await request('/api/v1/incidents', { method: 'POST', body: { ...payload, reporter_id: reporterId } });
    if (status !== 201 && status !== 200) throw new ApiError(`Unexpected status ${status} from the server.`, { status });
    const incident = data.incident;
    if (!incident?.incident_id) throw new ApiError('The server responded without an incident ID, so the report cannot be confirmed. Please try again.');
    myReports.add(incident.incident_id);
    return { ...normalize(incident), ai_guidance: data.ai_guidance || null };
  },

  // PROPOSED endpoint (not in the v1 contract). Only used when VITE_ENABLE_IMAGE_UPLOAD=true.
  async uploadImage(incidentId, file) {
    const fd = new FormData();
    fd.append('image', file);
    await request(`/api/v1/incidents/${encodeURIComponent(incidentId)}/image`, { method: 'POST', formData: fd });
  },

  // PROPOSED endpoint (department only). Not in the v1 contract.
  async updateStatus(incidentId, status) {
    const { data } = await request(`/api/v1/incidents/${encodeURIComponent(incidentId)}/status`, { method: 'PATCH', body: { status } });
    return normalize(data.incident || { incident_id: incidentId, status });
  },
};
