import { useCallback, useEffect, useRef, useState } from 'react';
import { ShieldAlert, Route, DoorOpen, AlertTriangle, Clock, Sparkles, RefreshCw } from 'lucide-react';
import { fetchSecurityAiSummary } from '../../services/securityAi.js';

const PRIORITY_STYLE = {
  Critical: 'bg-red-100 text-red-800', High: 'bg-orange-100 text-orange-800',
  Medium: 'bg-amber-100 text-amber-800', Low: 'bg-slate-100 text-slate-700',
};
const VERIFY_LABEL = { victim_reported: 'Victim-reported (unverified)', officially_confirmed: 'Officially confirmed', field_verified: 'Field-verified' };
const BASIS_LABEL = { victim_reported: 'Victim-reported', ai_detected: 'AI-detected', satellite_estimate: 'Satellite estimate',
  officially_confirmed: 'Officially confirmed', field_verified: 'Field-verified', department_reported: 'Department-reported',
  operational_record: 'Operational record', source_flag: 'Source-flagged' };

const fmt = (iso) => { if (!iso) return 'Unknown time'; const d = new Date(iso); return Number.isNaN(d.getTime()) ? 'Unknown time' : d.toLocaleString(); };
const list = (v) => (Array.isArray(v) ? v : []);
const Badge = ({ children, className = '' }) => <span className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-semibold ${className}`}>{children}</span>;
const Basis = ({ b }) => (b ? <Badge className="bg-slate-100 text-slate-700">{BASIS_LABEL[b] || b}</Badge> : null);

function Section({ title, items, empty, render }) {
  const arr = list(items);
  return (
    <section className="rounded-xl border border-[#E2E8F0] bg-white p-4" aria-label={title}>
      <h3 className="text-sm font-bold text-[#10243A]">{title} <span className="font-normal text-[#64748B]">({arr.length})</span></h3>
      {arr.length === 0 ? <p className="mt-1 text-sm text-[#64748B]">{empty}</p>
        : <ul className="mt-2 space-y-2 text-sm text-[#334155]">{arr.map((x, i) => <li key={i} className="rounded border border-[#E2E8F0] p-2">{render(x)}</li>)}</ul>}
    </section>
  );
}

function IncidentRow({ inc }) {
  const [open, setOpen] = useState(false);
  const id = `inc-${inc.incident_id}`;
  return (
    <li className="rounded-lg border border-[#E2E8F0] p-3">
      <button type="button" className="flex w-full items-start justify-between gap-2 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]"
        aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>
        <span>
          <span className="font-semibold text-[#10243A]">{inc.incident_id}</span>{' '}
          <Badge className={PRIORITY_STYLE[inc.priority] || PRIORITY_STYLE.Low}>{inc.priority} priority</Badge>{' '}
          <Badge className="bg-blue-50 text-blue-800">{VERIFY_LABEL[inc.verification_state] || inc.verification_state}</Badge>
          {inc.stale && <> <Badge className="bg-amber-50 text-amber-800">Stale</Badge></>}
          {inc.unacknowledged_overdue && <> <Badge className="bg-red-50 text-red-800">Unacknowledged</Badge></>}
          {inc.possible_duplicate_of && <> <Badge className="bg-slate-100 text-slate-700">Possible duplicate of {inc.possible_duplicate_of}</Badge></>}
          <span className="mt-1 block text-sm text-[#334155]">{inc.location} · {fmt(inc.timestamp)} · {inc.status}</span>
        </span>
        <span aria-hidden="true" className="text-xs text-[#64748B]">{open ? 'Hide' : 'Details'}</span>
      </button>
      {open && (
        <div id={id} className="mt-2 space-y-1 text-xs text-[#475569]">
          <p><strong>Categories (AI-detected):</strong> {list(inc.categories).join(', ') || 'none'}</p>
          {list(inc.negated_categories).length > 0 && <p><strong>Reported as absent/resolved:</strong> {inc.negated_categories.join(', ')}</p>}
          <p><strong>Priority basis:</strong> {list(inc.priority_basis).join('; ')}</p>
          {list(inc.satellite_observations).map((s, i) => (
            <p key={i}>Satellite estimate ({s.sensor || 'sensor n/a'}, confidence {s.confidence ?? 'unknown'}{s.uncertain ? ', uncertain' : ''}): {s.note} <em>Not a confirmed ground condition.</em></p>
          ))}
        </div>
      )}
    </li>
  );
}

export function SecurityAIPanel({ apiBaseUrl, getAuthToken, fetchImpl }) {
  const [state, setState] = useState({ status: 'loading', data: null, error: null });
  const ctl = useRef(null);

  const load = useCallback(async () => {
    ctl.current?.abort();
    const c = new AbortController(); ctl.current = c;
    setState((s) => ({ ...s, status: 'loading', error: null }));
    try {
      const data = await fetchSecurityAiSummary({ apiBaseUrl, getAuthToken, signal: c.signal, fetchImpl });
      if (!c.signal.aborted) setState({ status: 'ready', data, error: null });
    } catch (e) {
      if (e?.name !== 'AbortError' && !c.signal.aborted) setState({ status: 'error', data: null, error: e.message || 'Request failed' });
    }
  }, [apiBaseUrl, getAuthToken, fetchImpl]);

  useEffect(() => { load(); return () => ctl.current?.abort(); }, [load]);

  const { status, data, error } = state;
  const header = (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="flex items-center gap-2 text-base font-bold text-[#10243A]"><ShieldAlert className="h-5 w-5" aria-hidden="true" /> Security AI</h2>
      <button type="button" onClick={load} disabled={status === 'loading'}
        className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] px-2 py-1 text-xs font-semibold text-[#10243A] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] disabled:opacity-50">
        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Refresh
      </button>
    </div>
  );

  if (status === 'loading' && !data) {
    return <div className="rounded-xl border border-[#E2E8F0] bg-white p-4" role="status" aria-live="polite">{header}<p className="mt-2 text-sm text-[#64748B]">Loading Security AI intelligence…</p></div>;
  }
  if (status === 'error') {
    return <div className="rounded-xl border border-red-200 bg-red-50 p-4" role="alert">{header}<p className="mt-2 text-sm text-red-800">{error}</p></div>;
  }
  const d = data;
  const sources = Object.entries(d.sources || {});
  const live = d.input_source === 'aegis_backend';
  return (
    <section className="space-y-4" aria-label="Security AI intelligence">
      <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel">
        {header}
        <p className="mt-2 flex flex-wrap items-center gap-2 text-xs">
          <Badge className="bg-violet-100 text-violet-800"><Sparkles className="mr-1 inline h-3 w-3" aria-hidden="true" />AI-generated</Badge>
          <Badge className={live ? 'bg-green-100 text-green-800' : 'bg-amber-100 text-amber-800'}>{live ? 'Live AEGIS data' : 'Not live data'}</Badge>
          <span className="text-[#64748B]">Generated {fmt(d.generated_at)} · report by {d.sitrep_source === 'bedrock' ? 'Amazon Bedrock' : 'rule-based engine'}</span>
        </p>
        <p className="mt-2 text-sm text-[#334155]">{d.situation_report}</p>
        {d.sitrep_note && <p className="mt-1 text-xs text-amber-800">{d.sitrep_note}</p>}
        <p className="mt-2 text-[11px] text-[#64748B]">{d.disclaimer}</p>
        {sources.some(([, s]) => s.status === 'not_configured' || s.status === 'error') && (
          <ul className="mt-2 text-xs text-amber-800" aria-label="Data source warnings">
            {sources.filter(([, s]) => s.status === 'not_configured' || s.status === 'error').map(([k, s]) => (
              <li key={k}>Source “{k}”: {s.status === 'error' ? `error (${s.detail})` : 'not connected'} — analysis may be incomplete.</li>))}
          </ul>
        )}
      </div>

      <div className="grid gap-3 sm:grid-cols-4">
        <Stat icon={<Route className="h-4 w-4 text-[#DC2626]" aria-hidden="true" />} label="Reported road blockages" n={list(d.reported_road_blockages).length} />
        <Stat icon={<DoorOpen className="h-4 w-4 text-[#2563EB]" aria-hidden="true" />} label="Evacuation-assistance reports" n={list(d.evacuation_requirements).length} />
        <Stat icon={<AlertTriangle className="h-4 w-4" aria-hidden="true" />} label="Conflicts / outdated alerts" n={list(d.conflicting_or_outdated_alerts).length} warn />
        <Stat icon={<Clock className="h-4 w-4" aria-hidden="true" />} label="Delayed / unacknowledged" n={list(d.delayed_requests).length} warn />
      </div>

      <section className="rounded-xl border border-[#E2E8F0] bg-white p-4" aria-label="Incidents">
        <h3 className="text-sm font-bold text-[#10243A]">Incidents ({list(d.incident_summaries).length}; {d.pending_and_unresolved ?? 0} not closed)</h3>
        {list(d.incident_summaries).length === 0
          ? <p className="mt-1 text-sm text-[#64748B]">No incident records were returned. This does not indicate that conditions are safe.</p>
          : <ul className="mt-2 space-y-2">{d.incident_summaries.map((i) => <IncidentRow key={i.incident_id} inc={i} />)}</ul>}
      </section>

      <Section title="Evacuation concerns" items={d.evacuation_requirements} empty="No evacuation-assistance reports."
        render={(e) => <><strong>{e.incident_id}</strong> · {e.location} <Basis b={e.basis} /> <Badge className="bg-slate-100 text-slate-700">Official order: {String(e.official_evacuation_order_status).replaceAll('_', ' ')}</Badge><br />{e.note}</>} />
      <Section title="Road accessibility and reported hazards" items={[...list(d.reported_road_blockages), ...list(d.potentially_unsafe_areas)]} empty="No reported blockages or hazards."
        render={(x) => <><strong>{x.incident_id}</strong> · {x.location} · {x.type || list(x.hazards).join(', ')} <Basis b={x.basis} /> {x.description && <><br />{x.description}</>}</>} />
      <Section title="Delayed and unacknowledged" items={d.delayed_requests} empty="None detected."
        render={(x) => <>{x.type.replaceAll('_', ' ')} · {x.incident_id || x.task_id} · {x.reason || x.status}{x.age_minutes ? ` · ${x.age_minutes} min` : ''} <Basis b={x.basis} /></>} />
      <Section title="Conflicting or outdated information" items={d.conflicting_or_outdated_alerts} empty="None detected."
        render={(x) => <><strong>{x.type.replaceAll('_', ' ')}</strong> <Basis b={x.basis} /><br />{x.detail}</>} />
      <Section title="Needs field verification" items={d.field_verification_requirements} empty="None flagged."
        render={(x) => <><strong>{x.incident_id}</strong> · {x.priority} · {x.location}<br />{list(x.reasons).map((r) => r.replaceAll('_', ' ')).join('; ')}</>} />
      <Section title="Cross-department alerts" items={[...list(d.cross_department_requests), ...list(d.cross_department_assistance)]} empty="None."
        render={(x) => <>{x.from_department || x.department}: {x.request || x.reason} <Basis b={x.basis} /></>} />
      {list(d.data_quality).length > 0 && (
        <Section title="Data-quality notes" items={d.data_quality} empty="" render={(x) => <>{x.source}: {x.issue}{x.id ? ` (${x.id})` : ''}{x.count ? ` ×${x.count}` : ''}</>} />
      )}
    </section>
  );
}

function Stat({ icon, label, n, warn }) {
  return (
    <div className={`rounded-xl border p-3 ${warn ? 'border-amber-200 bg-amber-50' : 'border-[#E2E8F0] bg-white'}`}>
      <p className="flex items-center gap-1.5 text-xs font-semibold text-[#64748B]">{icon} {label}</p>
      <p className="mt-1 text-2xl font-extrabold text-[#10243A]">{n}</p>
    </div>
  );
}

export default SecurityAIPanel;
