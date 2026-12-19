import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  RefreshCw, Siren, MapPin, Users, Activity, ClipboardList, Radio,
  PackageCheck, GitCompareArrows, Landmark, UserCheck2, Wrench,
  BarChart3, Bell, UserCircle, Settings, ShieldAlert
} from 'lucide-react';
import OperationalRecords from '@/components/dashboard/OperationalRecords';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { PageTitle, Spinner, EmptyState } from '@/components/common/Feedback';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { IncidentMap } from '@/components/map/IncidentMap';
import { useAuth } from '@/context/AuthContext';
import { useIncidents } from '@/hooks/useIncidents';
import { HAZARDS, SEVERITIES, STATUSES } from '@/utils/constants';
import { formatDateTime } from '@/utils/format';

export function RescueAssignedIncidents() {
  const { incidents, loading, error, reload } = useIncidents();
  const [params] = useSearchParams();
  const [f, setF] = useState({
    q: params.get('q') || '',
    status: 'all',
    severity: 'all',
    hazard: 'all',
  });

  const rows = useMemo(() => {
    const q = f.q.trim().toLowerCase();
    return (incidents || [])
      .filter(
        (i) =>
          (f.status === 'all' || i.status === f.status) &&
          (f.severity === 'all' || i.severity === f.severity) &&
          (f.hazard === 'all' || i.hazard_type === f.hazard) &&
          (!q ||
            String(i.incident_id).toLowerCase().includes(q) ||
            String(i.description || '').toLowerCase().includes(q) ||
            String(i.hazard_type || '').toLowerCase().includes(q))
      )
      .sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  }, [incidents, f]);

  return (
    <div className="space-y-4">
      <PageTitle title="Assigned Incidents">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <input
          type="search"
          value={f.q}
          onChange={(e) => setF({ ...f, q: e.target.value })}
          placeholder="Filter by ID or description…"
          className="h-11 rounded-md border border-[#E2E8F0] bg-white px-3 text-sm"
        />
        <select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} className="h-11 rounded-md border border-[#E2E8F0] bg-white px-3 text-sm">
          <option value="all">All Statuses</option>
          {STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
        <select value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value })} className="h-11 rounded-md border border-[#E2E8F0] bg-white px-3 text-sm">
          <option value="all">All Severities</option>
          {SEVERITIES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
        <select value={f.hazard} onChange={(e) => setF({ ...f, hazard: e.target.value })} className="h-11 rounded-md border border-[#E2E8F0] bg-white px-3 text-sm">
          <option value="all">All Categories</option>
          {HAZARDS.map((h) => <option key={h.value} value={h.value}>{h.label}</option>)}
        </select>
      </div>

      {error && <Alert variant="error" title="Could not load incidents">{error}</Alert>}

      {loading ? (
        <Spinner label="Loading rescue incidents…" />
      ) : rows.length === 0 ? (
        <div className="panel"><EmptyState title="No matching rescue incidents" /></div>
      ) : (
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
              <tr>
                <th className="px-4 py-3">Incident ID</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Severity</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Reported</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {rows.map((i) => (
                <tr key={i.incident_id} className="hover:bg-[#F4F7FA]/60">
                  <td className="px-4 py-3 font-mono text-xs font-bold text-[#10243A]">{i.incident_id}</td>
                  <td className="px-4 py-3"><HazardLabel value={i.hazard_type} /></td>
                  <td className="px-4 py-3"><SeverityBadge value={i.severity} /></td>
                  <td className="px-4 py-3"><StatusBadge value={i.status} /></td>
                  <td className="px-4 py-3 text-xs text-[#64748B]">{formatDateTime(i.created_at)}</td>
                  <td className="px-4 py-3 text-right">
                    <Link to={`/department/incidents/${encodeURIComponent(i.incident_id)}`} className="text-xs font-semibold text-[#DC2626] hover:underline">
                      Open Details
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function RescueSosQueue() {
  const { incidents, loading, error, reload } = useIncidents();
  const sosRows = useMemo(
    () =>
      (incidents || [])
        .filter((i) => i.severity === 'critical' || String(i.description || '').toLowerCase().includes('sos'))
        .sort((a, b) => new Date(b.created_at) - new Date(a.created_at)),
    [incidents]
  );

  return (
    <div className="space-y-4">
      <PageTitle title="SOS Requests">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>
      {error && <Alert variant="error" title="Could not load SOS requests">{error}</Alert>}
      <div className="panel overflow-hidden">
        {loading ? (
          <div className="p-6"><Spinner label="Loading SOS requests…" /></div>
        ) : sosRows.length === 0 ? (
          <EmptyState title="No SOS requests forwarded to Rescue">Urgent SOS incidents will appear here.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[46rem] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">SOS ID</th>
                  <th className="px-4 py-3">Emergency Description</th>
                  <th className="px-4 py-3">GPS Coordinates</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Received</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {sosRows.map((i) => (
                  <tr key={i.incident_id} className="hover:bg-red-50/40">
                    <td className="px-4 py-3 font-mono text-xs font-bold text-[#DC2626]">
                      <span className="inline-flex items-center gap-1"><Siren className="h-3.5 w-3.5" aria-hidden="true" />{i.incident_id}</span>
                    </td>
                    <td className="max-w-xs px-4 py-3 text-xs">{i.description}</td>
                    <td className="px-4 py-3 text-xs text-[#64748B]">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                        {i.latitude != null ? `${Number(i.latitude).toFixed(4)}, ${Number(i.longitude).toFixed(4)}` : 'N/A'}
                      </span>
                    </td>
                    <td className="px-4 py-3"><StatusBadge value={i.status} /></td>
                    <td className="px-4 py-3 text-xs text-[#64748B]">{formatDateTime(i.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <Link to={`/department/incidents/${encodeURIComponent(i.incident_id)}`} className="rounded-md bg-[#DC2626] px-2.5 py-1 text-xs font-semibold text-white hover:bg-red-700">
                        Respond
                      </Link>
                    </td>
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

export function RescueOperationsMap() {
  const { incidents, loading, error, reload } = useIncidents();
  const [selected, setSelected] = useState(null);
  const [severity, setSeverity] = useState('all');

  const filtered = (incidents || []).filter((i) => severity === 'all' || i.severity === severity);

  return (
    <div className="space-y-4">
      <PageTitle title="Rescue Operations Map">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>
      {error && <Alert variant="error" title="Could not load incidents">{error}</Alert>}
      <div className="panel p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-[#64748B]">
            Live team GPS positions are shown only when authorized and supported by backend telemetry; no simulated positions are displayed.
          </p>
          <select value={severity} onChange={(e) => setSeverity(e.target.value)} className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium">
            <option value="all">All Severities</option>
            {SEVERITIES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </div>
        {loading ? (
          <Spinner label="Loading rescue map…" />
        ) : (
          <IncidentMap incidents={filtered} selectedId={selected?.incident_id} onSelect={setSelected} className="h-[68vh] min-h-[420px]" ariaLabel="Full rescue operations map" />
        )}
        {selected && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-[#F4F7FA] p-3 text-sm">
            <div>
              <p className="font-bold text-[#10243A]">{selected.incident_id} · {selected.hazard_type}</p>
              <p className="text-xs text-[#64748B]">{selected.description}</p>
            </div>
            <Link to={`/department/incidents/${encodeURIComponent(selected.incident_id)}`} className="rounded-md bg-[#DC2626] px-3 py-1.5 text-xs font-semibold text-white">
              Open Details
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}


export const RescueTeams = () => <OperationalRecords department="rescue" resource="teams" title="Team Management" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;
export const RescueAvailability = () => <OperationalRecords department="rescue" resource="availability" title="Team Availability" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;
export const RescueAssignments = () => <OperationalRecords department="rescue" resource="assignments" title="Team Assignments" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;
export const RescueFieldUpdates = () => <OperationalRecords department="rescue" resource="field-updates" title="Field Updates" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;
export const RescueRequirements = () => <OperationalRecords department="rescue" resource="requirements" title="Rescue Requirements" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;
export const RescueCoordination = () => <OperationalRecords department="rescue" resource="coordination-requests" title="Cross-Department Requests" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;
export const RescueOrganizations = () => <OperationalRecords department="rescue" resource="organizations" title="Organization Management" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;
export const RescuePersonnel = () => <OperationalRecords department="rescue" resource="personnel" title="Personnel Management" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;
export const RescueCapabilities = () => <OperationalRecords department="rescue" resource="capabilities" title="Rescue Capabilities" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;
export const RescueEquipment = () => <OperationalRecords department="rescue" resource="equipment" title="Equipment & Resources" detail="Live records are stored in Neon PostgreSQL and shared with authorized rescue operations users." />;

export function RescueAnalytics() {
  const { incidents, loading } = useIncidents();
  const list = Array.isArray(incidents) ? incidents : [];
  const bySeverity = ['critical', 'high', 'medium', 'low'].map((s) => ({
    label: s,
    count: list.filter((i) => i.severity === s).length,
  }));

  return (
    <div className="space-y-4">
      <PageTitle title="Rescue Reports & Analytics" />
      <p className="text-sm text-[#64748B]">Live incident breakdown from the database ({loading ? '…' : list.length} total records).</p>
      <div className="panel max-w-xl p-5">
        <h2 className="panel-title mb-4 flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-[#DC2626]" aria-hidden="true" />
          Incidents by Severity
        </h2>
        <div className="space-y-3">
          {bySeverity.map((row) => (
            <div key={row.label} className="space-y-1">
              <div className="flex justify-between text-xs font-semibold capitalize">
                <span>{row.label}</span>
                <span>{row.count}</span>
              </div>
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#F4F7FA]">
                <div className="h-full rounded-full bg-[#DC2626]" style={{ width: `${list.length ? (row.count / list.length) * 100 : 0}%` }} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export const RescueNotifications = () => <OperationalRecords department="rescue" resource="notifications" title="Notifications" />;

export function RescueProfile() {
  const { user } = useAuth();
  return (
    <div className="space-y-4">
      <PageTitle title="My Profile" />
      <div className="panel max-w-2xl space-y-3 p-6 text-sm">
        <div className="flex items-center gap-3">
          <span className="rounded-full bg-[#10243A] p-3 text-white"><UserCircle className="h-6 w-6" aria-hidden="true" /></span>
          <div>
            <h2 className="text-base font-bold text-[#10243A]">{user?.name || 'Rescue Officer'}</h2>
            <p className="text-xs text-[#64748B]">{user?.departmentRole || 'Rescue Department Head'}</p>
          </div>
        </div>
        <dl className="grid gap-3 border-t border-[#E2E8F0] pt-4 sm:grid-cols-2">
          <div><dt className="text-[#64748B]">Email</dt><dd className="font-medium">{user?.email || '—'}</dd></div>
          <div><dt className="text-[#64748B]">Role</dt><dd className="font-medium">{user?.departmentRole || 'Rescue Officer'}</dd></div>
          <div><dt className="text-[#64748B]">Organization</dt><dd className="font-medium">{user?.organization || '—'}</dd></div>
          <div><dt className="text-[#64748B]">Jurisdiction</dt><dd className="font-medium">{user?.jurisdiction || 'Assigned Sector'}</dd></div>
        </dl>
      </div>
    </div>
  );
}

export function RescueSettings() {
  return (
    <div className="space-y-4">
      <PageTitle title="Settings" />
      <div className="panel max-w-2xl space-y-2 p-6 text-sm">
        <div className="flex items-center gap-2 font-bold text-[#10243A]">
          <Settings className="h-4 w-4 text-[#DC2626]" aria-hidden="true" />
          Rescue Interface Preferences
        </div>
        <p className="text-[#64748B]">Role permissions, team scopes, and command hierarchy are enforced server-side and cannot be altered client-side.</p>
      </div>
    </div>
  );
}
