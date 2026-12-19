/** Display helpers for AEGIS Food & Resources AI components. */

export function formatQuantity(value) {
  if (value === null || value === undefined) return 'not stated';
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  const num = Number(value);
  if (!Number.isFinite(num)) return String(value);
  if (Number.isInteger(num)) return String(num);
  return String(Number(num.toFixed(2)));
}

export function formatTimestamp(isoValue) {
  if (!isoValue || typeof isoValue !== 'string') return 'timestamp not recorded';
  const date = new Date(isoValue);
  if (Number.isNaN(date.getTime())) return `invalid timestamp (${isoValue})`;
  return `${date.toLocaleString()} (${isoValue})`;
}

export function formatAgeHours(ageHours) {
  if (ageHours === null || ageHours === undefined) return 'age unknown';
  const num = Number(ageHours);
  if (!Number.isFinite(num)) return 'age unknown';
  return `${formatQuantity(num)}h old`;
}

export function urgencyClass(urgency) {
  const key = String(urgency || '').toLowerCase();
  if (key === 'critical') return 'bg-red-100 text-red-800';
  if (key === 'high') return 'bg-orange-100 text-orange-800';
  if (key === 'medium') return 'bg-amber-100 text-amber-800';
  return 'bg-slate-100 text-slate-700';
}

export function statusClass(status) {
  const key = String(status || '').toLowerCase();
  if (key === 'shortage') return 'bg-red-100 text-red-800';
  if (key === 'surplus') return 'bg-emerald-100 text-emerald-800';
  if (key === 'balanced') return 'bg-slate-100 text-slate-700';
  return 'bg-slate-100 text-slate-700';
}

export function verificationLabel(item) {
  if (!item) return 'unknown';
  if (item.availability_status === 'verified') return 'verified';
  return 'reported (unverified)';
}

export function deliveryFlagLabels(delivery) {
  const flags = delivery?.flags || {
    delayed: Boolean(delivery?.is_delayed),
    blocked: Boolean(delivery?.is_blocked),
    incomplete: Boolean(delivery?.is_incomplete),
    overdue: Boolean(delivery?.is_overdue),
  };
  const labels = [];
  if (flags.delayed) labels.push('delayed');
  if (flags.blocked) labels.push('blocked');
  if (flags.incomplete) labels.push('incomplete');
  if (flags.overdue) labels.push('overdue');
  return labels;
}

export function isStaleAnalysis(analysis, staleAfterMinutes = 30) {
  if (!analysis || !analysis.generated_at) return true;
  const generated = new Date(analysis.generated_at);
  if (Number.isNaN(generated.getTime())) return true;
  return (Date.now() - generated.getTime()) / 60000 > staleAfterMinutes;
}
