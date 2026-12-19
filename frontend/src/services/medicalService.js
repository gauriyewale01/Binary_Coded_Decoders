import { request as rawRequest } from './api';

// api.request resolves to { data, status }; the Medical UI only needs the JSON body.
const request = async (...args) => (await rawRequest(...args)).data;

const B = '/api/v1/medical';
const post = (p, body) => request(`${B}${p}`, { method: 'POST', body });
const patch = (p, body) => request(`${B}${p}`, { method: 'PATCH', body });

export const medicalService = {
  overview: () => request(`${B}/ai/overview`),
  requests: (detail = false) => request(`${B}/ai/requests${detail ? '?detail=true' : ''}`),
  requestDetail: (ref) => request(`${B}/ai/requests/${encodeURIComponent(ref)}`),
  review: (ref, body) => post(`/ai/requests/${encodeURIComponent(ref)}/review`, body),
  demand: () => request(`${B}/ai/demand`),
  capacity: () => request(`${B}/ai/capacity`),
  report: () => request(`${B}/ai/report`),
  reports: () => request(`${B}/ai/reports`),
  hospitals: () => request(`${B}/hospitals`),
  addHospital: (b) => post('/hospitals', b),
  availability: () => request(`${B}/hospitals/availability`),
  reportAvailability: (id, b) => post(`/hospitals/${encodeURIComponent(id)}/availability`, b),
  ambulances: () => request(`${B}/ambulances`),
  addAmbulance: (b) => post('/ambulances', b),
  setAmbulanceStatus: (id, status) => patch(`/ambulances/${encodeURIComponent(id)}/status`, { status }),
  resources: () => request(`${B}/resources`),
  addResource: (b) => post('/resources', b),
  transfers: () => request(`${B}/transfers`),
  addTransfer: (b) => post('/transfers', b),
  setTransferStatus: (id, status) => patch(`/transfers/${encodeURIComponent(id)}/status`, { status }),
  fieldUpdates: () => request(`${B}/field-updates`),
  addFieldUpdate: (b) => post('/field-updates', b),
  coordination: () => request(`${B}/coordination-requests`),
  addCoordination: (b) => post('/coordination-requests', b),
  setCoordinationStatus: (id, status) => patch(`/coordination-requests/${encodeURIComponent(id)}`, { status }),
};
