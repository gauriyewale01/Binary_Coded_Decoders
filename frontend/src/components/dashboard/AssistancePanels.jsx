import { useEffect, useState } from 'react';
import { Building2, Megaphone, Phone, RefreshCw, MapPin, Info } from 'lucide-react';
import { request } from '@/services/api';
import { EMERGENCY_CONTACTS } from '@/data/safety';
import { EmptyState } from '@/components/common/Feedback';
import { Button } from '@/components/ui/button';

export function SheltersPanel({ compact = false }) {
  const [items, setItems] = useState([]); const [loading, setLoading] = useState(true); const [error, setError] = useState('');
  const load = async () => { setLoading(true); setError(''); try { const { data } = await request('/api/v1/public/relief-centres'); setItems(Array.isArray(data.centres) ? data.centres : []); } catch (e) { setItems([]); setError(e.message); } finally { setLoading(false); } };
  useEffect(() => { load(); }, []);
  return <section className="panel" aria-labelledby="shelters-h"><div className="flex items-center justify-between border-b border-surface-line px-4 py-3"><h2 id="shelters-h" className="panel-title flex items-center gap-2"><Building2 className="h-5 w-5"/>Verified relief centres</h2><Button variant="ghost" size="sm" onClick={load} aria-label="Refresh relief centres"><RefreshCw className="h-4 w-4"/></Button></div>{loading ? <p className="p-4 text-sm text-slate-600">Loading verified centres…</p> : error ? <p className="p-4 text-sm text-amber-800">Live relief-centre information is currently unavailable. {error}</p> : items.length ? <ul className="divide-y divide-surface-line">{items.slice(0, compact ? 3 : 20).map((x) => <li key={x.id || x.centre_id} className="px-4 py-3"><b className="text-sm">{x.name}</b><p className="mt-1 flex items-center gap-1 text-xs text-slate-600"><MapPin className="h-3 w-3"/>{x.address || x.location}</p>{x.phone && <a className="text-sm font-semibold text-navy-700 underline" href={`tel:${x.phone}`}>{x.phone}</a>}</li>)}</ul> : <EmptyState title="No verified relief centres available">Verified shelter and relief-centre details will appear here when published by the response authority.</EmptyState>}</section>;
}

export function AnnouncementsPanel() {
  const [items, setItems] = useState([]); const [loading, setLoading] = useState(true);
  useEffect(() => { let active = true; request('/api/v1/public/announcements').then(({data}) => { if (active) setItems(Array.isArray(data.announcements) ? data.announcements : []); }).catch(() => { if (active) setItems([]); }).finally(() => { if (active) setLoading(false); }); return () => { active = false; }; }, []);
  return <section className="panel" aria-labelledby="ann-h"><div className="border-b border-surface-line px-4 py-3"><h2 id="ann-h" className="panel-title flex items-center gap-2"><Megaphone className="h-5 w-5"/>Official safety announcements</h2></div>{loading ? <p className="p-4 text-sm text-slate-600">Checking for official updates…</p> : items.length ? <ul className="divide-y divide-surface-line">{items.map(a => <li key={a.id} className="px-4 py-3"><b className="text-sm">{a.title}</b><p className="mt-1 text-sm text-slate-700">{a.body}</p></li>)}</ul> : <EmptyState title="No active official announcements">There are no published announcements available right now. Check this section again for verified updates.</EmptyState>}</section>;
}

export function ContactsPanel() {
  return <section className="panel" aria-labelledby="contacts-h"><div className="border-b border-surface-line px-4 py-3"><h2 id="contacts-h" className="panel-title flex items-center gap-2"><Phone className="h-5 w-5"/>Emergency contacts · India</h2></div><ul className="divide-y divide-surface-line">{EMERGENCY_CONTACTS.slice(0,1).map(c => <li key={c.number} className="flex items-center justify-between gap-3 px-4 py-4"><div><p className="text-sm font-semibold">{c.name}</p><p className="text-xs text-slate-600">{c.note}</p></div><a href={`tel:${c.number}`} className="inline-flex h-11 min-w-[5rem] items-center justify-center rounded-md bg-alert-red px-4 text-lg font-bold text-white">{c.number}</a></li>)}</ul><p className="flex items-start gap-2 border-t border-surface-line px-4 py-3 text-xs text-slate-600"><Info className="h-4 w-4 shrink-0"/>For immediate danger, call 112. AEGIS is not a replacement for emergency services.</p></section>;
}
