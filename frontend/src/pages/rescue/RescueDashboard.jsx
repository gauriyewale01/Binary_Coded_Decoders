import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  RefreshCw, ShieldAlert, Siren, Clock, Activity, Users, AlertOctagon,
  CheckCircle2, ArrowUpRight, Calendar, Radio
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { Spinner, EmptyState } from '@/components/common/Feedback';
import { IncidentMap } from '@/components/map/IncidentMap';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { useAuth } from '@/context/AuthContext';
import { useIncidents } from '@/hooks/useIncidents';
import { formatDateTime } from '@/utils/format';

export default function RescueDashboard() {
  const { incidents, loading, error, reload } = useIncidents();
  const { user } = useAuth();
  const [selected, setSelected] = useState(null);

  const list = Array.isArray(incidents) ? incidents : [];
  const active = list.filter((i) => i.status !== 'resolved');
  const critical = active.filter((i) => i.severity === 'critical');
  const assigned = list.filter((i) => i.status === 'response_assigned' || i.status === 'in_progress');
  const pendingAck = list.filter((i) => i.status === 'reported');
  const completed = list.filter((i) => i.status === 'resolved');
  const recent = [...list].sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 6);

  const roleLabel = user?.departmentRole || 'Rescue Department Head';
  const now = new Date().toLocaleString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

  const statCards = [
    { label: 'Active Rescue Incidents', value: active.length, desc: 'Open emergency incidents', icon: ShieldAlert, color: '#DC2626', to: '/rescue/incidents' },
    { label: 'New Assignments', value: assigned.length, desc: 'Routed to rescue response', icon: Siren, color: '#EA580C', to: '/rescue/assignments' },
    { label: 'Pending Acknowledgements', value: pendingAck.length, desc: 'Awaiting initial review', icon: Clock, color: '#D97706', to: '/rescue/incidents' },
    { label: 'Ongoing Rescue Operations', value: assigned.length, desc: 'Active field response', icon: Activity, color: '#0D9488', to: '/rescue/field-updates' },
    { label: 'Available Teams', value: '—', desc: 'Needs team roster API', icon: Users, color: '#16A34A', to: '/rescue/availability' },
    { label: 'Busy Teams', value: '—', desc: 'Needs team roster API', icon: Users, color: '#2563EB', to: '/rescue/teams' },
    { label: 'Blocked Operations', value: '—', desc: 'Needs blocker status API', icon: AlertOctagon, color: '#991B1B', to: '/rescue/requirements' },
    { label: 'Completed Rescue Operations', value: completed.length, desc: 'Resolved in database', icon: CheckCircle2, color: '#16A34A', to: '/rescue/incidents' },
  ];

  return (
    <div className="space-y-6">
      {/* A. Welcome Banner */}
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-[#10243A] via-[#193B5A] to-[#DC2626]/90 p-6 text-white shadow-sm">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="mb-1 text-[11px] font-bold uppercase tracking-[.16em] text-red-200">
              Rescue Department Command &amp; Field Coordination
            </p>
            <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">
              AEGIS Rescue Operations
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-blue-100">
              Coordinate rescue teams, manage emergency assignments and monitor field operations.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-blue-100/90">
              <span>Officer: <strong className="text-white">{user?.name || 'Rescue Officer'}</strong></span>
              <span>Role: <strong className="text-white">{roleLabel}</strong></span>
              {user?.organization && <span>Organization: <strong className="text-white">{user.organization}</strong></span>}
              <span>Jurisdiction: <strong className="text-white">{user?.jurisdiction || 'Assigned Sector'}</strong></span>
              <span className="inline-flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                {now}
              </span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Link
              to="/rescue/field-updates"
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#DC2626] px-3.5 py-2 text-xs font-bold text-white shadow hover:bg-red-700"
            >
              <Radio className="h-4 w-4" aria-hidden="true" />
              Post Field Update
            </Link>
            <Button variant="outline" size="sm" className="border-white/30 bg-white/10 text-white hover:bg-white/20" onClick={reload} loading={loading}>
              {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
              Refresh
            </Button>
          </div>
        </div>
      </section>

      {error && <Alert variant="error" title="Could not load rescue incidents">{error}</Alert>}

      {/* B. Emergency Statistics Cards */}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {statCards.map((s) => {
          const Icon = s.icon;
          return (
            <Link
              key={s.label}
              to={s.to}
              className="group rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel transition hover:-translate-y-0.5 hover:border-[#DC2626]/40 hover:shadow-md"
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
                <span className="inline-flex items-center font-semibold text-[#DC2626] opacity-80 group-hover:opacity-100">
                  Details <ArrowUpRight className="h-3 w-3" />
                </span>
              </div>
            </Link>
          );
        })}
      </section>

      {/* F. Rescue Operations Map & H. Critical Alerts */}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <section className="panel p-4" aria-labelledby="rmap">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 id="rmap" className="panel-title">Rescue Operations Map</h2>
              <p className="text-xs text-[#64748B]">Active incidents and authorized locations (no fabricated live team tracking)</p>
            </div>
            <Link to="/rescue/map" className="text-xs font-semibold text-[#DC2626] hover:underline">
              Full Operations Map →
            </Link>
          </div>
          {loading ? (
            <Spinner label="Loading rescue map…" />
          ) : (
            <IncidentMap incidents={list} selectedId={selected?.incident_id} onSelect={setSelected} className="h-[26rem]" ariaLabel="Rescue operations map" />
          )}
          {selected && (
            <p className="mt-2 text-xs">
              Selected: <Link className="font-semibold text-[#DC2626] underline" to={`/department/incidents/${encodeURIComponent(selected.incident_id)}`}>{selected.incident_id} — open incident details</Link>
            </p>
          )}
        </section>

        <div className="space-y-6">
          {/* H. Critical Alerts */}
          <section className="panel overflow-hidden border-red-200">
            <div className="flex items-center justify-between border-b border-red-100 bg-red-50/70 px-4 py-3">
              <h2 className="panel-title flex items-center gap-2 text-[#DC2626]">
                <Siren className="h-4 w-4" aria-hidden="true" />
                Critical Rescue Alerts
              </h2>
              <Link to="/rescue/sos" className="text-xs font-semibold text-[#DC2626] hover:underline">SOS Queue</Link>
            </div>
            {critical.length === 0 ? (
              <div className="p-4 text-sm text-[#64748B]">No critical rescue alerts currently flagged.</div>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] text-sm">
                {critical.slice(0, 4).map((c) => (
                  <li key={c.incident_id} className="flex items-start justify-between gap-2 px-4 py-3">
                    <div>
                      <p className="font-bold text-[#DC2626]">{c.incident_id} · {c.hazard_type}</p>
                      <p className="line-clamp-1 text-xs text-[#172B4D]">{c.description}</p>
                    </div>
                    <Link to={`/department/incidents/${encodeURIComponent(c.incident_id)}`} className="shrink-0 text-xs font-semibold text-[#DC2626] underline">
                      Open
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* G. Recent Field Updates */}
          <section className="panel overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
              <h2 className="panel-title">Recent Incident &amp; Field Activity</h2>
              <Link to="/rescue/field-updates" className="text-xs font-semibold text-[#DC2626] hover:underline">Field Updates</Link>
            </div>
            {recent.length === 0 ? (
              <div className="p-4 text-sm text-[#64748B]">No recent rescue updates recorded.</div>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] text-xs">
                {recent.slice(0, 5).map((i) => (
                  <li key={i.incident_id} className="flex items-center justify-between gap-2 px-4 py-2.5">
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-[#10243A]">{i.incident_id} · <HazardLabel value={i.hazard_type} /></p>
                      <p className="truncate text-[#64748B]">{i.description}</p>
                    </div>
                    <span className="shrink-0 text-[11px] text-[#64748B]">{formatDateTime(i.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>

      {/* C & D. Assigned & Active Rescue Operations */}
      <section className="panel overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
          <div>
            <h2 className="panel-title">Assigned &amp; Active Rescue Incidents</h2>
            <p className="text-xs text-[#64748B]">Live incidents from the AEGIS backend</p>
          </div>
          <Link to="/rescue/incidents" className="text-xs font-semibold text-[#DC2626] hover:underline">
            All Assigned Incidents →
          </Link>
        </div>
        {loading ? (
          <div className="p-6"><Spinner label="Loading incidents…" /></div>
        ) : active.length === 0 ? (
          <EmptyState title="No active rescue incidents">Active incidents routed to Rescue will appear here.</EmptyState>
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
                {active.slice(0, 8).map((i) => (
                  <tr key={i.incident_id} className="hover:bg-[#F4F7FA]/60">
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-[#10243A]">{i.incident_id}</td>
                    <td className="px-4 py-3"><HazardLabel value={i.hazard_type} /></td>
                    <td className="px-4 py-3"><SeverityBadge value={i.severity} /></td>
                    <td className="px-4 py-3"><StatusBadge value={i.status} /></td>
                    <td className="px-4 py-3 text-xs text-[#64748B]">{formatDateTime(i.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <Link to={`/department/incidents/${encodeURIComponent(i.incident_id)}`} className="text-xs font-semibold text-[#DC2626] hover:underline">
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
    </div>
  );
}
