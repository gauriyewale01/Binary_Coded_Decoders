import { useCallback, useEffect, useRef, useState } from 'react';

/** Load + auto-refresh (default 30 s) a Medical AI resource. Errors never blank previous data. */
export function useMedicalData(loader, { intervalMs = 30000 } = {}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [updatedAt, setUpdatedAt] = useState(null);
  const ref = useRef(loader);
  ref.current = loader;

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      setData(await ref.current());
      setError('');
      setUpdatedAt(new Date());
    } catch (e) {
      setError(e?.message || 'Request failed');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    reload();
    if (!intervalMs) return undefined;
    const t = setInterval(reload, intervalMs);
    return () => clearInterval(t);
  }, [reload, intervalMs]);

  return { data, error, loading, reload, updatedAt };
}
