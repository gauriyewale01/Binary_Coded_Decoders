import { Loader2, Inbox } from 'lucide-react';

export const Spinner = ({ label = 'Loading…' }) => (
  <div role="status" className="flex items-center gap-2 py-8 text-sm text-slate-700"><Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />{label}</div>
);

export const EmptyState = ({ title, children, action }) => (
  <div className="flex flex-col items-center px-4 py-10 text-center">
    <Inbox className="h-9 w-9 text-navy-300" aria-hidden="true" />
    <p className="mt-3 font-semibold text-navy-900">{title}</p>
    {children && <p className="mt-1 max-w-sm text-sm text-slate-600">{children}</p>}
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const PageTitle = ({ title, children }) => (
  <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
    <h1 className="text-2xl font-bold text-navy-900">{title}</h1>
    {children}
  </div>
);
