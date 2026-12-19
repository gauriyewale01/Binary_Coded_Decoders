import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  RefreshCw, ClipboardList, Clock, Boxes, AlertTriangle, Warehouse,
  Store, Truck, CheckCircle2, ArrowUpRight, Calendar, PackageCheck
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { Spinner, EmptyState } from '@/components/common/Feedback';
import { IncidentMap } from '@/components/map/IncidentMap';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { useAuth } from '@/context/AuthContext';
import { useIncidents } from '@/hooks/useIncidents';
import { formatDateTime } from '@/utils/format';

const RESOURCE_CATEGORIES = [
  { name: 'Food Supplies', desc: 'Food grains, packaged food, ready-to-eat meals' },
  { name: 'Drinking Water', desc: 'Safe potable water and purification supplies' },
  { name: 'Medical Relief Supplies', desc: 'Approved medical relief materials via inventory' },
  { name: 'Shelter Materials', desc: 'Tarpaulins, tents, blankets, and clothing' },
  { name: 'Essential Goods', desc: 'Hygiene kits, sanitation, and household essentials' },
  { name: 'Other Relief Resources', desc: 'Additional relief stock tracked in backend' },
];

export default function FoodResourcesDashboard() {
  const { incidents, loading, error, reload } = useIncidents();
  const { user } = useAuth();
  const [selected, setSelected] = useState(null);

  const list = Array.isArray(incidents) ? incidents : [];
  const active = list.filter((i) => i.status !== 'resolved');
  const resolved = list.filter((i) => i.status === 'resolved');
  const recent = [...list].sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 6);

  const roleLabel = user?.departmentRole || 'Food & Resources Department Head';
  const now = new Date().toLocaleString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

  const statCards = [
    { label: 'Active Resource Requests', value: '—', desc: 'Needs resource requests API', icon: ClipboardList, color: '#16A34A', to: '/food-resources/requests' },
    { label: 'Pending Requests', value: '—', desc: 'Needs resource requests API', icon: Clock, color: '#D97706', to: '/food-resources/requests' },
    { label: 'Available Inventory Items', value: '—', desc: 'Needs inventory API', icon: Boxes, color: '#0D9488', to: '/food-resources/inventory' },
    { label: 'Critical Shortages', value: '—', desc: 'Needs shortage API', icon: AlertTriangle, color: '#DC2626', to: '/food-resources/shortages' },
    { label: 'Active Warehouses', value: '—', desc: 'Needs warehouse API', icon: Warehouse, color: '#2563EB', to: '/food-resources/warehouses' },
    { label: 'Active Distribution Centres', value: '—', desc: 'Needs distribution API', icon: Store, color: '#16A34A', to: '/food-resources/distribution-centres' },
    { label: 'Ongoing Deliveries', value: '—', desc: 'Needs delivery tracking API', icon: Truck, color: '#EA580C', to: '/food-resources/deliveries' },
    { label: 'Completed Distributions', value: resolved.length, desc: 'Resolved incidents in feed', icon: CheckCircle2, color: '#16A34A', to: '/food-resources/distributions' },
  ];

  return (
    <div className="space-y-6">
      {/* Welcome Banner */}
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-[#10243A] via-[#193B5A] to-[#16A34A]/90 p-6 text-white shadow-sm">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="mb-1 text-[11px] font-bold uppercase tracking-[.16em] text-emerald-200">
              Relief Supply &amp; Distribution Operations
            </p>
            <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">
              AEGIS Food &amp; Resources Operations
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-blue-100">
              Coordinate essential supplies, manage inventory and monitor relief distribution.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-blue-100/90">
              <span>Officer: <strong className="text-white">{user?.name || 'Resources Officer'}</strong></span>
              <span>Role: <strong className="text-white">{roleLabel}</strong></span>
              {user?.organization && <span>Organization: <strong className="text-white">{user.organization}</strong></span>}
              <span>Region: <strong className="text-white">{user?.jurisdiction || 'Assigned Region'}</strong></span>
              <span className="inline-flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                {now}
              </span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Link
              to="/food-resources/inventory"
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#16A34A] px-3.5 py-2 text-xs font-bold text-white shadow hover:bg-green-700"
            >
              <PackageCheck className="h-4 w-4" aria-hidden="true" />
              Inventory
            </Link>
            <Button variant="outline" size="sm" className="border-white/30 bg-white/10 text-white hover:bg-white/20" onClick={reload} loading={loading}>
              {!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
              Refresh
            </Button>
          </div>
        </div>
      </section>

      {error && <Alert variant="error" title="Could not load incident context">{error}</Alert>}

      {/* Statistics Cards */}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {statCards.map((s) => {
          const Icon = s.icon;
          return (
            <Link
              key={s.label}
              to={s.to}
              className="group rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel transition hover:-translate-y-0.5 hover:border-[#16A34A]/40 hover:shadow-md"
              style={{ borderLeft: `4px solid ${s.color}` }}
            >
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-semibold text-[#64748B]">{s.label}</p>
                  <p className="mt-1 text-3xl font-extrabold text-[#10243A]">{s.value}</p>
                </div>
                <span className="rounded-lg bg-[#F4F7FA] p-2" style={{ color: s.color }}>
                  <Icon className="h-5 w-5" aria-hidden="true" />
                </span>
              </div>
              <div className="mt-2 flex items-center justify-between text-[11px] text-[#64748B]">
                <span>{s.desc}</span>
                <span className="inline-flex items-center font-semibold text-[#16A34A] opacity-80 group-hover:opacity-100">
                  Open <ArrowUpRight className="h-3 w-3" />
                </span>
              </div>
            </Link>
          );
        })}
      </section>

      {/* Resource Categories Overview */}
      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="panel-title">Resource Overview</h2>
          <Link to="/food-resources/inventory" className="text-xs font-semibold text-[#16A34A] hover:underline">
            Manage Inventory →
          </Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {RESOURCE_CATEGORIES.map((c) => (
            <div key={c.name} className="rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-panel">
              <h3 className="text-sm font-bold text-[#10243A]">{c.name}</h3>
              <p className="mt-1 text-xs text-[#64748B]">{c.desc}</p>
              <p className="mt-3 text-[11px] font-medium text-[#64748B]">
                Live stock quantities populate once the inventory API endpoint is connected.
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* Map & Recent Incidents */}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <section className="panel p-4" aria-labelledby="frmap">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 id="frmap" className="panel-title">Disaster &amp; Relief Context Map</h2>
              <p className="text-xs text-[#64748B]">Active incidents from backend feed (no fabricated delivery tracking)</p>
            </div>
            <Link to="/food-resources/map" className="text-xs font-semibold text-[#16A34A] hover:underline">
              Resource Operations Map →
            </Link>
          </div>
          {loading ? (
            <Spinner label="Loading map…" />
          ) : (
            <IncidentMap incidents={list} selectedId={selected?.incident_id} onSelect={setSelected} className="h-[24rem]" ariaLabel="Food and resources map" />
          )}
        </section>

        <section className="panel overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
            <h2 className="panel-title">Active Incident Context</h2>
            <span className="text-xs font-semibold text-[#16A34A]">{active.length} Open</span>
          </div>
          {loading ? (
            <div className="p-6"><Spinner label="Loading incidents…" /></div>
          ) : recent.length === 0 ? (
            <EmptyState title="No recent incidents">Active incidents requiring relief resources will appear here.</EmptyState>
          ) : (
            <ul className="divide-y divide-[#E2E8F0] text-xs">
              {recent.map((i) => (
                <li key={i.incident_id} className="flex items-center justify-between gap-2 px-4 py-3">
                  <div className="min-w-0">
                    <p className="truncate font-semibold text-[#10243A]">{i.incident_id} · <HazardLabel value={i.hazard_type} /></p>
                    <p className="truncate text-[#64748B]">{i.description}</p>
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-1">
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
  );
}
