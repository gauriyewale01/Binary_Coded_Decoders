export function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString(undefined, { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}
export const formatCoord = (n) => (typeof n === 'number' && Number.isFinite(n) ? n.toFixed(5) : '—');
export const isValidLat = (n) => Number.isFinite(n) && n >= -90 && n <= 90;
export const isValidLng = (n) => Number.isFinite(n) && n >= -180 && n <= 180;
