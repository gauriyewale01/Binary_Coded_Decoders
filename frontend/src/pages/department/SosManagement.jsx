import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw, Siren, MapPin, AlertTriangle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { PageTitle, Spinner, EmptyState } from '@/components/common/Feedback';
import { SeverityBadge, StatusBadge } from '@/components/common/badges';
import { useIncidents } from '@/hooks/useIncidents';
import { formatDateTime } from '@/utils/format';

export default function AdminSos() {
  const { incidents, loading, error, reload } = useIncidents();
  const [filter, setFilter] = useState('all');

  const sosItems = useMemo(() => {
    const base = (incidents || []).filter(
      (i) => i.severity === 'critical' || String(i.description || '').toLowerCase().includes('sos')
    );
    const filtered = base.filter((i) => {
      if (filter === 'active') return i.status !== 'resolved';
      if (filter === 'new') return i.status === 'reported';
      if (filter === 'assigned') return i.status === 'response_assigned' || i.status === 'in_progress';
      if (filter === 'resolved') return i.status === 'resolved';
      return true;
    });
    return filtered.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  }, [incidents, filter]);

  const tabs = [
    { id: 'all', label: 'All SOS' },
    { id: 'active', label: 'Active' },
    { id: 'new', label: 'Newly Received' },
    { id: 'assigned', label: 'Assigned / In Progress' },
    { id: 'resolved', label: 'Resolved' },
  ];

  return (
    <div className="space-y-4">
      <PageTitle title="SOS Management">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>

      <div className="flex flex-wrap gap-2">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setFilter(t.id)}
            className={`rounded-full border px-4 py-1.5 text-xs font-semibold transition ${
              filter === t.id
                ? 'border-[#DC2626] bg-[#DC2626] text-white'
                : 'border-[#E2E8F0] bg-white text-[#172B4D] hover:bg-slate-50'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {error && <Alert variant="error" title="Could not load SOS queue">{error}</Alert>}

      <div className="panel overflow-hidden">
        {loading ? (
          <div className="p-6"><Spinner label="Loading SOS requests…" /></div>
        ) : sosItems.length === 0 ? (
          <EmptyState title="No SOS requests in this view">
            Critical and SOS-tagged emergency reports from citizens will appear here immediately.
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[52rem] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">SOS ID</th>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">Coordinates</th>
                  <th className="px-4 py-3">Severity</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Received</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {sosItems.map((i) => (
                  <tr key={i.incident_id} className="hover:bg-red-50/40">
                    <td className="px-4 py-3 font-mono text-xs font-bold text-[#DC2626]">
                      <span className="inline-flex items-center gap-1.5">
                        <Siren className="h-3.5 w-3.5" aria-hidden="true" />
                        {i.incident_id}
                      </span>
                    </td>
                    <td className="max-w-xs px-4 py-3 text-xs text-[#172B4D]">
                      <p className="line-clamp-2">{i.description}</p>
                    </td>
                    <td className="px-4 py-3 text-xs text-[#64748B]">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                        {i.latitude != null ? `${Number(i.latitude).toFixed(4)}, ${Number(i.longitude).toFixed(4)}` : 'N/A'}
                      </span>
                    </td>
                    <td className="px-4 py-3"><SeverityBadge value={i.severity} /></td>
                    <td className="px-4 py-3"><StatusBadge value={i.status} /></td>
                    <td className="px-4 py-3 text-xs text-[#64748B]">{formatDateTime(i.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        to={`/department/incidents/${encodeURIComponent(i.incident_id)}`}
                        className="inline-flex items-center gap-1 rounded-md bg-[#10243A] px-2.5 py-1 text-xs font-semibold text-white hover:bg-[#193B5A]"
                      >
                        Review
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <Alert variant="warning" title="Priority Handling">
        <span className="inline-flex items-center gap-1.5 text-xs">
          <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
          Citizen personal contact details are masked until authorized verification. Dispatch and escalation endpoints must be enforced server-side.
        </span>
      </Alert>
    </div>
  );
}
