import { useCallback, useEffect, useState } from 'react';
import { incidentService, myReports } from '@/services/incidentService';
import { useAuth } from '@/context/AuthContext';

export function useIncidents() {
  const { user } = useAuth();
  const [incidents, setIncidents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async (signal) => {
    if (!user) {
      setIncidents([]);
      setLoading(false);
      setError('');
      return;
    }
    setLoading(true);
    setError('');
    try {
      setIncidents(await incidentService.list({ signal }));
    } catch (e) {
      if (e?.name === 'AbortError') return;
      setIncidents([]);
      setError(e.message || 'Could not load incidents.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    const ctrl = new AbortController();
    load(ctrl.signal);
    return () => ctrl.abort();
  }, [load]);

  return { incidents, loading, error, reload: () => load() };
}

// Incidents belonging to this citizen: submitted from this device, or tagged with their reporter_id.
export function useMyIncidents(user) {
  const state = useIncidents();
  const ids = new Set(myReports.ids());
  const mine = state.incidents
    .filter((i) => ids.has(i.incident_id) || (user && i.reporter_id === user.id))
    .sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  return { ...state, mine };
}
