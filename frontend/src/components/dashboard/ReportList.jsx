import { Link } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';
import { HazardLabel, SeverityBadge, StatusBadge } from '@/components/common/badges';
import { formatDateTime } from '@/utils/format';

export function ReportList({ incidents, basePath = '/citizen/history' }) {
  return (
    <ul className="divide-y divide-surface-line">
      {incidents.map((i) => (
        <li key={i.incident_id}>
          <Link to={`${basePath}/${encodeURIComponent(i.incident_id)}`} className="flex items-center gap-3 px-4 py-3 hover:bg-navy-50">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <HazardLabel value={i.hazard_type} />
                <span className="font-mono text-xs text-slate-600">{i.incident_id}</span>
              </div>
              <p className="mt-0.5 truncate text-sm text-slate-700">{i.description}</p>
              <p className="mt-1 text-xs text-slate-600">{formatDateTime(i.created_at)}</p>
            </div>
            <div className="flex shrink-0 flex-col items-end gap-1.5"><StatusBadge value={i.status} /><SeverityBadge value={i.severity} /></div>
            <ChevronRight className="h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
          </Link>
        </li>
      ))}
    </ul>
  );
}
