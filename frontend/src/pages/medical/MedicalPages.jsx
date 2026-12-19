import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  RefreshCw, ClipboardList, Siren, Building2, Ambulance, Landmark,
  Users, UserCheck2, Activity, Pill, ArrowLeftRight, Droplets,
  GitCompareArrows, Radio, BarChart3, Bell, UserCircle, Settings,
  ShieldAlert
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

export function MedAssignments() {
  const { incidents, loading, error, reload } = useIncidents();
  const rows = useMemo(
    () => (incidents || []).sort((a, b) => new Date(b.created_at) - new Date(a.created_at)),
    [incidents]
  );

  return (
    <div className="space-y-4">
      <PageTitle title="Medical Assignments">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>
      {error && <Alert variant="error" title="Could not load assignments">{error}</Alert>}
      <div className="panel overflow-hidden">
        {loading ? (
          <div className="p-6"><Spinner label="Loading medical assignments…" /></div>
        ) : rows.length === 0 ? (
          <EmptyState title="No medical assignments">Assignments routed to Medical will appear here.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">Incident ID</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Priority / Severity</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Assigned / Reported</th>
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
                      <Link to={`/department/incidents/${encodeURIComponent(i.incident_id)}`} className="text-xs font-semibold text-[#2563EB] hover:underline">
                        View Assignment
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

export function MedRequests() {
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
      <PageTitle title="Emergency Medical Requests">
        <Button variant="outline" onClick={reload} loading={loading}>
          {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
          Refresh
        </Button>
      </PageTitle>
      {error && <Alert variant="error" title="Could not load medical requests">{error}</Alert>}
      <div className="panel overflow-hidden">
        {loading ? (
          <div className="p-6"><Spinner label="Loading emergency medical requests…" /></div>
        ) : rows.length === 0 ? (
          <EmptyState title="No emergency medical requests">Emergency requests will appear here.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">Request / Incident ID</th>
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
                      <Link to={`/department/incidents/${encodeURIComponent(i.incident_id)}`} className="text-xs font-semibold text-[#2563EB] hover:underline">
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

export function MedOperationsMap() {
  const { incidents } = useIncidents();
  const [selected, setSelected] = useState(null);
  return (
    <div className="space-y-4">
      <PageTitle title="Medical Operations Map" />
      <div className="panel p-4">
        <p className="mb-3 text-xs text-[#64748B]">
          Displays verified backend incident locations. Live ambulance or patient-transfer tracking renders only when authorized telemetry endpoints exist.
        </p>
        <IncidentMap incidents={incidents || []} selectedId={selected?.incident_id} onSelect={setSelected} className="h-[68vh] min-h-[420px]" ariaLabel="Medical operations map" />
      </div>
    </div>
  );
}


export const MedHospitals = () => <OperationalRecords department="medical" resource="hospitals" title="Hospital Management" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedAmbulances = () => <OperationalRecords department="medical" resource="ambulances" title="Ambulance Management" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedOrganizations = () => <OperationalRecords department="medical" resource="organizations" title="Medical Organization Management" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedTeams = () => <OperationalRecords department="medical" resource="teams" title="Medical Team Management" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedPersonnel = () => <OperationalRecords department="medical" resource="personnel" title="Personnel Management" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedHospitalAvailability = () => <OperationalRecords department="medical" resource="hospital-availability" title="Hospital Availability" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedResources = () => <OperationalRecords department="medical" resource="resources" title="Medical Resources" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedTransfers = () => <OperationalRecords department="medical" resource="transfers" title="Patient Transfers" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedBloodBanks = () => <OperationalRecords department="medical" resource="blood-banks" title="Blood Bank Management" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedCoordination = () => <OperationalRecords department="medical" resource="coordination-requests" title="Cross-Department Requests" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedFieldUpdates = () => <OperationalRecords department="medical" resource="field-updates" title="Field Updates" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedNotifications = () => <OperationalRecords department="medical" resource="notifications" title="Notifications" detail="Operational data is saved to the shared AEGIS database. Patient-identifiable clinical details should only be entered into an approved, access-controlled clinical system." />;
export const MedAnalytics = () => <OperationalRecords department="medical" resource="field-updates" title="Medical Reports & Analytics" />;

export function MedProfile() {
  const { user } = useAuth();
  return (
    <div className="space-y-4">
      <PageTitle title="My Profile" />
      <div className="panel max-w-2xl space-y-3 p-6 text-sm">
        <div className="flex items-center gap-3">
          <span className="rounded-full bg-[#10243A] p-3 text-white"><UserCircle className="h-6 w-6" aria-hidden="true" /></span>
          <div>
            <h2 className="text-base font-bold text-[#10243A]">{user?.name || 'Medical Officer'}</h2>
            <p className="text-xs text-[#64748B]">{user?.departmentRole || 'Medical Department Head'}</p>
          </div>
        </div>
        <dl className="grid gap-3 border-t border-[#E2E8F0] pt-4 sm:grid-cols-2">
          <div><dt className="text-[#64748B]">Email</dt><dd className="font-medium">{user?.email || '—'}</dd></div>
          <div><dt className="text-[#64748B]">Role</dt><dd className="font-medium">{user?.departmentRole || 'Medical Officer'}</dd></div>
          <div><dt className="text-[#64748B]">Organization / Hospital</dt><dd className="font-medium">{user?.organization || '—'}</dd></div>
          <div><dt className="text-[#64748B]">Jurisdiction</dt><dd className="font-medium">{user?.jurisdiction || 'Assigned Jurisdiction'}</dd></div>
        </dl>
      </div>
    </div>
  );
}

export function MedSettings() {
  return (
    <div className="space-y-4">
      <PageTitle title="Settings" />
      <div className="panel max-w-2xl space-y-2 p-6 text-sm">
        <div className="flex items-center gap-2 font-bold text-[#10243A]">
          <Settings className="h-4 w-4 text-[#2563EB]" aria-hidden="true" />
          Medical Interface Settings
        </div>
        <p className="text-[#64748B]">Role-based access, hospital/organization scopes, and patient privacy protections are enforced server-side.</p>
      </div>
    </div>
  );
}
