import { config } from './config';

const USERS_KEY = 'aegis.accounts';
const SESSION_KEY = 'aegis.session';
const REQUESTS_KEY = 'aegis.verificationRequests';

// ---------------------------------------------------------------------------
// Shared organisation model (mirrors backend/app/auth.py DEPARTMENTS/APPROVER)
// ---------------------------------------------------------------------------
export const DEPARTMENTS = {
  Administration: ['National Admin', 'State Admin', 'District Admin'],
  Rescue: ['Rescue Department Head', 'Rescue Team Head', 'Rescue Team Member'],
  Medical: ['Medical Department Head', 'Hospital Coordinator', 'Medical Staff'],
  'Food & Resources': ['Food & Resources Department Head', 'Organization Coordinator', 'Resource Team Member'],
  Security: ['Security Department Head', 'Security Representative', 'Security Personnel'],
};

const APPROVER = {
  'National Admin': 'Super Admin', 'State Admin': 'National Admin', 'District Admin': 'State Admin',
  'Rescue Department Head': 'Admin', 'Rescue Team Head': 'Rescue Department Head', 'Rescue Team Member': 'Rescue Team Head',
  'Medical Department Head': 'Admin', 'Hospital Coordinator': 'Medical Department Head', 'Medical Staff': 'Hospital Coordinator',
  'Food & Resources Department Head': 'Admin', 'Organization Coordinator': 'Food & Resources Department Head', 'Resource Team Member': 'Organization Coordinator',
  'Security Department Head': 'Admin', 'Security Representative': 'Security Department Head', 'Security Personnel': 'Security Representative',
};
export const getApprover = (role) => APPROVER[role] || 'Admin';

/** Landing route for a signed-in account based on its role and department. */
export function homePathFor(user) {
  if (!user) return '/login';
  if (user.role === 'citizen') return '/citizen';
  if (user.role === 'admin') return '/department';
  switch (user.department) {
    case 'Rescue': return '/rescue';
    case 'Medical': return '/medical';
    case 'Food & Resources': return '/food-resources';
    case 'Security': return '/security';
    default: return '/department';
  }
}

const writeSession = (s) => {
  try { localStorage.setItem(SESSION_KEY, JSON.stringify(s)); } catch { /* ignore */ }
};
const readSession = () => {
  try { return JSON.parse(localStorage.getItem(SESSION_KEY) || 'null'); } catch { return null; }
};
const clearSession = () => { try { localStorage.removeItem(SESSION_KEY); } catch { /* ignore */ } };

// ---------------------------------------------------------------------------
// Server-backed authentication (default): POST /api/v1/auth/*
// Users, password hashes and approval requests live in PostgreSQL; the server
// returns the same signed bearer token used by every department and AI route.
// ---------------------------------------------------------------------------
function authError(message, status) {
  const err = new Error(message);
  err.status = status || 0;
  return err;
}

async function authRequest(path, { method = 'GET', body, token } = {}) {
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(`${config.apiBaseUrl}/api/v1/auth${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw authError(`Cannot reach the AEGIS server at ${config.apiBaseUrl}. Check your connection and that the backend is running.`, 0);
  }
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON body */ }
  if (!res.ok) {
    const detail = data?.error || data?.detail;
    const message = typeof detail === 'string'
      ? detail
      : Array.isArray(detail)
        ? detail.map((d) => `${(d.loc || []).slice(-1)[0] || ''}: ${d.msg || ''}`).join('; ')
        : `The server responded with an error (HTTP ${res.status}).`;
    throw authError(message || `The server responded with an error (HTTP ${res.status}).`, res.status);
  }
  return data;
}

const serverAdapter = {
  async signIn({ email, password }) {
    const data = await authRequest('/login', { method: 'POST', body: { email, password } });
    if (!data?.user || !data?.token) throw authError('The server did not return a session.', 500);
    const session = { user: data.user, token: data.token };
    writeSession(session);
    return session;
  },
  async signUp(payload) {
    const data = await authRequest('/register', { method: 'POST', body: payload });
    if (data?.pending) return { pending: true, approver: data.approver };
    if (!data?.user || !data?.token) throw authError('The server did not return a session.', 500);
    const session = { user: data.user, token: data.token };
    writeSession(session);
    return session;
  },
  async signOut() { clearSession(); },
  async restore() {
    const session = readSession();
    if (!session?.token) return null;
    try {
      const data = await authRequest('/me', { token: session.token });
      const next = { user: data.user || session.user, token: session.token };
      writeSession(next);
      return next;
    } catch (err) {
      if (err?.status === 401 || err?.status === 403) {
        clearSession();
        return null;
      }
      return session;
    }
  },
  async updateProfile(session, changes) {
    const data = await authRequest('/profile', { method: 'PATCH', body: changes, token: session?.token });
    const next = { user: data.user || { ...session.user, ...changes }, token: data.token || session?.token };
    writeSession(next);
    return next;
  },
  async getApprovalRequests() {
    const session = readSession();
    if (!session?.token) throw authError('Please sign in to view approval requests.', 401);
    const data = await authRequest('/verification-requests', { token: session.token });
    return Array.isArray(data.requests) ? data.requests : [];
  },
  async decideRequest(id, decision) {
    const session = readSession();
    if (!session?.token) throw authError('Please sign in to review requests.', 401);
    const data = await authRequest(`/verification-requests/${encodeURIComponent(id)}/decide`, {
      method: 'POST', body: { decision }, token: session.token,
    });
    return data.request;
  },
  getToken: (session) => session?.token || null,
};

// ---------------------------------------------------------------------------
// Browser-local development adapter (only when VITE_AUTH_MODE=local-browser).
// Kept for offline demos; accounts live in localStorage and are NOT server-verified.
// ---------------------------------------------------------------------------
const read = (key) => { try { return JSON.parse(localStorage.getItem(key) || '[]'); } catch { return []; } };
const write = (key, value) => localStorage.setItem(key, JSON.stringify(value));
const readUsers = () => read(USERS_KEY);
const readRequests = () => read(REQUESTS_KEY);
async function hash(text) {
  if (globalThis.crypto?.subtle) { const b = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)); return [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join(''); }
  return `x${btoa(unescape(encodeURIComponent(text)))}`;
}

const localAccountAdapter = {
  async signIn({ email, password }) {
    const mail = email.trim().toLowerCase();
    const passwordHash = await hash(password);
    const found = readUsers().find(u => u.email === mail && u.hash === passwordHash);
    if (found?.status === 'pending') throw new Error(`Your registration is awaiting verification by ${found.approver}. You cannot sign in until it is approved.`);
    if (found?.status === 'rejected') throw new Error('Your registration was rejected. Please contact the approving authority.');
    if (!found || found.status !== 'approved') throw new Error('Email or password is incorrect.');
    const session = { user: { id: found.id, name: found.name, email: found.email, phone: found.phone, role: found.accountType === 'citizen' ? 'citizen' : found.accountType === 'admin' ? 'admin' : 'department', department: found.department, departmentRole: found.departmentRole } };
    writeSession(session); return session;
  },
  async signUp({ name, email, password, phone, accountType, department, departmentRole, organization, location, supportingDocument }) {
    const mail = email.trim().toLowerCase();
    if (readUsers().some(u => u.email === mail)) throw new Error('An account with this email already exists.');
    const citizen = accountType === 'citizen';
    const user = { id: `aegis-${Date.now().toString(36)}`, name: name.trim(), email: mail, phone, hash: await hash(password), accountType: citizen ? 'citizen' : 'department', department: citizen ? '' : department, departmentRole: citizen ? 'Citizen' : departmentRole, organization, location, supportingDocument, status: citizen ? 'approved' : 'pending', approver: citizen ? '' : getApprover(departmentRole), createdAt: new Date().toISOString() };
    write(USERS_KEY, [...readUsers(), user]);
    if (!citizen) { write(REQUESTS_KEY, [...readRequests(), { id: `VR-${Date.now().toString().slice(-6)}`, userId: user.id, name: user.name, email: user.email, phone, department, departmentRole, organization, location, supportingDocument, approver: user.approver, status: 'Pending', createdAt: user.createdAt }]); return { pending: true, approver: user.approver }; }
    const session = { user: { id: user.id, name: user.name, email: user.email, phone, role: 'citizen' } }; writeSession(session); return session;
  },
  async getApprovalRequests(approverRole) { return readRequests().filter(r => r.status === 'Pending' && (approverRole === 'Super Admin' ? ['Super Admin', 'Admin'].includes(r.approver) : approverRole === 'Admin' ? r.approver === 'Admin' : r.approver === approverRole)); },
  async decideRequest(id, decision, reviewer) {
    const requests = readRequests(); const target = requests.find(r => r.id === id);
    if (!target) throw new Error('Registration request not found.');
    const allowed = reviewer === 'Super Admin' ? ['Super Admin', 'Admin'].includes(target.approver) : reviewer === 'Admin' ? target.approver === 'Admin' : target.approver === reviewer;
    if (!allowed) throw new Error('You are not authorized to review this registration.');
    target.status = decision; target.reviewedBy = reviewer; target.reviewedAt = new Date().toISOString(); write(REQUESTS_KEY, requests);
    const users = readUsers(); const u = users.find(x => x.id === target.userId); if (u) { u.status = decision.toLowerCase(); u.reviewedBy = reviewer; u.reviewedAt = target.reviewedAt; write(USERS_KEY, users); }
    return target;
  },
  async signOut() { clearSession(); },
  async restore() { return readSession(); },
  async updateProfile(session, changes) { const next = { ...session, user: { ...session.user, ...changes } }; writeSession(next); return next; },
  getToken: () => null,
};

const cognitoAdapter = {
  async signIn() { throw new Error('Amazon Cognito sign-in is handled by your Cognito hosted UI, not this form.'); },
  async signUp() { throw new Error('Amazon Cognito is not configured.'); },
  async signOut() { clearSession(); }, async restore() { return null; },
  async getApprovalRequests() { return []; }, async decideRequest() { throw new Error('Approval API is not connected.'); },
  async updateProfile(s, c) { return { ...s, user: { ...s.user, ...c } }; }, getToken: s => s?.token || null,
};

export const authService = config.authMode === 'cognito'
  ? cognitoAdapter
  : config.authMode === 'local-browser'
    ? localAccountAdapter
    : serverAdapter;
