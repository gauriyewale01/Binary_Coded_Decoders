import { Building2, Landmark, Users, ClipboardList, GitCompareArrows, Route as RouteIcon, Package, Bell, BarChart3, History, UserCircle, Settings, ShieldAlert } from 'lucide-react';
import { PageTitle } from '@/components/common/Feedback';
import { Alert } from '@/components/common/Alert';
import { useAuth } from '@/context/AuthContext';
import { useIncidents } from '@/hooks/useIncidents';
import { useCallback, useEffect, useState } from 'react';
import { request } from '@/services/api';
import NotificationInbox from '@/components/dashboard/NotificationInbox';

const DEPARTMENTS = [
  { name: 'Rescue Department', orgs: 'NDRF, SDRF, Fire & Rescue, Civil Defence, Home Guards', desc: 'Search, extraction, and emergency rescue operations.' },
  { name: 'Medical Department', orgs: 'Government Hospitals, Private Hospitals, Ambulances, Blood Banks, Medical NGOs', desc: 'Trauma care, triage, and emergency medical response.' },
  { name: 'Food & Resources Department', orgs: 'Civil Supplies, FCI Operations, NGOs, Warehouses, Community Kitchens', desc: 'Food, drinking water, shelters, and relief supply distribution.' },
  { name: 'Security Department', orgs: 'Police, Traffic Police, Home Guards, Civil Defence, SRPF', desc: 'Law enforcement, perimeter security, and crowd management.' },
];

export function AdminDepartments() {
  return (
    <div className="space-y-4">
      <PageTitle title="Department Management" />
      <Alert variant="info" title="Official Operational Structure">
        AEGIS coordinates four operational departments. Transportation and logistics are managed internally by each department.
      </Alert>
      <div className="grid gap-4 md:grid-cols-2">
        {DEPARTMENTS.map((d) => (
          <div key={d.name} className="panel space-y-2 p-5">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-base font-bold text-[#10243A]">
                <Building2 className="h-5 w-5 text-[#0D9488]" aria-hidden="true" />
                {d.name}
              </h2>
              <span className="rounded-full bg-teal-50 px-2.5 py-0.5 text-xs font-semibold text-[#0D9488]">Operational</span>
            </div>
            <p className="text-sm text-[#64748B]">{d.desc}</p>
            <p className="text-xs text-[#172B4D]"><strong>Authorized organizations:</strong> {d.orgs}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

function AdminLiveTable({ title, icon: Icon, endpoint, resultKey, description, columns = [] }) {
  const [rows, setRows] = useState([]), [loading, setLoading] = useState(true), [error, setError] = useState('');
  const load = useCallback(async () => { setLoading(true); setError(''); try { const { data } = await request(endpoint); setRows(data[resultKey] || []); } catch (e) { setError(e.message); } finally { setLoading(false); } }, [endpoint, resultKey]);
  useEffect(() => { load(); }, [load]);
  const defaults = [{ key: 'record_id', label: 'Reference' }, { key: 'title', label: 'Title' }, { key: 'department', label: 'Department' }, { key: 'location', label: 'Location' }, { key: 'priority', label: 'Priority' }, { key: 'status', label: 'Status' }, { key: 'updated_at', label: 'Updated', date: true }];
  const fields = columns.length ? columns : defaults;
  return <div className="space-y-4"><PageTitle title={title}><button onClick={load} className="rounded-lg border px-3 py-2 text-sm">Refresh</button></PageTitle><p className="text-sm text-slate-600">{description}</p>{error && <Alert variant="error" title="Could not load live records">{error}</Alert>}<div className="panel overflow-x-auto">{loading ? <p className="p-6 text-sm">Loading records…</p> : rows.length === 0 ? <p className="p-6 text-sm text-slate-500">No matching records are currently stored in the database.</p> : <table className="w-full min-w-[48rem] text-left text-sm"><thead className="bg-slate-50"><tr>{fields.map(c=><th className="p-3" key={c.key}>{c.label}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row,i)=><tr key={row.record_id || row.audit_id || i}>{fields.map(c=><td className="p-3" key={c.key}>{c.date && row[c.key] ? new Date(row[c.key]).toLocaleString() : (typeof row[c.key] === 'object' && row[c.key] !== null ? JSON.stringify(row[c.key]) : row[c.key] ?? '—')}</td>)}</tr>)}</tbody></table>}</div></div>;
}

export function AdminOrganizations() {
  const [rows, setRows] = useState([]), [loading, setLoading] = useState(true), [error, setError] = useState(''), [busy, setBusy] = useState('');
  const load = useCallback(async () => { setError(''); try { const { data } = await request('/api/v1/admin/organizations'); setRows(data.organizations || []); } catch (e) { setError(e.message); } finally { setLoading(false); } }, []);
  useEffect(() => { load(); }, [load]);
  const update = async (row, status) => { setBusy(row.record_id); try { await request(`/api/v1/admin/organizations/${encodeURIComponent(row.record_id)}/status`, { method: 'PATCH', body: { status } }); await load(); } catch (e) { setError(e.message); } finally { setBusy(''); } };
  return <div className="space-y-4"><PageTitle title="Organization Management"><button onClick={load} className="rounded-lg border px-3 py-2 text-sm">Refresh</button></PageTitle><p className="text-sm text-slate-600">Live organization records registered by Rescue, Medical, Food & Resources and Security.</p>{error && <Alert variant="error" title="Could not load organizations">{error}</Alert>}<div className="panel overflow-x-auto">{loading ? <p className="p-6 text-sm">Loading organizations…</p> : rows.length === 0 ? <p className="p-6 text-sm text-slate-500">No organization registrations found in the database.</p> : <table className="w-full min-w-[48rem] text-left text-sm"><thead className="bg-slate-50"><tr>{['Organization','Department','Location','Status','Registered','Action'].map(x=><th className="p-3" key={x}>{x}</th>)}</tr></thead><tbody className="divide-y">{rows.map(row=><tr key={row.record_id}><td className="p-3 font-medium">{row.title}<div className="text-xs text-slate-500">{row.record_id}</div></td><td className="p-3 capitalize">{row.department.replace('-', ' & ')}</td><td className="p-3">{row.location || '—'}</td><td className="p-3">{row.status}</td><td className="p-3">{row.created_at ? new Date(row.created_at).toLocaleDateString() : '—'}</td><td className="p-3"><select disabled={busy===row.record_id} value={row.status} onChange={e=>update(row,e.target.value)} className="rounded border p-2"><option>Pending</option><option>Verified</option><option>Rejected</option><option>Active</option><option>Inactive</option></select></td></tr>)}</tbody></table>}</div></div>;
}

export const AdminTeams = () => <AdminLiveTable title="Team Management" icon={Users} endpoint="/api/v1/admin/teams" resultKey="teams" description="Live team records from Rescue, Medical, Food & Resources and Security." />;
export const AdminAssignments = () => <AdminLiveTable title="Department Assignments" icon={ClipboardList} endpoint="/api/v1/admin/assignments" resultKey="assignments" description="Assignments routed to operational departments, with acknowledgement and progress details." />;
export const AdminCoordination = () => <AdminLiveTable title="Cross-Department Coordination" icon={GitCompareArrows} endpoint="/api/v1/admin/coordination-requests" resultKey="requests" description="Inter-department support requests and their current status." />;
export const AdminEvacuation = () => <AdminLiveTable title="Evacuation Management" icon={RouteIcon} endpoint="/api/v1/admin/evacuations" resultKey="evacuations" description="Evacuation zones and shelter instructions recorded by authorized departments." />;
export const AdminResources = () => <AdminLiveTable title="Resource Monitoring" icon={Package} endpoint="/api/v1/admin/resources" resultKey="resources" description="Department-reported inventory, resource needs and shortages." />;

export const AdminNotifications = () => <NotificationInbox admin />;

export function AdminAnalytics() {
  const { incidents, loading } = useIncidents();
  const list = Array.isArray(incidents) ? incidents : [];
  const bySeverity = ['critical', 'high', 'medium', 'low'].map((s) => ({
    label: s,
    count: list.filter((i) => i.severity === s).length,
  }));
  const byStatus = ['reported', 'under_review', 'response_assigned', 'resolved'].map((s) => ({
    label: s.replace(/_/g, ' '),
    count: list.filter((i) => i.status === s).length,
  }));

  return (
    <div className="space-y-6">
      <PageTitle title="Reports & Analytics" />
      <p className="text-sm text-[#64748B]">Computed strictly from live database incident records ({loading ? '…' : list.length} total incidents).</p>
      <div className="grid gap-6 md:grid-cols-2">
        <div className="panel p-5">
          <h2 className="panel-title mb-4 flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-[#0D9488]" aria-hidden="true" />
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
                  <div
                    className="h-full rounded-full bg-[#0D9488]"
                    style={{ width: `${list.length ? (row.count / list.length) * 100 : 0}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className="panel p-5">
          <h2 className="panel-title mb-4">Incidents by Status</h2>
          <div className="space-y-3">
            {byStatus.map((row) => (
              <div key={row.label} className="space-y-1">
                <div className="flex justify-between text-xs font-semibold capitalize">
                  <span>{row.label}</span>
                  <span>{row.count}</span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#F4F7FA]">
                  <div
                    className="h-full rounded-full bg-[#2563EB]"
                    style={{ width: `${list.length ? (row.count / list.length) * 100 : 0}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export const AdminAudit = () => <AdminLiveTable title="Audit History" icon={History} endpoint="/api/v1/admin/audit-logs" resultKey="audit_logs" description="Backend-generated audit events. Entries are append-only through the API." columns={[{key:'audit_id',label:'Audit ID'},{key:'action',label:'Action'},{key:'entity_type',label:'Entity'},{key:'entity_id',label:'Reference'},{key:'actor_id',label:'Actor'},{key:'department',label:'Department'},{key:'created_at',label:'Timestamp',date:true},{key:'note',label:'Note'}]} />;

export function AdminProfile() {
  const { user } = useAuth();
  return (
    <div className="space-y-4">
      <PageTitle title="My Profile" />
      <div className="panel max-w-2xl space-y-4 p-6">
        <div className="flex items-center gap-3">
          <span className="rounded-full bg-[#10243A] p-3 text-white">
            <UserCircle className="h-6 w-6" aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-lg font-bold text-[#10243A]">{user?.name || 'Administrator'}</h2>
            <p className="text-xs text-[#64748B]">{user?.departmentRole || 'Administrator'}</p>
          </div>
        </div>
        <dl className="grid gap-3 border-t border-[#E2E8F0] pt-4 text-sm sm:grid-cols-2">
          <div><dt className="text-[#64748B]">Email</dt><dd className="font-medium">{user?.email || '—'}</dd></div>
          <div><dt className="text-[#64748B]">Mobile</dt><dd className="font-medium">{user?.phone || 'Not provided'}</dd></div>
          <div><dt className="text-[#64748B]">Assigned Role</dt><dd className="font-medium">{user?.role || 'staff'}</dd></div>
          <div><dt className="text-[#64748B]">Jurisdiction</dt><dd className="font-medium">{user?.jurisdiction || 'Assigned Scope'}</dd></div>
        </dl>
        <p className="text-xs text-[#64748B]">Role and authorization level are controlled server-side and cannot be changed from profile settings.</p>
      </div>
    </div>
  );
}

export function AdminSettings() {
  return (
    <div className="space-y-4">
      <PageTitle title="Settings" />
      <div className="panel max-w-2xl space-y-3 p-6 text-sm">
        <div className="flex items-center gap-2 font-bold text-[#10243A]">
          <Settings className="h-4 w-4 text-[#0D9488]" aria-hidden="true" />
          Control Room Preferences
        </div>
        <p className="text-[#64748B]">Notification, language, and display preferences are managed per session. Security permissions and jurisdiction access are enforced exclusively by the backend.</p>
      </div>
    </div>
  );
}
