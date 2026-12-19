import { useMemo } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { Alert } from '@/components/common/Alert';
import { PageTitle, Spinner } from '@/components/common/Feedback';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { IncidentMap } from '@/components/map/IncidentMap';
import { useAuth } from '@/context/AuthContext';
import { useMyIncidents } from '@/hooks/useIncidents';
import { STATUSES } from '@/utils/constants';
import { formatCoord, formatDateTime } from '@/utils/format';
import { cn } from '@/utils/cn';

export function StatusTimeline({ status }) {
  const idx = Math.max(0, STATUSES.findIndex((s) => s.value === status));
  return (
    <ol className="grid gap-2 sm:grid-cols-4" aria-label="Incident progress">
      {STATUSES.map((s, n) => (
        <li key={s.value} aria-current={n === idx ? 'step' : undefined} className={cn('rounded-md border px-3 py-2 text-sm', n < idx && 'border-green-300 bg-green-50 text-green-900', n === idx && 'border-navy-700 bg-navy-800 font-semibold text-white', n > idx && 'border-surface-line bg-white text-slate-600')}>
          {s.label}{n < idx && <span className="sr-only"> (done)</span>}
        </li>
      ))}
    </ol>
  );
}

export default function CitizenIncidentDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const { mine, loading, error } = useMyIncidents(user);
  const incident = useMemo(() => mine.find((i) => i.incident_id === id), [mine, id]);

  return (
    <>
      <Link to="/citizen/history" className="mb-3 inline-flex items-center gap-1.5 text-sm font-semibold text-navy-700 underline"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Back to my reports</Link>
      {loading ? <Spinner /> : error ? <Alert variant="error" title="Could not load this report">{error}</Alert>
        : !incident ? <Alert variant="warning" title="Report not found">No report with ID {id} is linked to this device or account.</Alert>
        : (
          <>
            <PageTitle title={`Incident ${incident.incident_id}`}><StatusBadge value={incident.status} /></PageTitle>
            <div className="grid gap-6 lg:grid-cols-2">
              <div className="panel space-y-4 p-5">
                <StatusTimeline status={incident.status} />
                <dl className="grid gap-4 text-sm sm:grid-cols-2">
                  <div><dt className="text-slate-600">Hazard</dt><dd><HazardLabel value={incident.hazard_type} /></dd></div>
                  <div><dt className="text-slate-600">Severity</dt><dd className="mt-0.5"><SeverityBadge value={incident.severity} /></dd></div>
                  <div><dt className="text-slate-600">Submitted</dt><dd className="font-medium">{formatDateTime(incident.created_at)}</dd></div>
                  <div><dt className="text-slate-600">Coordinates</dt><dd className="font-medium">{formatCoord(incident.latitude)}, {formatCoord(incident.longitude)}</dd></div>
                </dl>
                <div><p className="text-sm text-slate-600">Description</p><p className="mt-1 whitespace-pre-wrap">{incident.description}</p></div>
              </div>
              <IncidentMap incidents={[incident]} className="h-80" showLegend={false} />
            </div>
          </>
        )}
    </>
  );
}
