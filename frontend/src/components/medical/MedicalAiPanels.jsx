import { AlertTriangle, ShieldCheck } from 'lucide-react';
import { formatDateTime } from '@/utils/format';

const SRC = {
  victim_reported: ['Victim-reported', 'bg-amber-100 text-amber-900'],
  system_recorded: ['System-recorded', 'bg-slate-200 text-slate-800'],
  medically_verified: ['Medically verified', 'bg-emerald-100 text-emerald-900'],
  ai_rule_flag: ['AI rule flag – review', 'bg-blue-100 text-blue-900'],
};
export const SourceTag = ({ source }) => {
  const [label, cls] = SRC[source] || [source, 'bg-slate-100 text-slate-700'];
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${cls}`}>{label}</span>;
};

const LEVEL = {
  urgent_review: ['Urgent review', 'bg-red-100 text-red-800'],
  priority_review: ['Priority review', 'bg-orange-100 text-orange-800'],
  routine_review: ['Routine review', 'bg-slate-100 text-slate-700'],
};
export const LevelBadge = ({ level }) => {
  const [label, cls] = LEVEL[level] || [level, 'bg-slate-100'];
  return <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${cls}`}>{label}</span>;
};

export const Stat = ({ label, value, hint, tone }) => (
  <div className="panel p-4">
    <p className="text-xs font-semibold text-[#64748B]">{label}</p>
    <p className={`mt-1 text-2xl font-bold ${tone || 'text-[#10243A]'}`}>{value ?? '—'}</p>
    {hint && <p className="mt-1 text-[11px] text-[#64748B]">{hint}</p>}
  </div>
);

export function Disclaimer({ text }) {
  return (
    <p className="flex items-start gap-2 rounded-lg border border-blue-200 bg-blue-50 p-3 text-xs text-blue-950">
      <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      {text || 'Decision support only. Flags are rule matches for human review, not diagnoses or triage. Medical professionals remain responsible.'}
    </p>
  );
}

export function OverviewStats({ s }) {
  const o = s.overview;
  const cap = s.capacity;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Stat label="Open flagged requests" value={o.open_flagged_requests} hint="Victim-reported, rule-flagged" />
      <Stat label="Urgent-review flags" value={o.by_review_level.urgent_review || 0} tone="text-red-700" hint={`${o.urgent_flags_awaiting_officer_review} awaiting officer review`} />
      <Stat label="No recorded medical action" value={o.pending_medical_acknowledgement} hint={`${o.delayed} past threshold`} tone={o.delayed ? 'text-red-700' : undefined} />
      <Stat label="Pending transfers" value={o.pending_transfers} hint={`${o.stalled_transfers} without recent update`} />
      <Stat label="Hospitals with fresh report" value={`${cap.hospitals.with_fresh_report}/${cap.hospitals.registered}`} hint={cap.hospitals.fresh_beds_available_reported == null ? 'Bed availability unknown' : `${cap.hospitals.fresh_beds_available_reported} beds reported (unverified)`} />
      <Stat label="Ambulances Available" value={cap.ambulances.registered ? cap.ambulances.available_fresh : null} hint={cap.ambulances.registered ? `${cap.ambulances.registered} registered (fresh status only)` : 'None registered'} />
      <Stat label="Resource shortages" value={cap.resources.registered ? cap.resources.shortages.length : null} hint={cap.resources.registered ? 'Recorded stock lines' : 'No stock recorded'} />
      <Stat label="Open coordination requests" value={o.open_coordination_requests} hint={`${s.coordination.awaiting_response} awaiting response`} />
    </div>
  );
}

export function Priorities({ items }) {
  return (
    <div className="panel p-4">
      <h2 className="panel-title">Coordination priorities — for officer review</h2>
      {!items.length ? <p className="mt-2 text-sm text-[#64748B]">Nothing needs attention based on current records.</p> : (
        <ol className="mt-2 space-y-2 text-sm">
          {items.slice(0, 10).map((p) => (
            <li key={p.rank} className="flex gap-2"><span className="font-bold text-[#2563EB]">{p.rank}.</span><span>{p.text}</span></li>
          ))}
        </ol>
      )}
    </div>
  );
}

export function GapList({ gaps, quality }) {
  return (
    <div className="panel p-4">
      <h2 className="panel-title">Potential gaps &amp; data quality</h2>
      {gaps.map((g, i) => (
        <p key={i} className="mt-2 flex gap-2 text-sm text-amber-900"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{g.text}</p>
      ))}
      {quality.map((q, i) => <p key={i} className="mt-2 text-xs text-[#64748B]">• {q}</p>)}
      {!gaps.length && !quality.length && <p className="mt-2 text-sm text-[#64748B]">No gaps or data issues detected.</p>}
    </div>
  );
}

export function RequestsTable({ rows, onOpen }) {
  if (!rows.length) return <p className="p-4 text-sm text-[#64748B]">No requests are currently flagged for medical review.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[46rem] text-left text-sm">
        <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
          <tr><th className="px-3 py-2">Reference</th><th className="px-3 py-2">Flag</th><th className="px-3 py-2">Why flagged (victim-reported)</th><th className="px-3 py-2">Medical action</th><th className="px-3 py-2">Age</th></tr>
        </thead>
        <tbody className="divide-y divide-[#E2E8F0]">
          {rows.map((r) => (
            <tr key={r.ref} className="align-top hover:bg-[#F4F7FA]/60">
              <td className="px-3 py-2 font-mono text-xs font-bold">
                {onOpen ? <button className="text-[#2563EB] hover:underline" onClick={() => onOpen(r.ref)}>{r.ref}</button> : r.ref}
                {r.possible_duplicate_of && <div className="font-sans text-[10px] font-normal text-amber-700">possible duplicate of {r.possible_duplicate_of}</div>}
              </td>
              <td className="px-3 py-2"><LevelBadge level={r.review_level} />{r.verification.clinically_verified && <div className="mt-1"><SourceTag source="medically_verified" /></div>}</td>
              <td className="px-3 py-2 text-xs">
                {r.reasoning.map((x) => <div key={x.rule_id}>{x.label}</div>)}
                {r.negated_terms.length > 0 && <div className="text-[#64748B]">Text denies: {r.negated_terms.join(', ')}</div>}
              </td>
              <td className="px-3 py-2 text-xs">
                {r.closed ? 'Closed' : r.medical_acknowledged ? 'Recorded' : <span className={r.delayed ? 'font-semibold text-red-700' : ''}>{r.delayed ? 'Delayed – none recorded' : 'None recorded'}</span>}
                {r.ambulance_dispatch_recorded && <div className="text-emerald-800">Ambulance dispatch recorded</div>}
              </td>
              <td className="px-3 py-2 text-xs text-[#64748B]">{Math.round(r.age_minutes)} min</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function DemandTable({ cells }) {
  if (!cells.length) return <p className="p-4 text-sm text-[#64748B]">No open demand.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
          <tr><th className="px-3 py-2">Area (approx. cell centre)</th><th className="px-3 py-2">Open</th><th className="px-3 py-2">Urgent</th><th className="px-3 py-2">Needs</th><th className="px-3 py-2">Nearest Available ambulance</th></tr>
        </thead>
        <tbody className="divide-y divide-[#E2E8F0]">
          {cells.map((c) => (
            <tr key={c.cell.cell_id}>
              <td className="px-3 py-2 font-mono text-xs">{c.cell.lat.toFixed(3)}, {c.cell.lon.toFixed(3)}</td>
              <td className="px-3 py-2">{c.open_requests}</td>
              <td className="px-3 py-2 font-semibold text-red-700">{c.urgent_review}</td>
              <td className="px-3 py-2 text-xs">{Object.entries(c.categories).map(([k, v]) => `${k.replace('_', ' ')} (${v})`).join(', ')}</td>
              <td className="px-3 py-2 text-xs">{c.nearest_available_ambulance ? `${c.nearest_available_ambulance.callsign} · ${c.nearest_available_ambulance.straight_line_km} km straight-line` : 'Unknown'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ReportBox({ text, generatedAt }) {
  return (
    <div className="panel p-4">
      <h2 className="panel-title">AI situation report</h2>
      <p className="text-[11px] text-[#64748B]">Generated {formatDateTime(generatedAt)} · deterministic summary of recorded data</p>
      <pre className="mt-3 whitespace-pre-wrap font-sans text-sm text-[#334155]">{text}</pre>
    </div>
  );
}
