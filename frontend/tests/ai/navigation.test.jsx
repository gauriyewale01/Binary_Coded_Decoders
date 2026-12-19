import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

let mockAuth = { user: null, role: null, loading: false, signIn: vi.fn(), signUp: vi.fn(), signOut: vi.fn(), updateProfile: vi.fn(), getToken: async () => 'test-token' };
vi.mock('@/context/AuthContext', () => ({
  useAuth: () => mockAuth,
  AuthProvider: ({ children }) => children,
}));
vi.mock('@/services/api', () => ({
  ApiError: class ApiError extends Error {},
  setAuthTokenProvider: vi.fn(),
  request: vi.fn(async () => ({
    data: {
      success: true, incidents: [], notifications: [], requests: [], suggestions: [], history: [], prompts: [], next_steps: [],
      messages: [], resources: [], operations: [], jobs: [], announcements: [], centres: [], records: [], teams: [], assignments: [],
      resourcesList: [], role_label: 'Citizen', title: 'AEGIS Assistant', message: 'Hello', suggested_prompts: [],
      latest_map_available: false, before_preview_available: false, after_preview_available: false, configured: false, engine_available: true,
    },
    status: 200,
  })),
}));

import App from '@/App';

const setUser = (user, token = 'test-token') => {
  mockAuth = {
    user: user ? { id: 'u1', name: 'Test User', email: 'test@example.com', ...user } : null,
    role: user?.role || null,
    loading: false,
    signIn: vi.fn(), signUp: vi.fn(), signOut: vi.fn(), updateProfile: vi.fn(),
    getToken: async () => (user ? token : null),
  };
};

const renderAt = (path) => render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);

describe('role-aware navigation and guards', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('sends guests to the login page', async () => {
    setUser(null);
    renderAt('/');
    expect(await screen.findByText(/Sign in to AEGIS/i)).toBeTruthy();
  });

  it('lets Super Admin open administration and shared modules', async () => {
    setUser({ role: 'admin', department: 'Administration', departmentRole: 'Super Admin' });
    const { unmount } = renderAt('/department');
    expect(await screen.findByText(/AEGIS Administration Control Room/i)).toBeTruthy();
    unmount();
    const sat = renderAt('/department/satellite');
    expect((await screen.findAllByText(/Satellite Monitoring/i)).length).toBeGreaterThan(0);
    expect(screen.getByText(/Pre- and post-disaster comparison/i)).toBeTruthy();
    sat.unmount();
    const shared = renderAt('/department/shared-operations');
    expect((await screen.findAllByText(/Interdepartmental Coordination/i)).length).toBeGreaterThan(0);
    shared.unmount();
    renderAt('/approvals');
    expect(await screen.findByText(/Account verification/i)).toBeTruthy();
  });

  it('redirects rescue staff away from administration pages to their own module', async () => {
    setUser({ role: 'department', department: 'Rescue', departmentRole: 'Rescue Department Head' });
    const { unmount } = renderAt('/department');
    expect(await screen.findByRole('navigation', { name: /Rescue Department Navigation/i })).toBeTruthy();
    expect(screen.queryByText(/AEGIS Administration Control Room/i)).toBeNull();
    unmount();
    const { unmount: u2 } = renderAt('/medical');
    expect(await screen.findByRole('navigation', { name: /Rescue Department Navigation/i })).toBeTruthy();
    expect(screen.queryByRole('navigation', { name: /Medical Department Navigation/i })).toBeNull();
    u2();
    renderAt('/approvals');
    expect(await screen.findByText(/Account verification/i)).toBeTruthy();
  });

  it('renders every department layout without crashing and links to its modules', async () => {
    for (const [dept, base, navName] of [
      ['Rescue', '/rescue', /Rescue Department Navigation/i],
      ['Medical', '/medical', /Medical Department Navigation/i],
      ['Food & Resources', '/food-resources', /Food & Resources Navigation/i],
      ['Security', '/security', /Security Department Navigation/i],
    ]) {
      setUser({ role: 'department', department: dept, departmentRole: `${dept} Department Head` });
      const { unmount } = renderAt(base);
      expect(await screen.findByRole('navigation', { name: navName })).toBeTruthy();
      unmount();
    }
  });

  it('keeps citizens in the citizen portal and renders the public safety assistant', async () => {
    setUser({ role: 'citizen' });
    const { unmount } = renderAt('/department');
    expect(await screen.findByRole('navigation', { name: /Citizen Navigation/i })).toBeTruthy();
    expect(screen.queryByText(/AEGIS Administration Control Room/i)).toBeNull();
    unmount();
    setUser(null);
    renderAt('/citizen/safety');
    expect((await screen.findAllByText(/AEGIS Citizen Assistant/i)).length).toBeGreaterThan(0);
    expect(screen.queryByText(/A live AI service is not connected/i)).toBeNull();
  });
});
