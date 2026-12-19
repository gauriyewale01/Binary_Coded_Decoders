import { AlertTriangle, CheckCircle2, Clock, Loader2, Ban, MinusCircle, ShieldAlert } from 'lucide-react';
import { cn } from '@/utils/cn';
import { hazardMeta, severityMeta, statusMeta } from '@/utils/constants';

const pill = 'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold';

const STATUS_STYLE = {
  pending: { cls: 'bg-amber-50 text-amber-900 border-amber-300', icon: Clock },
  reported: { cls: 'bg-slate-100 text-slate-800 border-slate-300', icon: Clock },
  under_review: { cls: 'bg-blue-50 text-blue-800 border-blue-200', icon: Loader2 },
  assigned: { cls: 'bg-blue-50 text-blue-800 border-blue-200', icon: ShieldAlert },
  response_assigned: { cls: 'bg-teal-50 text-teal-800 border-teal-200', icon: ShieldAlert },
  acknowledged: { cls: 'bg-teal-50 text-teal-800 border-teal-200', icon: CheckCircle2 },
  in_progress: { cls: 'bg-teal-50 text-teal-800 border-teal-200', icon: Loader2 },
  blocked: { cls: 'bg-red-100 text-red-900 border-red-300', icon: Ban },
  completed: { cls: 'bg-green-50 text-green-800 border-green-300', icon: CheckCircle2 },
  resolved: { cls: 'bg-green-50 text-green-800 border-green-300', icon: CheckCircle2 },
  rejected: { cls: 'bg-red-50 text-red-800 border-red-300', icon: Ban },
  unavailable: { cls: 'bg-slate-100 text-slate-600 border-slate-300', icon: MinusCircle },
};

export const SeverityBadge = ({ value }) => {
  const m = severityMeta(value);
  return (
    <span className={cn(pill, m.badge)}>
      <AlertTriangle className="h-3.5 w-3.5" style={{ color: m.color }} aria-hidden="true" />
      {m.label}
    </span>
  );
};

export const StatusBadge = ({ value }) => {
  const m = statusMeta(value);
  const key = String(value || 'reported').trim().toLowerCase().replace(/[\s-]+/g, '_');
  const style = STATUS_STYLE[key] || { cls: m.badge, icon: Clock };
  const Icon = style.icon;
  return (
    <span className={cn(pill, style.cls)}>
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {m.label}
    </span>
  );
};

export const HazardLabel = ({ value, className }) => {
  const m = hazardMeta(value);
  const Icon = m.icon;
  return (
    <span className={cn('inline-flex items-center gap-1.5 font-semibold text-ink-primary', className)}>
      <Icon className="h-4 w-4 text-navy-700" aria-hidden="true" />
      {m.label}
    </span>
  );
};
