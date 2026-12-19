import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  RefreshCw, ClipboardList, ShieldAlert, AlertOctagon, Users,
  Activity, DoorOpen, LockKeyhole, Radio, ArrowUpRight, Calendar
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { Spinner, EmptyState } from '@/components/common/Feedback';
import { IncidentMap } from '@/components/map/IncidentMap';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { useAuth } from '@/context/AuthContext';
import { useIncidents } from '@/hooks/useIncidents';
import { formatDateTime } from '@/utils/format';

export default function SecurityDashboard() {
  const { incidents, loading, error, reload } = useIncidents();
  const { user } = useAuth();
  const [selected, setSelected] = useState(null);

  const list = Array.isArray(incidents) ? incidents : [];
  const active = list.filter((i) => i.status !== 'resolved');
  const critical = active.filter((i) => i.severity === 'critical');
  const recent = [...list].sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 6);

  const roleLabel = user?.departmentRole || 'Security Department Head';
  const now = new Date().toLocaleString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

  const statCards = [
    { label: 'Active Security Assignments', value: active.length, desc: 'Open security incidents', icon: ClipboardList, color: '#7C3AED', to: '/security/assignments' },
    { label: 'New Security Requests', value: '—', desc: 'Needs security request API', icon: ShieldAlert, color: '#2563EB', to: '/security/requests' },
    { label: 'Critical Security Incidents', value: critical.length, desc: 'Critical severity incidents', icon: AlertOctagon, color: '#DC2626', to: '/security/incidents' },
    { label: 'Available Teams', value: '—', desc: 'Needs team availability API', icon: Users, color: '#16A34A', to: '/security/team-availability' },
    { label: 'Busy Teams', value: '—', desc: 'Needs team status API', icon: Activity, color: '#EA580C', to: '/security/team-availability' },
    { label: 'Active Evacuation Operations', value: '—', desc: 'Needs evacuation API', icon: DoorOpen, color: '#0D9488', to: '/security/evacuation' },
    { label: 'Restricted Areas', value: '—', desc: 'Needs restricted-area API', icon: LockKeyhole, color: '#991B1B', to: '/security/restricted-areas' },
    { label: 'Pending Security Updates', value: '—', desc: 'Needs field-update API', icon: Radio, color: '#D97706', to: '/security/field-updates' },
  ];

  return (
    <div className="space-y-6">
      {/* Welcome Banner */}
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-[#10243A] via-[#193B5A] to-[#7C3AED]/90 p-6 text-white shadow-sm">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="mb-1 text-[11px] font-bold uppercase tracking-[.16em] text-purple-200">
              Emergency Security Coordination &amp; Public Safety Monitoring
            </p>
            <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">
              AEGIS Security Operations
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-purple-100">
              Coordinate public safety, security teams and emergency-site operations.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-purple-100/90">
              <span>Officer: <strong className="text-white">{user?.name || 'Security Officer'}</strong></span>
              <span>Role: <strong className="text-white">{roleLabel}</strong></span>
              {user?.organization && <span>Organization: <strong className="text-white">{user.organization}</strong></span>}
              <span>Jurisdiction: <strong className="text-white">{user?.jurisdiction || 'Assigned Jurisdiction'}</strong></span>
              <span className="inline-flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                {now}
              </span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Link
              to="/security/restricted-areas"
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#7C3AED] px-3.5 py-2 text-xs font-bold text-white shadow hover:bg-purple-700"
            >
              <LockKeyhole className="h-4 w-4" aria-hidden="true" />
              Restricted Areas
            </Link>
            <Button variant="outline" size="sm" className="border-white/30 bg-white/10 text-white hover:bg-white/20" onClick={reload} loading={loading}>
              {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
              Refresh
            </Button>
          </div>
        </div>
      </section>

      <div className="rounded-xl border border-purple-200 bg-purple-50/80 px-4 py-2.5 text-xs text-[#172B4D]">
        <strong>Command Notice:</strong> AEGIS is a coordination and monitoring platform and does not independently command police, military, or government forces. All actions must follow lawful authority and official command structures.
      </div>

      {error && <Alert variant="error" title="Could not load security incident context">{error}</Alert>}

      {/* Statistics Cards */}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {statCards.map((s) => {
          const Icon = s.icon;
          return (
            <Link
              key={s.label}
              to={s.to}
              className="group rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel transition hover:-translate-y-0.5 hover:border-[#7C3AED]/40 hover:shadow-md"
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
                <span className="inline-flex items-center font-semibold text-[#7C3AED] opacity-80 group-hover:opacity-100">
                  Open <ArrowUpRight className="h-3 w-3" />
                </span>
              </div>
            </Link>
          );
        })}
      </section>

      {/* Operations Map & Critical Alerts */}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <section className="panel p-4" aria-labelledby="secmap">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 id="secmap" className="panel-title">Security Operations Map</h2>
              <p className="text-xs text-[#64748B]">Incident locations from backend (no fabricated live team tracking)</p>
            </div>
            <Link to="/security/map" className="text-xs font-semibold text-[#7C3AED] hover:underline">
              Full Security Map →
            </Link>
          </div>
          {loading ? (
            <Spinner label="Loading security map…" />
          ) : (
            <IncidentMap incidents={list} selectedId={selected?.incident_id} onSelect={setSelected} className="h-[24rem]" ariaLabel="Security operations map" />
          )}
        </section>

        <div className="space-y-6">
          <section className="panel overflow-hidden border-red-200">
            <div className="flex items-center justify-between border-b border-red-100 bg-red-50/70 px-4 py-3">
              <h2 className="panel-title flex items-center gap-2 text-[#DC2626]">
                <AlertOctagon className="h-4 w-4" aria-hidden="true" />
                Critical Security Alerts
              </h2>
              <Link to="/security/incidents" className="text-xs font-semibold text-[#DC2626] hover:underline">All Incidents</Link>
            </div>
            {critical.length === 0 ? (
              <div className="p-4 text-sm text-[#64748B]">No critical security alerts currently flagged.</div>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] text-sm">
                {critical.slice(0, 4).map((c) => (
                  <li key={c.incident_id} className="flex items-start justify-between gap-2 px-4 py-3">
                    <div>
                      <p className="font-bold text-[#DC2626]">{c.incident_id} · {c.hazard_type}</p>
                      <p className="line-clamp-1 text-xs text-[#172B4D]">{c.description}</p>
                    </div>
                    <Link to={`/department/incidents/${encodeURIComponent(c.incident_id)}`} className="shrink-0 text-xs font-semibold text-[#7C3AED] underline">
                      Open
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="panel overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
              <h2 className="panel-title">Recent Security Incident Feed</h2>
              <Link to="/security/assignments" className="text-xs font-semibold text-[#7C3AED] hover:underline">Assignments</Link>
            </div>
            {loading ? (
              <div className="p-6"><Spinner label="Loading incidents…" /></div>
            ) : recent.length === 0 ? (
              <EmptyState title="No recent security incidents">Incident feeds will appear here.</EmptyState>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] text-xs">
                {recent.slice(0, 5).map((i) => (
                  <li key={i.incident_id} className="flex items-center justify-between gap-2 px-4 py-2.5">
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-[#10243A]">{i.incident_id} · <HazardLabel value={i.hazard_type} /></p>
                      <p className="truncate text-[#64748B]">{i.description}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <SeverityBadge value={i.severity} />
                      <StatusBadge value={i.status} />
                      <span className="text-[10px] text-[#64748B]">{formatDateTime(i.created_at)}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
