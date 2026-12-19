import { useEffect, useRef, useState } from 'react';
import { Bell, Megaphone, RefreshCw, CheckCircle2 } from 'lucide-react';
import { PageTitle, EmptyState, Spinner } from '@/components/common/Feedback';
import { Button } from '@/components/ui/button';
import { request } from '@/services/api';
import { useLanguage } from '@/context/LanguageContext';
import { useAuth } from '@/context/AuthContext';

export default function Notifications() {
  const { t } = useLanguage();
  const { user } = useAuth();
  const [items, setItems] = useState([]);
  const seenRef = useRef(new Set());
  const initializedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [readIds, setReadIds] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('aegis.readNotifs') || '[]');
    } catch {
      return [];
    }
  });

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const { data } = await request('/api/v1/public/announcements');
      const announcements = (Array.isArray(data.announcements) ? data.announcements : []).map((a) => ({ ...a, id: a.id || a.announcement_id, body: a.body || a.message, source: a.source || 'Official announcement', category: a.category || 'announcement' }));
      let personal = [];
      if (user) {
        try {
          const result = await request('/api/v1/notifications?limit=100');
          const incoming = result.data.notifications || [];
          if (initializedRef.current) {
            const fresh = incoming.filter((n) => !seenRef.current.has(n.notification_id));
            fresh.forEach((n) => { if (typeof Notification !== 'undefined' && Notification.permission === 'granted') { try { new Notification(n.title || 'AEGIS notification', { body: n.message || 'An emergency update is available.' }); } catch { /* browser may block notifications */ } } });
          }
          incoming.forEach((n) => seenRef.current.add(n.notification_id));
          initializedRef.current = true;
          personal = incoming.map((n) => ({ id: n.notification_id, notification_id: n.notification_id, title: n.title, body: n.message, created_at: n.created_at, category: 'notification', is_read: n.is_read }));
        } catch { /* public announcements remain available if personal notification service is offline */ }
      }
      setItems([...personal, ...announcements].sort((a,b)=>new Date(b.created_at||0)-new Date(a.created_at||0)));
    } catch (e) {
      setItems([]);
      setError(e.message || 'Could not load notifications.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    if (!user) return undefined;
    const timer = setInterval(load, 15000);
    return () => clearInterval(timer);
  }, [user]);

  const markRead = (id) => {
    if (readIds.includes(id)) return;
    const next = [...readIds, id];
    setReadIds(next);
    localStorage.setItem('aegis.readNotifs', JSON.stringify(next));
    const item = items.find((a) => (a.id || a.announcement_id) === id);
    if (item?.notification_id) request(`/api/v1/notifications/${encodeURIComponent(item.notification_id)}/read`, { method: 'PATCH' }).catch(() => {});
  };

  const markAllRead = () => {
    const next = items.map((a, i) => a.id || a.announcement_id || i);
    setReadIds(next);
    localStorage.setItem('aegis.readNotifs', JSON.stringify(next));
    items.filter((item) => item.notification_id).forEach((item) => request(`/api/v1/notifications/${encodeURIComponent(item.notification_id)}/read`, { method: 'PATCH' }).catch(() => {}));
  };
  const enableDesktopNotifications = async () => {
    if (typeof Notification === 'undefined') { setError('This browser does not support desktop notifications.'); return; }
    const permission = await Notification.requestPermission();
    if (permission !== 'granted') setError('Browser notification permission was not granted.');
  };

  return (
    <div className="space-y-4">
      <PageTitle title={t('navNotifications')}>
        <div className="flex items-center gap-2">
          {user && <Button variant="outline" size="sm" onClick={enableDesktopNotifications}>Enable desktop alerts</Button>}
          {items.length > 0 && (
            <Button variant="outline" size="sm" onClick={markAllRead}>
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              Mark all read
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={load} loading={loading}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            {t('refresh')}
          </Button>
        </div>
      </PageTitle>

      <div className="citizen-section-card overflow-hidden">
        {loading ? (
          <div className="p-6"><Spinner label="Checking official alerts and notifications…" /></div>
        ) : error ? (
          <div className="p-6 text-sm text-amber-800">
            Live announcements and notifications are currently unavailable. {error}
          </div>
        ) : items.length === 0 ? (
          <EmptyState title="No active alerts or notifications">
            Verified public safety announcements and emergency alerts will appear here when published by the response authority.
          </EmptyState>
        ) : (
          <ul className="divide-y divide-[#E2E8F0]">
            {items.map((a, idx) => {
              const id = a.id || a.announcement_id || idx;
              const isRead = readIds.includes(id) || Boolean(a.is_read);
              return (
                <li
                  key={id}
                  onClick={() => markRead(id)}
                  className={`cursor-pointer px-5 py-4 transition hover:bg-slate-50 ${
                    isRead ? 'bg-white' : 'bg-teal-50/40'
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <span className={`mt-0.5 rounded-lg p-2 ${isRead ? 'bg-slate-100 text-slate-500' : 'bg-[#0D9488]/10 text-[#0D9488]'}`}>
                        {a.category === 'alert' ? <Bell className="h-4 w-4" /> : <Megaphone className="h-4 w-4" />}
                      </span>
                      <div>
                        <div className="flex items-center gap-2">
                          <h3 className="text-sm font-bold text-[#10243A]">{a.title}</h3>
                          {!isRead && <span className="h-2 w-2 rounded-full bg-[#0D9488]" aria-label="Unread" />}
                        </div>
                        <p className="mt-1 text-sm text-[#64748B]">{a.body}</p>
                        {(a.created_at || a.source) && (
                          <p className="mt-1.5 text-xs text-slate-400">
                            {a.source ? `${a.source} · ` : ''}{a.created_at || ''}
                          </p>
                        )}
                      </div>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
