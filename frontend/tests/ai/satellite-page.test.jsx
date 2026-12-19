import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';

const mockAuth = { user: { id: 'u1', name: 'Admin', role: 'admin', department: 'Administration' }, loading: false, getToken: async () => 'test-token' };
vi.mock('@/context/AuthContext', () => ({ useAuth: () => mockAuth }));
vi.mock('@/services/config', () => ({ config: { apiBaseUrl: 'http://localhost:8000' } }));

const status = {
  success: true, engine_available: true, configured: true,
  latest_map_available: true, before_preview_available: true, after_preview_available: true,
  severity: {
    level: 'high', label: 'High', score: 65, affected_percent: 5.0, affected_area_hectares: 5.0,
    affected_pixels: 500, valid_pixels: 10000, basis: '5.00% of valid analysed pixels (5.0 ha) show potential new water / flood extent.',
    disclaimer: 'Preliminary satellite screening indicator.',
  },
  analysis: { method: 'Sentinel-2 L2A NDWI pre/post comparison', valid_common_percentage: 90 },
  acquisition_dates: { before: '2024-08-15', after: '2024-08-26' },
  latest_run: {
    sensor_used: 'sentinel-2', disaster_type: 'flood', region_name: 'Test AOI',
    finished_at: '2026-12-19T08:00:00Z', acquisition_dates: { before: '2024-08-15', after: '2024-08-26' },
  },
  defaults: {},
};
const jobs = { success: true, jobs: [{ job_id: 'SAT-1', disaster_type: 'flood', mode: 'auto', status: 'completed', region_name: 'Test AOI', result_json: { sensor_used: 'sentinel-2', severity: status.severity } }] };

vi.mock('@/services/api', () => ({
  request: vi.fn(async (path) => {
    if (path === '/api/v1/satellite/status') return { data: status, status: 200 };
    if (path === '/api/v1/satellite/analyses') return { data: jobs, status: 200 };
    return { data: { success: true }, status: 200 };
  }),
}));

import { AdminSatellite } from '@/pages/department/AdminSatellite.jsx';

describe('satellite monitoring page', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    global.fetch = vi.fn(async () => ({ ok: true, blob: async () => new Blob(['img'], { type: 'image/png' }) }));
  });

  it('shows computed severity, before/after comparison and loads imagery with the auth header', async () => {
    const { container } = render(<AdminSatellite />);
    expect(await screen.findByText(/Computed disaster severity/i)).toBeTruthy();
    expect(screen.getByText(/High · score 65\/100/i)).toBeTruthy();
    expect(screen.getByText(/5\.00% of valid pixels affected/i)).toBeTruthy();
    expect(screen.getByText(/5 ha affected area/i)).toBeTruthy();
    expect(screen.getByText(/Pre- and post-disaster comparison/i)).toBeTruthy();

    const beforeImg = screen.getByAltText(/Pre-disaster satellite preview/i);
    const afterImg = screen.getByAltText(/Post-disaster satellite preview/i);
    expect(beforeImg).toBeTruthy();
    expect(afterImg).toBeTruthy();
    const captions = [...container.querySelectorAll('figcaption')].map((node) => node.textContent);
    expect(captions.some((t) => t.includes('Before (pre-disaster)') && t.includes('2024-08-15'))).toBe(true);
    expect(captions.some((t) => t.includes('After (post-disaster)') && t.includes('2024-08-26'))).toBe(true);
    expect(screen.getByAltText(/change screening map/i)).toBeTruthy();

    await waitFor(() => {
      const urls = global.fetch.mock.calls.map((c) => c[0]);
      expect(urls.some((u) => u.includes('/api/v1/satellite/imagery/before_preview.png'))).toBe(true);
      expect(urls.some((u) => u.includes('/api/v1/satellite/imagery/after_preview.png'))).toBe(true);
      expect(urls.some((u) => u.includes('/api/v1/satellite/imagery/change_map.png'))).toBe(true);
    });
    for (const call of global.fetch.mock.calls) {
      expect(call[1].headers.Authorization).toBe('Bearer test-token');
    }
    // History row carries the computed severity as well.
    expect(screen.getAllByText(/Severity: High/i).length).toBeGreaterThan(0);
  });
});
