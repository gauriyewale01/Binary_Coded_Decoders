import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { SecurityAIPanel } from '../../src/components/security-ai/SecurityAIPanel.jsx';
import { fetchSecurityAiSummary } from '../../src/services/securityAi.js';

const intel = (over = {}) => ({
  input_source: 'aegis_backend', generated_at: '2026-12-18T09:00:00+00:00', sitrep_source: 'rule_based', sitrep_note: '',
  situation_report: 'Sitrep text', disclaimer: 'AI-generated decision support only.', pending_and_unresolved: 1,
  sources: { victim_reports: { status: 'ok', count: 1 }, evacuation_notices: { status: 'not_configured' } },
  incident_summaries: [{ incident_id: 'SEC-1', priority: 'Critical', verification_state: 'victim_reported', location: 'Godavari Bridge',
    timestamp: '2026-12-18T08:00:00+00:00', status: 'pending', categories: ['blocked_road'], negated_categories: [], priority_basis: ['x'],
    satellite_observations: [{ sensor: 'S2', confidence: 0.2, uncertain: true, note: 'estimate' }], stale: true }],
  reported_road_blockages: [{ incident_id: 'SEC-1', location: 'Godavari Bridge', type: 'blocked_road', basis: 'victim_reported' }],
  evacuation_requirements: [], potentially_unsafe_areas: [], delayed_requests: [{ type: 'unacknowledged_incident', incident_id: 'SEC-1', basis: 'ai_detected', age_minutes: 60 }],
  conflicting_or_outdated_alerts: [], field_verification_requirements: [], cross_department_requests: [], cross_department_assistance: [], data_quality: [],
  ...over,
});
const ok = (body, status = 200) => vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body });
const props = (fetchImpl) => ({ apiBaseUrl: 'https://api.test/', getAuthToken: async () => 'tok', fetchImpl });

describe('API client', () => {
  it('calls the real GET summary endpoint with bearer token', async () => {
    const f = ok({ success: true, intelligence: intel() });
    await fetchSecurityAiSummary(props(f));
    expect(f).toHaveBeenCalledWith('https://api.test/api/v1/security/ai/summary', expect.objectContaining({ method: 'GET', headers: expect.objectContaining({ Authorization: 'Bearer tok' }) }));
  });
  it.each([[401, /expired/], [403, /not authorized/], [503, /not connected/], [500, /failed \(500\)/]])('maps %i', async (s, re) => {
    await expect(fetchSecurityAiSummary(props(ok({}, s)))).rejects.toThrow(re);
  });
  it('rejects missing token, malformed body, network failure', async () => {
    await expect(fetchSecurityAiSummary({ apiBaseUrl: 'x', getAuthToken: async () => null })).rejects.toThrow(/not signed in/);
    await expect(fetchSecurityAiSummary(props(ok({ success: true })))).rejects.toThrow(/Unexpected/);
    await expect(fetchSecurityAiSummary(props(vi.fn().mockRejectedValue(new Error('net'))))).rejects.toThrow(/Could not reach/);
  });
});

describe('SecurityAIPanel', () => {
  it('shows loading then live data with AI + verification labels', async () => {
    render(<SecurityAIPanel {...props(ok({ success: true, intelligence: intel() }))} />);
    expect(screen.getByRole('status')).toHaveTextContent(/Loading/);
    expect(await screen.findByText('Sitrep text')).toBeInTheDocument();
    expect(screen.getByText('AI-generated')).toBeInTheDocument();
    expect(screen.getByText('Live AEGIS data')).toBeInTheDocument();
    expect(screen.getByText('Critical priority')).toBeInTheDocument();
    expect(screen.getByText('Victim-reported (unverified)')).toBeInTheDocument();
    expect(screen.getByText(/Source “evacuation_notices”: not connected/)).toBeInTheDocument();
  });
  it('labels client-supplied data as not live', async () => {
    render(<SecurityAIPanel {...props(ok({ success: true, intelligence: intel({ input_source: 'client_supplied' }) }))} />);
    expect(await screen.findByText('Not live data')).toBeInTheDocument();
  });
  it('incident details are a keyboard-operable button with aria-expanded', async () => {
    const u = userEvent.setup();
    render(<SecurityAIPanel {...props(ok({ success: true, intelligence: intel() }))} />);
    const btn = await screen.findByRole('button', { name: /SEC-1/ });
    expect(btn).toHaveAttribute('aria-expanded', 'false');
    btn.focus(); await u.keyboard('{Enter}');
    expect(btn).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText(/Not a confirmed ground condition/)).toBeInTheDocument();
  });
  it('renders empty state without implying safety', async () => {
    render(<SecurityAIPanel {...props(ok({ success: true, intelligence: intel({ incident_summaries: [], pending_and_unresolved: 0 }) }))} />);
    expect(await screen.findByText(/does not indicate that conditions are safe/)).toBeInTheDocument();
  });
  it('renders error state and retries via Refresh', async () => {
    const u = userEvent.setup();
    const f = vi.fn().mockResolvedValueOnce({ ok: false, status: 403, json: async () => ({}) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ success: true, intelligence: intel() }) });
    render(<SecurityAIPanel {...props(f)} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/not authorized/);
    await u.click(screen.getByRole('button', { name: /Refresh/ }));
    await waitFor(() => expect(screen.getByText('Sitrep text')).toBeInTheDocument());
    expect(f).toHaveBeenCalledTimes(2);
  });
  it('tolerates missing/null arrays in the response', async () => {
    render(<SecurityAIPanel {...props(ok({ success: true, intelligence: { situation_report: 'x', incident_summaries: null, delayed_requests: 'bad' } }))} />);
    expect(await screen.findByText('x')).toBeInTheDocument();
  });
});
