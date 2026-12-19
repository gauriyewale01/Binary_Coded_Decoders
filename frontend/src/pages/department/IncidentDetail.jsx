import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { Alert } from '@/components/common/Alert';
import { Button } from '@/components/ui/button';
import { PageTitle, Spinner } from '@/components/common/Feedback';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { IncidentMap } from '@/components/map/IncidentMap';
import { StatusTimeline } from '@/pages/citizen/IncidentDetail';
import { useIncidents } from '@/hooks/useIncidents';
import { incidentService } from '@/services/incidentService';
import { STATUSES } from '@/utils/constants';
import { formatCoord, formatDateTime } from '@/utils/format';

export default function DepartmentIncidentDetail() {
  const { id } = useParams();
  const { incidents, loading, error, reload } = useIncidents();
  const incident = incidents.find((i) => i.incident_id === id);
  const [next, setNext] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  useEffect(() => { if (incident) { const map = { New: 'reported', 'Under Verification': 'under_review', Assigned: 'response_assigned', Resolved: 'resolved' }; setNext(map[incident.status] || incident.status); } }, [incident]);

  const update = async () => {
    setBusy(true); setMsg(null);
    try { await incidentService.updateStatus(id, next); setMsg({ type: 'success', text: 'Status updated.' }); await reload(); }
    catch (e) { setMsg({ type: 'error', text: `Status was not changed. ${e.message}` }); }
    finally { setBusy(false); }
  };

  return (
    <>
      <Link to="/department/incidents" className="mb-3 inline-flex items-center gap-1.5 text-sm font-semibold underline"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Back to incidents</Link>
      {loading ? <Spinner /> : error ? <Alert variant="error" title="Could not load incident">{error}</Alert>
        : !incident ? <Alert variant="warning" title="Incident not found">No incident with ID {id}.</Alert> : (
          <>
            <PageTitle title={`Incident ${incident.incident_id}`}><StatusBadge value={incident.status} /></PageTitle>
            <div className="grid gap-6 lg:grid-cols-2">
              <div className="space-y-6">
                <div className="panel space-y-4 p-5">
                  <StatusTimeline status={incident.status} />
                  <dl className="grid gap-4 text-sm sm:grid-cols-2">
                    <div><dt className="text-slate-600">Hazard</dt><dd><HazardLabel value={incident.hazard_type} /></dd></div>
                    <div><dt className="text-slate-600">Severity</dt><dd className="mt-0.5"><SeverityBadge value={incident.severity} /></dd></div>
                    <div><dt className="text-slate-600">Reported</dt><dd className="font-medium">{formatDateTime(incident.created_at)}</dd></div>
                    <div><dt className="text-slate-600">Coordinates</dt><dd className="font-medium">{formatCoord(incident.latitude)}, {formatCoord(incident.longitude)}</dd></div>
                  </dl>
                  <div><p className="text-sm text-slate-600">Description</p><p className="mt-1 whitespace-pre-wrap">{incident.description}</p></div>
                </div>
                <section className="panel p-5" aria-labelledby="upd"><h2 id="upd" className="panel-title">Update status</h2>
                  {msg && <Alert variant={msg.type} className="mt-3">{msg.text}</Alert>}
                  <div className="mt-3 flex flex-wrap items-end gap-3">
                    <label className="text-sm font-semibold">New status
                      <select value={next} onChange={(e) => setNext(e.target.value)} className="mt-1 block h-11 min-w-[14rem] rounded-md border border-navy-200 bg-white px-2 text-[15px] font-normal">
                        {STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                      </select>
                    </label>
                    <Button onClick={update} loading={busy} disabled={next === incident.status || ({ New: 'reported', 'Under Verification': 'under_review', Assigned: 'response_assigned', Resolved: 'resolved' }[incident.status] === next)}>Save status</Button>
                  </div>
                  <p className="mt-2 text-xs text-slate-600">Uses the proposed endpoint PATCH /api/v1/incidents/{'{id}'}/status. If the backend has not implemented it, the change is not saved and an error is shown.</p>
                </section>
              </div>
              <IncidentMap incidents={[incident]} className="h-96" showLegend={false} ariaLabel="Incident location" />
            </div>
          </>
        )}
    </>
  );
}
