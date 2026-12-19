import { useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { PageTitle, Spinner, EmptyState } from '@/components/common/Feedback';
import { useAuth } from '@/context/AuthContext';
import { medicalService as api } from '@/services/medicalService';
import { useMedicalData } from '@/hooks/useMedicalAi';
import { formatDateTime } from '@/utils/format';
import {
  Disclaimer, GapList, OverviewStats, Priorities, ReportBox, RequestsTable, DemandTable, SourceTag, LevelBadge,
} from '@/components/medical/MedicalAiPanels';

const REGISTRY = ['Medical Department Head', 'Hospital Coordinator'];
const OPERATIONAL = [...REGISTRY, 'Medical Staff'];
const useCan = (roles) => { const { user } = useAuth(); return roles.includes(user?.departmentRole); };

const Refresh = ({ onClick, loading }) => (
  <Button variant="outline" onClick={onClick} loading={loading}>{!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}Refresh</Button>
);

/* ---------------------------------------------------------------- AI dashboard */
export function MedicalAiDashboard() {
  const ov = useMedicalData(api.overview);
  const rq = useMedicalData(() => api.requests(false));
  const dm = useMedicalData(api.demand);
  const [detail, setDetail] = useState(null);
  const [detailErr, setDetailErr] = useState('');
  const canReview = useCan(OPERATIONAL);
  const s = ov.data?.summary;
  const reload = () => { ov.reload(); rq.reload(); dm.reload(); };

  const open = async (ref) => {
    setDetailErr('');
    try { setDetail((await api.requestDetail(ref)).request); } catch (e) { setDetailErr(e.message); }
  };
  const review = async (decision, clinically_verified = false) => {
    try { await api.review(detail.ref, { decision, clinically_verified }); await open(detail.ref); rq.reload(); }
    catch (e) { setDetailErr(e.message); }
  };

  return (
    <div className="space-y-4">
      <PageTitle title="Medical AI Overview"><Refresh onClick={reload} loading={ov.loading} /></PageTitle>
      <Disclaimer text={s?.disclaimer} />
      {ov.error && <Alert variant="error" title="Could not load Medical AI">{ov.error}</Alert>}
      {!s && ov.loading && <Spinner label="Analysing recorded data…" />}
      {s && (
        <>
          <p className="text-xs text-[#64748B]">
            Updated {formatDateTime(s.generated_at)} · rules v{s.rules.version} — {s.rules.approval_status}
          </p>
          <OverviewStats s={s} />
          <div className="grid gap-4 lg:grid-cols-2">
            <Priorities items={s.priorities} />
            <GapList gaps={s.capacity.gaps} quality={s.data_quality} />
          </div>
          <div className="panel overflow-hidden">
            <h2 className="panel-title p-4 pb-0">Flagged requests <span className="text-xs font-normal text-[#64748B]">(location and free text hidden; open a request for detail — access is logged)</span></h2>
            <RequestsTable rows={(rq.data?.requests || []).filter((r) => !r.closed)} onOpen={open} />
          </div>
          {detailErr && <Alert variant="error" title="Detail unavailable">{detailErr}</Alert>}
          {detail && (
            <div className="panel space-y-2 p-4 text-sm">
              <div className="flex items-center justify-between">
                <h2 className="panel-title">{detail.ref} <LevelBadge level={detail.review_level} /></h2>
                <button className="text-xs text-[#64748B] hover:underline" onClick={() => setDetail(null)}>Close</button>
              </div>
              <p><SourceTag source="victim_reported" /> <span className="ml-1">{detail.detail.victim_text}</span></p>
              <p className="text-xs text-[#64748B]">Address: {detail.detail.address || 'not given'} · {detail.detail.latitude}, {detail.detail.longitude} · status as recorded: {detail.detail.status_as_recorded}</p>
              <ul className="list-disc pl-5 text-xs">
                {detail.reasoning.map((r) => <li key={r.rule_id}><b>{r.label}</b> — {r.rationale} {r.victim_text_excerpt && <i>“…{r.victim_text_excerpt}…”</i>}</li>)}
              </ul>
              <p className="text-xs">Officer review: {detail.verification.officer_review || 'none yet'} · Clinically verified: {detail.verification.clinically_verified ? 'yes (reviewer-asserted)' : 'no'}</p>
              {canReview && (
                <div className="flex flex-wrap gap-2">
                  <Button variant="outline" onClick={() => review('confirm_flag')}>Confirm flag</Button>
                  <Button variant="outline" onClick={() => review('confirm_flag', true)}>Confirm + clinically verified</Button>
                  <Button variant="outline" onClick={() => review('needs_more_information')}>Needs more info</Button>
                  <Button variant="outline" onClick={() => review('dismiss_flag')}>Dismiss flag</Button>
                </div>
              )}
            </div>
          )}
          <div className="panel overflow-hidden">
            <h2 className="panel-title p-4 pb-0">Location-wise demand</h2>
            <DemandTable cells={dm.data?.demand.cells || []} />
          </div>
          <div className="panel p-4 text-xs text-[#64748B]">
            <h2 className="panel-title">Cross-department inputs</h2>
            {Object.entries(s.cross_department_inputs).filter(([, v]) => v.note).map(([k, v]) => <p key={k}>• {k.replace('_', ' ')}: {v.note}</p>)}
          </div>
        </>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- situation report */
export function MedSituationReport() {
  const rp = useMedicalData(api.report, { intervalMs: 60000 });
  const hist = useMedicalData(api.reports, { intervalMs: 0 });
  return (
    <div className="space-y-4">
      <PageTitle title="Situation Report"><Refresh onClick={() => { rp.reload(); hist.reload(); }} loading={rp.loading} /></PageTitle>
      <Disclaimer text={rp.data?.disclaimer} />
      {rp.error && <Alert variant="error" title="Could not load report">{rp.error}</Alert>}
      {rp.data && <ReportBox text={rp.data.report} generatedAt={rp.data.generated_at} />}
      <div className="panel p-4">
        <h2 className="panel-title">Earlier reports (saved when data changed)</h2>
        {(hist.data?.reports || []).slice(0, 5).map((r) => (
          <details key={r.snapshot_id} className="mt-2 text-sm">
            <summary className="cursor-pointer">{formatDateTime(r.generated_at)} · {r.trigger}</summary>
            <pre className="mt-2 whitespace-pre-wrap font-sans text-xs text-[#334155]">{r.report_text}</pre>
          </details>
        ))}
        {!(hist.data?.reports || []).length && <p className="mt-2 text-sm text-[#64748B]">None yet.</p>}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- generic registry page */
function Field({ f, value, onChange, options }) {
  const cls = 'mt-1 w-full rounded-lg border border-[#CBD5E1] px-2 py-1.5 text-sm';
  const opts = f.options || options || [];
  return (
    <label className="text-xs font-semibold text-[#334155]">
      {f.label}{f.required && ' *'}
      {opts.length ? (
        <select className={cls} value={value ?? ''} onChange={(e) => onChange(e.target.value)} required={f.required}>
          <option value="">{f.required ? 'Select…' : '—'}</option>
          {opts.map((o) => <option key={o.value ?? o} value={o.value ?? o}>{o.label ?? o}</option>)}
        </select>
      ) : f.type === 'checkbox' ? (
        <input type="checkbox" className="ml-2" checked={!!value} onChange={(e) => onChange(e.target.checked)} />
      ) : (
        <input className={cls} type={f.type || 'text'} step={f.type === 'number' ? 'any' : undefined} min={f.type === 'number' ? 0 : undefined}
          value={value ?? ''} onChange={(e) => onChange(e.target.value)} required={f.required} />
      )}
    </label>
  );
}

function RegistryPage({ title, intro, loader, pick, columns, fields, create, canWrite, rowAction, remoteOptions }) {
  const { data, error, loading, reload } = useMedicalData(loader);
  const opt = useMedicalData(remoteOptions?.loader || (async () => ({})), { intervalMs: 0 });
  const [form, setForm] = useState({});
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const rows = data ? pick(data) : [];

  const submit = async (e) => {
    e.preventDefault(); setErr(''); setMsg('');
    const body = {};
    fields.forEach((f) => {
      let v = form[f.name];
      if (v === '' || v === undefined) return;
      if (f.type === 'number') v = Number(v);
      body[f.name] = v;
    });
    try { await create(body, form); setForm({}); setMsg('Saved.'); reload(); } catch (x) { setErr(x.message); }
  };

  return (
    <div className="space-y-4">
      <PageTitle title={title}><Refresh onClick={reload} loading={loading} /></PageTitle>
      {intro && <p className="text-sm text-[#64748B]">{intro}</p>}
      {error && <Alert variant="error" title="Could not load">{error}</Alert>}
      {canWrite && create && (
        <form onSubmit={submit} className="panel grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3">
          {fields.map((f) => (
            <Field key={f.name} f={f} value={form[f.name]} onChange={(v) => setForm((p) => ({ ...p, [f.name]: v }))}
              options={f.name === remoteOptions?.field ? remoteOptions.map(opt.data) : undefined} />
          ))}
          <div className="flex items-end gap-3"><Button type="submit">Save</Button>{msg && <span className="text-xs text-emerald-700">{msg}</span>}</div>
          {err && <div className="sm:col-span-2 lg:col-span-3"><Alert variant="error" title="Not saved">{err}</Alert></div>}
        </form>
      )}
      {!canWrite && <p className="text-xs text-[#64748B]">Read-only for your role.</p>}
      <div className="panel overflow-hidden">
        {loading && !data ? <div className="p-6"><Spinner /></div> : rows.length === 0 ? (
          <EmptyState title="No records yet">Nothing has been recorded. No placeholder data is shown.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
                <tr>{columns.map((c) => <th key={c.label} className="px-3 py-2">{c.label}</th>)}{rowAction && canWrite && <th className="px-3 py-2">Change status</th>}</tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {rows.map((r, i) => (
                  <tr key={r.hospital_id || r.ambulance_id || r.resource_id || r.transfer_id || r.update_id || r.request_id || i}>
                    {columns.map((c) => <td key={c.label} className="px-3 py-2 text-xs">{c.render ? c.render(r) : (r[c.key] ?? '—')}</td>)}
                    {rowAction && canWrite && (
                      <td className="px-3 py-2">
                        <select className="rounded border border-[#CBD5E1] px-1 py-1 text-xs" value="" onChange={async (e) => { if (e.target.value) { try { await rowAction.apply(r, e.target.value); reload(); } catch (x) { setErr(x.message); } } }}>
                          <option value="">…</option>{rowAction.options.map((o) => <option key={o}>{o}</option>)}
                        </select>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

const t = (v) => (v ? formatDateTime(v) : '—');
const hospitalOptions = { field: 'hospital_id', loader: api.hospitals, map: (d) => (d?.hospitals || []).map((h) => ({ value: h.hospital_id, label: h.name })) };

export const MedHospitals = () => (
  <RegistryPage title="Hospital Management" loader={api.hospitals} pick={(d) => d.hospitals} canWrite={useCan(REGISTRY)}
    intro="Hospitals you register here are the only ones the AI considers. Nothing is pre-filled."
    columns={[{ label: 'Name', key: 'name' }, { label: 'Type', key: 'hospital_type' }, { label: 'District', key: 'district' }, { label: 'Total beds', key: 'total_beds' }, { label: 'ICU beds', key: 'icu_beds' }, { label: 'Verified', render: (r) => (r.verified ? 'Yes' : 'No') }]}
    fields={[{ name: 'name', label: 'Hospital name', required: true }, { name: 'hospital_type', label: 'Type', options: ['Government', 'Private', 'Other'] }, { name: 'district', label: 'District' }, { name: 'address', label: 'Address' }, { name: 'latitude', label: 'Latitude', type: 'number' }, { name: 'longitude', label: 'Longitude', type: 'number' }, { name: 'contact_phone', label: 'Contact phone' }, { name: 'total_beds', label: 'Total beds', type: 'number' }, { name: 'icu_beds', label: 'ICU beds', type: 'number' }]}
    create={(b) => api.addHospital(b)} />
);

export const MedHospitalAvailability = () => (
  <RegistryPage title="Hospital Availability" loader={api.availability} pick={(d) => d.availability} canWrite={useCan(REGISTRY)}
    intro="Latest availability report per hospital. Reports older than the freshness limit are treated as outdated by the AI."
    remoteOptions={hospitalOptions}
    columns={[{ label: 'Hospital', key: 'name' }, { label: 'Status', key: 'status' }, { label: 'Beds', key: 'beds_available' }, { label: 'ICU', key: 'icu_available' }, { label: 'Ventilators', key: 'ventilators_available' }, { label: 'Reported', render: (r) => t(r.reported_at) }, { label: 'Source', render: (r) => <SourceTag source={r.verified ? 'medically_verified' : 'system_recorded'} /> }]}
    fields={[{ name: 'hospital_id', label: 'Hospital', required: true }, { name: 'status', label: 'Status', required: true, options: ['Available', 'Limited', 'Full', 'Unavailable'] }, { name: 'beds_available', label: 'Beds available', type: 'number' }, { name: 'icu_available', label: 'ICU available', type: 'number' }, { name: 'ventilators_available', label: 'Ventilators', type: 'number' }, { name: 'verified', label: 'Verified by me', type: 'checkbox' }]}
    create={(b) => { const { hospital_id, ...rest } = b; return api.reportAvailability(hospital_id, rest); }} />
);

const AMB = ['Available', 'Assigned', 'On Duty', 'Returning', 'Under Maintenance', 'Unavailable'];
export const MedAmbulances = () => (
  <RegistryPage title="Ambulance Management" loader={api.ambulances} pick={(d) => d.ambulances} canWrite={useCan(REGISTRY)}
    intro="Status shown is what was last recorded here; the AI ignores Available status older than the freshness limit."
    columns={[{ label: 'Call sign', key: 'callsign' }, { label: 'Type', key: 'vehicle_type' }, { label: 'Status', key: 'status' }, { label: 'Status recorded', render: (r) => t(r.status_reported_at) }]}
    fields={[{ name: 'callsign', label: 'Call sign', required: true }, { name: 'vehicle_type', label: 'Type', options: ['BLS', 'ALS', 'Neonatal', 'Patient Transport', 'Mobile Medical Unit', 'Other'] }, { name: 'status', label: 'Status', options: AMB }, { name: 'latitude', label: 'Latitude', type: 'number' }, { name: 'longitude', label: 'Longitude', type: 'number' }]}
    create={(b) => api.addAmbulance(b)} rowAction={{ options: AMB, apply: (r, s) => api.setAmbulanceStatus(r.ambulance_id, s) }} />
);

export const MedResources = () => (
  <RegistryPage title="Medical Resources" loader={api.resources} pick={(d) => d.resources} canWrite={useCan(REGISTRY)}
    intro="Only stock recorded here is used. Items under their minimum, or at zero, are listed as shortages."
    columns={[{ label: 'Item', key: 'name' }, { label: 'Category', key: 'category' }, { label: 'Available', render: (r) => `${r.quantity_available} ${r.unit}` }, { label: 'Minimum', key: 'minimum_required' }, { label: 'Updated', render: (r) => t(r.reported_at) }]}
    fields={[{ name: 'name', label: 'Item', required: true }, { name: 'category', label: 'Category', options: ['Medicine', 'First aid', 'Consumable', 'PPE', 'Oxygen', 'Equipment', 'Stretcher', 'Transport gear', 'Other'] }, { name: 'unit', label: 'Unit' }, { name: 'quantity_available', label: 'Quantity available', type: 'number', required: true }, { name: 'minimum_required', label: 'Minimum required', type: 'number' }, { name: 'location_label', label: 'Location' }]}
    create={(b) => api.addResource(b)} />
);

const TR = ['Requested', 'Accepted', 'Ambulance Assigned', 'In Transit', 'Arrived', 'Completed', 'Cancelled'];
export const MedTransfers = () => (
  <RegistryPage title="Patient Transfers" loader={api.transfers} pick={(d) => d.transfers} canWrite={useCan(OPERATIONAL)}
    intro="Use an opaque patient reference (e.g. PT-17). Do not enter patient names."
    columns={[{ label: 'Transfer', key: 'transfer_id' }, { label: 'Patient ref', key: 'patient_ref' }, { label: 'From', key: 'from_label' }, { label: 'To', key: 'to_label' }, { label: 'Status', key: 'status' }, { label: 'Updated', render: (r) => t(r.updated_at) }]}
    fields={[{ name: 'patient_ref', label: 'Patient reference (no names)', required: true }, { name: 'request_ref', label: 'Related request ID' }, { name: 'from_label', label: 'From' }, { name: 'to_label', label: 'To' }]}
    create={(b) => api.addTransfer(b)} rowAction={{ options: TR, apply: (r, s) => api.setTransferStatus(r.transfer_id, s) }} />
);

export const MedFieldUpdates = () => (
  <RegistryPage title="Field Updates" loader={api.fieldUpdates} pick={(d) => d.updates} canWrite={useCan(OPERATIONAL)}
    intro="Recording an update against a request is what the AI counts as medical action on it. Record a dispatch only when it actually happened."
    columns={[{ label: 'Request', key: 'request_ref' }, { label: 'Type', key: 'update_type' }, { label: 'Team', key: 'team_label' }, { label: 'Note', key: 'note' }, { label: 'Time', render: (r) => t(r.created_at) }]}
    fields={[{ name: 'request_ref', label: 'Request ID' }, { name: 'update_type', label: 'Update type', required: true, options: ['acknowledged', 'operation_started', 'care_provided', 'ambulance_dispatched', 'transfer_requested', 'camp_established', 'blocked', 'completed', 'other'] }, { name: 'team_label', label: 'Team' }, { name: 'note', label: 'Note' }]}
    create={(b) => api.addFieldUpdate(b)} />
);

export const MedCoordination = () => (
  <RegistryPage title="Cross-Department Requests" loader={api.coordination} pick={(d) => d.requests} canWrite={useCan(OPERATIONAL)}
    intro="Requests to Rescue, Food & Resources and Security. AI suggestions appear on the overview; only you can send a request."
    columns={[{ label: 'To', key: 'to_department' }, { label: 'Need', key: 'need_type' }, { label: 'Related', key: 'related_request_ref' }, { label: 'Priority', key: 'priority' }, { label: 'Status', key: 'status' }, { label: 'Created', render: (r) => t(r.created_at) }]}
    fields={[{ name: 'to_department', label: 'Department', required: true, options: ['Rescue', 'Food & Resources', 'Security'] }, { name: 'need_type', label: 'Need', required: true }, { name: 'related_request_ref', label: 'Related request ID' }, { name: 'priority', label: 'Priority', options: ['Normal', 'Urgent'] }, { name: 'details', label: 'Details' }]}
    create={(b) => api.addCoordination(b)} rowAction={{ options: ['Open', 'Acknowledged', 'In Progress', 'Completed', 'Declined', 'Cancelled'], apply: (r, s) => api.setCoordinationStatus(r.request_id, s) }} />
);
