import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, Clock, Layers, RefreshCw, Satellite, ShieldAlert } from 'lucide-react';
import { AdminAiApiError, fetchAdminAiSummary } from './api';
import { AdminAiChat } from './AdminAiChat';
import { formatTimestamp, verificationLabel } from './format';
export { verificationLabel, formatTimestamp };

function isOlderThanMinutes(value, minutes) {
  if (!value) return false;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return false;
  return Date.now() - parsed.getTime() > minutes * 60 * 1000;
}

function Badge({ basis }) {
  return (
    <span
      className="inline-flex items-center rounded-full border border-[#CBD5E1] bg-[#F8FAFC] px-2 py-0.5 text-[10px] font-semibold text-[#334155]"
      title={`Verification basis: ${verificationLabel(basis)}`}
    >
      {verificationLabel(basis)}
    </span>
  );
}

function EmptyState({ gaps }) {
  return (
    <section
      className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900"
      role="status"
      aria-live="polite"
    >
      <p className="font-semibold">No operational data available</p>
      <p className="mt-1">
        Administration AI could not load incident, SOS, department, task or satellite data. This is not a
        confirmed zero-incident situation — check the AEGIS data source connection.
      </p>
      {Array.isArray(gaps) && gaps.length > 0 && (
        <ul className="mt-2 list-disc space-y-1 pl-5 text-xs">
          {gaps.slice(0, 5).map((gap, index) => (
            <li key={`${gap.module || 'gap'}-${index}`}>{gap.issue || String(gap)}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

function DataGaps({ gaps }) {
  if (!Array.isArray(gaps) || gaps.length === 0) return null;
  const important = gaps.filter((gap) => gap.severity !== 'info');
  const shown = important.length > 0 ? important : gaps;
  return (
    <details className="rounded-xl border border-[#E2E8F0] bg-white p-3 text-xs text-[#475569]">
      <summary className="cursor-pointer font-semibold text-[#10243A]">
        Data freshness &amp; gaps ({shown.length})
      </summary>
      <ul className="mt-2 list-disc space-y-1 pl-5">
        {shown.slice(0, 12).map((gap, index) => (
          <li key={`${gap.module || 'gap'}-${index}`}>
            <strong className="capitalize">{(gap.module || 'data').toString().replace(/_/g, ' ')}:</strong>{' '}
            {gap.issue || 'unspecified gap'}
          </li>
        ))}
      </ul>
    </details>
  );
}

export function AdminAIPanel({
  intelligence: externalIntelligence,
  getToken,
  onRequestAssignment,
  assignmentUrl,
  staleAfterMinutes = 60,
}) {
  const [intelligence, setIntelligence] = useState(externalIntelligence || null);
  const [status, setStatus] = useState(externalIntelligence ? 'ready' : 'loading');
  const [error, setError] = useState(null);

  useEffect(() => {
    if (externalIntelligence) {
      setIntelligence(externalIntelligence);
      setStatus('ready');
      setError(null);
    }
  }, [externalIntelligence]);

  const load = useCallback(async () => {
    setStatus((current) => (current === 'ready' ? 'refreshing' : 'loading'));
    setError(null);
    try {
      const response = await fetchAdminAiSummary({ getToken });
      if (!response.intelligence || typeof response.intelligence !== 'object') {
        throw new AdminAiApiError('Server response did not include Administration AI intelligence', {
          code: 'INVALID_RESPONSE',
        });
      }
      setIntelligence(response.intelligence);
      setStatus('ready');
    } catch (err) {
      const message =
        err instanceof AdminAiApiError
          ? err.message
          : 'Unable to load Administration AI briefing. Please try again.';
      setError(message);
      setStatus('error');
    }
  }, [getToken]);

  useEffect(() => {
    if (!externalIntelligence) {
      load();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const derived = useMemo(() => {
    if (!intelligence) return null;
    const shortages = intelligence.shortages_overview || {};
    const coverage = shortages.coverage || {};
    const depts = Object.entries(intelligence.department_summaries || {});
    const highPriority = intelligence.high_priority_incidents || [];
    const recommendations = intelligence.suggested_department_recommendations || [];
    const conflicts = intelligence.coordination_conflicts || [];
    const duplicates = intelligence.duplicate_reports || [];
    const satellite = intelligence.satellite_summary || {};
    const verification = intelligence.verification_summary || {};
    const generatedStale = isOlderThanMinutes(intelligence.generated_at, staleAfterMinutes);
    const staleDepartments = intelligence.stale_departments || [];
    const shortageTotal =
      (shortages.food_resource_shortages_count || 0) +
      (shortages.medical_resource_shortages_count || 0) +
      (shortages.rescue_blocked_tasks_count || 0);
    return {
      shortages,
      coverage,
      depts,
      highPriority,
      recommendations,
      conflicts,
      duplicates,
      satellite,
      verification,
      generatedStale,
      staleDepartments,
      shortageTotal,
    };
  }, [intelligence, staleAfterMinutes]);

  if (status === 'loading' && !intelligence) {
    return (
      <section
        className="rounded-xl border border-[#E2E8F0] bg-white p-4 text-sm text-[#64748B]"
        role="status"
        aria-live="polite"
        aria-busy="true"
      >
        Loading Administration AI briefing…
      </section>
    );
  }

  if (status === 'error' && !intelligence) {
    return (
      <section className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900" role="alert">
        <p className="font-semibold">Administration AI could not be loaded</p>
        <p className="mt-1">{error}</p>
        <button
          type="button"
          onClick={load}
          className="mt-3 inline-flex items-center gap-1 rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Retry
        </button>
      </section>
    );
  }

  if (!intelligence) {
    return <EmptyState gaps={[]} />;
  }

  const {
    shortages,
    coverage,
    depts,
    highPriority,
    recommendations,
    conflicts,
    duplicates,
    satellite,
    verification,
    generatedStale,
    staleDepartments,
    shortageTotal,
  } = derived;
  const isNoData = intelligence.data_status === 'no_data';
  const isMock = intelligence.is_mock_ai === true;
  const isLoading = status === 'loading' || status === 'refreshing';

  return (
    <section className="space-y-4" aria-label="Administration AI decision support">
      {isMock && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs font-semibold text-amber-900" role="alert">
          Demo/mock data is displayed — this is not live operational information.
        </div>
      )}

      <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Layers className="h-5 w-5 text-[#10243A]" aria-hidden="true" />
            <h2 className="text-base font-bold text-[#10243A]">Administration AI Consolidated Briefing</h2>
          </div>
          <div className="flex items-center gap-2 text-[11px] text-[#64748B]">
            <span className="rounded-full border border-[#E2E8F0] px-2 py-0.5">Status: {intelligence.data_status || 'unknown'}</span>
            <span title="Generated time">
              <Clock className="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />
              <time dateTime={intelligence.generated_at || undefined}>{formatTimestamp(intelligence.generated_at)}</time>
            </span>
            <button
              type="button"
              onClick={load}
              disabled={isLoading}
              aria-label="Refresh Administration AI briefing"
              className="inline-flex items-center gap-1 rounded-lg border border-[#CBD5E1] px-2 py-1 font-semibold text-[#10243A] hover:bg-[#F8FAFC] disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} aria-hidden="true" />
              {isLoading ? 'Refreshing' : 'Refresh'}
            </button>
          </div>
        </div>

        {error && (
          <p className="mt-2 rounded-lg border border-red-200 bg-red-50 p-2 text-xs text-red-900" role="alert">
            Refresh failed: {error}. Showing the last loaded briefing.
          </p>
        )}

        {(generatedStale || staleDepartments.length > 0) && (
          <p className="mt-2 flex items-start gap-1 rounded-lg border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900" role="status">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>
              Stale data warning:
              {generatedStale ? ' this briefing is older than the freshness threshold' : ''}
              {staleDepartments.length > 0 ? ` stale department updates: ${staleDepartments.join(', ')}` : ''}.
              Verify with the department before acting.
            </span>
          </p>
        )}

        <p className="mt-2 text-sm text-[#334155]">{intelligence.consolidated_situation_report}</p>
        <p className="mt-2 text-[11px] text-[#64748B]">
          {intelligence.disclaimer}
          {intelligence.sitrep_source === 'deterministic_fallback' &&
            ' Bedrock was unavailable; a deterministic summary from authorised data was used.'}
          {intelligence.sitrep_source === 'bedrock' && ' Summary text generated by Amazon Bedrock from authorised data.'}
        </p>
      </div>

      {isNoData ? (
        <EmptyState gaps={intelligence.data_freshness_and_gaps || []} />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-[#E2E8F0] bg-white p-3">
              <p className="text-xs font-semibold text-[#64748B]">Unassigned Incidents</p>
              <p className="mt-1 text-2xl font-extrabold text-[#10243A]">{(intelligence.unassigned_incidents || []).length}</p>
            </div>
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
              <p className="flex items-center gap-1 text-xs font-semibold text-amber-800">
                <Clock className="h-4 w-4" aria-hidden="true" /> Pending Acks
              </p>
              <p className="mt-1 text-2xl font-extrabold text-amber-900">{(intelligence.pending_acknowledgements || []).length}</p>
            </div>
            <div className="rounded-xl border border-red-200 bg-red-50 p-3">
              <p className="flex items-center gap-1 text-xs font-semibold text-red-800">
                <AlertTriangle className="h-4 w-4" aria-hidden="true" /> Shortage Signals
              </p>
              <p className="mt-1 text-2xl font-extrabold text-red-900">
                {Object.values(coverage).some((value) => value === 'unavailable') ? `${shortageTotal} (partial)` : shortageTotal}
              </p>
            </div>
            <div className="rounded-xl border border-[#E2E8F0] bg-white p-3">
              <p className="flex items-center gap-1 text-xs font-semibold text-[#64748B]">
                <Satellite className="h-4 w-4 text-[#0D9488]" aria-hidden="true" /> Satellite Estimates
              </p>
              <p className="mt-1 text-2xl font-extrabold text-[#10243A]">{satellite.count ?? 0}</p>
              <p className="text-[10px] text-[#64748B]">Estimates only — not confirmed ground truth</p>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {depts.map(([dept, info]) => (
              <div key={dept} className="rounded-xl border border-[#E2E8F0] bg-white p-3 text-xs">
                <div className="flex items-center justify-between font-bold capitalize text-[#10243A]">
                  <span>{dept.replace(/_/g, ' ')}</span>
                  <span className={info.status === 'connected' && !info.stale ? 'text-emerald-700' : 'text-amber-700'}>
                    {info.status === 'unavailable' ? 'unavailable' : info.freshness || info.status}
                  </span>
                </div>
                <p className="mt-1 text-[#64748B]">
                  {info.status === 'unavailable'
                    ? 'Module not connected — status and shortages unknown (not zero).'
                    : info.summary || 'No summary text supplied.'}
                </p>
                {info.generated_at && (
                  <p className="mt-1 text-[10px] text-[#64748B]">
                    Updated: <time dateTime={info.generated_at}>{formatTimestamp(info.generated_at)}</time>
                    {typeof info.age_minutes === 'number' ? ` (${info.age_minutes} min ago)` : ''}
                  </p>
                )}
              </div>
            ))}
          </div>

          <section className="rounded-xl border border-[#E2E8F0] bg-white p-4" aria-labelledby="admin-ai-priority-heading">
            <h3 id="admin-ai-priority-heading" className="text-sm font-bold text-[#10243A]">
              High-priority incidents (AI assessment with evidence)
            </h3>
            {highPriority.length === 0 ? (
              <p className="mt-2 text-xs text-[#64748B]">No incidents meet the configured high/critical thresholds.</p>
            ) : (
              <ul className="mt-2 space-y-2">
                {highPriority.slice(0, 10).map((item) => (
                  <li key={item.incident_id} className="rounded-lg border border-[#E2E8F0] p-3 text-xs">
                    <div className="flex flex-wrap items-center gap-2 font-semibold text-[#10243A]">
                      <span>{item.incident_id}</span>
                      <span className="rounded-full bg-red-100 px-2 py-0.5 text-red-900">
                        {item.priority_level} · {item.priority_score}/100
                      </span>
                      <span>{item.location}</span>
                      <Badge basis={item.verification_level} />
                      <span className="text-[#64748B]">Reported severity: {item.severity}</span>
                    </div>
                    <p className="mt-1 text-[#334155]">{item.explanation}</p>
                    {Array.isArray(item.negated_evidence_excluded) && item.negated_evidence_excluded.length > 0 && (
                      <p className="mt-1 text-[11px] text-[#64748B]">
                        Excluded negated claims: {item.negated_evidence_excluded.map((entry) => entry.term).join(', ')}
                      </p>
                    )}
                    <p className="mt-1 text-[10px] text-[#64748B]">
                      AI decision support only; final priority is decided by an authorised officer.
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="rounded-xl border border-[#E2E8F0] bg-white p-4" aria-labelledby="admin-ai-recommendations-heading">
            <h3 id="admin-ai-recommendations-heading" className="text-sm font-bold text-[#10243A]">
              Department recommendations (suggestions requiring officer review)
            </h3>
            <p className="mt-1 text-[11px] text-[#64748B]">
              AI never assigns departments, teams or resources automatically.
            </p>
            {recommendations.length === 0 ? (
              <p className="mt-2 text-xs text-[#64748B]">No department recommendations in the current data.</p>
            ) : (
              <ul className="mt-2 space-y-2">
                {recommendations.slice(0, 15).map((rec) => {
                  const suggested = rec.suggested_departments || [];
                  return (
                    <li key={rec.incident_id} className="rounded-lg border border-[#E2E8F0] p-3 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2 font-semibold text-[#10243A]">
                          <span>{rec.incident_id}</span>
                          <span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[10px] text-amber-900">
                            Suggestion only — requires officer review
                          </span>
                          <span className="text-[#64748B]">
                            Current assignment: {rec.current_assignment || 'Unassigned'}
                          </span>
                        </div>
                        {typeof onRequestAssignment === 'function' && !rec.current_assignment && !rec.insufficient_information && (
                          <button
                            type="button"
                            onClick={() => onRequestAssignment(rec)}
                            className="rounded-lg border border-[#10243A] px-2 py-1 text-[11px] font-semibold text-[#10243A] hover:bg-[#F1F5F9]"
                          >
                            Review assignment
                          </button>
                        )}
                        {typeof onRequestAssignment !== 'function' && assignmentUrl && !rec.current_assignment && !rec.insufficient_information && (
                          <a
                            href={assignmentUrl}
                            className="rounded-lg border border-[#10243A] px-2 py-1 text-[11px] font-semibold text-[#10243A] hover:bg-[#F1F5F9]"
                          >
                            Open assignment workflow
                          </a>
                        )}
                      </div>
                      <p className="mt-1">
                        Suggested departments:{' '}
                        {suggested.length ? suggested.map((dept) => dept.replace(/_/g, ' ')).join(', ') : 'insufficient information'}
                      </p>
                      <p className="mt-1 text-[#475569]">{rec.reasoning}</p>
                      {Array.isArray(rec.reasons) &&
                        rec.reasons.map((entry) => (
                          <ul key={entry.department} className="mt-1 list-disc pl-5 text-[11px] text-[#475569]">
                            {(entry.reasons || []).slice(0, 3).map((reason, index) => (
                              <li key={`${entry.department}-${index}`}>
                                <strong className="capitalize">{entry.department.replace(/_/g, ' ')}</strong>:{' '}
                                {reason.detail}
                                {reason.evidence ? ` (evidence: "${reason.evidence}")` : ''}
                              </li>
                            ))}
                          </ul>
                        ))}
                      {Array.isArray(rec.coordination_requirements) && rec.coordination_requirements.length > 0 && (
                        <p className="mt-1 text-[11px] text-[#475569]">
                          Coordination needed: {rec.coordination_requirements.map((c) => c.reason).join('; ')}
                        </p>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <div className="grid gap-3 lg:grid-cols-2">
            <section className="rounded-xl border border-[#E2E8F0] bg-white p-4 text-xs" aria-labelledby="admin-ai-monitoring-heading">
              <h3 id="admin-ai-monitoring-heading" className="text-sm font-bold text-[#10243A]">Response monitoring</h3>
              <p className="mt-2">
                Pending acknowledgements: {(intelligence.response_monitoring || {}).pending_acknowledgements_count ?? 0}
                {((intelligence.response_monitoring || {}).stale_pending_acknowledgements_count || 0) > 0
                  ? ` (stale: ${intelligence.response_monitoring.stale_pending_acknowledgements_count})`
                  : ''}
                ; delayed/overdue tasks: {(intelligence.response_monitoring || {}).delayed_or_overdue_tasks_count ?? 0}
                ; blocked tasks: {(intelligence.response_monitoring || {}).blocked_tasks_count ?? 0}
                ; unresolved incidents: {(intelligence.response_monitoring || {}).unresolved_incidents_count ?? 0}
                ; incomplete reports: {(intelligence.response_monitoring || {}).incomplete_reports_count ?? 0}.
              </p>
              {Array.isArray(intelligence.incomplete_reports) && intelligence.incomplete_reports.length > 0 && (
                <ul className="mt-2 list-disc space-y-1 pl-5 text-[11px] text-[#475569]">
                  {intelligence.incomplete_reports.slice(0, 5).map((item, index) => (
                    <li key={`${item.record_type}-${item.record_id}-${index}`}>
                      {item.record_type} {item.record_id}: missing{' '}
                      {[...(item.missing_fields || []), ...(item.invalid_fields || [])].join(', ') || 'fields'}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="rounded-xl border border-[#E2E8F0] bg-white p-4 text-xs" aria-labelledby="admin-ai-verification-heading">
              <h3 id="admin-ai-verification-heading" className="text-sm font-bold text-[#10243A]">Verification &amp; provenance</h3>
              <ul className="mt-2 space-y-1">
                <li>Reported incidents: {(verification.incidents_by_basis || {}).reported ?? verification.reported_incidents ?? 0}</li>
                <li>Officially confirmed: {(verification.incidents_by_basis || {}).officially_confirmed ?? verification.officially_confirmed_incidents ?? 0}</li>
                <li>Field verified: {(verification.incidents_by_basis || {}).field_verified ?? verification.field_verified_incidents ?? 0}</li>
                <li>AI-detected assessments: decision support only</li>
                <li>Satellite-estimated observations: {verification.satellite_estimated_observations ?? satellite.count ?? 0} (estimates only)</li>
              </ul>
            </section>
          </div>

          {(conflicts.length > 0 || duplicates.length > 0) && (
            <section className="rounded-xl border border-[#E2E8F0] bg-white p-4 text-xs" aria-labelledby="admin-ai-conflicts-heading">
              <h3 id="admin-ai-conflicts-heading" className="flex items-center gap-1 text-sm font-bold text-[#10243A]">
                <ShieldAlert className="h-4 w-4" aria-hidden="true" /> Conflicts &amp; duplicates requiring review
              </h3>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {conflicts.slice(0, 10).map((conflict, index) => (
                  <li key={`conflict-${index}`}>
                    <strong>{conflict.type}</strong>
                    {conflict.incident_id ? ` (${conflict.incident_id})` : ''}
                    {conflict.location ? ` at ${conflict.location}` : ''}: {conflict.note || 'review required'}
                  </li>
                ))}
                {duplicates.slice(0, 10).map((duplicate, index) => (
                  <li key={`duplicate-${index}`}>
                    <strong>{duplicate.type}</strong>
                    {duplicate.incident_id ? ` (${duplicate.incident_id})` : ''}
                    {duplicate.incident_ids ? ` (${duplicate.incident_ids.join(', ')})` : ''}:{' '}
                    {duplicate.note || 'duplicate notice'}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="rounded-xl border border-[#E2E8F0] bg-white p-4 text-xs" aria-labelledby="admin-ai-satellite-heading">
            <h3 id="admin-ai-satellite-heading" className="text-sm font-bold text-[#10243A]">
              Satellite estimates (Sentinel-2/1) — estimates only
            </h3>
            <p className="mt-1 text-[11px] text-[#64748B]">{satellite.disclaimer || 'Satellite observations are estimates only, not confirmed ground truth.'}</p>
            {Array.isArray(satellite.items) && satellite.items.length > 0 ? (
              <ul className="mt-2 space-y-1">
                {satellite.items.map((item, index) => (
                  <li key={`sat-${index}`} className="rounded border border-[#E2E8F0] p-2">
                    <strong>{item.sensor || 'Unknown sensor'}</strong> · confidence: {item.confidence || 'unknown'} ·{' '}
                    <Badge basis={item.basis || 'satellite_estimated'} />
                    {item.bbox_wgs84 ? ` · bbox: ${item.bbox_wgs84.join(', ')}` : ''}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-[#64748B]">No valid satellite estimates available.</p>
            )}
          </section>

          <DataGaps gaps={intelligence.data_freshness_and_gaps} />
        </>
      )}

      <AdminAiChat getToken={getToken} />
    </section>
  );
}
