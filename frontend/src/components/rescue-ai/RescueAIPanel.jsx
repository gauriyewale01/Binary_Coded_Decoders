import { useCallback, useEffect, useState } from 'react';
import { ShieldAlert, RefreshCw, Users, MapPin, AlertTriangle } from 'lucide-react';
import { request } from '@/services/api';

export function RescueAIPanel({ onSelectIncident }) {
  const [intelligence, setIntelligence] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadSummary = useCallback(async (signal) => {
    setLoading(true);
    setError('');
    try {
      const { data } = await request('/api/v1/rescue/ai/summary', { signal });
      setIntelligence(data.intelligence || null);
    } catch (err) {
      if (err?.name === 'AbortError') return;
      setError(err?.message || 'Unable to load Rescue AI intelligence.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadSummary(controller.signal);
    return () => controller.abort();
  }, [loadSummary]);

  if (loading) {
    return (
      <div role="status" aria-live="polite" className="rounded-xl border border-[#E2E8F0] bg-white p-4 text-sm text-[#64748B]">
        Loading Rescue AI summary…
      </div>
    );
  }

  if (error) {
    return (
      <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800 space-y-2">
        <p className="flex items-center gap-2 font-semibold"><AlertTriangle className="h-4 w-4" aria-hidden="true" /> {error}</p>
        <button
          type="button"
          onClick={() => loadSummary()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100 focus:outline-none focus:ring-2 focus:ring-red-500"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Retry
        </button>
      </div>
    );
  }

  const queue = intelligence?.priority_queue || [];
  const matches = intelligence?.suggested_team_matches || [];

  return (
    <section aria-labelledby="rescue-ai-heading" className="space-y-4">
      <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-5 w-5 text-[#DC2626]" aria-hidden="true" />
            <h2 id="rescue-ai-heading" className="text-base font-bold text-[#10243A]">Rescue AI Operational Briefing</h2>
          </div>
          <button
            type="button"
            onClick={() => loadSummary()}
            aria-label="Refresh Rescue AI summary"
            className="inline-flex items-center gap-1 rounded-lg border border-[#CBD5E1] px-2.5 py-1 text-xs font-semibold text-[#10243A] hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-[#10243A]"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Refresh
          </button>
        </div>
        <p className="mt-2 text-sm text-[#334155]">{intelligence?.operational_briefing}</p>
        <p className="mt-1 text-[11px] text-[#64748B]">
          Updated: {intelligence?.generated_at} · Source: {intelligence?.data_source}
        </p>
        <p className="mt-1 text-[11px] text-[#64748B]">{intelligence?.disclaimer}</p>
      </div>

      {queue.length === 0 ? (
        <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 text-sm text-[#64748B]">
          No active incidents returned by AEGIS backend.
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {queue.map((item) => {
            const match = matches.find((m) => m.incident_id === item.incident_id);
            return (
              <button
                key={item.incident_id}
                type="button"
                onClick={() => onSelectIncident && onSelectIncident(item)}
                className="w-full rounded-xl border border-[#E2E8F0] bg-white p-4 text-left hover:border-[#10243A] focus:outline-none focus:ring-2 focus:ring-[#10243A]"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-bold text-[#10243A]">{item.incident_id} · {item.category}</span>
                  <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-800">
                    Score {item.priority_score}
                  </span>
                </div>
                <p className="mt-1 flex items-center gap-1 text-xs text-[#64748B]">
                  <MapPin className="h-3.5 w-3.5" aria-hidden="true" /> {item.zone} · Verification: {item.verification_state}
                </p>
                <p className="mt-2 text-xs text-[#334155]">{item.reasoning}</p>
                {match && (
                  <p className="mt-2 flex items-center gap-1 text-[11px] font-medium text-amber-800">
                    <Users className="h-3.5 w-3.5" aria-hidden="true" />
                    Suggested (not assigned): {match.suggested_team_name || 'No available team'} · State: {match.recommendation_state}
                  </p>
                )}
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
