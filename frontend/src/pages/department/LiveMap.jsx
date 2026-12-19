import { useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw, Map as MapIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { PageTitle, Spinner } from '@/components/common/Feedback';
import { IncidentMap } from '@/components/map/IncidentMap';
import { useIncidents } from '@/hooks/useIncidents';
import { HAZARDS, SEVERITIES } from '@/utils/constants';

export default function AdminMap() {
  const { incidents, loading, error, reload } = useIncidents();
  const [selected, setSelected] = useState(null);
  const [severity, setSeverity] = useState('all');
  const [hazard, setHazard] = useState('all');

  const filtered = (incidents || []).filter(
    (i) =>
      (severity === 'all' || i.severity === severity) &&
      (hazard === 'all' || i.hazard_type === hazard)
  );

  return (
    <div className="space-y-4">
      <PageTitle title="Live Disaster Map">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>

      {error && <Alert variant="error" title="Could not load incidents">{error}</Alert>}

      <div className="panel p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#10243A]">
            <MapIcon className="h-4 w-4 text-[#0D9488]" aria-hidden="true" />
            Operational Layers ({filtered.length} incidents)
          </div>
          <div className="flex flex-wrap gap-2">
            <select
              value={hazard}
              onChange={(e) => setHazard(e.target.value)}
              className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium"
            >
              <option value="all">All Categories</option>
              {HAZARDS.map((h) => <option key={h.value} value={h.value}>{h.label}</option>)}
            </select>
            <select
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
              className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium"
            >
              <option value="all">All Severities</option>
              {SEVERITIES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
          </div>
        </div>

        {loading ? (
          <Spinner label="Loading operational map…" />
        ) : (
          <IncidentMap
            incidents={filtered}
            selectedId={selected?.incident_id}
            onSelect={setSelected}
            className="h-[70vh] min-h-[420px]"
            ariaLabel="Administration live disaster map"
          />
        )}

        {selected && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-[#F4F7FA] p-3 text-sm">
            <div>
              <p className="font-bold text-[#10243A]">{selected.incident_id} · {selected.hazard_type}</p>
              <p className="text-xs text-[#64748B]">{selected.description}</p>
            </div>
            <Link
              to={`/department/incidents/${encodeURIComponent(selected.incident_id)}`}
              className="rounded-md bg-[#0D9488] px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-700"
            >
              Open Incident Details
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}
