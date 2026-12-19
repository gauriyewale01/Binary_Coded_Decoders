import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  RefreshCw, AlertTriangle, Siren, Clock, ShieldCheck, Activity,
  Building2, Package, CheckCircle2, ArrowUpRight, Bell, Calendar
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { Spinner, EmptyState } from '@/components/common/Feedback';
import { IncidentMap } from '@/components/map/IncidentMap';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { useAuth } from '@/context/AuthContext';
import { useIncidents } from '@/hooks/useIncidents';
import { formatDateTime } from '@/utils/format';

const DEPARTMENTS = [
  { name: 'Rescue Department', key: 'rescue', desc: 'Search, extraction, and emergency rescue' },
  { name: 'Medical Department', key: 'medical', desc: 'Hospitals, trauma care, and ambulances' },
  { name: 'Food & Resources', key: 'food', desc: 'Food, water, shelter, and relief supplies' },
  { name: 'Security Department', key: 'security', desc: 'Law enforcement, perimeter, and crowd safety' },
];

export default function DepartmentOverview() {
  const { incidents, loading, error, reload } = useIncidents();
  const { user } = useAuth();
  const [selected, setSelected] = useState(null);

  const list = Array.isArray(incidents) ? incidents : [];
  const active = list.filter((i) => i.status !== 'resolved');
  const critical = active.filter((i) => i.severity === 'critical');
  const sosRequests = active.filter(
    (i) => i.severity === 'critical' || String(i.description || '').toLowerCase().includes('sos')
  );
  const pendingVerification = list.filter((i) => i.status === 'reported');
  const inProgress = list.filter((i) => i.status === 'response_assigned' || i.status === 'in_progress');
  const completed = list.filter((i) => i.status === 'resolved');
  const recent = [...list].sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 8);

  const now = new Date().toLocaleString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

  const stats = [
    { label: 'Total Active Incidents', value: active.length, desc: 'Open across all categories', icon: Activity, color: '#2563EB', to: '/department/incidents' },
    { label: 'Critical Incidents', value: critical.length, desc: 'Immediate response priority', icon: AlertTriangle, color: '#DC2626', to: '/department/incidents' },
    { label: 'Active SOS Requests', value: sosRequests.length, desc: 'Urgent citizen alerts', icon: Siren, color: '#DC2626', to: '/department/sos' },
    { label: 'Pending Verification', value: pendingVerification.length, desc: 'Awaiting admin review', icon: Clock, color: '#D97706', to: '/department/incidents' },
    { label: 'Ongoing Operations', value: inProgress.length, desc: 'Assigned / in progress', icon: ShieldCheck, color: '#0D9488', to: '/department/assignments' },
    { label: 'Medical Requests', value: active.filter((i) => i.hazard_type === 'other' || String(i.description || '').toLowerCase().includes('injur')).length, desc: 'Flagged for medical review', icon: Building2, color: '#2563EB', to: '/department/departments' },
    { label: 'Resource Requests', value: active.filter((i) => i.hazard_type === 'flood' || i.hazard_type === 'storm').length, desc: 'Weather / supply watch', icon: Package, color: '#EA580C', to: '/department/resources' },
    { label: 'Completed Operations', value: completed.length, desc: 'Verified and resolved', icon: CheckCircle2, color: '#16A34A', to: '/department/incidents' },
  ];

  return (
    <div className="space-y-6">
      {/* A. Welcome & Overview Banner */}
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-[#10243A] via-[#193B5A] to-[#0D9488]/90 p-6 text-white shadow-sm">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="mb-1 text-[11px] font-bold uppercase tracking-[.16em] text-teal-200">
              Emergency Operations Centre (EOC)
            </p>
            <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">
              AEGIS Administration Control Room
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-blue-100">
              Monitor emergencies, coordinate response departments and manage disaster operations from one place.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-blue-100/90">
              <span>Officer: <strong className="text-white">{user?.name || 'Administrator'}</strong></span>
              <span>Level: <strong className="text-white">{user?.departmentRole || 'Administrator'}</strong></span>
              <span>Jurisdiction: <strong className="text-white">{user?.jurisdiction || 'Assigned Scope'}</strong></span>
              <span className="inline-flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                {now}
              </span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-white/25 bg-white/10 px-3 py-1.5 text-xs font-semibold">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              Operational
            </span>
            <Button variant="outline" size="sm" className="border-white/30 bg-white/10 text-white hover:bg-white/20" onClick={reload} loading={loading}>
              {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
              Refresh
            </Button>
          </div>
        </div>
      </section>

      {error && <Alert variant="error" title="Could not load live incidents">{error}</Alert>}

      {/* B. Emergency Statistics Cards */}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {stats.map((s) => {
          const Icon = s.icon;
          return (
            <Link
              key={s.label}
              to={s.to}
              className="group rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel transition hover:-translate-y-0.5 hover:border-[#0D9488]/40 hover:shadow-md"
              style={{ borderLeft: `4px solid ${s.color}` }}
            >
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-semibold text-[#64748B]">{s.label}</p>
                  <p className="mt-1 text-3xl font-extrabold text-[#10243A]">{loading ? '–' : s.value}</p>
                </div>
                <span className="rounded-lg bg-[#F4F7FA] p-2" style={{ color: s.color }}>
                  <Icon className="h-5 w-5" aria-hidden="true" />
                </span>
              </div>
              <div className="mt-2 flex items-center justify-between text-[11px] text-[#64748B]">
                <span>{s.desc}</span>
                <span className="inline-flex items-center font-semibold text-[#0D9488] opacity-80 group-hover:opacity-100">
                  View <ArrowUpRight className="h-3 w-3" />
                </span>
              </div>
            </Link>
          );
        })}
      </section>

      {/* D. Live Disaster Map & G. Important Alerts / F. Activity Feed */}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <section className="panel p-4" aria-labelledby="dmap">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 id="dmap" className="panel-title">Live Disaster Map</h2>
              <p className="text-xs text-[#64748B]">Authorized operational markers from backend incident feed</p>
            </div>
            <Link className="text-xs font-semibold text-[#0D9488] hover:underline" to="/department/map">
              Open Full Map →
            </Link>
          </div>
          {loading ? (
            <Spinner label="Loading map incidents…" />
          ) : (
            <IncidentMap incidents={list} selectedId={selected?.incident_id} onSelect={setSelected} className="h-[26rem]" ariaLabel="Control room incident map" />
          )}
          {selected && (
            <p className="mt-2 text-xs">
              Selected: <Link className="font-semibold text-[#0D9488] underline" to={`/department/incidents/${encodeURIComponent(selected.incident_id)}`}>{selected.incident_id} — open details</Link>
            </p>
          )}
        </section>

        <div className="space-y-6">
          {/* G. Important Alerts */}
          <section className="panel overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
              <h2 className="panel-title flex items-center gap-2">
                <Bell className="h-4 w-4 text-[#DC2626]" aria-hidden="true" />
                Important Alerts
              </h2>
              <Link to="/department/sos" className="text-xs font-semibold text-[#DC2626] hover:underline">SOS Queue</Link>
            </div>
            {critical.length === 0 && pendingVerification.length === 0 ? (
              <div className="p-4 text-sm text-[#64748B]">No unacknowledged critical alerts right now.</div>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] text-sm">
                {critical.slice(0, 3).map((c) => (
                  <li key={c.incident_id} className="flex items-start justify-between gap-2 bg-red-50/60 px-4 py-3">
                    <div>
                      <p className="font-bold text-[#DC2626]">Critical · {c.incident_id}</p>
                      <p className="line-clamp-1 text-xs text-[#172B4D]">{c.description}</p>
                    </div>
                    <Link to={`/department/incidents/${encodeURIComponent(c.incident_id)}`} className="shrink-0 text-xs font-semibold text-[#DC2626] underline">
                      Open
                    </Link>
                  </li>
                ))}
                {pendingVerification.slice(0, 3).map((p) => (
                  <li key={p.incident_id} className="flex items-start justify-between gap-2 px-4 py-3">
                    <div>
                      <p className="font-semibold text-[#D97706]">Pending verification · {p.incident_id}</p>
                      <p className="line-clamp-1 text-xs text-[#64748B]">{p.description}</p>
                    </div>
                    <Link to={`/department/incidents/${encodeURIComponent(p.incident_id)}`} className="shrink-0 text-xs font-semibold text-[#0D9488] underline">
                      Review
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* F. Recent Activity Feed */}
          <section className="panel overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
              <h2 className="panel-title">Recent Activity Feed</h2>
              <Link to="/department/audit" className="text-xs font-semibold text-[#0D9488] hover:underline">Audit History</Link>
            </div>
            {recent.length === 0 ? (
              <div className="p-4 text-sm text-[#64748B]">No recent operational activity recorded.</div>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] text-xs">
                {recent.slice(0, 5).map((i) => (
                  <li key={i.incident_id} className="flex items-center justify-between gap-2 px-4 py-2.5">
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-[#10243A]">
                        {i.incident_id} · {i.status.replace(/_/g, ' ')}
                      </p>
                      <p className="truncate text-[#64748B]">{i.hazard_type} ({i.severity})</p>
                    </div>
                    <span className="shrink-0 text-[11px] text-[#64748B]">{formatDateTime(i.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>

      {/* C. Live Emergency Overview Table */}
      <section className="panel overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
          <div>
            <h2 className="panel-title">Live Emergency Overview</h2>
            <p className="text-xs text-[#64748B]">Recent incidents from the database</p>
          </div>
          <Link to="/department/incidents" className="text-xs font-semibold text-[#0D9488] hover:underline">
            All Incidents →
          </Link>
        </div>
        {loading ? (
          <div className="p-6"><Spinner label="Loading incidents…" /></div>
        ) : recent.length === 0 ? (
          <EmptyState title="No incidents reported yet">New citizen reports will appear here.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[46rem] text-left text-sm">
              <thead className="border-b border-[#E2E8F0] bg-[#F4F7FA] text-xs font-semibold text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">Incident ID</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Severity</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Reported</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {recent.map((i) => (
                  <tr key={i.incident_id} className="hover:bg-[#F4F7FA]/60">
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-[#10243A]">{i.incident_id}</td>
                    <td className="px-4 py-3"><HazardLabel value={i.hazard_type} /></td>
                    <td className="px-4 py-3"><SeverityBadge value={i.severity} /></td>
                    <td className="px-4 py-3"><StatusBadge value={i.status} /></td>
                    <td className="px-4 py-3 text-xs text-[#64748B]">{formatDateTime(i.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <Link to={`/department/incidents/${encodeURIComponent(i.incident_id)}`} className="text-xs font-semibold text-[#0D9488] hover:underline">
                        View Details
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* E. Department Activity Overview */}
      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="panel-title">Department Activity Overview</h2>
          <Link to="/department/departments" className="text-xs font-semibold text-[#0D9488] hover:underline">
            Manage Departments →
          </Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {DEPARTMENTS.map((d) => (
            <Link
              key={d.key}
              to="/department/departments"
              className="rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel transition hover:-translate-y-0.5 hover:border-[#0D9488]/40"
            >
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-[#10243A]">{d.name}</h3>
                <span className="rounded-full bg-teal-50 px-2 py-0.5 text-[10px] font-semibold text-[#0D9488]">
                  Active
                </span>
              </div>
              <p className="mt-1 text-xs text-[#64748B]">{d.desc}</p>
              <p className="mt-3 text-[11px] font-medium text-[#64748B]">
                Live per-department assignment metrics require the department-assignments API endpoint.
              </p>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
