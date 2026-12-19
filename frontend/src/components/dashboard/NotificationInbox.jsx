import { useCallback, useEffect, useState } from 'react';
import { Bell, Check, RefreshCw } from 'lucide-react';
import { request } from '@/services/api';
import { PageTitle, Spinner, EmptyState } from '@/components/common/Feedback';
import { Alert } from '@/components/common/Alert';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/context/AuthContext';

const normalizeDepartment = (value) => ({ 'Food & Resources': 'food-resources', Administration: 'administration' }[value] || String(value || 'all').toLowerCase());
export default function NotificationInbox({ admin = false }) {
  const { user } = useAuth();
  const department = admin ? 'all' : normalizeDepartment(user?.department);
  const userId = user?.id || '';
  const [rows, setRows] = useState([]), [loading, setLoading] = useState(true), [error, setError] = useState(''), [busy, setBusy] = useState('');
  const load = useCallback(async () => {
    setError('');
    try {
      const { data } = await request(`${admin ? '/api/v1/admin/notifications' : '/api/v1/notifications'}?department=${encodeURIComponent(department)}&user_id=${encodeURIComponent(userId)}`);
      setRows(data.notifications || []);
    } catch (e) { setError(e.message || 'Could not load notifications.'); }
    finally { setLoading(false); }
  }, [admin, department, userId]);
  useEffect(() => { load(); const timer = window.setInterval(load, 30000); return () => window.clearInterval(timer); }, [load]);
  const markRead = async (row) => {
    setBusy(row.notification_id);
    try { await request(`/api/v1/notifications/${encodeURIComponent(row.notification_id)}/read`, { method: 'PATCH', body: { user_id: userId || 'admin-console' } }); await load(); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  };
  return <div className="space-y-4"><PageTitle title="Notifications"><Button variant="outline" onClick={load}><RefreshCw className="h-4 w-4"/>Refresh</Button></PageTitle>{error && <Alert variant="error" title="Notifications unavailable">{error}</Alert>}{loading ? <div className="panel p-6"><Spinner label="Loading live notifications…"/></div> : rows.length === 0 ? <EmptyState title="No notifications yet">New SOS alerts, incident updates and organization events will appear here.</EmptyState> : <div className="space-y-3">{rows.map(row => <article key={row.notification_id} className={`panel flex items-start justify-between gap-4 p-4 ${row.is_read ? 'opacity-75' : 'border-l-4 border-l-teal-500'}`}><div className="flex gap-3"><Bell className="mt-1 h-5 w-5 shrink-0 text-teal-700"/><div><h2 className="font-semibold text-slate-900">{row.title}</h2><p className="mt-1 text-sm text-slate-600">{row.message}</p><p className="mt-2 text-xs text-slate-400">{row.target_department} · {row.created_at ? new Date(row.created_at).toLocaleString() : ''}</p></div></div>{row.is_read ? <span className="text-xs text-slate-500">Read</span> : <Button variant="outline" loading={busy === row.notification_id} onClick={() => markRead(row)}><Check className="h-4 w-4"/>Mark read</Button>}</article>)}</div>}</div>;
}
