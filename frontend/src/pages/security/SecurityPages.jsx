import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  RefreshCw, Landmark, Users, UserCheck2, Activity, DoorOpen,
  UsersRound, LockKeyhole, Route, GitCompareArrows, Radio,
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
import { formatDateTime } from '@/utils/format';

export function SecAssignments() {
  const { incidents, loading, error, reload } = useIncidents();
  const rows = useMemo(
    () => (incidents || []).sort((a, b) => new Date(b.created_at) - new Date(a.created_at)),
    [incidents]
  );

  return (
    <div className="space-y-4">
      <PageTitle title="Security Assignments">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>
      {error && <Alert variant="error" title="Could not load assignments">{error}</Alert>}
      <div className="panel overflow-hidden">
        {loading ? (
          <div className="p-6"><Spinner label="Loading security assignments…" /></div>
        ) : rows.length === 0 ? (
          <EmptyState title="No security assignments">Assignments routed to Security will appear here.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">Incident ID</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Priority / Severity</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Assigned Date</th>
                  <th className="px-4 py-3 text-right">Action</th>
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
                      <Link to={`/department/incidents/${encodeURIComponent(i.incident_id)}`} className="text-xs font-semibold text-[#7C3AED] hover:underline">
                        Review Assignment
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

export function SecRequests() {
  const { incidents, loading, error, reload } = useIncidents();
  const [params] = useSearchParams();
  const q = (params.get('q') || '').trim().toLowerCase();

  const rows = useMemo(
    () =>
      (incidents || [])
        .filter(
          (i) =>
            !q ||
            String(i.incident_id).toLowerCase().includes(q) ||
            String(i.description || '').toLowerCase().includes(q) ||
            String(i.hazard_type || '').toLowerCase().includes(q)
        )
        .sort((a, b) => new Date(b.created_at) - new Date(a.created_at)),
    [incidents, q]
  );

  return (
    <div className="space-y-4">
      <PageTitle title="Security Requests">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>
      {error && <Alert variant="error" title="Could not load security requests">{error}</Alert>}
      <div className="panel overflow-hidden">
        {loading ? (
          <div className="p-6"><Spinner label="Loading security requests…" /></div>
        ) : rows.length === 0 ? (
          <EmptyState title="No security requests">Incoming security requests will appear here.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">Incident / Request ID</th>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">Priority</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {rows.map((i) => (
                  <tr key={i.incident_id} className="hover:bg-[#F4F7FA]/60">
                    <td className="px-4 py-3 font-mono text-xs font-bold text-[#10243A]">{i.incident_id}</td>
                    <td className="max-w-md px-4 py-3 text-xs">{i.description}</td>
                    <td className="px-4 py-3"><SeverityBadge value={i.severity} /></td>
                    <td className="px-4 py-3"><StatusBadge value={i.status} /></td>
                    <td className="px-4 py-3 text-right">
                      <Link to={`/department/incidents/${encodeURIComponent(i.incident_id)}`} className="text-xs font-semibold text-[#7C3AED] hover:underline">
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
    </div>
  );
}

export function SecIncidents() {
  const { incidents, loading, error, reload } = useIncidents();
  const [params] = useSearchParams();
  const q = (params.get('q') || '').trim().toLowerCase();

  const rows = useMemo(
    () =>
      (incidents || [])
        .filter(
          (i) =>
            !q ||
            String(i.incident_id).toLowerCase().includes(q) ||
            String(i.description || '').toLowerCase().includes(q) ||
            String(i.hazard_type || '').toLowerCase().includes(q)
        )
        .sort((a, b) => new Date(b.created_at) - new Date(a.created_at)),
    [incidents, q]
  );

  return (
    <div className="space-y-4">
      <PageTitle title="Active Security Incidents">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>
      {error && <Alert variant="error" title="Could not load security incidents">{error}</Alert>}
      <div className="panel overflow-hidden">
        {loading ? (
          <div className="p-6"><Spinner label="Loading active security incidents…" /></div>
        ) : rows.length === 0 ? (
          <EmptyState title="No active security incidents">Security incidents will appear here.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">Incident ID</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">Severity</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {rows.map((i) => (
                  <tr key={i.incident_id} className="hover:bg-[#F4F7FA]/60">
                    <td className="px-4 py-3 font-mono text-xs font-bold text-[#10243A]">{i.incident_id}</td>
                    <td className="px-4 py-3"><HazardLabel value={i.hazard_type} /></td>
                    <td className="max-w-md px-4 py-3 text-xs">{i.description}</td>
                    <td className="px-4 py-3"><SeverityBadge value={i.severity} /></td>
                    <td className="px-4 py-3"><StatusBadge value={i.status} /></td>
                    <td className="px-4 py-3 text-right">
                      <Link to={`/department/incidents/${encodeURIComponent(i.incident_id)}`} className="text-xs font-semibold text-[#7C3AED] hover:underline">
                        Inspect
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

export function SecOperationsMap() {
  const { incidents } = useIncidents();
  const [selected, setSelected] = useState(null);
  return (
    <div className="space-y-4">
      <PageTitle title="Security Operations Map" />
      <div className="panel p-4">
        <p className="mb-3 text-xs text-[#64748B]">
          Displays verified backend incident locations. Live team telemetry, confidential routes, and unverified zones are never fabricated.
        </p>
        <IncidentMap incidents={incidents || []} selectedId={selected?.incident_id} onSelect={setSelected} className="h-[68vh] min-h-[420px]" ariaLabel="Security operations map" />
      </div>
    </div>
  );
}


export const SecOrganizations = () => <OperationalRecords department="security" resource="organizations" title="Organization Management" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecTeams = () => <OperationalRecords department="security" resource="teams" title="Team Management" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecPersonnel = () => <OperationalRecords department="security" resource="personnel" title="Personnel Management" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecTeamAvailability = () => <OperationalRecords department="security" resource="team-availability" title="Team Availability" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecEvacuation = () => <OperationalRecords department="security" resource="evacuations" title="Evacuation Management" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecCrowd = () => <OperationalRecords department="security" resource="crowd-operations" title="Crowd Management" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecRestrictedAreas = () => <OperationalRecords department="security" resource="restricted-areas" title="Restricted Area Management" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecAccessCoordination = () => <OperationalRecords department="security" resource="access-requests" title="Access Coordination" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecCoordination = () => <OperationalRecords department="security" resource="coordination-requests" title="Cross-Department Requests" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecFieldUpdates = () => <OperationalRecords department="security" resource="field-updates" title="Field Updates" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecNotifications = () => <OperationalRecords department="security" resource="notifications" title="Notifications" detail="Security operational records are stored in the AEGIS database. Restricted locations and sensitive deployment details must only be entered under authorized access controls." />;
export const SecAnalytics = () => <OperationalRecords department="security" resource="field-updates" title="Security Reports & Analytics" />;

export function SecProfile() {
  const { user } = useAuth();
  return (
    <div className="space-y-4">
      <PageTitle title="My Profile" />
      <div className="panel max-w-2xl space-y-3 p-6 text-sm">
        <div className="flex items-center gap-3">
          <span className="rounded-full bg-[#10243A] p-3 text-white"><UserCircle className="h-6 w-6" aria-hidden="true" /></span>
          <div>
            <h2 className="text-base font-bold text-[#10243A]">{user?.name || 'Security Officer'}</h2>
            <p className="text-xs text-[#64748B]">{user?.departmentRole || 'Security Department Head'}</p>
          </div>
        </div>
        <dl className="grid gap-3 border-t border-[#E2E8F0] pt-4 sm:grid-cols-2">
          <div><dt className="text-[#64748B]">Email</dt><dd className="font-medium">{user?.email || '—'}</dd></div>
          <div><dt className="text-[#64748B]">Role</dt><dd className="font-medium">{user?.departmentRole || 'Security Officer'}</dd></div>
          <div><dt className="text-[#64748B]">Organization</dt><dd className="font-medium">{user?.organization || '—'}</dd></div>
          <div><dt className="text-[#64748B]">Jurisdiction</dt><dd className="font-medium">{user?.jurisdiction || 'Assigned Jurisdiction'}</dd></div>
        </dl>
      </div>
    </div>
  );
}

export function SecSettings() {
  return (
    <div className="space-y-4">
      <PageTitle title="Settings" />
      <div className="panel max-w-2xl space-y-2 p-6 text-sm">
        <div className="flex items-center gap-2 font-bold text-[#10243A]">
          <Settings className="h-4 w-4 text-[#7C3AED]" aria-hidden="true" />
          Security Interface Settings
        </div>
        <p className="text-[#64748B]">Role, organization, and team permissions, audit logging, and confidential security safeguards are enforced server-side.</p>
      </div>
    </div>
  );
}
