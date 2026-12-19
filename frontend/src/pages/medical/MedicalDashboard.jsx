import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  RefreshCw, Siren, AlertTriangle, Building2, Ambulance, Users,
  HeartPulse, ArrowLeftRight, Pill, ArrowUpRight, Calendar
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { Spinner, EmptyState } from '@/components/common/Feedback';
import { IncidentMap } from '@/components/map/IncidentMap';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { useAuth } from '@/context/AuthContext';
import { useIncidents } from '@/hooks/useIncidents';
import { formatDateTime } from '@/utils/format';

export default function MedicalDashboard() {
  const { incidents, loading, error, reload } = useIncidents();
  const { user } = useAuth();
  const [selected, setSelected] = useState(null);

  const list = Array.isArray(incidents) ? incidents : [];
  const active = list.filter((i) => i.status !== 'resolved');
  const critical = active.filter((i) => i.severity === 'critical');
  const recent = [...list].sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 6);

  const roleLabel = user?.departmentRole || 'Medical Department Head';
  const now = new Date().toLocaleString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

  const statCards = [
    { label: 'Active Medical Requests', value: active.length, desc: 'Open emergency incidents', icon: Siren, color: '#2563EB', to: '/medical/requests' },
    { label: 'Critical Medical Requests', value: critical.length, desc: 'Critical severity incidents', icon: AlertTriangle, color: '#DC2626', to: '/medical/requests' },
    { label: 'Available Hospitals', value: '—', desc: 'Needs hospital availability API', icon: Building2, color: '#16A34A', to: '/medical/hospital-availability' },
    { label: 'Available Ambulances', value: '—', desc: 'Needs ambulance fleet API', icon: Ambulance, color: '#0D9488', to: '/medical/ambulances' },
    { label: 'Active Medical Teams', value: '—', desc: 'Needs medical team API', icon: Users, color: '#2563EB', to: '/medical/teams' },
    { label: 'Patients Requiring Assistance', value: '—', desc: 'Needs patient triage API', icon: HeartPulse, color: '#DC2626', to: '/medical/requests' },
    { label: 'Pending Patient Transfers', value: '—', desc: 'Needs transfer queue API', icon: ArrowLeftRight, color: '#D97706', to: '/medical/transfers' },
    { label: 'Medical Resource Shortages', value: '—', desc: 'Needs medical stock API', icon: Pill, color: '#EA580C', to: '/medical/resources' },
  ];

  return (
    <div className="space-y-6">
      {/* Welcome Banner */}
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-[#10243A] via-[#193B5A] to-[#2563EB]/90 p-6 text-white shadow-sm">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="mb-1 text-[11px] font-bold uppercase tracking-[.16em] text-blue-200">
              Emergency Medical Command &amp; Hospital Coordination
            </p>
            <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">
              AEGIS Medical Operations
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-blue-100">
              Coordinate emergency medical assistance, hospitals, ambulances and medical teams.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-blue-100/90">
              <span>Officer: <strong className="text-white">{user?.name || 'Medical Officer'}</strong></span>
              <span>Role: <strong className="text-white">{roleLabel}</strong></span>
              {user?.organization && <span>Organization / Hospital: <strong className="text-white">{user.organization}</strong></span>}
              <span>Jurisdiction: <strong className="text-white">{user?.jurisdiction || 'Assigned Jurisdiction'}</strong></span>
              <span className="inline-flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                {now}
              </span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Link
              to="/medical/hospital-availability"
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#2563EB] px-3.5 py-2 text-xs font-bold text-white shadow hover:bg-blue-700"
            >
              <Building2 className="h-4 w-4" aria-hidden="true" />
              Hospital Status
            </Link>
            <Button variant="outline" size="sm" className="border-white/30 bg-white/10 text-white hover:bg-white/20" onClick={reload} loading={loading}>
              {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
              Refresh
            </Button>
          </div>
        </div>
      </section>

      {error && <Alert variant="error" title="Could not load medical incident context">{error}</Alert>}

      {/* Statistics Cards */}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {statCards.map((s) => {
          const Icon = s.icon;
          return (
            <Link
              key={s.label}
              to={s.to}
              className="group rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel transition hover:-translate-y-0.5 hover:border-[#2563EB]/40 hover:shadow-md"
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
                <span className="inline-flex items-center font-semibold text-[#2563EB] opacity-80 group-hover:opacity-100">
                  Open <ArrowUpRight className="h-3 w-3" />
                </span>
              </div>
            </Link>
          );
        })}
      </section>

      {/* Emergency Alerts & Overviews */}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <section className="panel p-4" aria-labelledby="medmap">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 id="medmap" className="panel-title">Medical Operations Map</h2>
              <p className="text-xs text-[#64748B]">Incident locations from backend (no fabricated live ambulance/patient tracking)</p>
            </div>
            <Link to="/medical/map" className="text-xs font-semibold text-[#2563EB] hover:underline">
              Full Medical Map →
            </Link>
          </div>
          {loading ? (
            <Spinner label="Loading medical map…" />
          ) : (
            <IncidentMap incidents={list} selectedId={selected?.incident_id} onSelect={setSelected} className="h-[24rem]" ariaLabel="Medical operations map" />
          )}
        </section>

        <div className="space-y-6">
          <section className="panel overflow-hidden border-red-200">
            <div className="flex items-center justify-between border-b border-red-100 bg-red-50/70 px-4 py-3">
              <h2 className="panel-title flex items-center gap-2 text-[#DC2626]">
                <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                Critical Medical Alerts
              </h2>
              <Link to="/medical/requests" className="text-xs font-semibold text-[#DC2626] hover:underline">All Requests</Link>
            </div>
            {critical.length === 0 ? (
              <div className="p-4 text-sm text-[#64748B]">No critical medical alerts currently flagged.</div>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] text-sm">
                {critical.slice(0, 4).map((c) => (
                  <li key={c.incident_id} className="flex items-start justify-between gap-2 px-4 py-3">
                    <div>
                      <p className="font-bold text-[#DC2626]">{c.incident_id} · {c.hazard_type}</p>
                      <p className="line-clamp-1 text-xs text-[#172B4D]">{c.description}</p>
                    </div>
                    <Link to={`/department/incidents/${encodeURIComponent(c.incident_id)}`} className="shrink-0 text-xs font-semibold text-[#2563EB] underline">
                      Open
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="panel overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
              <h2 className="panel-title">Recent Incident Feed</h2>
              <Link to="/medical/assignments" className="text-xs font-semibold text-[#2563EB] hover:underline">Assignments</Link>
            </div>
            {loading ? (
              <div className="p-6"><Spinner label="Loading incidents…" /></div>
            ) : recent.length === 0 ? (
              <EmptyState title="No recent medical incidents">Incident feeds will appear here.</EmptyState>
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
