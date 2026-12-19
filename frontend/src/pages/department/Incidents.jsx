import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { PageTitle, Spinner, EmptyState } from '@/components/common/Feedback';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { useIncidents } from '@/hooks/useIncidents';
import { HAZARDS, SEVERITIES, STATUSES } from '@/utils/constants';
import { formatDateTime } from '@/utils/format';

const Select = ({ label, value, onChange, options }) => (
  <label className="text-sm font-semibold">{label}
    <select value={value} onChange={(e) => onChange(e.target.value)} className="mt-1 block h-11 w-full rounded-md border border-navy-200 bg-white px-2 text-[15px] font-normal">
      <option value="all">All</option>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  </label>
);

export default function DepartmentIncidents() {
  const { incidents, loading, error, reload } = useIncidents();
  const [f, setF] = useState({ status: 'all', severity: 'all', hazard: 'all' });
  const rows = useMemo(() => incidents
    .filter((i) => (f.status === 'all' || i.status === f.status) && (f.severity === 'all' || i.severity === f.severity) && (f.hazard === 'all' || i.hazard_type === f.hazard))
    .sort((a, b) => new Date(b.created_at) - new Date(a.created_at)), [incidents, f]);

  return (
    <>
      <PageTitle title="Incidents"><Button variant="outline" onClick={reload} loading={loading}>{!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}Refresh</Button></PageTitle>
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Select label="Status" value={f.status} onChange={(v) => setF({ ...f, status: v })} options={STATUSES} />
        <Select label="Severity" value={f.severity} onChange={(v) => setF({ ...f, severity: v })} options={SEVERITIES} />
        <Select label="Hazard" value={f.hazard} onChange={(v) => setF({ ...f, hazard: v })} options={HAZARDS} />
      </div>
      {error && <Alert variant="error" title="Could not load incidents" className="mb-4">{error}</Alert>}
      {loading ? <Spinner /> : rows.length === 0 ? <div className="panel"><EmptyState title="No incidents match these filters" /></div> : (
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[40rem] text-left text-sm">
            <caption className="sr-only">Incident list</caption>
            <thead className="border-b border-surface-line bg-navy-50 text-slate-700"><tr><th scope="col" className="px-4 py-3">ID</th><th scope="col" className="px-4 py-3">Hazard</th><th scope="col" className="px-4 py-3">Severity</th><th scope="col" className="px-4 py-3">Status</th><th scope="col" className="px-4 py-3">Reported</th></tr></thead>
            <tbody className="divide-y divide-surface-line">
              {rows.map((i) => (
                <tr key={i.incident_id} className="hover:bg-navy-50">
                  <td className="px-4 py-3 font-mono"><Link className="font-semibold text-navy-700 underline" to={`/department/incidents/${encodeURIComponent(i.incident_id)}`}>{i.incident_id}</Link></td>
                  <td className="px-4 py-3"><HazardLabel value={i.hazard_type} /></td>
                  <td className="px-4 py-3"><SeverityBadge value={i.severity} /></td>
                  <td className="px-4 py-3"><StatusBadge value={i.status} /></td>
                  <td className="px-4 py-3">{formatDateTime(i.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
